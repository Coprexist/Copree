/**
 * 未读线的状态管理：消息区可见性判定、本地打勾、未读线推进与距离提示。
 *
 * 可见性以消息滚动容器（消息区）为唯一参照，不使用浏览器视口。滚动回调只安排一次延迟结算，
 * 不读取 DOM 矩形，也不更新 React 状态；结算在滚动停止约 80ms 后进行，读取一次容器与
 * 已渲染消息的位置，按容器 scrollTop 与 clientHeight 扣除顶部悬浮头部、提示条与底部
 * 悬浮输入区，得到消息区可见范围。结算时取可见消息中达到可见比例（短消息露出自身一半、
 * 长消息覆盖消息区一半以上）的最新一条作为已读前沿：前沿及之前的未读候选与实时消息视为
 * 看过，不设停留时长，未读线随之推进到前沿之后。页面隐藏时不结算。
 *
 * 打勾集合只保存在内存中，切换会话时清空。未读线只覆盖进入会话时固定的未读区间；
 * 入场后到达的实时消息由 liveUnseenIds 单独传入，被看到后通过 onLiveSeen 通知父组件。
 */
import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from 'react'
import type { Message } from '../../types/chat'
import { isPageVisible } from '../../hooks/useReadingConversation'
import { CHAT_HEADER_GAP_PX } from '../shared/chatHeaderInset'
import {
  entryUnreadCandidates, isFirstUnreadLoaded, measureMessageVisibility,
  resolveMessageViewport, resolveResidualLine, resolveUnreadHint,
  resolveUnreadLine, resolveUnreadTargetRelation, type MessageBand, type UnreadEntry,
  type UnreadHint, type UnreadLineRelation,
} from '../../utils/unreadViewport'

/** 滚动停止后到结算的延迟（毫秒）：防抖，不用于计算阅读停留时长。 */
export const UNREAD_SETTLE_MS = 80
/** 主线消失时的淡出时长（毫秒），与 index.css 中 .unread-line-leave 保持一致。 */
const UNREAD_LINE_FADE_MS = 300

type LoadingState = 'initial' | 'older' | 'newer' | null

export interface UnreadHintWithTarget extends UnreadHint {
  targetId: number
}

export interface UnreadLineState {
  /** 当前主线目标消息 id；首条未读未加载、全部看完或本次未读已清空时为 null */
  lineId: number | null
  /** 淡色残留线所在消息 id，即上一条未读线的位置 */
  residualId: number | null
  /** 主线消失后正在淡出的旧目标消息 id */
  exitingLineId: number | null
  hint: UnreadHintWithTarget | null
  /** 清空本次入场未读区间：收起主线与提示，保留残留线，不滚动消息区 */
  clearUnread: () => void
}

interface UseUnreadLineOptions {
  conversationKey: string
  conversationType: 'group' | 'dm'
  messages: Message[]
  entryUnread: UnreadEntry | null
  liveUnseenIds: number[]
  userId: number
  loadingState: LoadingState
  composerH: number
  gapPx: number
  /** 布局版本：消息实测高度或窗口高度变化时递增，触发一次重新结算 */
  layoutVersion: number
  windowStart: number
  windowEnd: number
  containerRef: RefObject<HTMLDivElement | null>
  onLiveSeen: (ids: number[]) => void
}

interface LatestState {
  messages: Message[]
  entryUnread: UnreadEntry | null
  candidates: number[]
  firstUnreadLoaded: boolean
  lineId: number | null
  liveUnseenIds: number[]
  loadingState: LoadingState
  composerH: number
  gapPx: number
  windowStart: number
  windowEnd: number
  indexById: Map<number, number>
  onLiveSeen: (ids: number[]) => void
}

function sameHint(a: UnreadHintWithTarget | null, b: UnreadHintWithTarget | null): boolean {
  if (a === b) return true
  if (!a || !b) return false
  return a.direction === b.direction && a.count === b.count && a.targetId === b.targetId
}

interface PositionedBand extends MessageBand {
  id: number
}

/** 在按文档顺序排列的消息区间中，二分查找第一条底边越过消息区可见上边界的位置。 */
function findFirstVisible(bands: PositionedBand[], visibleTop: number): number {
  let lo = 0
  let hi = bands.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (bands[mid].bottom > visibleTop) hi = mid
    else lo = mid + 1
  }
  return lo
}

/** 在按文档顺序排列的消息区间中，二分查找最后一条顶边未越过消息区可见下边界的位置之后一位。 */
function findVisibleEnd(bands: PositionedBand[], visibleBottom: number, from: number): number {
  let lo = from
  let hi = bands.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (bands[mid].top < visibleBottom) lo = mid + 1
    else hi = mid
  }
  return lo
}

export function useUnreadLine(options: UseUnreadLineOptions): UnreadLineState {
  const {
    conversationKey, conversationType, messages, entryUnread, liveUnseenIds,
    userId, loadingState, composerH, gapPx, layoutVersion, windowStart, windowEnd,
    containerRef, onLiveSeen,
  } = options

  const candidates = useMemo(
    () => entryUnreadCandidates(messages, entryUnread, conversationType, userId),
    [messages, entryUnread, conversationType, userId],
  )
  const firstUnreadLoaded = useMemo(
    () => isFirstUnreadLoaded(messages, entryUnread),
    [messages, entryUnread],
  )
  const indexById = useMemo(() => {
    const map = new Map<number, number>()
    messages.forEach((msg, index) => map.set(msg.id, index))
    return map
  }, [messages])

  // 本次入场未读区间里已被已读前沿覆盖的候选 id；切换会话时清空
  const seenRef = useRef<Set<number>>(new Set())
  const [lineVersion, setLineVersion] = useState(0)
  // 本次入场未读区间已被用户清空：隐藏主线与提示，保留残留线；切换会话时重置
  const entryClearedRef = useRef(false)
  const [entryCleared, setEntryCleared] = useState(false)
  const lineId = useMemo(
    () => (entryCleared ? null : resolveUnreadLine(candidates, seenRef.current, firstUnreadLoaded)),
    [candidates, firstUnreadLoaded, lineVersion, entryCleared],
  )
  const residualRef = useRef<number | null>(null)
  const exitingRef = useRef<number | null>(null)
  const [residualId, setResidualId] = useState<number | null>(null)
  const [exitingLineId, setExitingLineId] = useState<number | null>(null)
  const [hint, setHint] = useState<UnreadHintWithTarget | null>(null)

  const latestRef = useRef<LatestState>({
    messages, entryUnread, candidates, firstUnreadLoaded, lineId, liveUnseenIds,
    loadingState, composerH, gapPx, windowStart, windowEnd, indexById, onLiveSeen,
  })
  latestRef.current = {
    messages, entryUnread, candidates, firstUnreadLoaded, lineId, liveUnseenIds,
    loadingState, composerH, gapPx, windowStart, windowEnd, indexById, onLiveSeen,
  }

  const settleTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const exitTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const settleRef = useRef<() => void>(() => {})

  const scheduleSettle = useCallback((delay = UNREAD_SETTLE_MS) => {
    if (settleTimerRef.current != null) clearTimeout(settleTimerRef.current)
    settleTimerRef.current = setTimeout(() => {
      settleTimerRef.current = null
      settleRef.current()
    }, Math.max(0, delay))
  }, [])

  const clearExit = useCallback(() => {
    if (exitTimerRef.current != null) {
      clearTimeout(exitTimerRef.current)
      exitTimerRef.current = null
    }
    if (exitingRef.current != null) {
      exitingRef.current = null
      setExitingLineId(null)
    }
  }, [])

  const startExit = useCallback((id: number) => {
    // 系统开启减少动态效果时不保留淡出层，淡色残留线立即出现
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    exitingRef.current = id
    setExitingLineId(id)
    if (exitTimerRef.current != null) clearTimeout(exitTimerRef.current)
    exitTimerRef.current = setTimeout(() => {
      exitTimerRef.current = null
      exitingRef.current = null
      setExitingLineId(null)
    }, UNREAD_LINE_FADE_MS)
  }, [])

  const clearUnread = useCallback(() => {
    if (entryClearedRef.current) return
    entryClearedRef.current = true
    const previousLineId = latestRef.current.lineId
    const nextResidual = resolveResidualLine(previousLineId, null, residualRef.current)
    if (nextResidual !== residualRef.current) {
      residualRef.current = nextResidual
      setResidualId(nextResidual)
    }
    if (previousLineId != null) startExit(previousLineId)
    else clearExit()
    setHint(null)
    setEntryCleared(true)
  }, [clearExit, startExit])

  const settle = () => {
    const container = containerRef.current
    const latest = latestRef.current
    if (!container || latest.loadingState !== null) return
    if (!isPageVisible()) return
    if (latest.entryUnread == null && latest.liveUnseenIds.length === 0) {
      setHint((prev) => (prev ? null : prev))
      return
    }
    const cleared = entryClearedRef.current

    const containerRect = container.getBoundingClientRect()
    const scrollTop = container.scrollTop
    const padTop = parseFloat(getComputedStyle(container).paddingTop) || 0
    // 消息区可见范围：以滚动容器内容坐标为基准，顶部扣掉悬浮头部与提示条，底部扣掉悬浮输入区。
    // 消息位置统一换算到同一内容坐标系，不使用浏览器视口，也不受页面滚动影响。
    const viewport = resolveMessageViewport({
      scrollTop,
      clientHeight: container.clientHeight,
      paddingTop: padTop,
      composerHeight: latest.composerH,
      headerGap: CHAT_HEADER_GAP_PX,
    })
    const els = Array.from(container.querySelectorAll<HTMLElement>('[data-message-id]'))
    const bands: PositionedBand[] = []
    const bandById = new Map<number, PositionedBand>()
    for (const el of els) {
      const id = Number(el.dataset.messageId)
      if (!Number.isFinite(id) || id <= 0) continue
      const rect = el.getBoundingClientRect()
      const band: PositionedBand = {
        id,
        top: rect.top - containerRect.top + scrollTop,
        bottom: rect.bottom - containerRect.top + scrollTop,
      }
      bands.push(band)
      bandById.set(id, band)
    }
    const hasViewport = viewport.bottom > viewport.top && bands.length > 0
    const firstVisiblePos = hasViewport ? findFirstVisible(bands, viewport.top) : 0
    const visibleEndPos = hasViewport ? findVisibleEnd(bands, viewport.bottom, firstVisiblePos) : 0
    const visibleBands = hasViewport ? bands.slice(firstVisiblePos, visibleEndPos) : []
    const firstVisibleIndex = visibleBands.length > 0
      ? (latest.indexById.get(visibleBands[0].id) ?? -1)
      : -1
    const lastVisibleIndex = visibleBands.length > 0
      ? (latest.indexById.get(visibleBands[visibleBands.length - 1].id) ?? -1)
      : -1

    // 已读前沿：当前可见消息中达到可见比例（短消息露出自身一半、长消息覆盖消息区一半）的最新一条。
    // 前沿及之前的未读候选与实时消息视为看过，不设停留时长；未读线随之推进到前沿之后。
    let frontier: number | null = null
    for (const band of visibleBands) {
      if (measureMessageVisibility(band, viewport).visible && (frontier == null || band.id > frontier)) {
        frontier = band.id
      }
    }

    let nextLineId = latest.lineId
    if (frontier != null) {
      const newlySeen = cleared
        ? []
        : latest.candidates.filter((id) => id <= frontier && !seenRef.current.has(id))
      const liveSeen = latest.liveUnseenIds.filter((id) => id <= frontier)
      if (newlySeen.length > 0) {
        const previousLineId = cleared ? null : latest.lineId
        for (const id of newlySeen) seenRef.current.add(id)
        nextLineId = cleared ? null : resolveUnreadLine(latest.candidates, seenRef.current, latest.firstUnreadLoaded)
        const nextResidual = resolveResidualLine(previousLineId, nextLineId, residualRef.current)
        if (nextResidual !== residualRef.current) {
          residualRef.current = nextResidual
          setResidualId(nextResidual)
        }
        if (previousLineId != null && nextLineId == null) {
          startExit(previousLineId)
        } else if (nextLineId != null) {
          clearExit()
        }
        setLineVersion((version) => version + 1)
      }
      if (liveSeen.length > 0) latest.onLiveSeen(liveSeen)
    }

    let nextHint: UnreadHintWithTarget | null = null
    if (!cleared && latest.entryUnread != null) {
      if (!latest.firstUnreadLoaded) {
        nextHint = { direction: 'up', count: null, targetId: latest.entryUnread.firstUnreadId }
      } else if (nextLineId != null) {
        const lineIndex = latest.indexById.get(nextLineId) ?? -1
        let relation: UnreadLineRelation
        const targetBand = bandById.get(nextLineId)
        if (targetBand) {
          relation = resolveUnreadTargetRelation(targetBand, viewport)
        } else if (lineIndex >= 0 && lineIndex < latest.windowStart) {
          relation = 'above'
        } else if (lineIndex >= 0 && lineIndex >= latest.windowEnd) {
          relation = 'below'
        } else if (firstVisibleIndex >= 0 && lineIndex >= 0 && lineIndex < firstVisibleIndex) {
          relation = 'above'
        } else {
          relation = 'below'
        }
        const base = resolveUnreadHint({
          hasEntry: true,
          firstUnreadLoaded: true,
          lineId: nextLineId,
          lineIndex,
          lineRelation: relation,
          firstVisibleIndex,
          lastVisibleIndex,
        })
        if (base) nextHint = { ...base, targetId: nextLineId }
      }
    }
    setHint((prev) => (sameHint(prev, nextHint) ? prev : nextHint))
  }
  settleRef.current = settle

  // 切换会话：清空打勾集合、残留线与提示
  useEffect(() => {
    seenRef.current.clear()
    if (settleTimerRef.current != null) {
      clearTimeout(settleTimerRef.current)
      settleTimerRef.current = null
    }
    if (exitTimerRef.current != null) {
      clearTimeout(exitTimerRef.current)
      exitTimerRef.current = null
    }
    residualRef.current = null
    exitingRef.current = null
    entryClearedRef.current = false
    setEntryCleared(false)
    setResidualId(null)
    setExitingLineId(null)
    setHint(null)
    setLineVersion((version) => version + 1)
    scheduleSettle(0)
  }, [conversationKey, scheduleSettle])

  // 滚动只重置结算计时器；页面隐藏时不结算，回到前台后重新结算
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const onScroll = () => scheduleSettle(UNREAD_SETTLE_MS)
    container.addEventListener('scroll', onScroll, { passive: true })
    const onVisibility = () => {
      if (isPageVisible()) scheduleSettle(UNREAD_SETTLE_MS)
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      container.removeEventListener('scroll', onScroll)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [containerRef, scheduleSettle])

  // 消息、快照、实时未看列表、布局或加载状态变化后重新结算
  useEffect(() => {
    if (loadingState === 'initial') {
      setHint((prev) => (prev ? null : prev))
      return
    }
    scheduleSettle(UNREAD_SETTLE_MS)
  }, [messages, entryUnread, liveUnseenIds, loadingState, composerH, gapPx, layoutVersion, scheduleSettle])

  useEffect(() => () => {
    if (settleTimerRef.current != null) clearTimeout(settleTimerRef.current)
    if (exitTimerRef.current != null) clearTimeout(exitTimerRef.current)
  }, [])

  return { lineId, residualId, exitingLineId, hint, clearUnread }
}

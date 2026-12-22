/**
 * 聊天消息列表：滚动容器、虚拟窗口、高度测量、上下哨兵，以及未读线、未读提示与底部按钮。
 *
 * 职责边界：本组件负责滚动与视口内的渲染调度；消息数据、加载、发送、已读游标与实时未看队列由 ChatView 持有。
 * 滚动状态（scrollTop / viewportH）只影响本组件；非虚拟化会话滚动时不写入 React 状态。
 * 未读线的可见性与打勾由 useUnreadLine 在滚动停止后结算，滚动回调不读取 DOM 矩形。
 */
import {
  forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState,
  type ReactNode, type RefObject,
} from 'react'
import { ArrowDown, ArrowUp, Loader2, MessageSquare, X } from 'lucide-react'
import { useT } from '../../i18n/I18nContext'
import { BOTTOM_THRESHOLD } from '../../hooks/useStickToBottom'
import { scrollToInContainer } from '../../utils/scroll'
import { isLocateSettled, resolveLocatePosition } from '../../utils/scrollLocate'
import {
  estimateItemHeight, cumulativeHeights, shouldVirtualize, visibleRange,
  measureCompensation, anchorCompensation, shouldLocateUnread,
} from '../../utils/scrollVirtual'
import { resolveReply } from '../../utils/replyPreview'
import { EmptyState, LoadFailure } from '../ui'
import type { Message } from '../../types/chat'
import type { UnreadEntry } from '../../utils/unreadViewport'
import { UnreadLine, UnreadResidual } from './UnreadLine'
import { useUnreadLine } from './useUnreadLine'

type LoadingState = 'initial' | 'older' | 'newer' | null

const AUTO_LOCATE_RECENT = 10
const SCROLL_RETRY_MS = 60
const SCROLL_RETRY_MAX = 8
/** 虚拟窗口：视口上下的额外渲染范围。 */
const VIRTUAL_OVERSCAN = 40
const OVERSCAN_PX = 1200

/** 读取当前消息间距（--msg-mb，单位 px）；密度或断点切换时由监听器重新读取。 */
function readMsgGap(): number {
  if (typeof window === 'undefined') return 20
  const value = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--msg-mb'))
  return Number.isFinite(value) && value > 0 ? value : 20
}

export interface MessageListHandle {
  /**
   * 定位到某条消息。center=true 时居中于消息可见区（长消息顶部对齐），否则对齐到头部下方。
   * smooth=false 立即定位（用于替换窗口后的首次定位）；onArrived 在定位结束（到达、停住或超时）后调用，
   * 被新定位取代时不调用。
   */
  scrollToMessage: (messageId: number, center?: boolean, smooth?: boolean, onArrived?: () => void) => void
  /** 定位到未读线目标消息：让未读线停在头部下方可见。 */
  scrollToUnread: (messageId: number) => void
  scrollToBottom: (smooth?: boolean) => void
  /** 加载旧页前记录视口里最上面那条已渲染消息与它的屏幕位置。 */
  captureAnchor: () => void
  /** 加载旧页后把锚点消息拉回原来的屏幕位置。 */
  restoreAnchor: () => void
}

interface MessageListProps {
  /** 会话身份：变化时重置滚动、测量与未读状态 */
  conversationKey: string
  conversationType: 'group' | 'dm'
  messages: Message[]
  /** 渲染一条消息（不含外层 data-message-id 容器与未读线标记） */
  renderMessage: (msg: Message) => ReactNode
  /** 进入会话时固定的未读区间 */
  entryUnread: UnreadEntry | null
  /** 入场后到达且尚未看到的实时消息 id */
  liveUnseenIds: number[]
  userId: number
  hasMoreBefore: boolean
  hasMoreAfter: boolean
  loadingState: LoadingState
  loadFailed: boolean
  onRetryInitial: () => void
  onLoadOlder: () => void
  onLoadNewer: () => void
  onAtBottomChange: (atBottom: boolean) => void
  /** 实时消息被看到后通知父组件从本地未看列表移除 */
  onLiveSeen: (ids: number[]) => void
  /** 点击未读提示时定位到未读线目标 */
  onLocateUnread: (targetId: number) => void
  composerH: number
  containerRef: RefObject<HTMLDivElement | null>
  /** 当前搜索定位到的消息 id：整条淡色高亮，切换结果或关闭搜索后清空 */
  highlightMessageId?: number | null
  /** 当前窗口下方还有未加载消息时，回到底部改为直接加载最新一页 */
  onReturnToLatest?: () => void
}

/** 返回使目标消息顶部位于头部下方且上方间隙可见的滚动偏移（offset 参数取负值）。 */
function revealTopOffset(container: HTMLElement, extraPx: number): number {
  const padTop = parseFloat(getComputedStyle(container).paddingTop) || 0
  return -(padTop + extraPx)
}

/**
 * 上下哨兵：滚到边界就去加载下一页。
 * 加载状态与方向变化时重建观察器；游标由父组件持有，回调不依赖消息列表本身。
 */
function useSentinel({
  containerRef, sentinelRef, hasMore, loadingState, onLoad,
}: {
  containerRef: RefObject<HTMLDivElement | null>
  sentinelRef: RefObject<HTMLDivElement | null>
  hasMore: boolean
  loadingState: LoadingState
  onLoad: () => void
}) {
  useEffect(() => {
    const sentinel = sentinelRef.current
    if (!sentinel) return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting && hasMore && !loadingState) onLoad()
      },
      { root: containerRef.current, threshold: 0.1 },
    )
    observer.observe(sentinel)
    return () => observer.disconnect()
  }, [hasMore, loadingState, onLoad, containerRef, sentinelRef])
}

const MessageList = forwardRef<MessageListHandle, MessageListProps>(function MessageList({
  conversationKey, conversationType, messages, renderMessage, entryUnread, liveUnseenIds, userId,
  hasMoreBefore, hasMoreAfter, loadingState, loadFailed, onRetryInitial,
  onLoadOlder, onLoadNewer, onAtBottomChange, onLiveSeen, onLocateUnread, composerH, containerRef,
  highlightMessageId = null, onReturnToLatest,
}, ref) {
  const t = useT()
  const [gapPx, setGapPx] = useState(readMsgGap)
  useEffect(() => {
    const sync = () => setGapPx(readMsgGap())
    const media = window.matchMedia('(min-width: 768px)')
    media.addEventListener('change', sync)
    const observer = new MutationObserver(sync)
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-ui-density'] })
    return () => {
      media.removeEventListener('change', sync)
      observer.disconnect()
    }
  }, [])
  const [scrollTop, setScrollTop] = useState(0)
  const [viewportH, setViewportH] = useState(600)
  const [measureVersion, setMeasureVersion] = useState(0)
  const [atBottom, setAtBottom] = useState(true)

  const topSentinelRef = useRef<HTMLDivElement>(null)
  const bottomSentinelRef = useRef<HTMLDivElement>(null)
  const isAtBottomRef = useRef(true)
  const isAutoScrollingRef = useRef(false)
  const autoScrollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const anchorRef = useRef<{ id: number; top: number } | null>(null)
  const prevMessageCountRef = useRef(0)
  const unreadLocatedRef = useRef<number | null>(null)
  // 首屏定位到未读线后，图片与内容迟到变高会把目标推离视口；在用户操作前按实测高度重新对齐
  const pendingLocateRef = useRef<{ id: number } | null>(null)
  const locateTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const retryTimersRef = useRef<Set<ReturnType<typeof setTimeout>>>(new Set())
  const lastRangeRef = useRef<{ start: number; end: number } | null>(null)
  // 消息定位的请求序号与重试定时器：新的定位会取消旧的等待，只跟随最后一次目标
  const locateRunRef = useRef(0)
  const messageLocateTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const messageWrapRef = useRef<HTMLDivElement | null>(null)

  // ── 高度测量 ──
  const measuredRef = useRef<Map<number, number>>(new Map())
  const observedRef = useRef<Map<Element, number>>(new Map())
  const observerRef = useRef<ResizeObserver | null>(null)
  const refCallbacksRef = useRef<Map<number, (el: HTMLDivElement | null) => void | (() => void)>>(new Map())

  const messageById = useMemo(() => new Map(messages.map((m) => [m.id, m])), [messages])
  // 引用缩略图优先取后端摘要的 image（跨页可用），缺失时回退本地消息列表；撤回与缺失不显示缩略图。
  const replyImageIds = useMemo(() => {
    const ids = new Set<number>()
    const lookup = { findMessage: (id: number) => messageById.get(id) }
    for (const m of messages) {
      if (m.reply_to == null && !m.reply) continue
      const preview = resolveReply(m, lookup)
      if (preview?.image) ids.add(m.id)
    }
    return ids
  }, [messages, messageById])
  const heights = useMemo(() => messages.map((m) => {
    const measured = measuredRef.current.get(m.id)
    return measured ?? estimateItemHeight(m, replyImageIds.has(m.id))
  }), [messages, replyImageIds, measureVersion])
  const cumHeights = useMemo(() => cumulativeHeights(heights), [heights])
  const totalHeight = cumHeights[cumHeights.length - 1] || 0

  const virtualized = shouldVirtualize(messages.length)
  const windowRange = useMemo(() => {
    if (!virtualized) return { s: 0, e: messages.length }
    const { start, end } = visibleRange(cumHeights, scrollTop, viewportH, OVERSCAN_PX, VIRTUAL_OVERSCAN)
    return { s: start, e: end }
  }, [virtualized, cumHeights, scrollTop, viewportH, messages.length])

  // 滚动回调通过 ref 读取最新值，不需要因滚动位置重建监听
  const virtualizedRef = useRef(virtualized)
  virtualizedRef.current = virtualized
  const cumHeightsRef = useRef(cumHeights)
  cumHeightsRef.current = cumHeights
  const heightsRef = useRef(heights)
  heightsRef.current = heights
  const windowRangeRef = useRef(windowRange)
  windowRangeRef.current = windowRange

  const setAtBottomInternal = useCallback((next: boolean) => {
    if (isAtBottomRef.current === next) return
    isAtBottomRef.current = next
    setAtBottom(next)
    onAtBottomChange(next)
  }, [onAtBottomChange])

  const markAutoScrolling = useCallback((ms = 500) => {
    isAutoScrollingRef.current = true
    if (autoScrollTimerRef.current) clearTimeout(autoScrollTimerRef.current)
    autoScrollTimerRef.current = setTimeout(() => {
      isAutoScrollingRef.current = false
      autoScrollTimerRef.current = null
      const el = containerRef.current
      if (!el) return
      if (virtualizedRef.current) {
        const next = visibleRange(cumHeightsRef.current, el.scrollTop, el.clientHeight, OVERSCAN_PX, VIRTUAL_OVERSCAN)
        const last = lastRangeRef.current
        if (!last || next.start !== last.start || next.end !== last.end) setScrollTop(el.scrollTop)
        setViewportH(el.clientHeight)
      }
      setAtBottomInternal(el.scrollHeight - el.scrollTop - el.clientHeight < BOTTOM_THRESHOLD)
    }, ms)
  }, [containerRef, setAtBottomInternal])

  // ── 实测高度：渲染出来的每条量一次，迟到变化再报 ──
  const estimatorRef = useRef<(id: number) => number>(() => 0)
  estimatorRef.current = (id: number) => {
    const msg = messageById.get(id)
    if (!msg) return 0
    return estimateItemHeight(msg, replyImageIds.has(msg.id))
  }
  const registerMeasured = useCallback((id: number, el: HTMLElement | null) => {
    if (!el) return
    observedRef.current.set(el, id)
    // 进 DOM 时先用估算占位，ResizeObserver 第一次报回实测值后再计算差值
    if (!measuredRef.current.has(id)) measuredRef.current.set(id, estimatorRef.current(id))
    observerRef.current?.observe(el)
    return () => {
      observedRef.current.delete(el)
      observerRef.current?.unobserve(el)
    }
  }, [])

  /** ref 回调按消息 id 缓存：同一条消息重渲染时不重新挂观察器 */
  const refCallbackFor = useCallback((id: number) => {
    let callback = refCallbacksRef.current.get(id)
    if (!callback) {
      callback = (el: HTMLDivElement | null) => registerMeasured(id, el)
      refCallbacksRef.current.set(id, callback)
    }
    return callback
  }, [registerMeasured])

  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const observer = new ResizeObserver((entries) => {
      const containerTop = container.getBoundingClientRect().top
      // 贴底时内容变高后保持贴底；不贴底时只补偿视口上方的差值，视口内与视口下方不动
      const stick = isAtBottomRef.current
      let changed = false
      let viewportChanged = false
      for (const entry of entries) {
        if (entry.target === container) {
          viewportChanged = true
          continue
        }
        const el = entry.target as HTMLElement
        const id = observedRef.current.get(el)
        if (id == null) continue
        const next = Math.round(entry.contentRect.height)
        const prev = measuredRef.current.get(id)
        if (prev != null && Math.abs(prev - next) < 1) continue
        measuredRef.current.set(id, next)
        changed = true
        if (stick) continue
        const shift = measureCompensation(
          el.getBoundingClientRect().bottom - containerTop, next - (prev ?? next))
        if (shift) container.scrollTop += shift
      }
      // 在 ResizeObserver 回调内同步贴底：高度变化与布局 effect 之间隔着一次状态更新，
      // 等待布局 effect 会先显示一帧偏移；语音文稿、图片与活动提示条都会迟到变高。
      if (stick && (changed || viewportChanged)) {
        container.scrollTop = container.scrollHeight
      }
      if (changed) setMeasureVersion((v) => v + 1)
    })
    observerRef.current = observer
    observer.observe(container)
    observedRef.current.forEach((_id, el) => observer.observe(el))
    return () => {
      observer.disconnect()
      observerRef.current = null
    }
  }, [containerRef])

  // 贴底时内容高度变化后重新贴底，在布局阶段执行，不出现中间帧
  useLayoutEffect(() => {
    if (!isAtBottomRef.current) return
    const el = containerRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [measureVersion, composerH, containerRef])

  // 切换会话：重置滚动、测量与未读定位状态
  useEffect(() => {
    isAtBottomRef.current = true
    isAutoScrollingRef.current = false
    if (autoScrollTimerRef.current) { clearTimeout(autoScrollTimerRef.current); autoScrollTimerRef.current = null }
    retryTimersRef.current.forEach(clearTimeout)
    retryTimersRef.current.clear()
    locateRunRef.current += 1
    if (messageLocateTimerRef.current) { clearTimeout(messageLocateTimerRef.current); messageLocateTimerRef.current = null }
    anchorRef.current = null
    prevMessageCountRef.current = 0
    unreadLocatedRef.current = null
    pendingLocateRef.current = null
    if (locateTimerRef.current) { clearTimeout(locateTimerRef.current); locateTimerRef.current = null }
    measuredRef.current.clear()
    observedRef.current.clear()
    refCallbacksRef.current.clear()
    lastRangeRef.current = null
    setAtBottom(true)
    setScrollTop(0)
    setMeasureVersion((v) => v + 1)
    onAtBottomChange(true)
  }, [conversationKey, onAtBottomChange])

  useEffect(() => () => {
    if (autoScrollTimerRef.current) clearTimeout(autoScrollTimerRef.current)
    if (locateTimerRef.current) clearTimeout(locateTimerRef.current)
    if (messageLocateTimerRef.current) clearTimeout(messageLocateTimerRef.current)
    locateRunRef.current += 1
    retryTimersRef.current.forEach(clearTimeout)
    retryTimersRef.current.clear()
  }, [])

  const firstUnreadId = entryUnread?.firstUnreadId ?? null

  // ── 首屏定位（paint 之前执行）──
  // 首条未读在最新 AUTO_LOCATE_RECENT 条内时定位到它，否则停在最新。
  // 未读快照可能晚于首屏到达：首屏已停在最新时仍补一次定位。
  useLayoutEffect(() => {
    if (loadingState !== null || messages.length === 0) return
    const container = containerRef.current
    if (!container) return
    const firstPaint = prevMessageCountRef.current === 0
    const unreadIdx = firstUnreadId ? messages.findIndex((m) => m.id === firstUnreadId) : -1
    const locateUnread = shouldLocateUnread(unreadIdx, messages.length, AUTO_LOCATE_RECENT)
    const unreadNotLocated = firstUnreadId != null && unreadLocatedRef.current !== firstUnreadId
    if (!firstPaint && !(unreadNotLocated && locateUnread)) return
    if (firstPaint) prevMessageCountRef.current = messages.length
    if (unreadNotLocated && locateUnread) {
      unreadLocatedRef.current = firstUnreadId
      pendingLocateRef.current = { id: firstUnreadId }
      if (locateTimerRef.current) clearTimeout(locateTimerRef.current)
      locateTimerRef.current = setTimeout(() => {
        pendingLocateRef.current = null
        locateTimerRef.current = null
      }, 3000)
      setAtBottomInternal(false)
      const msgEl = container.querySelector(`[data-message-id="${firstUnreadId}"]`)
      if (msgEl) {
        markAutoScrolling()
        scrollToInContainer(container, msgEl as HTMLElement, { offset: revealTopOffset(container, gapPx / 2 + 2) })
      } else {
        container.scrollTop = cumHeights[unreadIdx] ?? 0
      }
    } else if (firstPaint) {
      setAtBottomInternal(true)
      if (container.scrollHeight > container.clientHeight) {
        container.scrollTop = container.scrollHeight
      }
    }
  }, [loadingState, messages, firstUnreadId, markAutoScrolling, cumHeights, containerRef, setAtBottomInternal, gapPx])

  // 定位未读线后，实测高度变化（图片与字体迟到加载）可能把目标推离视口；用户操作前重新对齐
  useLayoutEffect(() => {
    const pending = pendingLocateRef.current
    if (!pending || loadingState !== null) return
    const container = containerRef.current
    if (!container) return
    const msgEl = container.querySelector(`[data-message-id="${pending.id}"]`)
    if (!msgEl) return
    markAutoScrolling()
    scrollToInContainer(container, msgEl as HTMLElement, {
      offset: revealTopOffset(container, gapPx / 2 + 2),
    })
  }, [measureVersion, composerH, loadingState, containerRef, gapPx, markAutoScrolling])

  // 用户主动交互后停止自动对齐，避免与手动滚动争夺位置
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const stop = () => { pendingLocateRef.current = null }
    container.addEventListener('wheel', stop, { passive: true })
    container.addEventListener('touchstart', stop, { passive: true })
    container.addEventListener('pointerdown', stop)
    container.addEventListener('keydown', stop)
    return () => {
      container.removeEventListener('wheel', stop)
      container.removeEventListener('touchstart', stop)
      container.removeEventListener('pointerdown', stop)
      container.removeEventListener('keydown', stop)
    }
  }, [containerRef])

  // ── 滚动：只更新列表自身状态 ──
  // 非虚拟化会话不因滚动写入 React 状态；虚拟化会话只在渲染窗口跨越条目时更新 scrollTop。
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    let rafId = 0
    const handleScroll = () => {
      if (rafId) return
      rafId = requestAnimationFrame(() => {
        rafId = 0
        const { scrollTop: st, scrollHeight, clientHeight } = container
        const syncWindow = () => {
          if (!virtualizedRef.current) return
          const next = visibleRange(cumHeightsRef.current, st, clientHeight, OVERSCAN_PX, VIRTUAL_OVERSCAN)
          const last = lastRangeRef.current
          if (!last || next.start !== last.start || next.end !== last.end) {
            setScrollTop((prev) => (Math.abs(prev - st) > 1 ? st : prev))
          }
          setViewportH((prev) => (prev === clientHeight ? prev : clientHeight))
        }
        if (isAutoScrollingRef.current) {
          // 平滑定位或回到底部期间，虚拟窗口仍需跟随视口，否则滚动经过的区域会空白；
          // 贴底状态统一在自动滚动结束后结算，避免经过中间位置时闪烁
          syncWindow()
          return
        }
        pendingLocateRef.current = null
        setAtBottomInternal(scrollHeight - st - clientHeight < BOTTOM_THRESHOLD)
        syncWindow()
      })
    }
    container.addEventListener('scroll', handleScroll, { passive: true })
    return () => {
      container.removeEventListener('scroll', handleScroll)
      if (rafId) cancelAnimationFrame(rafId)
    }
  }, [containerRef, setAtBottomInternal])

  useEffect(() => {
    lastRangeRef.current = { start: windowRange.s, end: windowRange.e }
  }, [windowRange.s, windowRange.e])

  // ── 滚动辅助 ──
  const scrollToBottom = useCallback((smooth = true) => {
    const el = containerRef.current
    if (!el) return
    markAutoScrolling()
    setAtBottomInternal(true)
    el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'instant' })
  }, [containerRef, markAutoScrolling, setAtBottomInternal])

  // 回到底部：当前窗口下方还有未加载的历史时直接加载最新一页，避免逐页滚动补齐长距离缺口
  const goToLatest = useCallback(() => {
    if (hasMoreAfter && onReturnToLatest) onReturnToLatest()
    else scrollToBottom(true)
  }, [hasMoreAfter, onReturnToLatest, scrollToBottom])

  const scrollToMessage = useCallback((messageId: number, center = false, smooth = true, onArrived?: () => void) => {
    const el = containerRef.current
    if (!el) return
    const idx = messages.findIndex((m) => m.id === messageId)
    if (idx < 0) return
    const run = ++locateRunRef.current
    if (messageLocateTimerRef.current) {
      clearTimeout(messageLocateTimerRef.current)
      messageLocateTimerRef.current = null
    }
    const mode = center ? 'center' : 'top'
    const readTarget = (msgEl: HTMLElement | null) => {
      const elRect = el.getBoundingClientRect()
      if (msgEl) {
        const rect = msgEl.getBoundingClientRect()
        return { offsetTop: rect.top - elRect.top, height: rect.height || heightsRef.current[idx] || 0 }
      }
      // 目标未渲染（虚拟窗口外）：按累计高度估算消息顶部在滚动内容中的位置
      const wrap = messageWrapRef.current
      const wrapContentTop = wrap
        ? wrap.getBoundingClientRect().top - elRect.top + el.scrollTop
        : el.scrollTop
      const contentTop = wrapContentTop + (cumHeightsRef.current[idx] ?? 0)
      return { offsetTop: contentTop - el.scrollTop, height: heightsRef.current[idx] || 0 }
    }
    const locateTop = (msgEl: HTMLElement | null) => {
      const target = readTarget(msgEl)
      return resolveLocatePosition({
        currentScrollTop: el.scrollTop,
        targetOffsetTop: target.offsetTop,
        targetHeight: target.height,
        containerHeight: el.clientHeight,
        scrollHeight: el.scrollHeight,
        paddingTop: parseFloat(getComputedStyle(el).paddingTop) || 0,
        composerHeight: composerH,
        mode,
      })
    }
    let tries = 0
    let jumped = false
    // 平滑滚动的到达判定：按帧检查位置稳定或到达目标；被新定位取代后停止
    const notifyArrived = (targetTop: number) => {
      if (!onArrived) return
      const startedAt = performance.now()
      let lastTop = el.scrollTop
      let lastMoveAt = startedAt
      const tick = () => {
        if (run !== locateRunRef.current) return
        const now = performance.now()
        const top = el.scrollTop
        if (Math.abs(top - lastTop) > 0.5) {
          lastTop = top
          lastMoveAt = now
        }
        if (isLocateSettled({
          elapsedMs: now - startedAt,
          sinceMoveMs: now - lastMoveAt,
          distance: Math.abs(top - targetTop),
        })) {
          onArrived()
          return
        }
        requestAnimationFrame(tick)
      }
      requestAnimationFrame(tick)
    }
    const align = () => {
      if (run !== locateRunRef.current) return
      const msgEl = el.querySelector<HTMLElement>(`[data-message-id="${messageId}"]`)
      const range = windowRangeRef.current
      const outsideWindow = virtualizedRef.current && (idx < range.s || idx >= range.e)
      if (!msgEl && !outsideWindow) {
        // 非虚拟化或目标应在渲染窗口内：等 DOM 挂载后再定位，不先移动视口
        if (tries++ < SCROLL_RETRY_MAX) {
          messageLocateTimerRef.current = setTimeout(() => {
            messageLocateTimerRef.current = null
            align()
          }, SCROLL_RETRY_MS)
        }
        return
      }
      const next = locateTop(msgEl)
      setAtBottomInternal(false)
      if (Math.abs(next.scrollTop - el.scrollTop) <= 1) {
        onArrived?.()
        return
      }
      if (!msgEl) {
        // 目标在虚拟窗口外：按估算位置即时移窗让目标进入渲染范围；后续只做一次精确对齐，不播放平滑动画
        jumped = true
        markAutoScrolling(500)
        el.scrollTop = next.scrollTop
      } else if (smooth && !jumped) {
        // 目标已渲染：从当前滚动位置直接平滑到目标在可见区的位置，不先瞬移
        markAutoScrolling(800)
        el.scrollTo({ top: next.scrollTop, behavior: 'smooth' })
        notifyArrived(next.scrollTop)
        return
      } else {
        markAutoScrolling(500)
        el.scrollTop = next.scrollTop
        onArrived?.()
      }
      if (!msgEl && tries++ < SCROLL_RETRY_MAX) {
        messageLocateTimerRef.current = setTimeout(() => {
          messageLocateTimerRef.current = null
          align()
        }, SCROLL_RETRY_MS)
      }
    }
    align()
  }, [messages, composerH, markAutoScrolling, setAtBottomInternal])

  const scrollToUnread = useCallback((messageId: number) => {
    const el = containerRef.current
    if (!el) return
    const idx = messages.findIndex((m) => m.id === messageId)
    if (idx < 0 || cumHeights[idx] === undefined) return
    el.scrollTop = Math.max(0, cumHeights[idx] - 80)
    setAtBottomInternal(false)
    let tries = 0
    const align = () => {
      const msgEl = el.querySelector(`[data-message-id="${messageId}"]`)
      if (!msgEl) {
        if (tries++ < SCROLL_RETRY_MAX) {
          const timer = setTimeout(() => {
            retryTimersRef.current.delete(timer)
            align()
          }, SCROLL_RETRY_MS)
          retryTimersRef.current.add(timer)
        }
        return
      }
      markAutoScrolling()
      scrollToInContainer(el, msgEl as HTMLElement, {
        smooth: true,
        offset: revealTopOffset(el, gapPx / 2 + 2),
      })
    }
    align()
  }, [containerRef, messages, cumHeights, gapPx, markAutoScrolling, setAtBottomInternal])

  const captureAnchor = useCallback(() => {
    const container = containerRef.current
    if (!container) return
    const containerTop = container.getBoundingClientRect().top
    let anchor: { id: number; top: number } | null = null
    for (const el of container.querySelectorAll<HTMLElement>('[data-message-id]')) {
      if (el.getBoundingClientRect().bottom > containerTop) {
        anchor = { id: Number(el.dataset.messageId), top: el.getBoundingClientRect().top }
        break
      }
    }
    anchorRef.current = anchor
  }, [containerRef])

  const restoreAnchor = useCallback(() => {
    requestAnimationFrame(() => {
      const container = containerRef.current
      const anchor = anchorRef.current
      anchorRef.current = null
      if (!container || !anchor) return
      const el = container.querySelector<HTMLElement>(`[data-message-id="${anchor.id}"]`)
      if (!el) return
      const shift = anchorCompensation(anchor.top, el.getBoundingClientRect().top)
      if (shift) container.scrollTop += shift
    })
  }, [containerRef])

  useImperativeHandle(ref, () => ({
    scrollToMessage, scrollToUnread, scrollToBottom, captureAnchor, restoreAnchor,
  }), [scrollToMessage, scrollToUnread, scrollToBottom, captureAnchor, restoreAnchor])

  useSentinel({
    containerRef, sentinelRef: topSentinelRef, hasMore: hasMoreBefore, loadingState, onLoad: onLoadOlder,
  })
  useSentinel({
    containerRef, sentinelRef: bottomSentinelRef, hasMore: hasMoreAfter, loadingState, onLoad: onLoadNewer,
  })

  // ── 未读线：滚动停止后结算 ──
  const { lineId, residualId, exitingLineId, hint, clearUnread } = useUnreadLine({
    conversationKey,
    conversationType,
    messages,
    entryUnread,
    liveUnseenIds,
    userId,
    loadingState,
    composerH,
    gapPx,
    layoutVersion: measureVersion,
    windowStart: windowRange.s,
    windowEnd: windowRange.e,
    containerRef,
    onLiveSeen,
  })

  const messageElements = useMemo(() => {
    const { s, e } = windowRange
    const items = messages.slice(s, e).map((msg) => (
      <div
        key={msg.id}
        data-message-id={msg.id}
        ref={refCallbackFor(msg.id)}
        className={'relative' + (msg.id === highlightMessageId ? ' chat-search-hit' : '')}
      >
        {msg.id === lineId && <UnreadLine gapPx={gapPx} />}
        {msg.id === exitingLineId && msg.id !== lineId && <UnreadLine gapPx={gapPx} fading />}
        {msg.id === residualId && msg.id !== lineId && msg.id !== exitingLineId && (
          <UnreadResidual gapPx={gapPx} />
        )}
        {renderMessage(msg)}
      </div>
    ))
    return {
      beforeH: cumHeights[s],
      afterH: totalHeight - cumHeights[e],
      items,
    }
  }, [
    windowRange.s, windowRange.e, messages, cumHeights, totalHeight, renderMessage,
    refCallbackFor, gapPx, lineId, residualId, exitingLineId, highlightMessageId,
  ])

  // 未读提示与底部按钮的可见条件
  const showHint = loadingState !== 'initial' && messages.length > 0
  const showBottomControls = showHint && (liveUnseenIds.length > 0 || hint?.direction === 'down' || !atBottom)

  return (
    <div className="absolute inset-0">
      <div
        ref={containerRef}
        className="chat-canvas absolute inset-0 overflow-y-auto px-2 md:px-4 bg-canvas chat-scroll"
        // 滚动条读这个属性算轨道底边（MobileScrollbar）
        data-composer-inset={composerH}
      >
        {/* 顶部哨兵（加载更旧消息的触发器） */}
        <div ref={topSentinelRef} className="h-1" />

        {loadingState === 'older' && (
          <div className="flex items-center justify-center py-3">
            <Loader2 className="animate-spin text-textMuted" size={16} />
          </div>
        )}

        {!hasMoreBefore && messages.length > 0 && (
          <div className="text-center text-3xs text-textMuted py-2 select-none">
            {t('chat:beginningOfChat')}
          </div>
        )}

        {loadingState === 'initial' ? (
          <div className="flex items-center justify-center h-full">
            <Loader2 className="animate-spin text-textMuted" size={24} />
          </div>
        ) : loadFailed && messages.length === 0 ? (
          <LoadFailure onRetry={onRetryInitial} />
        ) : messages.length === 0 ? (
          <EmptyState
            icon={MessageSquare}
            title={t(conversationType === 'dm' ? 'chat:startDirect' : 'chat:startGroup')}
            description={t(conversationType === 'dm' ? 'chat:startDirectHint' : 'chat:startGroupHint')}
          />
        ) : (
          <div ref={messageWrapRef} style={{ paddingTop: messageElements.beforeH, paddingBottom: messageElements.afterH }}>
            {messageElements.items}
          </div>
        )}

        {loadingState === 'newer' && (
          <div className="flex items-center justify-center py-3">
            <Loader2 className="animate-spin text-textMuted" size={16} />
          </div>
        )}

        <div ref={bottomSentinelRef} className="h-1" />
      </div>

      {showHint && hint?.direction === 'up' && (
        <div
          className="absolute right-4 z-drawer flex items-center gap-1.5"
          style={{ top: 'calc(var(--header-inset, 0px) + var(--header-strip, 0px) + 0.5rem)' }}
        >
          <div className="btn-split elev-lg backdrop-blur-sm">
            <button
              type="button"
              onClick={() => onLocateUnread(hint.targetId)}
              className="btn btn-sm btn-primary"
            >
              <ArrowUp size={14} />
              {hint.count != null
                ? t('chat:unreadDistance', { count: hint.count })
                : t('chat:unreadMore')}
            </button>
            <button
              type="button"
              onClick={clearUnread}
              className="btn btn-sm btn-primary"
              title={t('chat:clearUnread')}
              aria-label={t('chat:clearUnread')}
            >
              <X size={14} />
            </button>
          </div>
        </div>
      )}

      {showBottomControls && (
        <div className="absolute right-4 z-drawer flex flex-col items-end gap-2" style={{ bottom: composerH + 16 }}>
          {hint?.direction === 'down' && (
            <div className="btn-split elev-lg backdrop-blur-sm">
              <button
                type="button"
                onClick={() => onLocateUnread(hint.targetId)}
                className="btn btn-sm btn-primary"
              >
                {t('chat:unreadBelow')}
                <ArrowDown size={14} />
              </button>
              <button
                type="button"
                onClick={clearUnread}
                className="btn btn-sm btn-primary"
                title={t('chat:clearUnread')}
                aria-label={t('chat:clearUnread')}
              >
                <X size={14} />
              </button>
            </div>
          )}
          {liveUnseenIds.length > 0 ? (
            <button type="button" onClick={goToLatest} className="btn btn-sm btn-secondary elev-lg">
              {t('chat:newMessagesCount', { count: liveUnseenIds.length })}
              <ArrowDown size={14} />
            </button>
          ) : !atBottom ? (
            <button
              type="button"
              onClick={goToLatest}
              className="float-btn"
              title={t('chat:scrollToBottom')}
            >
              <ArrowDown size={16} />
            </button>
          ) : null}
        </div>
      )}
    </div>
  )
})

export default MessageList

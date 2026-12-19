/**
 * 聊天未读线模型：入场未读区间、打勾集合与未读线位置。
 *
 * 未读口径与后端 app/chat/unread.py 一致：消息 id 大于已读位，且发送者不是当前用户。
 * 进入会话时固定本次未读区间 [firstUnreadId, lastUnreadId]。用户看到消息后在内存里打勾，
 * 未读线指向区间内最旧的未打勾消息；勾选较新的消息不改变线位置，线只向下推进。
 * 本模块只做计算，不保存状态，也不访问 DOM。
 */
import type { Message } from '../types/chat'

export type ConversationType = 'group' | 'dm'

/** 进入会话时固定的未读区间；首条未读与区间上界都来自会话列表接口。 */
export interface UnreadEntry {
  firstUnreadId: number
  lastUnreadId: number
}

export interface UnreadHint {
  direction: 'up' | 'down'
  /** 消息区可见范围到未读线之间的消息条数；首条未读尚未加载时为 null */
  count: number | null
}

export type UnreadLineRelation = 'visible' | 'above' | 'below'

/**
 * 消息是否计入当前用户的未读。
 * 群聊排除 sender_type = 'human' 且 sender_id 等于当前用户的消息；
 * 私信排除 sender_id 等于当前用户的消息。
 */
export function isOwnUnreadMessage(
  msg: Pick<Message, 'sender_type' | 'sender_id'>,
  conversationType: ConversationType,
  userId: number,
): boolean {
  if (conversationType === 'dm') return msg.sender_id === userId
  return msg.sender_type === 'human' && msg.sender_id === userId
}

/** 已加载消息中属于入场未读区间的候选消息 id，按消息顺序返回。 */
export function entryUnreadCandidates(
  messages: ReadonlyArray<Pick<Message, 'id' | 'sender_type' | 'sender_id'>>,
  entry: UnreadEntry | null,
  conversationType: ConversationType,
  userId: number,
): number[] {
  if (!entry) return []
  const out: number[] = []
  for (const msg of messages) {
    if (msg.id < entry.firstUnreadId || msg.id > entry.lastUnreadId) continue
    if (isOwnUnreadMessage(msg, conversationType, userId)) continue
    out.push(msg.id)
  }
  return out
}

/** 入场首条未读是否已加载；未加载时不能定位未读线。 */
export function isFirstUnreadLoaded(
  messages: ReadonlyArray<Pick<Message, 'id'>>,
  entry: UnreadEntry | null,
): boolean {
  if (!entry) return false
  return messages.some((msg) => msg.id === entry.firstUnreadId)
}

/**
 * 未读线目标：首条未读已加载时，取区间内最旧的未打勾候选。
 * 首条未读未加载时返回 null；区间内候选全部打勾时返回 null。
 */
export function resolveUnreadLine(
  candidates: readonly number[],
  seen: ReadonlySet<number>,
  firstUnreadLoaded: boolean,
): number | null {
  if (!firstUnreadLoaded) return null
  for (const id of candidates) {
    if (!seen.has(id)) return id
  }
  return null
}

/**
 * 淡色残留线的位置：主线移动或消失时，记录主线移动前所在的旧目标。
 * 主线未移动时保持已有残留位置。
 */
export function resolveResidualLine(
  previousLineId: number | null,
  nextLineId: number | null,
  previousResidualId: number | null,
): number | null {
  if (previousLineId != null && previousLineId !== nextLineId) return previousLineId
  return previousResidualId
}

/** 消息区可见范围，坐标与消息在滚动内容中的位置一致。 */
export interface MessageViewport {
  top: number
  bottom: number
}

/** 消息在滚动内容坐标中的纵向范围。 */
export interface MessageBand {
  top: number
  bottom: number
}

/** 可见判据：可见高度达到消息高度与消息区可见高度较小值的一半。 */
export const MESSAGE_VISIBLE_RATIO = 0.5

/**
 * 消息区可见范围（滚动内容坐标）。
 *
 * 以消息滚动容器为唯一参照：scrollTop 定位滚动内容，clientHeight 为容器可见高度。
 * 顶部扣除悬浮头部与提示条，底部扣除悬浮输入区；聊天页用 padding-top 让出头部与提示条，
 * 头部下沿到内容起点的间距为 headerGap。遮挡覆盖整个容器时返回空范围（bottom === top）。
 */
export function resolveMessageViewport(input: {
  scrollTop: number
  clientHeight: number
  paddingTop: number
  composerHeight: number
  headerGap: number
}): MessageViewport {
  const height = Math.max(0, input.clientHeight)
  const topOverlay = Math.min(height, Math.max(0, input.paddingTop - input.headerGap))
  const bottomOverlay = Math.min(height, Math.max(0, input.composerHeight))
  const top = input.scrollTop + topOverlay
  const bottom = Math.max(top, input.scrollTop + height - bottomOverlay)
  return { top, bottom }
}

export interface MessageVisibility {
  /** 与消息区可见范围有任意交集。 */
  inViewport: boolean
  /** 可见高度达到可见判据；只有它为 true 的消息才进入停留计时。 */
  visible: boolean
  /** 可见高度占判据分母（消息高度与消息区可见高度的较小值）的比例。 */
  ratio: number
}

/**
 * 测量一条消息在消息区可见范围内的可见比例。
 * 短消息按自身高度计算：露出自身一半才可见；长消息按消息区可见高度计算：覆盖消息区一半才可见。
 */
export function measureMessageVisibility(
  message: MessageBand,
  viewport: MessageViewport,
  minRatio = MESSAGE_VISIBLE_RATIO,
): MessageVisibility {
  const viewHeight = Math.max(0, viewport.bottom - viewport.top)
  const itemHeight = Math.max(0, message.bottom - message.top)
  const visibleHeight = Math.max(
    0,
    Math.min(message.bottom, viewport.bottom) - Math.max(message.top, viewport.top),
  )
  const denominator = Math.min(itemHeight, viewHeight)
  const ratio = denominator > 0 ? Math.min(1, visibleHeight / denominator) : 0
  return { inViewport: visibleHeight > 0, visible: denominator > 0 && ratio >= minRatio, ratio }
}

/**
 * 未读线目标消息相对消息区可见范围的位置。
 *
 * 以目标消息与消息区可见范围是否有交集判定：目标消息正在被浏览时，未读线标记本身
 * 可能已被头部遮住或滚出可见范围上方，此时返回 visible，不显示距离提示。
 */
export function resolveUnreadTargetRelation(target: MessageBand, viewport: MessageViewport): UnreadLineRelation {
  if (viewport.bottom <= viewport.top) return target.bottom <= viewport.top ? 'above' : 'below'
  if (target.bottom <= viewport.top) return 'above'
  if (target.top >= viewport.bottom) return 'below'
  return 'visible'
}

export interface UnreadHintInput {
  hasEntry: boolean
  firstUnreadLoaded: boolean
  lineId: number | null
  /** 线目标消息在已加载消息中的索引；未加载时为 -1 */
  lineIndex: number
  /** 未读线目标消息相对消息区可见范围的位置 */
  lineRelation: UnreadLineRelation
  /** 消息区可见范围内第一条消息的索引；没有可见消息时为 -1 */
  firstVisibleIndex: number
  /** 消息区可见范围内最后一条消息的索引；没有可见消息时为 -1 */
  lastVisibleIndex: number
}

/**
 * 未读距离提示。
 * 线在消息区可见范围内、没有未读或区间已全部看完时返回 null；
 * 首条未读未加载时返回向上提示且数量为 null；
 * 其余情况返回方向，以及消息区可见范围边缘到未读线目标消息之间的消息条数（最小为 1）。
 */
export function resolveUnreadHint(input: UnreadHintInput): UnreadHint | null {
  if (!input.hasEntry) return null
  if (!input.firstUnreadLoaded) return { direction: 'up', count: null }
  if (input.lineId == null) return null
  if (input.lineRelation === 'visible') return null
  if (input.lineRelation === 'above') {
    const count = input.lineIndex >= 0 && input.firstVisibleIndex >= 0
      ? Math.max(1, input.firstVisibleIndex - input.lineIndex)
      : null
    return { direction: 'up', count }
  }
  const count = input.lineIndex >= 0 && input.lastVisibleIndex >= 0
    ? Math.max(1, input.lineIndex - input.lastVisibleIndex)
    : null
  return { direction: 'down', count }
}

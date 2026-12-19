/**
 * 会话列表（/groups + /dm/sessions）的唯一来源
 *
 * 侧栏要它的全部、标签页未读计数要它的数字、站内弹窗要它的名字头像与免打扰——三个消费者
 * 要的是同一份东西，而一条新消息会同时惊动三家。各自去拉就是每条消息三倍的请求，而这两个
 * 接口都不便宜（实测：16 条私信的会话列表 69 条 SQL、1.2 秒）。所以：
 * - 列表只在这里拉，同一时刻的多次调用合并成一次往返；
 * - 新消息**就地改这一份**（预览、时间、未读 +1），不重拉；
 * - 已读落库成功后把那一项清零；
 * - 只有「列表本身可能变了」（新建群/新私信/自己发过消息）才真的重拉。
 */
import { useSyncExternalStore } from 'react'
import { api } from '../api/client'
import { conversationKey, openedConversationKey } from './useReadingConversation'

export type ChatListsStatus = 'loading' | 'ok' | 'error'

export interface ChatLists {
  groups: any[]
  sessions: any[]
  /** 至少成功拉过一次；没过之前别拿空列表当「没有会话」 */
  loaded: boolean
  /** 最近一次拉取的结果。'error' 要能显示成「加载失败」，不能和「确实没有会话」长一样 */
  status: ChatListsStatus
}

let state: ChatLists = { groups: [], sessions: [], loaded: false, status: 'loading' }
const listeners = new Set<() => void>()

// 失败重试：1s → 3s → 9s，最多三次。之后停在 error，等用户点重试或网络事件
const RETRY_DELAYS_MS = [1000, 3000, 9000]
let retryCount = 0
let retryTimer: ReturnType<typeof setTimeout> | null = null

function setState(next: ChatLists) {
  state = next
  listeners.forEach((fn) => fn())
}

function subscribe(fn: () => void): () => void {
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}

/** 订阅会话列表变化（非组件场景：进入会话时等列表加载完成后补取未读快照） */
export function subscribeChatLists(fn: () => void): () => void {
  return subscribe(fn)
}

/** 订阅会话列表（侧栏渲染、未读计数都用它） */
export function useChatLists(): ChatLists {
  return useSyncExternalStore(subscribe, () => state)
}

/**
 * 读此刻的会话列表快照（非组件代码用，如进入会话时取未读快照）。
 * 组件里要用响应式版本，用 useChatLists。
 */
export function getChatLists(): ChatLists {
  return state
}

let inflight: Promise<ChatLists> | null = null
/** 登出或换号后递增；在途请求回来时据此丢弃旧账号的结果 */
let generation = 0

/** 失败后按 RETRY_DELAYS_MS 退避重试；到顶就停在 error，不再打后端 */
function scheduleRetry(): void {
  if (retryCount >= RETRY_DELAYS_MS.length) return
  const delay = RETRY_DELAYS_MS[retryCount]
  retryCount += 1
  retryTimer = setTimeout(() => {
    retryTimer = null
    void refreshChatLists()
  }, delay)
}

let networkListenersAttached = false
/** 网络恢复、页面重新可见时补拉一次：这两个时机比定时轮询更贴近真实原因 */
function ensureNetworkListeners(): void {
  if (networkListenersAttached) return
  networkListenersAttached = true
  window.addEventListener('online', () => {
    retryCount = 0
    void refreshChatLists()
  })
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && state.status === 'error') {
      retryCount = 0
      void refreshChatLists()
    }
  })
}

/** 拉一次会话列表；同一时刻的多次调用共用同一次往返 */
export function refreshChatLists(): Promise<ChatLists> {
  ensureNetworkListeners()
  if (inflight) return inflight
  if (retryTimer !== null) {
    clearTimeout(retryTimer)
    retryTimer = null
  }
  const gen = generation
  inflight = Promise.all([
    api.get<any[]>('/groups').catch(() => null),
    api.get<any[]>('/dm/sessions').catch(() => null),
  ])
    .then(([groups, sessions]) => {
      if (gen !== generation) return state
      // 失败的那一半保持原样：宁可显示旧数据，也别把侧栏清空
      const ok = groups != null && sessions != null
      setState({
        groups: groups ?? state.groups,
        sessions: sessions ?? state.sessions,
        loaded: state.loaded || ok,
        status: ok ? 'ok' : 'error',
      })
      if (ok) retryCount = 0
      else scheduleRetry()
      return state
    })
    .finally(() => { if (gen === generation) inflight = null })
  return inflight
}

/** 登出或换号：清空会话列表缓存、去重表与重试计时器，防止下一个账号看到上一个账号的会话 */
export function resetChatLists(): void {
  generation += 1
  if (retryTimer !== null) {
    clearTimeout(retryTimer)
    retryTimer = null
  }
  retryCount = 0
  inflight = null
  lastApplied.clear()
  setState({ groups: [], sessions: [], loaded: false, status: 'loading' })
}

/** 手动重试（空态上的按钮）：清零退避后立即拉一次 */
export function retryChatLists(): void {
  retryCount = 0
  void refreshChatLists()
}

/** 同一条消息会从两条 ws（会话连接 + 常驻通知连接）各到一次，按会话记住最后应用的 id 去重 */
const lastApplied = new Map<string, number>()

export interface IncomingMessage {
  conversationType: 'group' | 'dm'
  conversationId: number | string
  messageId?: number
  preview: string | null
  at: string | null
  mentionedMe?: boolean
  /** 自己发出的消息：只更新预览与时间，不计未读 */
  isOwn?: boolean
}

/** 新消息就地落到列表上：预览、时间、最后一条消息 id 与未读数 +1。
 *
 *  当前用户打开且页面可见的会话保持未读为 0；自己发出的消息不计未读，这条消息的未读只属于接收方。
 *  isOwn 由常驻通知连接按当前用户判定（见 useNotificationSocket）。 */
export function applyIncomingMessage(ev: IncomingMessage, retried = false): void {
  if (!state.loaded) {
    // 列表还没到（页面刚打开）：等这一次拉取落地再改，否则这条就白丢了。只重试一次
    if (!retried) refreshChatLists().then(() => { if (state.loaded) applyIncomingMessage(ev, true) })
    return
  }
  const key = conversationKey(ev.conversationType, ev.conversationId)
  if (ev.messageId != null) {
    const prev = lastApplied.get(key)
    if (prev != null && ev.messageId <= prev) return
    lastApplied.set(key, ev.messageId)
  }
  const opened = openedConversationKey() === key
  // 当前打开且页面可见的会话不累计未读；自己发出的消息只更新预览
  const bumpUnread = !ev.isOwn && !opened

  if (ev.conversationType === 'group') {
    const id = Number(ev.conversationId)
    const target = state.groups.find((g) => g.id === id)
    if (!target) { refreshChatLists(); return }
    const prevUnread = Number(target.unread_count) || 0
    const unread = opened ? 0 : bumpUnread ? prevUnread + 1 : prevUnread
    const firstUnread = opened
      ? null
      : prevUnread === 0 && bumpUnread
        ? (ev.messageId ?? target.first_unread_message_id ?? null)
        : (target.first_unread_message_id ?? null)
    setState({ ...state, groups: state.groups.map((g) => g.id === id ? {
      ...g,
      last_message_preview: ev.preview ?? g.last_message_preview,
      last_message_at: ev.at ?? g.last_message_at,
      last_message_id: ev.messageId ?? g.last_message_id ?? null,
      unread_count: unread,
      first_unread_message_id: firstUnread,
      has_mention: opened ? false : (g.has_mention || (bumpUnread && ev.mentionedMe === true)),
    } : g) })
    return
  }
  const sid = String(ev.conversationId)
  const session = state.sessions.find((s) => s.session_id === sid)
  if (!session) { refreshChatLists(); return }
  const prevUnread = Number(session.unread_count) || 0
  const unread = opened ? 0 : bumpUnread ? prevUnread + 1 : prevUnread
  const firstUnread = opened
    ? null
    : prevUnread === 0 && bumpUnread
      ? (ev.messageId ?? session.first_unread_message_id ?? null)
      : (session.first_unread_message_id ?? null)
  setState({ ...state, sessions: state.sessions.map((s) => s.session_id === sid ? {
    ...s,
    last_message_preview: ev.preview ?? s.last_message_preview,
    last_message_at: ev.at ?? s.last_message_at,
    last_message_id: ev.messageId ?? s.last_message_id ?? null,
    unread_count: unread,
    first_unread_message_id: firstUnread,
  } : s) })
}

/** 本地把会话未读清零：进入会话时与回到底部且页面可见时调用。不等待服务端回传。 */
export function markConversationRead(type: 'group' | 'dm', id: number | string): void {
  if (type === 'group') {
    const gid = Number(id)
    if (!state.groups.some((g) => g.id === gid && (g.unread_count > 0 || g.has_mention || g.first_unread_message_id))) return
    setState({ ...state, groups: state.groups.map((g) => g.id === gid
      ? { ...g, unread_count: 0, has_mention: false, first_unread_message_id: null } : g) })
    return
  }
  const sid = String(id)
  if (!state.sessions.some((s) => s.session_id === sid && (s.unread_count > 0 || s.first_unread_message_id))) return
  setState({ ...state, sessions: state.sessions.map((s) => s.session_id === sid
    ? { ...s, unread_count: 0, first_unread_message_id: null } : s) })
}

/** 进入会话时的未读快照：区间首尾与未读条数。 */
export interface UnreadEntrySnapshot {
  firstUnreadId: number
  lastUnreadId: number
  unreadCount: number
}

/**
 * 取会话列表中的未读快照，并立即把该项本地未读清零。
 * 列表尚未加载或会话不在列表中时返回 null；未读快照只在进入会话时取一次。
 */
export function openConversationUnread(
  type: 'group' | 'dm',
  id: number | string,
): UnreadEntrySnapshot | null {
  const item = type === 'group'
    ? state.groups.find((g) => g.id === Number(id))
    : state.sessions.find((s) => s.session_id === String(id))
  if (!item) return null
  const first = item.first_unread_message_id != null ? Number(item.first_unread_message_id) : null
  const last = item.last_message_id != null ? Number(item.last_message_id) : null
  const count = Number(item.unread_count) || 0
  markConversationRead(type, id)
  if (first == null || count <= 0) return null
  return {
    firstUnreadId: first,
    lastUnreadId: last != null && last >= first ? last : first,
    unreadCount: count,
  }
}

/** 离开会话时恢复本地未读：只补充尚未被服务端列表反映的未看消息，不覆盖已有的更高未读数。 */
export function restoreConversationUnread(
  type: 'group' | 'dm',
  id: number | string,
  snapshot: { unreadCount: number; firstUnreadId: number | null; lastMessageId?: number | null },
): void {
  const count = Math.max(0, Math.floor(snapshot.unreadCount))
  if (count <= 0) return
  if (type === 'group') {
    const gid = Number(id)
    const item = state.groups.find((g) => g.id === gid)
    if (!item) return
    const existing = Number(item.unread_count) || 0
    const existingFirst = item.first_unread_message_id != null ? Number(item.first_unread_message_id) : null
    if (existing >= count && existingFirst != null) return
    const firstCandidates = [existingFirst, snapshot.firstUnreadId].filter((n): n is number => n != null)
    const first = firstCandidates.length ? Math.min(...firstCandidates) : null
    const last = snapshot.lastMessageId ?? item.last_message_id ?? null
    setState({ ...state, groups: state.groups.map((g) => g.id === gid
      ? { ...g, unread_count: Math.max(existing, count), first_unread_message_id: first, last_message_id: last } : g) })
    return
  }
  const sid = String(id)
  const session = state.sessions.find((s) => s.session_id === sid)
  if (!session) return
  const existing = Number(session.unread_count) || 0
  const existingFirst = session.first_unread_message_id != null ? Number(session.first_unread_message_id) : null
  if (existing >= count && existingFirst != null) return
  const firstCandidates = [existingFirst, snapshot.firstUnreadId].filter((n): n is number => n != null)
  const first = firstCandidates.length ? Math.min(...firstCandidates) : null
  const last = snapshot.lastMessageId ?? session.last_message_id ?? null
  setState({ ...state, sessions: state.sessions.map((s) => s.session_id === sid
    ? { ...s, unread_count: Math.max(existing, count), first_unread_message_id: first, last_message_id: last } : s) })
}

/** 就地改一项（置顶、头像、在线人数这些局部变化，不必为它重拉整张表） */
export function updateGroup(id: number, patch: Record<string, any>): void {
  if (!state.groups.some((g) => g.id === id)) return
  setState({ ...state, groups: state.groups.map((g) => g.id === id ? { ...g, ...patch } : g) })
}

export function updateSession(sessionId: string, patch: Record<string, any>): void {
  if (!state.sessions.some((s) => s.session_id === sessionId)) return
  setState({ ...state, sessions: state.sessions.map((s) => s.session_id === sessionId ? { ...s, ...patch } : s) })
}

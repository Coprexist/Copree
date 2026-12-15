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
import { conversationKey, readingKey } from './useReadingConversation'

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
  inflight = Promise.all([
    api.get<any[]>('/groups').catch(() => null),
    api.get<any[]>('/dm/sessions').catch(() => null),
  ])
    .then(([groups, sessions]) => {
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
    .finally(() => { inflight = null })
  return inflight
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

/** 新消息就地落到列表上：预览、时间与未读数 +1（当前用户贴在该会话底部时保持 0）。
 *
 *  自己发出的消息不计未读：这条消息的未读只属于接收方。isOwn 由常驻通知连接按当前用户
 *  判定（见 useNotificationSocket）。 */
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
  const reading = readingKey() === key
  // 正在读这个会话（贴底且页面可见）时未读数由 reading 判定为 0；自己发出的消息只更新预览
  const bumpUnread = !ev.isOwn && !reading

  if (ev.conversationType === 'group') {
    const id = Number(ev.conversationId)
    if (!state.groups.some((g) => g.id === id)) { refreshChatLists(); return }
    setState({ ...state, groups: state.groups.map((g) => g.id === id ? {
      ...g,
      last_message_preview: ev.preview ?? g.last_message_preview,
      last_message_at: ev.at ?? g.last_message_at,
      unread_count: reading ? 0 : bumpUnread ? (g.unread_count || 0) + 1 : (g.unread_count || 0),
      has_mention: reading ? false : (g.has_mention || (bumpUnread && ev.mentionedMe === true)),
    } : g) })
    return
  }
  const sid = String(ev.conversationId)
  if (!state.sessions.some((s) => s.session_id === sid)) { refreshChatLists(); return }
  setState({ ...state, sessions: state.sessions.map((s) => s.session_id === sid ? {
    ...s,
    last_message_preview: ev.preview ?? s.last_message_preview,
    last_message_at: ev.at ?? s.last_message_at,
    unread_count: reading ? 0 : bumpUnread ? (s.unread_count || 0) + 1 : (s.unread_count || 0),
  } : s) })
}

/** 已读落库成功后把那一项清零（红数泡的来源就是这个 unread_count） */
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

/** 就地改一项（置顶、头像、在线人数这些局部变化，不必为它重拉整张表） */
export function updateGroup(id: number, patch: Record<string, any>): void {
  if (!state.groups.some((g) => g.id === id)) return
  setState({ ...state, groups: state.groups.map((g) => g.id === id ? { ...g, ...patch } : g) })
}

export function updateSession(sessionId: string, patch: Record<string, any>): void {
  if (!state.sessions.some((s) => s.session_id === sessionId)) return
  setState({ ...state, sessions: state.sessions.map((s) => s.session_id === sessionId ? { ...s, ...patch } : s) })
}

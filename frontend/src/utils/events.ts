/**
 * 前端统一事件表：业务事件与消息表现事件集中定义，订阅通过 on 返回取消函数。
 *
 * 事件只在本模块的事件目标上派发，不向 window 挂裸事件名。
 * 消息表现事件由 ChatView、ChatInput 与特效运行时消费；业务事件替代原先散落的 CustomEvent。
 */

export interface EnterTransitionRect {
  x: number
  y: number
  w: number
  h: number
}

export interface EnterTransitionDetail {
  rect?: EnterTransitionRect
  brand?: EnterTransitionRect
  variant?: 'login' | 'register'
}

export interface BalancePromptPayload {
  agent_id: number
  agent_name: string
  session_id: string
}

export interface AppEventMap {
  // ── 消息表现事件（特效运行时消费） ──
  'message:appear': { messageId: number; mine?: boolean; replyTo?: number | null }
  'message:reply': { messageId: number; targetMessageId: number }
  'message:mention': { messageId: number }
  'message:revoke': { messageId: number; quotedBy?: number[] }
  'message:send': { messageId: number }
  'unread:locate': { messageId: number }
  'typing': { phase: 'start' | 'stop'; scope: 'chat' | 'dm' }

  // ── 业务事件 ──
  'app:ready': undefined
  'app:data-ready': undefined
  'enter-transition': EnterTransitionDetail
  'group:list-changed': undefined
  'group:avatar-changed': { groupId: number; avatar_url: string; avatar_mode?: string }
  'group:pin-changed': { groupId?: number; sessionId?: string; isPinned: boolean }
  'plugins:changed': undefined
  'balance:prompt': BalancePromptPayload
  'maintenance:soft': undefined
  'maintenance:hard': { detail?: string; msg?: Record<string, any>; maintenance?: boolean; [key: string]: any }
  'maintenance:cleared': undefined
  'maintenance:ws': { mode: string; msg?: Record<string, any> }
  'maintenance:saved': undefined
  'chat:refresh': { type?: string; [key: string]: any } | undefined
  'online-count:changed': { type: string; data?: { group_id?: number; [key: string]: any } }
  'dm-partner-state:changed': Record<string, any>
  'invite:open': undefined
  'chat:search:open': undefined
  'api-config:changed': undefined
  'market:github-bind-changed': undefined
  'mermaid:report-error': { message: string }
  'demo:message-updated': { group_id: number }
  'requests:changed': undefined
  'chat-sidebar:prefs-changed': undefined
  'service:reachable': undefined
  'i18n:lang-changed': undefined
}

export type AppEventName = keyof AppEventMap
export type AppEventPayload<K extends AppEventName> = AppEventMap[K]
type AppEventHandler<K extends AppEventName> = (payload: AppEventPayload<K>) => void

const target = new EventTarget()

/** 派发事件；无载荷事件不携带 detail。 */
export function emit<K extends AppEventName>(name: K, payload?: AppEventPayload<K>): void {
  target.dispatchEvent(new CustomEvent(name, payload === undefined ? undefined : { detail: payload }))
}

/** 订阅事件，返回取消函数；组件在 effect 清理中调用取消函数。 */
export function on<K extends AppEventName>(name: K, handler: AppEventHandler<K>): () => void {
  const listener = (event: Event) => {
    handler((event as CustomEvent).detail as AppEventPayload<K>)
  }
  target.addEventListener(name, listener)
  return () => target.removeEventListener(name, listener)
}

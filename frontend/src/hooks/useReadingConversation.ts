/**
 * 会话阅读状态：当前打开的会话、贴底跟随状态与页面可见性。
 *
 * 打开状态与跟随状态分开维护。打开状态用于两点：侧栏隐藏当前会话的未读角标；
 * 新消息入口不为当前会话累计未读。只有页面可见时，打开状态才生效。
 * 跟随状态表示用户贴在该会话底部，只有页面可见且贴底时才把已读游标推进到最新。
 *
 * 为什么放在模块级 store：读它的会话列表与写它的聊天视图互为兄弟。
 * 事件只能表达"发生了变化"，无法表达"此刻是否处于该状态"，而渲染阶段需要同步读取。
 */
import { useSyncExternalStore } from 'react'

/** 会话身份：`group:39` / `dm:12_106`，在群聊与私信之间唯一。 */
export type ConversationKey = string

export function conversationKey(type: 'group' | 'dm', id: number | string): ConversationKey {
  return `${type}:${id}`
}

let opened: ConversationKey | null = null
let following: ConversationKey | null = null
let visible = true
const listeners = new Set<() => void>()

function emit() {
  listeners.forEach((fn) => fn())
}

/** 聊天视图挂载时上报当前打开的会话；卸载时传 null。 */
export function setOpenedConversation(key: ConversationKey | null): void {
  if (opened === key) return
  opened = key
  emit()
}

/** 当前打开且页面可见的会话；页面不可见时返回 null。 */
export function openedConversationKey(): ConversationKey | null {
  return visible ? opened : null
}

/** 聊天视图上报贴底跟随的会话；滚离底部或卸载时传 null。 */
export function setFollowingConversation(key: ConversationKey | null): void {
  if (following === key) return
  following = key
  emit()
}

/** 当前贴底跟随且页面可见的会话；页面不可见时返回 null。 */
export function followingConversationKey(): ConversationKey | null {
  return visible ? following : null
}

/** 页面是否可见（标签页在前台）。页面隐藏时不把打开状态与跟随状态计入已读判断。 */
export function isPageVisible(): boolean {
  return visible
}

/** 登出或换号：清掉打开状态与跟随状态，避免下一个账号沿用上一个账号的阅读态。 */
export function resetReadingConversation(): void {
  if (opened === null && following === null) return
  opened = null
  following = null
  emit()
}

function subscribe(fn: () => void): () => void {
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}

/** 当前打开的会话（页面不可见时为 null）。侧栏与新消息入口使用。 */
export function useOpenedConversationKey(): ConversationKey | null {
  return useSyncExternalStore(subscribe, openedConversationKey)
}

/** 当前贴底跟随的会话（页面不可见时为 null）。聊天视图用于判断何时同步已读游标。 */
export function useFollowingConversationKey(): ConversationKey | null {
  return useSyncExternalStore(subscribe, followingConversationKey)
}

if (typeof document !== 'undefined') {
  visible = document.visibilityState === 'visible'
  document.addEventListener('visibilitychange', () => {
    const next = document.visibilityState === 'visible'
    if (next === visible) return
    visible = next
    emit()
  })
}

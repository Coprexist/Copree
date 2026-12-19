/**
 * 聊天输入框的键盘判定：纯函数，聊天输入框共用。
 *
 * 输入法组合态下按 Enter 是在确认候选词，不能触发发送或菜单选择。
 * Safari 在组合态会把 keyCode 置为 229，单独判断 isComposing 不够。
 */

export interface ImeKeyState {
  isComposing?: boolean
  keyCode?: number
}

export interface SubmitKeyInput extends ImeKeyState {
  key: string
  shiftKey: boolean
  ctrlKey: boolean
  metaKey: boolean
  /** 允许 Ctrl/⌘+Enter 提交的输入框传 true；普通 Enter 仍只在无修饰键时提交 */
  allowModifier?: boolean
}

export function isImeComposing(event: ImeKeyState): boolean {
  return event.isComposing === true || event.keyCode === 229
}

export function shouldSubmitOnEnter(input: SubmitKeyInput): boolean {
  if (input.key !== 'Enter' || input.shiftKey || isImeComposing(input)) return false
  if (input.ctrlKey || input.metaKey) return input.allowModifier === true
  return true
}

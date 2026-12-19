/**
 * 聊天草稿存取：按会话类型与 id 隔离，读写异常不打断输入。
 *
 * 草稿只有一个所有者（ChatInput）。ChatView 发送成功后只调用 clearDraft，
 * 不再保存第二份值，避免两处写同一个 localStorage 键互相覆盖。
 */
const DRAFT_MAX_CHARS = 100_000

export function draftKey(conversationType: string, conversationId: number | string): string {
  return `draft_${conversationType}_${conversationId}`
}

export function loadDraft(conversationType: string, conversationId: number | string): string {
  try {
    return localStorage.getItem(draftKey(conversationType, conversationId)) || ''
  } catch {
    return ''
  }
}

/** 保存草稿：空内容删除键，超过上限不保存，存储配额异常忽略 */
export function saveDraft(conversationType: string, conversationId: number | string, value: string): void {
  const key = draftKey(conversationType, conversationId)
  const trimmed = value.trim()
  try {
    if (!trimmed) {
      localStorage.removeItem(key)
    } else if (trimmed.length <= DRAFT_MAX_CHARS) {
      localStorage.setItem(key, trimmed)
    }
  } catch {
    /* 配额满时放弃这份草稿 */
  }
}

export function clearDraft(conversationType: string, conversationId: number | string): void {
  try {
    localStorage.removeItem(draftKey(conversationType, conversationId))
  } catch {
    /* 存储不可用时忽略 */
  }
}

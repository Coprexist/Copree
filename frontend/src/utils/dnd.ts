/**
 * 免打扰与未读呈现的唯一来源
 *
 * 接口给的是到期时间（ISO）或永久免打扰的远期时间；本地乐观更新可能先写 'permanent'。
 * 「字段非空」不等于「正在免打扰」：取消后库里可能留着过期时间，临时免打扰到点后也会留旧值。
 */
export interface UnreadSource {
  unread_count?: number | null
  dnd_until?: string | null
  my_dnd_until?: string | null
}

export function isDndActive(until: string | null | undefined): boolean {
  if (!until) return false
  if (until === 'permanent' || until === '永久') return true
  const at = Date.parse(until)
  if (Number.isNaN(at)) return true
  return at > Date.now()
}

/** 群看 dnd_until，私信看我这一侧的 my_dnd_until */
export function isConversationMuted(source: UnreadSource): boolean {
  return isDndActive(source.dnd_until) || isDndActive(source.my_dnd_until)
}

/** 未读角标的形态：不显示、只显示红点、显示数字 */
export function unreadIndicator(source: UnreadSource): 'none' | 'dot' | 'count' {
  const count = Number(source.unread_count) || 0
  if (count <= 0) return 'none'
  return isConversationMuted(source) ? 'dot' : 'count'
}

/** 计入合计的未读数：免打扰会话只亮红点，不计入分组合计与标题未读 */
export function countedUnread(source: UnreadSource): number {
  if (isConversationMuted(source)) return 0
  return Math.max(0, Number(source.unread_count) || 0)
}

export function totalUnread(sources: UnreadSource[] | null | undefined): number {
  return (sources || []).reduce((sum, source) => sum + countedUnread(source), 0)
}

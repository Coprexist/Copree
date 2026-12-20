/**
 * 会话已读状态纯逻辑：消息 id 边界、服务端已读快照解析与实时消息新旧判断。
 *
 * ChatView 用消息 id 边界定位分页游标与请求目标；useChatLists 用服务端快照覆盖本地未读；
 * 实时消息按 id 与会话最后已知消息比较，避免与已经应用的服务端快照重复计数。
 */

export interface MessageIdBounds {
  oldestId: number | null
  newestId: number | null
}

/** 有效消息 id 的最小值与最大值；负数的临时消息（例如本地公告占位）不参与。 */
export function messageIdBounds(messages: ReadonlyArray<{ id: number }>): MessageIdBounds {
  let oldestId: number | null = null
  let newestId: number | null = null
  for (const message of messages) {
    const id = message.id
    if (!Number.isFinite(id) || id <= 0) continue
    if (oldestId == null || id < oldestId) oldestId = id
    if (newestId == null || id > newestId) newestId = id
  }
  return { oldestId, newestId }
}

/** 服务端已读接口在事务内计算的权威状态；字段名与会话列表接口一致。 */
export interface ReadSnapshot {
  unread_count: number
  first_unread_message_id: number | null
  last_read_message_id: number | null
  last_message_id: number | null
}

function positiveIntegerId(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value > 0 ? value : null
}

function nullableMessageId(value: unknown): number | null | undefined {
  if (value == null) return null
  const id = positiveIntegerId(value)
  return id == null ? undefined : id
}

/**
 * 解析已读接口返回的权威快照。
 * 四个字段必须齐全且类型合法；旧后端或异常响应返回 null，调用方重拉会话列表。
 */
export function normalizeReadSnapshot(payload: unknown): ReadSnapshot | null {
  if (payload == null || typeof payload !== 'object') return null
  const raw = payload as Record<string, unknown>
  if (
    !('unread_count' in raw)
    || !('first_unread_message_id' in raw)
    || !('last_read_message_id' in raw)
    || !('last_message_id' in raw)
  ) return null
  const count = raw.unread_count
  if (typeof count !== 'number' || !Number.isInteger(count) || count < 0) return null
  const first = nullableMessageId(raw.first_unread_message_id)
  const read = nullableMessageId(raw.last_read_message_id)
  const last = nullableMessageId(raw.last_message_id)
  if (first === undefined || read === undefined || last === undefined) return null
  return {
    unread_count: count,
    first_unread_message_id: first,
    last_read_message_id: read,
    last_message_id: last,
  }
}

/**
 * 本地会话最后消息 id 不大于服务端快照的最新消息 id 时，快照才能覆盖本地未读。
 * 本地已经收到更新的实时消息时，服务端快照已过期，保留本地未读等待下一次已读上报。
 */
export function shouldApplyReadSnapshot(
  localLastMessageId: number | null | undefined,
  snapshot: ReadSnapshot,
): boolean {
  if (localLastMessageId == null || !Number.isFinite(localLastMessageId)) return true
  if (snapshot.last_message_id == null) return false
  return localLastMessageId <= snapshot.last_message_id
}

/** 同一会话待上报的已读目标合并：null 表示推进到服务端最新，优先于具体消息 id。 */
export function mergeReadTarget(current: number | null, next: number | null): number | null {
  if (current == null || next == null) return null
  return Math.max(current, next)
}

export type IncomingMessageRelation = 'older' | 'same' | 'newer' | 'unknown'

/**
 * 实时消息相对会话列表最后已知消息 id 的关系。
 * messageId 缺失时为 unknown；本地没有最后消息 id 时带 id 的消息按 newer 处理。
 */
export function incomingMessageRelation(
  messageId: number | null | undefined,
  lastMessageId: number | null | undefined,
): IncomingMessageRelation {
  if (messageId == null || !Number.isFinite(messageId)) return 'unknown'
  if (lastMessageId == null || !Number.isFinite(lastMessageId)) return 'newer'
  if (messageId > lastMessageId) return 'newer'
  if (messageId === lastMessageId) return 'same'
  return 'older'
}

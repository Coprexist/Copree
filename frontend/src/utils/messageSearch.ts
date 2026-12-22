/**
 * 聊天页消息搜索的纯逻辑：结果响应归一化、高亮切分、分页合并与命中步进。
 *
 * 搜索结果来自当前会话全部历史的服务端接口；本文件不处理请求与 DOM。
 */
import type { Message } from '../types/chat'

export interface MessageSearchAttachment {
  index: number
  file_id: number | null
  name: string
  size?: number | null
  mime_type?: string | null
}

export interface MessageSearchHit {
  id: number
  created_at: string
  sender_type: string
  sender_id: number
  sender_name: string
  sender_avatar_url?: string | null
  snippet: string
  matched_in: 'content' | 'attachment'
  attachments?: MessageSearchAttachment[]
}

export interface MessageSearchResponse {
  query: string
  total: number
  has_more: boolean
  results: MessageSearchHit[]
}

export interface MessageAroundResponse {
  messages: Message[]
  has_more_before: boolean
  has_more_after: boolean
}

export interface HighlightRange {
  start: number
  end: number
}

export interface HighlightPart {
  text: string
  hit: boolean
}

/** 输入停止到发起搜索的延迟（毫秒）。 */
export const SEARCH_DEBOUNCE_MS = 280
/** 结果每页条数，与后端默认值一致。 */
export const SEARCH_PAGE_SIZE = 20
/** 搜索结果定位窗口的条数，与后端默认值一致。 */
export const SEARCH_AROUND_LIMIT = 40

function isSearchHit(value: unknown): value is MessageSearchHit {
  if (!value || typeof value !== 'object') return false
  const item = value as Record<string, unknown>
  return typeof item.id === 'number' && Number.isFinite(item.id) && item.id > 0
    && typeof item.snippet === 'string'
}

/** 校验并补齐搜索响应；旧后端或异常响应归一化为空结果，不抛出异常。 */
export function normalizeSearchResponse(raw: unknown): MessageSearchResponse {
  const data = raw && typeof raw === 'object' ? raw as Record<string, unknown> : {}
  const rawResults = Array.isArray(data.results) ? data.results : []
  const results = rawResults.filter(isSearchHit).map((item) => ({
    ...item,
    created_at: typeof item.created_at === 'string' ? item.created_at : '',
    sender_type: typeof item.sender_type === 'string' ? item.sender_type : 'human',
    sender_id: typeof item.sender_id === 'number' ? item.sender_id : 0,
    sender_name: typeof item.sender_name === 'string' ? item.sender_name : '',
    matched_in: item.matched_in === 'attachment' ? 'attachment' : 'content',
    snippet: item.snippet,
    attachments: Array.isArray(item.attachments) ? item.attachments : [],
  })) as MessageSearchHit[]
  const rawTotal = typeof data.total === 'number' && Number.isFinite(data.total)
    ? Math.floor(data.total) : results.length
  return {
    query: typeof data.query === 'string' ? data.query : '',
    total: Math.max(results.length, rawTotal),
    has_more: data.has_more === true,
    results,
  }
}

/** 文本中与关键词字面相等的区间（大小写不敏感、从左到右、不重叠）。 */
export function highlightRanges(text: string, query: string): HighlightRange[] {
  const source = String(text ?? '')
  const keyword = String(query ?? '').trim().toLowerCase()
  if (!source || !keyword) return []
  const lower = source.toLowerCase()
  const ranges: HighlightRange[] = []
  let cursor = 0
  while (cursor <= lower.length - keyword.length) {
    const start = lower.indexOf(keyword, cursor)
    if (start < 0) break
    ranges.push({ start, end: start + keyword.length })
    cursor = start + keyword.length
  }
  return ranges
}

/** 把文本切成普通片段与命中片段，供渲染高亮。 */
export function splitHighlights(text: string, query: string): HighlightPart[] {
  const source = String(text ?? '')
  if (!source) return []
  const ranges = highlightRanges(source, query)
  if (ranges.length === 0) return [{ text: source, hit: false }]
  const parts: HighlightPart[] = []
  let cursor = 0
  for (const range of ranges) {
    if (range.start > cursor) parts.push({ text: source.slice(cursor, range.start), hit: false })
    parts.push({ text: source.slice(range.start, range.end), hit: true })
    cursor = range.end
  }
  if (cursor < source.length) parts.push({ text: source.slice(cursor), hit: false })
  return parts
}

/** 合并下一页结果：按消息 id 去重，保持已有顺序。 */
export function mergeSearchHits(existing: MessageSearchHit[], incoming: MessageSearchHit[]): MessageSearchHit[] {
  if (incoming.length === 0) return existing
  const seen = new Set(existing.map((hit) => hit.id))
  const fresh: MessageSearchHit[] = []
  for (const hit of incoming) {
    if (seen.has(hit.id)) continue
    seen.add(hit.id)
    fresh.push(hit)
  }
  return fresh.length === 0 ? existing : [...existing, ...fresh]
}

/**
 * 命中步进：当前没有定位时下一条跳到第一条（上一条返回 null）；
 * 越界返回 null，由调用方决定加载更多或停在边界。
 */
export function searchStepTarget(current: number | null, direction: -1 | 1, loaded: number): number | null {
  if (loaded <= 0) return null
  if (current == null) return direction > 0 ? 0 : null
  const next = current + direction
  if (next < 0 || next >= loaded) return null
  return next
}

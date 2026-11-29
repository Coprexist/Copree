/**
 * 创建助手的前端客户端：草稿 CRUD + 一轮对话的流式读帧。
 *
 * 一帧 = 一个 JSON（{type: text|reasoning|tool|tool_result|form|notice|done|error}）。
 * 表单 patch 交给调用方应用——表单状态全站仍只有 CreateAgentPanel 里那一份 AgentForm。
 *
 * 这里不用 utils/sse.ts 的 streamSse：那条是 GET 重连流，断线重发等于重跑一轮对话。
 */
import { api, errorText, getApiBaseUrl } from '../../api/client'
import { ChunkUploadError } from '../../utils/upload'
import type { AgentForm } from './types'

export interface CreationDraft {
  id: number
  title: string
  form: Partial<AgentForm>
  preset: string | null
  sub: string | null
  status: 'open' | 'created' | 'abandoned'
  agent_id: number | null
  /** 从聊天记录导入时挂在草稿上的 import_sessions.id：后端据此把摘要放进创建助手，
   *  建成后按 import_id 落历史（正文不再随 apply 传回来） */
  import_id: number | null
  created_at: string | null
  updated_at: string | null
}

/** 落库历史平铺回来的一行：正文（user / assistant）与工具结果（tool）混在一起。
 *  role 必须带 tool —— 后端 visible_messages 会把工具组拆成 assistant 正文 + tool 结果两条。 */
export interface TranscriptItem { role: 'user' | 'assistant' | 'tool'; content: string }

/** 一轮消息的长度上限，与后端 TurnRequest.message 的 max_length 同值（超了后端回 422） */
export const MAX_TURN_CHARS = 2000

export interface TurnFrame {
  type: 'text' | 'reasoning' | 'tool' | 'tool_result' | 'form' | 'notice' | 'done' | 'error'
  delta?: string
  name?: string
  label?: string
  args?: Record<string, unknown>
  ok?: boolean
  summary?: string
  patch?: Partial<AgentForm>
  form?: Partial<AgentForm>
  preset?: string | null
  sub?: string | null
  message?: string
}

export const listDrafts = () =>
  api.get<{ drafts: CreationDraft[] }>('/agent-creator/drafts').then((r) => r.drafts)

export const createDraft = () => api.post<CreationDraft>('/agent-creator/drafts', {})

export const getDraft = (id: number) =>
  api.get<CreationDraft & { messages: TranscriptItem[] }>(`/agent-creator/drafts/${id}`)

export const patchDraft = (id: number, patch: Partial<CreationDraft>) =>
  api.patch<CreationDraft>(`/agent-creator/drafts/${id}`, patch)

export const deleteDraft = (id: number) => api.delete(`/agent-creator/drafts/${id}`)

/**
 * 离开创建页时让后端 compact 这份草稿：会话内一直保留是为了让 prompt 前缀命中缓存；
 * 退出后隔很久缓存必然失效，压缩成「摘要 + 最近几条」才是纯收益（后端另有 6h 兜底）。
 *
 * 主路径是 fetch + keepalive：页面卸载后浏览器仍会把这条请求发完，而且能带 Authorization 头——
 * JWT 绝不进 URL（URL 会进浏览器历史、服务器访问日志与 Referer）。
 * 只有极老环境没有 fetch（调用时同步抛错）才回退 sendBeacon；那条路径带不了 header，
 * token 只能走 query。body 只发空对象——summary 不在前端生成。
 * 两条路径都失败静默：这只是优化，不该在离开页面的路上弹错。
 */
export function compactDraftOnLeave(draftId: number): void {
  const token = localStorage.getItem('access_token') || ''
  const url = `${getApiBaseUrl()}/agent-creator/drafts/${draftId}/compact`
  const body = '{}'
  try {
    void fetch(url, {
      method: 'POST',
      keepalive: true,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body,
    }).catch(() => { /* 请求失败也静默：后端有 6h 兜底，不在这里重试 */ })
    return
  } catch { /* fetch 本身不可用（极老环境）：落到下面的 sendBeacon 兜底 */ }
  try {
    // Blob 的 type 决定 Content-Type：字符串会被发成 text/plain，后端按 JSON 解析会 422
    navigator.sendBeacon?.(
      `${url}?token=${encodeURIComponent(token)}`,
      new Blob([body], { type: 'application/json' }),
    )
  } catch { /* 离开页面的路上装死 */ }
}

/** 跑一轮：POST + 流式读帧；abort 即断开（服务端那一轮会自己跑完并存档） */
export async function runCreatorTurn(
  draftId: number, message: string, onFrame: (frame: TurnFrame) => void, signal: AbortSignal,
): Promise<void> {
  const token = localStorage.getItem('access_token')
  const res = await fetch(`${getApiBaseUrl()}/agent-creator/drafts/${draftId}/turns`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ message }),
    signal,
  })
  if (!res.ok || !res.body) {
    let detail: unknown
    try { detail = (await res.json())?.detail } catch { /* 非 JSON 就用状态码 */ }
    onFrame({ type: 'error', message: errorText(detail, `HTTP ${res.status}`) })
    return
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const chunk = await reader.read()
    if (chunk.done) break
    buffer += decoder.decode(chunk.value, { stream: true })
    const blocks = buffer.split('\n\n')
    buffer = blocks.pop() || ''
    for (const block of blocks) {
      const line = block.split('\n').find((l) => l.startsWith('data: '))
      if (!line) continue
      try { onFrame(JSON.parse(line.slice(6))) } catch { /* 坏帧跳过 */ }
    }
  }
}

/**
 * 上传完成后让服务端解析导入包：返回结构与 /chat-import/resolve 完全一致。
 *
 * 放在这里而不是 utils/upload.ts：上传通道不认识业务，「解析成对话」是导入自己的事。
 * 失败抛 ChunkUploadError('resolve_failed')，与上传阶段的错误同一套码，调用方一处判断。
 */
export async function resolveChatImportUpload<T = {
  import_id: number
  transcript: Record<string, unknown>
  stats: Record<string, unknown>
  warnings: string[]
  suggested_summary?: string
}>(uploadId: string, signal?: AbortSignal): Promise<T> {
  const token = localStorage.getItem('access_token')
  const res = await fetch(`${getApiBaseUrl()}/chat-import/resolve-upload`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ upload_id: uploadId }),
    signal,
  })
  if (!res.ok) {
    let detail: unknown
    try { detail = (await res.json())?.detail } catch { /* 非 JSON 就用状态码 */ }
    throw new ChunkUploadError('resolve_failed', errorText(detail, `HTTP ${res.status}`))
  }
  return (await res.json()) as T
}

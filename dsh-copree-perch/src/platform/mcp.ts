// SPDX-License-Identifier: MIT
/**
 * Copree agent endpoint 的 MCP 客户端（JSON-RPC 2.0 over Streamable HTTP）。
 *
 * 只实现这个外驻真正需要的三个方法：initialize / tools/list / tools/call。
 * 契约见 docs/spec/runtime-integration.md §2；v0.1 没有 GET SSE 流、没有 session、
 * 没有 notifications 语义（我们只发一次 initialized 宣告，平台忽略也无妨）。
 *
 * 错误分两类（§6）：
 *   - JSON-RPC `error` 对象 → {@link McpProtocolError}：请求形状不对，不原地重试；
 *   - 合法 result 里的 `isError: true` → 业务失败，交回模型。
 * HTTP 层另立 {@link McpHttpError}（401 令牌失效 / 5xx 等），属于传输层。
 */

export interface McpToolInfo {
  name: string
  description?: string
  inputSchema?: Record<string, unknown>
}

export interface McpImage {
  /** 图片的 base64 数据，不含 data URL 前缀。 */
  data: string
  /** 图片 MIME，如 image/png。 */
  mediaType: string
}

export interface McpToolResult {
  /** 工具自己报告失败（合法 result）。 */
  isError: boolean
  /** 面向模型的文本；多块按行拼接。 */
  text: string
  /** 平台的结构化结果（`structuredContent`），没有则 undefined。 */
  structured?: unknown
  /** MCP image 内容块；工具不返回图片时为空数组。 */
  images: McpImage[]
}

/** JSON-RPC `error`：请求形状不对，修请求而不是原地重试。 */
export class McpProtocolError extends Error {
  readonly code: number
  readonly data?: unknown
  constructor(method: string, code: number, message: string, data?: unknown) {
    super(`MCP 协议错误（${method} ${code}）：${message}`)
    this.name = 'McpProtocolError'
    this.code = code
    this.data = data
  }
}

/** HTTP / 网络层失败：令牌、可达性、服务端 5xx。 */
export class McpHttpError extends Error {
  readonly status?: number
  constructor(message: string, status?: number) {
    super(message)
    this.name = 'McpHttpError'
    this.status = status
  }
}

export interface McpClientOptions {
  baseUrl: string
  token: string
  /** 单次请求超时（毫秒）。 */
  timeoutMs?: number
  /** 诊断用日志：绝不传入令牌。 */
  log?: (message: string) => void
}

const PROTOCOL_VERSION = '2025-11-25'
const CLIENT_INFO = { name: 'dsh-copree-perch', version: '0.2.0' }

export class McpClient {
  private nextId = 1
  private ready = false

  constructor(private readonly options: McpClientOptions) {}

  private endpoint(): string {
    return `${this.options.baseUrl}/agent-endpoint/mcp`
  }

  /** 建连（initialize + initialized 宣告）。重复调用只做一次。 */
  async initialize(): Promise<void> {
    if (this.ready) return
    const result = await this.request('initialize', {
      protocolVersion: PROTOCOL_VERSION,
      capabilities: { tools: {} },
      clientInfo: CLIENT_INFO,
    })
    const negotiated = typeof result?.protocolVersion === 'string' ? result.protocolVersion : 'unknown'
    this.options.log?.(`MCP initialize 完成，协商版本 ${negotiated}`)
    // 通知没有 id、没有响应体；平台若返回 200/202/204 都算送达。
    await this.notify('notifications/initialized', {}).catch(() => undefined)
    this.ready = true
  }

  /** 工具清单（第一项固定 fetch_events，由 runtime 自己处理，不交给模型）。 */
  async listTools(): Promise<McpToolInfo[]> {
    await this.initialize()
    const result = await this.request('tools/list', {})
    const tools = Array.isArray(result?.tools) ? result.tools : []
    return tools
      .filter((tool: unknown): tool is { name: string } =>
        typeof tool === 'object' && tool !== null && typeof (tool as { name?: unknown }).name === 'string')
      .map((tool: { name: string; description?: unknown; inputSchema?: unknown }) => ({
        name: tool.name,
        ...(typeof tool.description === 'string' ? { description: tool.description } : {}),
        ...(typeof tool.inputSchema === 'object' && tool.inputSchema !== null
          ? { inputSchema: tool.inputSchema as Record<string, unknown> }
          : {}),
      }))
  }

  /** 调一个工具；`isError` 是业务失败，原样返回给调用方。 */
  async callTool(name: string, args: unknown, signal?: AbortSignal): Promise<McpToolResult> {
    await this.initialize()
    const result = await this.request('tools/call', { name, arguments: args ?? {} }, signal)
    const content = Array.isArray(result?.content) ? result.content : []
    const text = content
      .filter((block: { type?: string; text?: unknown }) => block?.type === 'text' && typeof block.text === 'string')
      .map((block: { text: string }) => block.text)
      .join('\n')
    const images: McpImage[] = content
      .filter((block: { type?: string; data?: unknown; mimeType?: unknown }) =>
        block?.type === 'image' && typeof block.data === 'string' && typeof block.mimeType === 'string')
      .map((block: { data: string; mimeType: string }) => ({
        data: block.data,
        mediaType: block.mimeType,
      }))
    const structured = result?.structuredContent
    // 有图片时不用整份 result 兜底文本，避免图片 base64 在文本中重复出现。
    const fallbackText = images.length > 0
      ? (structured === undefined ? '' : JSON.stringify(structured))
      : JSON.stringify(structured ?? result ?? null)
    return {
      isError: result?.isError === true,
      text: text.length > 0 ? text : fallbackText,
      ...(structured === undefined ? {} : { structured }),
      images,
    }
  }

  /** 取事件；返回平台给的 `events` 与 `next_cursor`（游标由 runtime 保存）。 */
  async fetchEvents(after: number, limit = 50, signal?: AbortSignal): Promise<{
    events: Array<Record<string, unknown> & { seq: number; kind: string }>
    nextCursor: number
    /** 批次级的资料版本：变了说明人设/名字/头像在平台上被改过。 */
    profileEtag?: string
  }> {
    const result = await this.callTool('fetch_events', { after, limit }, signal)
    if (result.isError) {
      // fetch_events 是 runtime 自己的入口：它失败意味着取数链路有问题，按可恢复失败处理。
      throw new McpHttpError(`fetch_events 返回业务失败：${result.text}`)
    }
    const structured = (result.structured ?? {}) as {
      events?: unknown
      next_cursor?: unknown
      profile_etag?: unknown
    }
    const rawEvents = Array.isArray(structured.events) ? structured.events : []
    const events = rawEvents
      .filter((event: unknown): event is Record<string, unknown> & { seq: number; kind: string } => {
        if (typeof event !== 'object' || event === null) return false
        const candidate = event as { seq?: unknown; kind?: unknown }
        return typeof candidate.seq === 'number' && typeof candidate.kind === 'string'
      })
      .sort((a, b) => a.seq - b.seq)
    const nextCursor = typeof structured.next_cursor === 'number'
      ? structured.next_cursor
      : events.reduce((max, event) => Math.max(max, event.seq), after)
    const profileEtag = typeof structured.profile_etag === 'string' && structured.profile_etag !== ''
      ? structured.profile_etag
      : undefined
    return { events, nextCursor, ...(profileEtag === undefined ? {} : { profileEtag }) }
  }

  private async notify(method: string, params: unknown): Promise<void> {
    await this.post({ jsonrpc: '2.0', method, params }, undefined)
  }

  /**
   * 底层 JSON-RPC 调用。正常情况下由 initialize/listTools/callTool 使用；
   * 公开出来是为了让联调探针能构造一个**坏请求**，验证协议错误分类。
   */
  async request(method: string, params: unknown, signal?: AbortSignal): Promise<any> {
    const id = this.nextId++
    const body = { jsonrpc: '2.0', id, method, params }
    const payload = await this.post(body, signal)
    const envelope = payload as { result?: unknown; error?: { code?: number; message?: string; data?: unknown } }
    if (envelope.error !== undefined) {
      throw new McpProtocolError(
        method,
        typeof envelope.error.code === 'number' ? envelope.error.code : -32000,
        typeof envelope.error.message === 'string' ? envelope.error.message : '未知错误',
        envelope.error.data,
      )
    }
    return envelope.result
  }

  /** 发一次 HTTP；兼容 `application/json` 与 `text/event-stream` 两种响应。 */
  private async post(body: Record<string, unknown>, signal?: AbortSignal): Promise<unknown> {
    const timeout = AbortSignal.timeout(this.options.timeoutMs ?? 30_000)
    const composed = signal === undefined ? timeout : AbortSignal.any([signal, timeout])
    let response: Response
    try {
      response = await fetch(this.endpoint(), {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${this.options.token}`,
          'Content-Type': 'application/json',
          'Accept': 'application/json, text/event-stream',
        },
        body: JSON.stringify(body),
        signal: composed,
      })
    } catch (error) {
      throw new McpHttpError(`请求 ${this.endpoint()} 失败：${error instanceof Error ? error.message : String(error)}`)
    }
    if (!response.ok) {
      const detail = await response.text().catch(() => '')
      const hint = response.status === 401
        ? '外驻令牌无效或已撤销'
        : response.status === 403 ? '凭据无权访问该外驻' : 'HTTP 请求失败'
      throw new McpHttpError(`${hint}（HTTP ${response.status}）${detail.slice(0, 200)}`, response.status)
    }
    const contentType = response.headers.get('content-type') ?? ''
    const text = await response.text()
    if (text.trim() === '') return undefined
    if (contentType.includes('text/event-stream')) return parseSseBody(text, body['id'])
    try {
      return JSON.parse(text)
    } catch {
      throw new McpHttpError(`响应不是 JSON：${text.slice(0, 200)}`)
    }
  }
}

/** 从 SSE 文本里挑出与请求 id 对应的那条 JSON-RPC 响应。 */
function parseSseBody(text: string, id: unknown): unknown {
  let fallback: unknown
  for (const line of text.split(/\r?\n/)) {
    if (!line.startsWith('data:')) continue
    const data = line.slice('data:'.length).trim()
    if (data === '' || data === '[DONE]') continue
    let parsed: unknown
    try {
      parsed = JSON.parse(data)
    } catch {
      continue
    }
    if (typeof parsed === 'object' && parsed !== null && 'id' in parsed) {
      const candidate = parsed as { id?: unknown }
      if (candidate.id === id) return parsed
      fallback = parsed
    }
  }
  if (fallback !== undefined) return fallback
  throw new McpHttpError('SSE 响应里没有 JSON-RPC 消息')
}

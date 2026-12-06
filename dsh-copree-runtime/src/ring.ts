// SPDX-License-Identifier: MIT
/**
 * 响铃（可选加速器）。
 *
 * `POST /agent-endpoint/connect-token` 换一次性票据 → 连 `ws(s)://…/agent-endpoint/ws?ticket=…`。
 * 帧只带指针：`{kind:"ring", endpoint_id, agent_id, reason, next_seq}`。
 * 本模块对帧只做三件事：记下 endpoint/agent 身份（日志与分流）、记下 reason/next_seq
 * 做诊断、**触发一次取数**。绝不从帧里读内容，也不把帧当事件处理。
 *
 * 断线处理：重新换票（旧 URL 不能复用），指数退避；`close(4401)` / 换票 403 视为
 * 令牌或票据问题，退避更长并在状态里标出来。Node 24 自带 WebSocket，不引第三方包。
 */

export interface RingFrame {
  kind: 'ring'
  endpoint_id: number
  agent_id: number
  reason: string
  next_seq: number
}

export type RingStatus = 'off' | 'connecting' | 'open' | 'reconnecting' | 'invalid-token'

export interface RingClientOptions {
  baseUrl: string
  token: string
  onRing: (frame: RingFrame) => void
  log: (message: string) => void
  /** 注入 WebSocket 实现，单测可替换。 */
  webSocketFactory?: (url: string) => Pick<WebSocket, 'addEventListener' | 'close' | 'readyState'>
}

const INITIAL_BACKOFF_MS = 1_000
const MAX_BACKOFF_MS = 30_000
const INVALID_TOKEN_BACKOFF_MS = 60_000

export class RingClient {
  private socket: ReturnType<NonNullable<RingClientOptions['webSocketFactory']>> | undefined
  private stopped = true
  private backoffMs = INITIAL_BACKOFF_MS
  private reconnectTimer: ReturnType<typeof setTimeout> | undefined
  private state: RingStatus = 'off'
  private lastFrameAt: string | undefined
  private lastError: string | undefined

  constructor(private readonly options: RingClientOptions) {}

  get status(): RingStatus {
    return this.state
  }

  get lastFrameAtIso(): string | undefined {
    return this.lastFrameAt
  }

  get lastErrorText(): string | undefined {
    return this.lastError
  }

  start(): void {
    if (!this.stopped) return
    this.stopped = false
    void this.connect()
  }

  stop(): void {
    this.stopped = true
    this.state = 'off'
    if (this.reconnectTimer !== undefined) {
      clearTimeout(this.reconnectTimer)
      this.reconnectTimer = undefined
    }
    this.closeSocket()
  }

  private closeSocket(): void {
    const socket = this.socket
    this.socket = undefined
    if (socket === undefined) return
    try {
      socket.close()
    } catch { /* 已经关了 */ }
  }

  private scheduleReconnect(delayMs: number): void {
    if (this.stopped) return
    this.state = 'reconnecting'
    if (this.reconnectTimer !== undefined) clearTimeout(this.reconnectTimer)
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = undefined
      void this.connect()
    }, delayMs)
  }

  private async connect(): Promise<void> {
    if (this.stopped) return
    this.state = this.state === 'open' ? 'reconnecting' : this.state === 'off' ? 'connecting' : this.state
    this.state = this.socket === undefined && this.state !== 'invalid-token' ? 'connecting' : this.state
    let url: string
    try {
      url = await this.mintTicket()
    } catch (error) {
      this.lastError = error instanceof Error ? error.message : String(error)
      const invalid = error instanceof RingTicketError && error.status === 403
      this.state = invalid ? 'invalid-token' : 'reconnecting'
      this.options.log(`响铃换票失败：${this.lastError}`)
      this.scheduleReconnect(invalid ? INVALID_TOKEN_BACKOFF_MS : this.backoffMs)
      this.backoffMs = Math.min(this.backoffMs * 2, MAX_BACKOFF_MS)
      return
    }

    const factory = this.options.webSocketFactory ?? ((target: string) => new WebSocket(target))
    let socket: ReturnType<NonNullable<RingClientOptions['webSocketFactory']>>
    try {
      socket = factory(url)
    } catch (error) {
      this.lastError = error instanceof Error ? error.message : String(error)
      this.scheduleReconnect(this.backoffMs)
      this.backoffMs = Math.min(this.backoffMs * 2, MAX_BACKOFF_MS)
      return
    }
    this.socket = socket
    this.state = 'connecting'

    socket.addEventListener('open', () => {
      if (this.socket !== socket) return
      this.state = 'open'
      this.backoffMs = INITIAL_BACKOFF_MS
      this.lastError = undefined
      this.options.log('响铃已连上（收到帧只触发取数，不读内容）')
    })
    socket.addEventListener('message', (event: MessageEvent) => {
      if (this.socket !== socket) return
      this.handleMessage(event.data)
    })
    socket.addEventListener('close', (event: CloseEvent) => {
      if (this.socket !== socket) return
      this.socket = undefined
      const invalid = event.code === 4401
      this.state = invalid ? 'invalid-token' : 'reconnecting'
      this.lastError = `WebSocket 关闭 code=${event.code}${invalid ? '（票据无效/过期/已用；先查令牌）' : ''}`
      this.options.log(this.lastError)
      this.scheduleReconnect(invalid ? INVALID_TOKEN_BACKOFF_MS : this.backoffMs)
      this.backoffMs = Math.min(this.backoffMs * 2, MAX_BACKOFF_MS)
    })
    socket.addEventListener('error', () => {
      // 具体的关闭码在 close 里处理；这里只记一笔，避免重复重连。
      this.lastError = 'WebSocket 错误（等待 close 事件）'
    })
  }

  private handleMessage(data: unknown): void {
    const frame = parseRingFrame(data)
    if (frame === undefined) {
      this.options.log('收到无法识别的响铃消息（不是 ring 帧或缺少指针字段），忽略')
      return
    }
    this.lastFrameAt = new Date().toISOString()
    this.options.onRing(frame)
  }

  private async mintTicket(): Promise<string> {
    let response: Response
    try {
      response = await fetch(`${this.options.baseUrl}/agent-endpoint/connect-token`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${this.options.token}`,
          'Content-Type': 'application/json',
        },
        body: '{}',
        signal: AbortSignal.timeout(15_000),
      })
    } catch (error) {
      throw new RingTicketError(`换票请求失败：${error instanceof Error ? error.message : String(error)}`)
    }
    if (!response.ok) {
      const detail = await response.text().catch(() => '')
      throw new RingTicketError(
        `换票被拒（HTTP ${response.status}）${detail.slice(0, 200)}`,
        response.status,
      )
    }
    const body = await response.json() as { url?: unknown }
    if (typeof body.url !== 'string' || body.url.length === 0) {
      throw new RingTicketError('换票响应里没有 url')
    }
    return body.url
  }
}

/**
 * 解析一帧响铃。**只读指针字段**：`endpoint_id` / `agent_id` / `reason` / `next_seq`。
 * 帧里若将来出现别的字段，这里一律不碰——内容必须走 MCP `fetch_events`。
 */
export function parseRingFrame(data: unknown): RingFrame | undefined {
  if (typeof data !== 'string') return undefined
  let parsed: unknown
  try {
    parsed = JSON.parse(data)
  } catch {
    return undefined
  }
  if (typeof parsed !== 'object' || parsed === null) return undefined
  const frame = parsed as Partial<RingFrame> & { kind?: unknown }
  if (frame.kind !== 'ring') return undefined
  if (typeof frame.endpoint_id !== 'number' || typeof frame.agent_id !== 'number') return undefined
  return {
    kind: 'ring',
    endpoint_id: frame.endpoint_id,
    agent_id: frame.agent_id,
    reason: typeof frame.reason === 'string' ? frame.reason : 'unknown',
    next_seq: typeof frame.next_seq === 'number' ? frame.next_seq : 0,
  }
}

/** 换票失败（带 HTTP 状态，403 = 票据/令牌问题）。 */
export class RingTicketError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message)
    this.name = 'RingTicketError'
  }
}

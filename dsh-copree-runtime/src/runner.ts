// SPDX-License-Identifier: MIT
/**
 * 事件循环 + DSH 会话驱动。
 *
 * 数据流（转接单 §6.2）：
 *
 *   响铃 WS ─┐（只带指针，收到就 wake）
 *            ├─→ 事件循环 ─→ fetch_events(after=cursor) ─→ 逐条渲染 prompt
 *   轮询定时 ─┘                          │
 *                                        └─→ sessionController.prompt → 一轮 DSH 会话
 *                                              → turn/end → 写游标（处理完一条才写）
 *
 * 错误分类（转接单 §6.6 / 契约 §6）：
 *   - 协议错误（JSON-RPC error）：取事件链路坏了 → 记日志、**不前进游标**、退避后再试；
 *   - 业务失败（isError:true）：工具没办成 → 回填模型，游标照常前进；
 *   - 模型/会话单轮失败：重试 maxRetries 次，仍失败则记录并前进游标（不允许卡死一条事件）；
 *   - 网络/HTTP 失败：记日志、退避，游标不动。
 */
import type { Config } from './config.ts'
import type { McpToolInfo, McpToolResult } from './mcp.ts'
import { McpClient, McpHttpError, McpProtocolError } from './mcp.ts'
import type { CopreeEvent } from './events.ts'
import { renderEventPrompt, summarizeEvent } from './events.ts'
import { buildCopreeEventMessage } from './message.ts'
import type { RingFrame } from './ring.ts'
import { RingClient } from './ring.ts'
import type { RuntimeState } from './cursor.ts'
import { StateStore } from './cursor.ts'
import { ToolInstaller, catalogSignature } from './tools.ts'

/** 只声明用到的 Cordis 能力，避免这个包对 DSH 类型包产生运行时/编译期依赖。 */
interface LoggerLike {
  info: (message: string) => void
  warn: (message: string) => void
  error: (message: string) => void
}

interface SessionEventLike {
  type: string
  data?: { turn?: number; reason?: { kind?: string; error?: unknown } }
}

interface AgentLike {
  id: string
  ctx: ToolHostContext
  session: { id: string }
  /** 投递一条消息并唤醒一轮（DSH 没有“只唤醒”的原语）。 */
  followup: (message: unknown) => void
  cancel: (cause: { kind: 'user' }) => void
  whenIdle: () => Promise<void>
}

interface ToolHostContext {
  tools?: {
    register?: (definition: unknown) => () => void
    definitions?: () => readonly { name: string }[]
    restrict?: (filter: { deny: string[] }) => () => void
  }
}

interface SessionControllerLike {
  create: (request: { cwd?: string; agentPreset?: string; sessionId?: string }) => Promise<{ sessionId: string; agentPreset?: string }>
  resolveAgent: (sessionId: string) => Promise<{ agent: AgentLike } | { error: { code: string; message: string } }>
}

interface HostContextLike {
  logger: (name: string) => LoggerLike
  on: (name: string, listener: (...args: any[]) => void) => () => void
  agents: {
    get: (sessionId: string) => AgentLike | undefined
    turnBoundaryOf: (session: unknown) => { lastTurn: number } | undefined
  }
  sessionController: SessionControllerLike
}

export interface RunnerOptions {
  ctx: HostContextLike
  config: Config
  logger: LoggerLike
  /** 诊断端点读取的实时快照。 */
  snapshot: () => RunnerSnapshot
  /** 状态变化时回调（游标/身份），供 index 更新诊断信息。 */
  onState?: (state: RuntimeState) => void
}

export interface RunnerSnapshot {
  enabled: boolean
  starting: boolean
  baseUrl: string
  cursor: number
  sessionId?: string
  endpointId?: number
  agentId?: number
  agentPreset?: string
  ring: string
  ringLastFrameAt?: string
  ringLastError?: string
  lastFetchAt?: string
  lastEvent?: string
  lastError?: string
  eventsProcessed: number
  toolCount: number
  toolNames: string[]
  statePath: string
  startError?: string
}

const MAX_EVENTS_PER_FETCH = 50
const TOOL_REFRESH_MS = 60_000
const RING_SAFE_POLL_MS = 30_000

export class CopreeRuntime {
  private readonly mcp: McpClient
  private readonly store: StateStore
  private state: RuntimeState = { version: 1, cursor: 0 }
  private running = false
  private busy = false
  private loopPromise: Promise<void> | undefined
  private wakeDeferred: (() => void) | undefined
  private ring: RingClient | undefined
  private agent: AgentLike | undefined
  private tools: ToolInstaller | undefined
  private toolsAt = 0
  private nextAllowedAt = 0
  private lastFetchAt: string | undefined
  private lastEvent: string | undefined
  private lastError: string | undefined
  private eventsProcessed = 0
  private starting = true
  private startError: string | undefined
  /** stop() 时中止正在等待的一轮，避免卸载被 turnTimeout 拖住。 */
  private abort = new AbortController()

  constructor(private readonly options: RunnerOptions) {
    this.mcp = new McpClient({
      baseUrl: options.config.baseUrl.replace(/\/+$/, ''),
      token: options.config.token,
      log: (message) => options.logger.info(message),
    })
    this.store = new StateStore(options.config.dataDir)
  }

  get statePath(): string {
    return this.store.path
  }

  snapshot(): RunnerSnapshot {
    return {
      enabled: this.options.config.token.length > 0,
      starting: this.starting,
      baseUrl: this.options.config.baseUrl,
      cursor: this.state.cursor,
      ...(this.state.sessionId === undefined ? {} : { sessionId: this.state.sessionId }),
      ...(this.state.endpointId === undefined ? {} : { endpointId: this.state.endpointId }),
      ...(this.state.agentId === undefined ? {} : { agentId: this.state.agentId }),
      ...(this.state.agentPreset === undefined ? {} : { agentPreset: this.state.agentPreset }),
      ring: this.ring?.status ?? (this.options.config.ringEnabled ? 'off' : 'disabled'),
      ...(this.ring?.lastFrameAtIso === undefined ? {} : { ringLastFrameAt: this.ring.lastFrameAtIso }),
      ...(this.ring?.lastErrorText === undefined ? {} : { ringLastError: this.ring.lastErrorText }),
      ...(this.lastFetchAt === undefined ? {} : { lastFetchAt: this.lastFetchAt }),
      ...(this.lastEvent === undefined ? {} : { lastEvent: this.lastEvent }),
      ...(this.lastError === undefined ? {} : { lastError: this.lastError }),
      eventsProcessed: this.eventsProcessed,
      toolCount: this.tools?.size ?? 0,
      toolNames: this.tools?.names() ?? [],
      statePath: this.store.path,
      ...(this.startError === undefined ? {} : { startError: this.startError }),
    }
  }

  async start(): Promise<void> {
    if (this.options.config.token.length === 0) {
      this.starting = false
      this.options.logger.warn('未配置外驻令牌（token），插件不启动：事件循环与响铃都不会起来。')
      return
    }
    this.running = true
    this.abort = new AbortController()
    try {
      this.state = await this.store.load((message) => this.options.logger.warn(message))
      await this.mcp.initialize()
      if (this.options.config.ringEnabled) {
        this.ring = new RingClient({
          baseUrl: this.options.config.baseUrl.replace(/\/+$/, ''),
          token: this.options.config.token,
          log: (message) => this.options.logger.info(message),
          onRing: (frame) => this.handleRing(frame),
        })
        this.ring.start()
      }
      this.options.logger.info(
        `Copree runtime 启动：baseUrl=${this.options.config.baseUrl} cursor=${this.state.cursor} `
        + `session=${this.state.sessionId ?? '（新建）'} ring=${this.options.config.ringEnabled ? 'on' : 'off'}`,
      )
      if (this.state.endpointId !== undefined) {
        this.options.logger.info(`外驻身份（来自上次响铃）：endpoint_id=${this.state.endpointId} agent_id=${this.state.agentId}`)
      } else {
        this.options.logger.info('外驻身份未知：等第一帧响铃的指针（endpoint_id/agent_id）')
      }
      this.loopPromise = this.loop()
    } catch (error) {
      this.startError = error instanceof Error ? error.message : String(error)
      this.starting = false
      this.running = false
      this.options.logger.error(`Copree runtime 启动失败：${this.startError}`)
      throw error
    }
    this.starting = false
  }

  async stop(): Promise<void> {
    this.running = false
    this.abort.abort()
    try {
      this.agent?.cancel({ kind: 'user' })
    } catch { /* 已经停了 */ }
    this.wake()
    this.ring?.stop()
    this.tools?.dispose()
    this.tools = undefined
    await this.loopPromise?.catch(() => undefined)
    this.options.logger.info(`Copree runtime 停止（已处理 ${this.eventsProcessed} 条事件，cursor=${this.state.cursor}）`)
  }

  /** 响铃帧只做三件事：记身份、记指针、触发一次取数；内容一律去 MCP 取。 */
  private handleRing(frame: RingFrame): void {
    const learned = this.state.endpointId !== frame.endpoint_id || this.state.agentId !== frame.agent_id
    if (learned) {
      this.state.endpointId = frame.endpoint_id
      this.state.agentId = frame.agent_id
      this.options.logger.info(`响铃帧带出外驻身份：endpoint_id=${frame.endpoint_id} agent_id=${frame.agent_id}`)
      void this.persist()
    }
    this.options.logger.info(`响铃：reason=${frame.reason} next_seq=${frame.next_seq}（只触发取数，不读内容）`)
    this.wake()
  }

  private wake(): void {
    const resolve = this.wakeDeferred
    this.wakeDeferred = undefined
    resolve?.()
  }

  private waitForWake(ms: number): Promise<void> {
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        this.wakeDeferred = undefined
        resolve()
      }, Math.max(10, ms))
      this.wakeDeferred = () => {
        clearTimeout(timer)
        resolve()
      }
    })
  }

  /** 响铃连着时把轮询放大成安全网；否则按配置轮询。 */
  private pollDelay(): number {
    const configured = this.options.config.pollIntervalMs
    if (this.ring !== undefined && this.ring.status === 'open') {
      return Math.max(configured, RING_SAFE_POLL_MS)
    }
    return configured
  }

  private async loop(): Promise<void> {
    while (this.running) {
      const untilBackoff = Math.max(0, this.nextAllowedAt - Date.now())
      await this.waitForWake(Math.max(this.pollDelay(), untilBackoff))
      if (!this.running) return
      if (Date.now() < this.nextAllowedAt) continue
      await this.drain()
    }
  }

  /** 一次取数 + 逐条处理。同一时刻只有一个 drain（事件串行）。 */
  private async drain(): Promise<void> {
    if (this.busy || !this.running) return
    this.busy = true
    try {
      const batch = await this.mcp.fetchEvents(this.state.cursor, MAX_EVENTS_PER_FETCH)
      this.lastFetchAt = new Date().toISOString()
      if (batch.events.length === 0) {
        if (batch.nextCursor > this.state.cursor) {
          this.state.cursor = batch.nextCursor
          await this.persist()
        }
        return
      }
      this.options.logger.info(
        `取到 ${batch.events.length} 条事件（after=${this.state.cursor}, next_cursor=${batch.nextCursor}）`,
      )
      for (const event of batch.events) {
        if (!this.running) return
        await this.processEvent(event)
      }
      if (batch.nextCursor > this.state.cursor) {
        this.state.cursor = batch.nextCursor
        await this.persist()
      }
    } catch (error) {
      this.handleFetchError(error)
    } finally {
      this.busy = false
    }
  }

  private handleFetchError(error: unknown): void {
    this.lastError = error instanceof Error ? error.message : String(error)
    if (error instanceof McpProtocolError) {
      // 请求形状不对：不原地重试、游标不动；人工修配置后自然恢复。
      this.nextAllowedAt = Date.now() + 60_000
      this.options.logger.error(`协议错误（不重试、游标停在 ${this.state.cursor}）：${this.lastError}`)
      return
    }
    if (error instanceof McpHttpError) {
      this.nextAllowedAt = Date.now() + (error.status === 401 ? 60_000 : 5_000)
      this.options.logger.error(`取事件失败（游标停在 ${this.state.cursor}）：${this.lastError}`)
      return
    }
    this.nextAllowedAt = Date.now() + 5_000
    this.options.logger.error(`取事件失败（游标停在 ${this.state.cursor}）：${this.lastError}`)
  }

  /** 处理一条事件：成功/重试耗尽都推进游标；只有“取数链路坏了”才不推进。 */
  private async processEvent(event: CopreeEvent): Promise<void> {
    this.lastEvent = summarizeEvent(event)
    this.options.logger.info(`事件 ${summarizeEvent(event)}：${renderEventPrompt(event).split('\n')[0]}`)
    const attempts = this.options.config.maxRetries + 1
    for (let attempt = 1; attempt <= attempts; attempt += 1) {
      if (!this.running) return
      const outcome = await this.runTurn(event, attempt)
      if (!this.running) return
      if (outcome.ok) {
        this.eventsProcessed += 1
        this.options.logger.info(`事件 #${event.seq} 处理完成（第 ${attempt} 次），游标推进到 ${event.seq}`)
        await this.advance(event.seq)
        return
      }
      this.lastError = outcome.reason ?? 'unknown'
      this.options.logger.warn(`事件 #${event.seq} 第 ${attempt}/${attempts} 次失败：${this.lastError}`)
      if (outcome.timedOut) await this.cancelAndSettle()
    }
    this.options.logger.error(`事件 #${event.seq} 重试 ${this.options.config.maxRetries} 次仍失败，前进游标（不卡死）`)
    await this.advance(event.seq)
  }

  private async advance(seq: number): Promise<void> {
    if (seq <= this.state.cursor) return
    this.state.cursor = seq
    await this.persist()
  }

  private async persist(): Promise<void> {
    try {
      await this.store.save(this.state)
      this.options.onState?.(this.state)
    } catch (error) {
      this.lastError = `保存游标失败：${String(error)}`
      this.options.logger.error(this.lastError)
    }
  }

  /** 确保有可驱动的 DSH 会话（有 sessionId 就续，没有就建）。 */
  private async ensureAgent(): Promise<AgentLike> {
    if (this.agent !== undefined) return this.agent
    if (this.state.sessionId !== undefined) {
      const existing = this.options.ctx.agents.get(this.state.sessionId)
      if (existing !== undefined) {
        this.agent = existing
        return existing
      }
      const found = await this.options.ctx.sessionController.resolveAgent(this.state.sessionId)
      if ('agent' in found) {
        this.agent = found.agent
        this.options.logger.info(`续上已有 DSH 会话 ${this.state.sessionId}`)
        return found.agent
      }
      if (found.error.code !== 'session/not-found') {
        throw new Error(`续会话失败（${found.error.code}）：${found.error.message}`)
      }
      this.options.logger.warn(`已存 sessionId ${this.state.sessionId} 不存在，新建会话`)
      this.state.sessionId = undefined
    }

    const request: { cwd?: string; agentPreset?: string } = { agentPreset: this.options.config.presetId }
    if (this.options.config.sessionCwd.length > 0) request.cwd = this.options.config.sessionCwd
    const created = await this.options.ctx.sessionController.create(request)
    this.state.sessionId = created.sessionId
    this.state.agentPreset = created.agentPreset ?? this.options.config.presetId
    await this.persist()
    const agent = this.options.ctx.agents.get(created.sessionId)
    if (agent === undefined) {
      throw new Error(`会话 ${created.sessionId} 已创建但找不到对应 agent`)
    }
    this.agent = agent
    this.options.logger.info(
      `新建 DSH 会话 ${created.sessionId}（preset=${this.state.agentPreset}，cwd=${request.cwd ?? '默认'}）`,
    )
    await this.syncTools(true)
    return agent
  }

  /** 刷新工具清单：清单变化才重装；60s 一次（或强制）。 */
  private async syncTools(force: boolean): Promise<void> {
    const agent = this.agent
    if (agent === undefined) return
    if (!force && this.tools !== undefined && Date.now() - this.toolsAt < TOOL_REFRESH_MS) return
    const catalog: McpToolInfo[] = await this.mcp.listTools()
    const signature = catalogSignature(catalog)
    this.toolsAt = Date.now()
    if (this.tools !== undefined && this.tools.currentSignature === signature) return
    if (agent.ctx.tools?.register === undefined) {
      throw new Error('agent 的 ctx 上没有 tools 服务，无法注册 Copree 工具')
    }
    const installer = new ToolInstaller({
      sessionId: agent.id,
      endpointLabel: this.endpointLabel(),
      caller: this.mcp,
      log: (message) => this.options.logger.info(message),
    })
    installer.install(agent.ctx as { tools: { register: (definition: unknown) => () => void } }, catalog)
    this.tools?.dispose()
    this.tools = installer
    this.restrictForeignTools(agent)
  }

  /** 只留 copree_*：把宿主全局工具从这条会话里 mask 掉（preset 本身不挂工具）。 */
  private restrictForeignTools(agent: AgentLike): void {
    const tools = agent.ctx.tools
    if (tools?.definitions === undefined || tools.restrict === undefined) return
    let names: string[]
    try {
      names = tools.definitions()
        .map((definition) => definition.name)
        .filter((name) => !name.startsWith('copree_') && name !== 'run_code')
    } catch (error) {
      this.options.logger.warn(`读取全局工具清单失败，跳过 mask：${String(error)}`)
      return
    }
    if (names.length === 0) return
    try {
      const ctx = this.options.ctx as unknown as { effect?: (fn: () => () => void, label?: string) => void }
      const register = () => tools.restrict!({ deny: names })
      if (ctx.effect !== undefined) ctx.effect(register, 'copree-runtime: restrict foreign tools')
      else register()
      this.options.logger.info(`已从本会话 mask 掉 ${names.length} 个宿主全局工具：${names.join(', ')}`)
    } catch (error) {
      this.options.logger.warn(`mask 宿主全局工具失败（模型可能仍看得到它们）：${String(error)}`)
    }
  }

  private endpointLabel(): string {
    if (this.state.endpointId === undefined) return '（身份未知）'
    return `endpoint_id=${this.state.endpointId} agent_id=${this.state.agentId}`
  }

  private lastTurnOf(agent: AgentLike): number {
    try {
      return this.options.ctx.agents.turnBoundaryOf(agent.session)?.lastTurn ?? 0
    } catch {
      return 0
    }
  }

  /**
   * 驱动一轮：投递一条 prompt，等这一轮的 `turn/end`；超时取消该轮。
   * 返回 `ok=false` 时由调用方决定重试还是前进游标。
   */
  private async runTurn(event: CopreeEvent, attempt: number): Promise<{ ok: boolean; reason?: string; timedOut?: boolean }> {
    let agent: AgentLike
    try {
      agent = await this.ensureAgent()
      await this.syncTools(false)
    } catch (error) {
      return { ok: false, reason: `准备会话失败：${error instanceof Error ? error.message : String(error)}` }
    }

    const beforeTurn = this.lastTurnOf(agent)
    let settled: (outcome: TurnOutcome) => void = () => undefined
    const turnEnded = new Promise<TurnOutcome>((resolve) => { settled = resolve })
    const off = this.options.ctx.on('session/event', (session: { id?: string }, event: SessionEventLike) => {
      if (session.id !== agent.id) return
      if (event.type !== 'turn/end') return
      const turn = event.data?.turn
      if (typeof turn !== 'number' || turn <= beforeTurn) return
      settled({ kind: event.data?.reason?.kind ?? 'unknown', error: event.data?.reason?.error })
    })

    let timer: ReturnType<typeof setTimeout> | undefined
    try {
      const text = renderEventPrompt(event, this.state.agentPreset)
      // 与 `dsh-schedule` 同一个做法：followup + 自己的 source.kind。
      // 不用 sessionController.prompt：那条路把来源写死成 kind:'user'，事件会
      // 在日志里和真人发言同形（可伪造）。见 src/message.ts 的说明。
      agent.followup(buildCopreeEventMessage(event, text, {
        ...(this.state.endpointId === undefined ? {} : { endpointId: this.state.endpointId }),
        ...(this.state.agentId === undefined ? {} : { agentId: this.state.agentId }),
        ...(this.state.agentPreset === undefined ? {} : { presetId: this.state.agentPreset }),
      }))

      const timedOut = Symbol('timeout')
      const stopped = Symbol('stopped')
      const timeout = new Promise<typeof timedOut>((resolve) => {
        timer = setTimeout(() => resolve(timedOut), this.options.config.turnTimeoutMs)
      })
      const abort = new Promise<typeof stopped>((resolve) => {
        if (this.abort.signal.aborted) resolve(stopped)
        else this.abort.signal.addEventListener('abort', () => resolve(stopped), { once: true })
      })
      const outcome = await Promise.race([turnEnded, timeout, abort])
      if (outcome === stopped) {
        try {
          agent.cancel({ kind: 'user' })
        } catch { /* 已经停了 */ }
        return { ok: false, reason: 'runtime stopping' }
      }
      if (outcome === timedOut) {
        this.options.logger.warn(`事件 #${event.seq} 超过 ${this.options.config.turnTimeoutMs}ms，取消该轮`)
        try {
          agent.cancel({ kind: 'user' })
        } catch { /* 已经停了 */ }
        return { ok: false, reason: 'turn timeout', timedOut: true }
      }
      if (outcome.kind === 'completed' || outcome.kind === 'max-tokens') return { ok: true }
      return { ok: false, reason: `turn/end: ${outcome.kind}${outcome.error === undefined ? '' : ` ${JSON.stringify(outcome.error).slice(0, 400)}`}` }
    } catch (error) {
      return { ok: false, reason: `投递 prompt 失败：${error instanceof Error ? error.message : String(error)}` }
    } finally {
      if (timer !== undefined) clearTimeout(timer)
      off()
    }
  }

  /** 超时取消后等它真正 idle，避免下一轮撞上还没收敛的活动。 */
  private async cancelAndSettle(): Promise<void> {
    const agent = this.agent
    if (agent === undefined) return
    await Promise.race([
      agent.whenIdle().catch(() => undefined),
      new Promise((resolve) => setTimeout(resolve, 5_000)),
    ])
  }
}

interface TurnOutcome {
  kind: string
  error?: unknown
}

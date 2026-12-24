// SPDX-License-Identifier: MIT
/**
 * 事件循环：取数 → 路由到帧 → 投进会话。
 *
 * 数据流：
 *
 *   响铃 WS ─┐（只带指针，收到就 wake）
 *            ├─→ 事件循环 ─→ fetch_events(after=cursor) ─→ 逐条
 *   轮询定时 ─┘                     │
 *                                   ├─ frame.ref → 落点键 → 会话
 *                                   ├─ 工具面就绪（清单变化才重装）
 *                                   └─ steer 投递 → 处理完推进游标
 *
 * 错误分类（契约 §6）：
 *   - 协议错误（JSON-RPC error）：取数链路坏了 → 记日志、**不动游标**、退避；
 *   - 业务失败（isError:true）：工具没办成 → 回填模型，游标照常前进；
 *   - 投递失败：重试 maxRetries 次，仍失败则记录并前进游标（不允许一条事件卡死整队）；
 *   - 网络/HTTP：记日志、退避，游标不动。
 */
import type { AgentState, CopreeEvent, FrameRecord, PerchSnapshot, RingFrame } from '../types.ts'
import { AI_FRAME_KEY, SINGLE_FRAME_KEY } from '../types.ts'
import { McpHttpError, McpProtocolError } from '../platform/mcp.ts'
import type { McpClient, McpToolInfo } from '../platform/mcp.ts'
import { attachmentStoreOf, prepareEventAttachments } from '../platform/attachments.ts'
import type { ProfileClient } from '../platform/profile.ts'
import type { RingClient } from '../platform/ring.ts'
import { buildCopreeEventMessage } from '../prompt/message.ts'
import { PersonaSections } from '../prompt/persona.ts'
import { eventFrame, renderEventPrompt, summarizeEvent } from '../prompt/render.ts'
import { catalogSignature } from '../tools/catalog.ts'
import type { InstallOptions } from '../tools/catalog.ts'
import { ToolInstaller } from '../tools/catalog.ts'
import type { WakeFrameArgs } from '../tools/wake-frame.ts'
import { isFrameRef } from '../tools/wake-frame.ts'
import { SessionGone } from './delivery.ts'
import type { AgentLike, Deliverer } from './delivery.ts'
import type { Landings } from './landing.ts'
import type { Presence } from './presence.ts'
import type { StateStore } from './store.ts'

interface LoggerLike {
  info: (message: string) => void
  warn: (message: string) => void
  error: (message: string) => void
}

interface SessionEventLike {
  type: string
  data?: { turn?: number; reason?: { kind?: string; error?: unknown } }
}

interface HostContextLike {
  logger: (name: string) => LoggerLike
  on: (name: string, listener: (...args: any[]) => void) => () => void
  agents: { get: (sessionId: string) => AgentLike | undefined }
  get?: (name: string) => unknown
  attachments?: unknown
}

export interface LoopOptions {
  ctx: HostContextLike
  mcp: McpClient
  profile: ProfileClient
  ring: RingClient | undefined
  store: StateStore
  landings: Landings
  deliverer: Deliverer
  /** 状态回传：让平台看得见「正在处理」与「处理完了」。 */
  presence: Presence
  log: LoggerLike
  presetId: string
  memory: 'platform' | 'local'
  pollIntervalMs: number
  toolRefreshMs: number
  maxEventsPerFetch: number
  maxRetries: number
  /** 启动失败重试的退避：起始毫秒数与封顶毫秒数。不给就用默认（1 秒起、60 秒封顶）；单测注入小值。 */
  startRetryInitialMs?: number
  startRetryMaxMs?: number
  /** `single` 落点不注册跨帧唤醒。 */
  allowWakeFrame: boolean
}

/** 交接摘要引用的最近事件条数：足以让模型恢复上下文，且不迁移旧日志。 */
const RECENT_EVENTS_LIMIT = 5
const RING_SAFE_POLL_MS = 30_000
/** 启动失败重试的退避：首次间隔与封顶。DSH 与 aischat 同时重启时，initialize 会先失败一次。 */
const START_RETRY_INITIAL_MS = 1_000
const START_RETRY_MAX_MS = 60_000

/** 重试间隔的可读写法：秒以下写毫秒，单测注入小值也读得懂。 */
function formatRetryDelay(ms: number): string {
  return ms >= 1_000 ? `${Math.round(ms / 1_000)} 秒` : `${Math.round(ms)} 毫秒`
}
/** AI 资料的刷新间隔：名字与头像不常变，但用户改了名字要能在一轮对话内看到。 */
const PROFILE_REFRESH_MS = 5 * 60_000

export class EventLoop {
  private running = false
  private busy = false
  /** 暂停取数：切换会话期间不再取新批次，已取批次在边界停下，恢复后从游标重取。 */
  private paused = false
  private currentDrain: Promise<void> | undefined
  private starting = true
  private startError: string | undefined
  private abort = new AbortController()
  private loopPromise: Promise<void> | undefined
  private wakeDeferred: (() => void) | undefined
  private nextAllowedAt = 0

  private catalog: McpToolInfo[] = []
  private catalogAt = 0
  private catalogDirty = true
  private readonly installers = new Map<string, ToolInstaller>()
  private readonly personas: PersonaSections
  private readonly sessionKeys = new Map<string, string>()
  /**
   * 会话 → 这一轮碰过的帧。轮结束要按会话收状态，而 single 落点下一轮可能处理好几帧
   * （不同群的事件落进同一个会话），所以收的是集合而不是单值。
   */
  private readonly sessionRefs = new Map<string, Set<string>>()

  private profileAt = 0
  private lastFetchAt: string | undefined
  private lastEvent: string | undefined
  private lastError: string | undefined
  private eventsProcessed = 0
  private readonly recent: { seq: number; summary: string }[] = []

  constructor(private readonly options: LoopOptions) {
    this.personas = new PersonaSections((message) => this.options.log.warn(message))
  }

  // ── 生命周期 ──

  /**
   * 启动：初始化 MCP、落点、工具清单与资料，成功后进入轮询。
   *
   * 启动失败必须重试。2026-12-14 的实例就是 DSH 比 aischat 先起，initialize 一次 fetch failed
   * 之后循环再没起来，两个栖木实例停摆一天。失败按退避重试直到成功或被 stop：首次间隔
   * startRetryInitialMs（1 秒），逐次翻倍，封顶 startRetryMaxMs（60 秒）。
   *
   * 返回 true 表示已进入轮询；false 表示等待重试时被 stop 取消，调用方不应再启动响铃、
   * 写入实例台账。
   */
  async start(): Promise<boolean> {
    this.running = true
    this.starting = true
    this.startError = undefined
    const initial = Math.max(1, this.options.startRetryInitialMs ?? START_RETRY_INITIAL_MS)
    const cap = Math.max(initial, this.options.startRetryMaxMs ?? START_RETRY_MAX_MS)
    let delay = initial
    while (this.running) {
      this.abort = new AbortController()
      try {
        await this.options.mcp.initialize()
        await this.options.landings.load()
        // initialize 期间被 stop 也要退出：否则会留下一个没人停止的循环
        if (!this.running) break
        const state = this.options.landings.agentState
        this.options.log.info(
          `栖木启动：landing=${state.landing} memory=${state.memory} cursor=${state.cursor} `
          + `ring=${this.options.ring?.status ?? 'off'}`,
        )
        if (state.endpointId !== undefined) {
          this.options.log.info(`外驻身份（来自上次）：endpoint_id=${state.endpointId} agent_id=${state.agentId}`)
        }
        await this.skipHistoryOnFirstRun()
        await this.refreshCatalog().catch((error: unknown) => {
          this.options.log.warn(`首次取工具清单失败（稍后重试）：${String(error)}`)
        })
        await this.refreshProfile().catch((error: unknown) => {
          // 取不到只影响面板上的名字：显示配置的键名，功能一点不受影响
          this.options.log.warn(`取 AI 资料失败（面板会显示配置的键名）：${String(error)}`)
        })
        if (!this.running) break
        this.registerTurnListener()
        this.loopPromise = this.loop()
        this.starting = false
        this.startError = undefined
        return true
      } catch (error) {
        this.startError = error instanceof Error ? error.message : String(error)
        if (!this.running) break
        this.options.log.error(
          `栖木启动失败（${formatRetryDelay(delay)}后重试）：${this.startError}`,
        )
        await this.waitForWake(delay)
        delay = Math.min(delay * 2, cap)
      }
    }
    this.starting = false
    return false
  }

  /** 暂停取数并等待当前事件投递完成；返回的 Promise 供切换事务在开始前等待。 */
  async pause(): Promise<void> {
    this.paused = true
    this.wake()
    if (this.busy) await this.currentDrain?.catch(() => undefined)
  }

  /** 恢复取数并立即唤醒一次；无论切换成功或失败，事务的 finally 都会调用。 */
  resume(): void {
    if (!this.paused) return
    this.paused = false
    this.wake()
  }

  get isPaused(): boolean {
    return this.paused
  }

  /** 已处理事件的最近几条摘要；进程重启后为空，交接说明改用状态中的 lastEvent。 */
  recentEvents(): readonly { seq: number; summary: string }[] {
    return [...this.recent]
  }

  /**
   * 从栖木运行态摘除旧会话：卸载其 Copree 工具并清除会话映射。
   * 旧会话及其历史保留；用户继续在旧会话聊天时不再携带栖木工具。
   */
  detachSession(sessionId: string): void {
    const installer = this.installers.get(sessionId)
    if (installer !== undefined) {
      installer.dispose()
      this.installers.delete(sessionId)
    }
    this.endRefs(sessionId)
    this.personas.forget(sessionId)
    this.sessionKeys.delete(sessionId)
    this.sessionRefs.delete(sessionId)
    this.options.deliverer.forget(sessionId)
    this.options.log.info(`旧会话 ${sessionId} 已从栖木落点摘除（历史与文件保留）`)
  }

  private recordRecent(event: CopreeEvent): void {
    const summary = summarizeEvent(event)
    this.recent.push({ seq: event.seq, summary })
    while (this.recent.length > RECENT_EVENTS_LIMIT) this.recent.shift()
  }

  async stop(): Promise<void> {
    this.running = false
    this.abort.abort()
    this.wake()
    this.options.ring?.stop()
    this.options.presence.stop()
    for (const installer of this.installers.values()) installer.dispose()
    this.installers.clear()
    this.personas.clear()
    this.options.deliverer.clear()
    await this.loopPromise?.catch(() => undefined)
    this.options.log.info(
      `栖木停止（已处理 ${this.eventsProcessed} 条事件，cursor=${this.options.landings.agentState.cursor}）`,
    )
  }

  /** 轮次结束把落点状态改回 idle：面板据此显示「在跑/空闲」。 */
  private registerTurnListener(): void {
    this.options.ctx.on('session/event', (session: { id?: string }, event: SessionEventLike) => {
      if (event.type !== 'turn/end') return
      const sessionId = session.id
      if (sessionId === undefined) return
      const key = this.sessionKeys.get(sessionId)
      if (key === undefined) return
      // 这一轮结束了：把这一轮碰过的帧一起收掉（single 落点下可能不止一帧）。
      // 放在落点状态之前——面板与群里的指示器是同一件事的两处展示，先让外面看见收工。
      this.endRefs(sessionId)
      const record = this.options.landings.get(key)
      if (record === undefined) return
      // 三类正常收尾（答完 / 触顶 / 被取消）都回到空闲；只有真正的失败才标错误。
      const kind = event.data?.reason?.kind
      const status = kind === 'completed' || kind === 'max-tokens' || kind === 'aborted' ? 'idle' : 'error'
      void this.options.landings.touch(key, record.lastSeq ?? 0, status).catch(() => undefined)
    })
  }

  /**
   * 首次启动跳过历史事件。
   *
   * 事件表是这只 AI 的历史账本：装栖木之前产生的事件属于上一轮外驻（或别的实现），
   * 重放它们只会让模型把旧消息再答一遍。首次启动（没有 AI 级状态）时把游标推到
   * 「现在」——从这一刻起的新事件才处理。
   *
   * 代价写在这里：首次启动前刚刚发生、还没被处理的事件也会被跳过。装之前先确认
   * 没有待处理事件，或者接受这一条。
   */
  private async skipHistoryOnFirstRun(): Promise<void> {
    if (!this.options.landings.isFirstRun) return
    const state = this.options.landings.agentState
    if (state.cursor > 0) return
    let cursor = 0
    let skipped = 0
    for (;;) {
      const batch = await this.options.mcp.fetchEvents(cursor, this.options.maxEventsPerFetch)
      if (batch.events.length === 0) break
      skipped += batch.events.length
      if (batch.nextCursor <= cursor) break
      cursor = batch.nextCursor
      if (batch.events.length < this.options.maxEventsPerFetch) break
    }
    if (cursor > 0) {
      await this.options.landings.saveAgent({ ...state, cursor })
      this.options.log.info(`首次启动：跳过 ${skipped} 条历史事件，游标从 ${cursor} 起`)
    } else {
      this.options.log.info('首次启动：事件表是空的，从 0 开始')
    }
  }

  // ── 取数与唤醒 ──

  /** 响铃帧只做三件事：记身份、记指针、触发一次取数；内容一律去 MCP 取。 */
  handleRing(frame: RingFrame): void {
    const state = this.options.landings.agentState
    const learned = state.endpointId !== frame.endpoint_id || state.agentId !== frame.agent_id
    if (learned) {
      const next: AgentState = {
        ...state,
        endpointId: frame.endpoint_id,
        agentId: frame.agent_id,
      }
      this.options.log.info(`响铃帧带出外驻身份：endpoint_id=${frame.endpoint_id} agent_id=${frame.agent_id}`)
      void this.options.landings.saveAgent(next).catch((error: unknown) => {
        this.options.log.warn(`保存外驻身份失败：${String(error)}`)
      })
    }
    this.options.log.info(`响铃：reason=${frame.reason} next_seq=${frame.next_seq}（只触发取数，不读内容）`)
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
    const configured = this.options.pollIntervalMs
    if (this.options.ring !== undefined && this.options.ring.status === 'open') {
      return Math.max(configured, RING_SAFE_POLL_MS)
    }
    return configured
  }

  private async loop(): Promise<void> {
    while (this.running) {
      if (this.paused) {
        await this.waitForWake(1_000)
        continue
      }
      const untilBackoff = Math.max(0, this.nextAllowedAt - Date.now())
      await this.waitForWake(Math.max(this.pollDelay(), untilBackoff))
      if (!this.running) return
      if (this.paused) continue
      if (Date.now() < this.nextAllowedAt) continue
      const drain = this.drain()
      this.currentDrain = drain
      try {
        await drain
      } finally {
        if (this.currentDrain === drain) this.currentDrain = undefined
      }
    }
  }

  /** 一次取数 + 逐条处理。同一时刻只有一个 drain（事件串行）。 */
  private async drain(): Promise<void> {
    if (this.busy || !this.running || this.paused) return
    this.busy = true
    try {
      await this.ensureCatalog()
      void this.ensureProfile()
      const cursor = this.options.landings.agentState.cursor
      const batch = await this.options.mcp.fetchEvents(cursor, this.options.maxEventsPerFetch)
      this.lastFetchAt = new Date().toISOString()
      // 取到批次就算恢复：lastError 的语义是「最近一次尝试的结果」，不是「历史上出过错」。
      // 必须放在空批次分支**之前**：恢复之后群里没新消息时，每轮都是空批次，
      // 走不到下面的 processEvent，不清的话「最近出错」会一直挂着（实测踩过）。
      this.lastError = undefined
      if (batch.events.length === 0) {
        if (batch.nextCursor > cursor) await this.advance(batch.nextCursor)
        return
      }
      this.options.log.info(`取到 ${batch.events.length} 条事件（after=${cursor}, next_cursor=${batch.nextCursor}）`)
      // 资料版本随批次返回。版本不同就说明平台上改过人设、名字或头像，先刷新再处理：
      // 前缀必须在本次事件之前换新，否则本轮仍读到旧人设。
      if (this.profileIsStale(batch.profileEtag)) {
        await this.refreshProfile().catch((error: unknown) => {
          this.options.log.warn(`资料版本过期，刷新失败，沿用本地旧版：${String(error)}`)
        })
      }
      for (const raw of batch.events) {
        // 暂停发生在批次中途：不推进批次游标，恢复后从已提交的事件之后重取剩余事件。
        if (!this.running || this.paused) return
        await this.processEvent(raw as CopreeEvent)
      }
      const latest = this.options.landings.agentState.cursor
      if (batch.nextCursor > latest) await this.advance(batch.nextCursor)
    } catch (error) {
      this.handleFetchError(error)
    } finally {
      this.busy = false
    }
  }

  private handleFetchError(error: unknown): void {
    this.lastError = error instanceof Error ? error.message : String(error)
    const cursor = this.options.landings.agentState.cursor
    if (error instanceof McpProtocolError) {
      // 请求形状不对：不原地重试、游标不动；人工修配置后自然恢复。
      this.nextAllowedAt = Date.now() + 60_000
      this.options.log.error(`协议错误（不重试、游标停在 ${cursor}）：${this.lastError}`)
      return
    }
    if (error instanceof McpHttpError) {
      this.nextAllowedAt = Date.now() + (error.status === 401 ? 60_000 : 5_000)
      this.options.log.error(`取事件失败（游标停在 ${cursor}）：${this.lastError}`)
      return
    }
    this.nextAllowedAt = Date.now() + 5_000
    this.options.log.error(`取事件失败（游标停在 ${cursor}）：${this.lastError}`)
  }

  // ── 单条事件 ──

  private async processEvent(event: CopreeEvent): Promise<void> {
    this.lastEvent = summarizeEvent(event)
    const frame = eventFrame(event)
    const key = this.options.landings.keyFor(frame?.ref)
    const frameType: FrameRecord['frameType'] = frame === undefined ? 'ai' : frame.type
    const attempts = this.options.maxRetries + 1
    let logged = false
    for (let attempt = 1; attempt <= attempts; attempt += 1) {
      if (!this.running) return
      try {
        const agent = await this.agentFor(key, frameType)
        this.lastError = undefined
        await this.syncTools(agent)
        // 人设由会话的系统提示承载；宿主没有 systemPrompt 注册面时才回退到事件正文。
        const persona = (this.options.landings.agentState.personaSystemPrompt ?? '').trim()
        const personaInSystem = this.personas.sync(agent.id, agent.ctx, persona)
        const attachmentStore = attachmentStoreOf(agent.ctx) ?? attachmentStoreOf(this.options.ctx)
        const prepared = await prepareEventAttachments(event, {
          caller: this.options.mcp,
          ...(attachmentStore === undefined ? {} : { store: attachmentStore }),
          log: (message) => this.options.log.warn(message),
        })
        const text = renderEventPrompt(event, {
          presetId: this.options.presetId,
          memory: this.options.memory,
          attachmentHints: prepared.hints,
          ...(persona !== '' && !personaInSystem ? { persona } : {}),
        })
        if (!logged) {
          this.options.log.info(
            `事件 ${summarizeEvent(event)} → 落点 ${key}：${text.split('\n')[0]}`,
          )
          logged = true
        }
        const message = buildCopreeEventMessage(event, text, {
          ...(this.options.landings.agentState.endpointId === undefined
            ? {} : { endpointId: this.options.landings.agentState.endpointId }),
          ...(this.options.landings.agentState.agentId === undefined
            ? {} : { agentId: this.options.landings.agentState.agentId }),
          presetId: this.options.presetId,
          ...(frame === undefined ? {} : { frameRef: frame.ref }),
          ...(prepared.images.length === 0 ? {} : { images: prepared.images }),
        })
        // 先报「在思考」，再投递：顺序反过来的话，模型特别快时会出现「先结束再开始」。
        if (frame !== undefined) this.beginRef(agent.id, frame.ref)
        this.options.deliverer.deliver(agent, message)
        await this.options.landings.touch(key, event.seq, 'running')
        this.eventsProcessed += 1
        await this.advance(event.seq)
        this.recordRecent(event)
        return
      } catch (error) {
        if (error instanceof SessionGone) {
          await this.options.landings.invalidate(key, error.message)
          this.personas.forget(error.sessionId)
          this.options.deliverer.forget(error.sessionId)
          continue
        }
        this.lastError = error instanceof Error ? error.message : String(error)
        this.options.log.warn(`事件 #${event.seq} 第 ${attempt}/${attempts} 次投递失败（落点 ${key}）：${this.lastError}`)
        if (attempt >= attempts) {
          await this.options.landings.markError(key, this.lastError).catch(() => undefined)
        }
      }
    }
    this.options.log.error(`事件 #${event.seq} 重试 ${this.options.maxRetries} 次仍失败，前进游标（不卡死）`)
    await this.advance(event.seq)
    this.recordRecent(event)
  }

  /** 取会话引用并保证工具面就绪。会话失效时重建落点。 */
  private async agentFor(key: string, frameType: FrameRecord['frameType']): Promise<AgentLike> {
    const record = await this.options.landings.ensure(key, frameType)
    this.sessionKeys.set(record.sessionId, key)
    return this.options.deliverer.resolve(record.sessionId)
  }

  /** 记下「这个会话正在处理这一帧」，并让平台开始显示思考中。 */
  private beginRef(sessionId: string, frameRef: string): void {
    const refs = this.sessionRefs.get(sessionId)
    if (refs === undefined) {
      this.sessionRefs.set(sessionId, new Set([frameRef]))
    } else {
      refs.add(frameRef)
    }
    this.options.presence.begin(frameRef)
  }

  /** 这一轮结束：按会话把碰过的帧一起收掉。 */
  private endRefs(sessionId: string): void {
    const refs = this.sessionRefs.get(sessionId)
    if (refs === undefined) return
    for (const ref of refs) this.options.presence.end(ref)
    this.sessionRefs.delete(sessionId)
  }

  private async advance(seq: number): Promise<void> {
    const state = this.options.landings.agentState
    if (seq <= state.cursor) return
    await this.options.landings.saveAgent({ ...state, cursor: seq })
  }

  // ── 工具面 ──

  /** 清单为空时先取一次；之后按 `toolRefreshMs` 定期刷新（平台准入会变）。 */
  private async ensureCatalog(): Promise<void> {
    if (this.catalog.length === 0) {
      await this.refreshCatalog()
      return
    }
    if (!this.catalogDirty && Date.now() - this.catalogAt > this.options.toolRefreshMs) {
      await this.refreshCatalog()
    }
  }

  private async refreshCatalog(): Promise<void> {
    const catalog = await this.options.mcp.listTools()
    const next = catalogSignature(catalog)
    const previous = catalogSignature(this.catalog)
    this.catalog = catalog
    this.catalogAt = Date.now()
    if (next !== previous) {
      this.catalogDirty = true
      this.options.log.info(`工具清单更新：${catalog.length} 项`)
    }
  }

  /** 资料过期才拉，且失败不影响主循环。 */
  private async ensureProfile(): Promise<void> {
    if (this.profileAt !== 0 && Date.now() - this.profileAt < PROFILE_REFRESH_MS) return
    await this.refreshProfile().catch((error: unknown) => {
      this.options.log.warn(`刷新 AI 资料失败：${String(error)}`)
    })
  }

  /**
   * 拉一次「我在跑谁」，写进 AI 级状态。
   *
   * 只覆盖展示字段：名字、头像、状态、所在群。外驻身份（endpoint/agent）在状态里
   * 还没有时才用资料补——响了半天的运行时可能已经知道得比它准。
   */
  /** 远端给出的资料版本与本地不一致 → 该重拉。远端没给版本时按「不知道」处理，不刷新。 */
  private profileIsStale(remoteEtag: string | undefined): boolean {
    if (remoteEtag === undefined || remoteEtag === '') return false
    return remoteEtag !== this.options.landings.agentState.profileEtag
  }

  /** 立即拉一次资料。调用点：面板换头像、资料版本过期、AI 改了自身资料。 */
  async refreshProfile(): Promise<void> {
    const profile = await this.options.profile.fetch()
    const state = this.options.landings.agentState
    const next: AgentState = {
      ...state,
      agentName: profile.identity.name,
      agentState: profile.identity.state,
      agentGroups: profile.groups,
      ...(profile.identity.user_id === undefined || profile.identity.user_id === null
        ? {} : { agentUserId: profile.identity.user_id }),
      ...(profile.avatar.url ? { agentAvatarUrl: profile.avatar.url } : {}),
      // etag 是「换头像」的唯一判据：既决定代理要不要重新取字节，也拼进前端 URL 做缓存失效
      ...(profile.avatar.url ? { avatarEtag: profile.avatar.etag } : {}),
      ...(state.endpointId === undefined ? { endpointId: profile.endpoint.id } : {}),
      ...(state.agentId === undefined ? { agentId: profile.identity.id } : {}),
      // 人设只在换版时替换：同一份人设每轮重写一次上下文，只会白占 token
      ...(profile.profile_etag === undefined ? {} : { profileEtag: profile.profile_etag }),
      ...(profile.persona === undefined || profile.persona.etag === state.personaEtag
        ? {}
        : {
            personaSystemPrompt: profile.persona.system_prompt,
            personaEtag: profile.persona.etag,
          }),
    }
    this.profileAt = Date.now()
    await this.options.landings.saveAgent(next)
  }

  /** 清单变化或会话新建时重装；签名一致就复用已有注册。 */
  private async syncTools(agent: AgentLike): Promise<void> {
    if (this.catalog.length === 0) return
    const signature = catalogSignature(this.catalog)
    const existing = this.installers.get(agent.id)
    if (existing !== undefined && existing.currentSignature === signature) return

    const options: InstallOptions = {
      sessionId: agent.id,
      endpointLabel: this.endpointLabel(),
      caller: this.options.mcp,
      memory: this.options.memory,
      log: (message) => this.options.log.info(message),
      ...(this.options.allowWakeFrame
        ? { wakeFrame: (args: unknown) => this.wakeFrame(args as WakeFrameArgs) }
        : {}),
      // 改了人设/名字/状态：立刻刷新，别让事件前缀停在旧版等人等到下次轮询
      onProfileMutated: (toolName: string) => {
        this.refreshProfile()
          .then(() => this.options.log.info(`${toolName} 改了资料，已刷新人设与展示字段`))
          .catch((error: unknown) => {
            this.options.log.warn(`${toolName} 之后刷新资料失败：${String(error)}`)
          })
      },
    }
    // 先释放旧注册，再装新的：否则同一会话里会出现两份同名工具。
    existing?.dispose()
    const installer = new ToolInstaller(options)
    const ctx = agent.ctx as { tools?: { register?: (definition: Record<string, unknown>) => () => void } } | undefined
    installer.install(ctx ?? {}, this.catalog)
    this.installers.set(agent.id, installer)
    this.catalogDirty = false
  }

  private endpointLabel(): string {
    const state = this.options.landings.agentState
    if (state.endpointId === undefined) return '（身份未知）'
    return `endpoint_id=${state.endpointId} agent_id=${state.agentId}`
  }

  // ── 跨帧唤醒（copree_wake_frame 的执行体） ──

  private async wakeFrame(args: WakeFrameArgs): Promise<string> {
    if (!isFrameRef(args.target)) {
      throw new Error(`target 不是帧标识：${args.target}（应为 group:<id> 或 dm:<session id>）`)
    }
    const key = this.options.landings.keyFor(args.target)
    if (key === AI_FRAME_KEY || key === SINGLE_FRAME_KEY) {
      throw new Error('当前落点模式不支持跨帧唤醒')
    }
    const type = args.target.startsWith('group:') ? 'group' : 'dm'
    const agent = await this.agentFor(key, type)
    await this.syncTools(agent)
    const persona = (this.options.landings.agentState.personaSystemPrompt ?? '').trim()
    const personaInSystem = this.personas.sync(agent.id, agent.ctx, persona)
    const text = [
      ...(persona !== '' && !personaInSystem ? [persona, ''] : []),
      `【跨帧唤醒 · 来自 ${this.endpointLabel()}】`,
      args.message,
      '',
      '这是同一只 AI 在另一个会话里发来的消息。按当前事件处理，需要行动就用 copree_ 工具。',
    ].join('\n')
    this.beginRef(agent.id, args.target)
    this.options.deliverer.deliver(agent, buildCopreeEventMessage(
      { seq: 0, kind: 'frame_wake', frame: { ref: args.target, type } },
      text,
      {
        ...(this.options.landings.agentState.endpointId === undefined
          ? {} : { endpointId: this.options.landings.agentState.endpointId }),
        ...(this.options.landings.agentState.agentId === undefined
          ? {} : { agentId: this.options.landings.agentState.agentId }),
        presetId: this.options.presetId,
        frameRef: args.target,
      },
    ))
    this.options.log.info(`跨帧唤醒：${args.target} 已投递`)
    return `已投递到 ${args.target}：目标会话在跑时消息排队，跑完接着处理。`
  }

  // ── 快照 ──

  snapshot(): Omit<PerchSnapshot, 'enabled' | 'baseUrl' | 'ring' | 'ringLastFrameAt' | 'ringLastError' | 'statePath' | 'presetId'> {
    const state = this.options.landings.agentState
    return {
      starting: this.starting,
      landing: state.landing,
      memory: state.memory,
      sessionId: this.options.landings.sessionId,
      cursor: state.cursor,
      ...(state.endpointId === undefined ? {} : { endpointId: state.endpointId }),
      ...(state.agentId === undefined ? {} : { agentId: state.agentId }),
      ...(state.agentName === undefined ? {} : { agentName: state.agentName }),
      ...(state.agentAvatarUrl === undefined ? {} : { agentAvatarUrl: state.agentAvatarUrl }),
      ...(state.avatarEtag === undefined ? {} : { agentAvatarVersion: state.avatarEtag }),
      ...(state.agentState === undefined ? {} : { agentState: state.agentState }),
      ...(state.agentUserId === undefined ? {} : { agentUserId: state.agentUserId }),
      ...(state.agentGroups === undefined ? {} : { agentGroups: state.agentGroups }),
      ...(state.workspace === undefined ? {} : { workspacePath: state.workspace.path }),
      ...(this.lastFetchAt === undefined ? {} : { lastFetchAt: this.lastFetchAt }),
      ...(this.lastEvent === undefined ? {} : { lastEvent: this.lastEvent }),
      ...(this.lastError === undefined ? {} : { lastError: this.lastError }),
      eventsProcessed: this.eventsProcessed,
      toolCount: [...this.installers.values()].reduce((sum, installer) => sum + installer.size, 0),
      frames: this.options.landings.snapshot(),
      ...(this.startError === undefined ? {} : { startError: this.startError }),
    }
  }
}

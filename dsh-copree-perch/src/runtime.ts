// SPDX-License-Identifier: MIT
/**
 * 单只 AI 的栖木运行时：事件循环、响铃、落点、状态回传与自己的四个 HTTP 端点。
 *
 * 由管理器按实例配置创建与停止；不再依赖 Cordis 为每只 AI 建一个条目。
 * 浏览器只经同源端点取状态与改落点，令牌留在宿主进程内。
 */
import os from 'node:os'
import type { ServerResponse } from 'node:http'
import type { Config } from './config.ts'
import { resolveConfig } from './paths.ts'
import { StateStore } from './core/store.ts'
import { Landings } from './core/landing.ts'
import { Deliverer } from './core/delivery.ts'
import { EventLoop } from './core/loop.ts'
import { Presence } from './core/presence.ts'
import { ProfileClient } from './platform/profile.ts'
import { McpClient } from './platform/mcp.ts'
import { RingClient } from './platform/ring.ts'
import { renderPanelHtml, statusPayload } from './panel.ts'
import { parseLandingPatch } from './panel-config.ts'
import { recordInstance, removeInstanceRecord } from './instances.ts'
import type { InstanceRecord } from './instances.ts'
import { readJsonBody, writeJson } from './http.ts'
import { AvatarProxy } from './avatar.ts'
import { SessionSwitchError, resolveExistingSessionWorkspace, runSessionSwitch } from './core/switch.ts'
import type { SessionServicesLike, SessionSwitchDeps, SwitchWorkspaceLike } from './core/switch.ts'
import type { PerchSnapshot } from './types.ts'

export const PLUGIN_NAME = 'dsh-copree-perch'

export interface LoggerLike {
  info: (message: string) => void
  warn: (message: string) => void
  error: (message: string) => void
}

export interface HostContextLike {
  logger: {
    (name: string): LoggerLike
    exporter: (options: {
      levels: { default: number }
      export: (message: { name: string; args: unknown[] }) => void
    }) => () => void
  }
  effect: (fn: () => (() => void) | undefined, label?: string) => () => void
  on: (name: string, listener: (...args: never[]) => void) => () => void
  agents: { get: (sessionId: string) => unknown }
  sessionController: {
    create: (request: { cwd?: string; agentPreset?: string }) => Promise<{ sessionId: string; agentPreset?: string }>
    rename?: (request: { sessionId: string; title: string }) => Promise<unknown>
    resolveAgent: (sessionId: string) => Promise<unknown>
    list?: (query: Record<string, unknown>) => Promise<{ items: unknown[] }>
    selectModel?: (request: {
      sessionId: string
      provider: string
      model: string
      reasoningEffort?: string
    }) => Promise<unknown>
  }
  /** 可选服务通过 ctx.get 读取；旧宿主没有这些服务时切换会话会被拒绝。 */
  get?: (name: string) => unknown
  webServer: {
    register: (options: {
      kind: 'exact'
      path: string
      handler: (req: unknown, res: ServerResponse) => void
    }) => () => void
  }
  workspaceRegistry: {
    create: (path: string, title?: string) => Promise<unknown>
    resolveByPath?: (path: string) => Promise<unknown>
  }
}

export interface RuntimeMeta {
  agentId?: number
  endpointId?: number
  agentName?: string
}

/** 管理器交给运行时的回写能力。 */
export interface RuntimeHooks {
  /** 把落点写回管理器配置（instances.json）；失败时由调用方决定回滚或记日志。 */
  persistConfig?: (change: {
    landing: 'per-frame' | 'single'
    sessionId: string
  }) => Promise<void>
}

const MAX_EVENTS_PER_FETCH = 50
const MAX_RETRIES = 2

/** 头像一律换成同源代理路径：`/<key>/avatar?file=…`。 */
function withProxyAvatar(snapshot: PerchSnapshot, key: string): PerchSnapshot {
  const url = snapshot.agentAvatarUrl
  const marker = '/download-avatar/'
  const at = url === undefined ? -1 : url.indexOf(marker)
  if (url === undefined || at < 0) return { ...snapshot, baseUrl: '' }
  const filename = url.slice(at + marker.length)
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(filename)) return { ...snapshot, baseUrl: '' }
  const version = snapshot.agentAvatarVersion ?? ''
  const query = `file=${encodeURIComponent(filename)}${version === '' ? '' : '&v=' + encodeURIComponent(version)}`
  return {
    ...snapshot,
    baseUrl: '',
    agentAvatarUrl: `/${key}/avatar?${query}`,
  }
}

function emptySnapshot(config: ReturnType<typeof resolveConfig>, statePath: string): PerchSnapshot {
  return {
    enabled: config.token.length > 0,
    starting: config.token.length > 0,
    baseUrl: '',
    landing: config.landing,
    memory: config.memory,
    sessionId: config.sessionId,
    cursor: 0,
    presetId: config.presetId,
    ring: config.ringEnabled ? 'off' : 'disabled',
    eventsProcessed: 0,
    toolCount: 0,
    frames: [],
    statePath,
  }
}

export class PerchRuntime {
  readonly key: string
  readonly resolved: ReturnType<typeof resolveConfig>
  private readonly ctx: HostContextLike
  private readonly log: LoggerLike
  private readonly meta: RuntimeMeta
  private readonly hooks: RuntimeHooks
  private configTail: Promise<void> = Promise.resolve()
  private readonly store: StateStore
  private readonly avatar: AvatarProxy
  private readonly disposers: (() => void)[] = []
  private loop: EventLoop | undefined
  private ring: RingClient | undefined
  private landings: Landings | undefined
  private started = false
  private disposed = false

  constructor(
    ctx: HostContextLike,
    config: Config,
    log: LoggerLike,
    meta: RuntimeMeta = {},
    hooks: RuntimeHooks = {},
  ) {
    this.ctx = ctx
    this.log = log
    this.meta = meta
    this.hooks = hooks
    this.key = config.pluginKey
    this.resolved = resolveConfig(config, os.homedir())
    this.store = new StateStore(this.resolved.dataDir)
    this.avatar = new AvatarProxy({
      baseUrl: this.resolved.baseUrl,
      token: this.resolved.token,
      dataDir: this.resolved.dataDir,
      log: this.log,
    })
  }

  /** 启动：先登记台账，再建循环；首次启动的「跳过历史事件」不阻塞端点响应。 */
  async start(): Promise<void> {
    if (this.started || this.disposed) return
    this.started = true
    this.registerRoutes()
    await recordInstance(this.record())
    if (this.resolved.token.length === 0) {
      this.log.warn('未配置外驻令牌（token），插件不启动：事件循环与响铃均不启动。')
      return
    }
    const mcp = new McpClient({
      baseUrl: this.resolved.baseUrl,
      token: this.resolved.token,
      log: (message) => this.log.info(message),
    })
    const deliverer = new Deliverer({
      agents: this.ctx.agents as never,
      sessionController: this.ctx.sessionController as never,
    }, (message) => this.log.info(message))
    const profile = new ProfileClient({ baseUrl: this.resolved.baseUrl, token: this.resolved.token })
    const presence = new Presence({
      baseUrl: this.resolved.baseUrl,
      token: this.resolved.token,
      log: { warn: (message) => this.log.warn(message) },
    })
    const landings = new Landings({
      registry: this.ctx.workspaceRegistry as never,
      sessions: this.ctx.sessionController as never,
      store: this.store,
      mode: this.resolved.landing,
      memory: this.resolved.memory,
      presetId: this.resolved.presetId,
      ...(this.meta.agentId === undefined ? {} : { agentId: this.meta.agentId }),
      ...(this.meta.agentName === undefined ? {} : { agentName: this.meta.agentName }),
      sessionId: this.resolved.sessionId,
      workspaceMode: this.resolved.workspaceMode,
      workspaceRoot: this.resolved.workspaceRoot,
      defaultCwd: this.resolved.defaultCwd,
      workspaceTitle: this.resolved.workspaceTitle,
      log: (message) => this.log.info(message),
      ...(this.hooks.persistConfig === undefined ? {} : { persistConfig: this.hooks.persistConfig }),
      // 单会话工作区对齐：按会话列表里的 cwd 解析工作区，不激活会话、不加载事件日志。
      resolveWorkspace: async (sessionId: string) => {
        const current = this.landings
        if (current === undefined) throw new Error('事件循环尚未就绪')
        return await resolveExistingSessionWorkspace(this.switchDeps(current), sessionId)
      },
    })
    this.landings = landings
    this.ring = this.resolved.ringEnabled
      ? new RingClient({
          baseUrl: this.resolved.baseUrl,
          token: this.resolved.token,
          log: (message) => this.log.info(message),
          onRing: (frame) => this.loop?.handleRing(frame),
        })
      : undefined
    this.loop = new EventLoop({
      ctx: this.ctx as never,
      mcp,
      profile,
      ring: this.ring,
      store: this.store,
      landings,
      deliverer,
      presence,
      log: this.log,
      presetId: this.resolved.presetId,
      memory: this.resolved.memory,
      pollIntervalMs: this.resolved.pollIntervalMs,
      toolRefreshMs: this.resolved.toolRefreshMs,
      maxEventsPerFetch: MAX_EVENTS_PER_FETCH,
      maxRetries: MAX_RETRIES,
      allowWakeFrame: this.resolved.landing === 'per-frame',
    })
    this.log.info(
      `栖木实例加载：key=${this.key} dataDir=${this.resolved.dataDir} workspaceRoot=${this.resolved.workspaceRoot} `
      + `landing=${this.resolved.landing} workspace=${this.resolved.workspaceMode} memory=${this.resolved.memory}`,
    )
    void this.loop.start()
      .then((started) => {
        if (!started || this.disposed) return
        this.ring?.start()
        return recordInstance(this.record())
      })
      .catch((error: unknown) => {
        this.log.error(`栖木启动异常：${error instanceof Error ? error.stack ?? error.message : String(error)}`)
      })
  }

  /** 停止：先摘端点，再停循环，最后移除台账；数据目录保留，重新接入可复用历史。 */
  async stop(): Promise<void> {
    this.disposed = true
    for (const dispose of this.disposers.splice(0)) {
      try { dispose() } catch { /* 路由已释放时忽略 */ }
    }
    const current = this.loop
    this.loop = undefined
    this.ring = undefined
    this.landings = undefined
    try { await current?.stop() } catch (error) {
      this.log.warn(`停止实例失败：${error instanceof Error ? error.message : String(error)}`)
    }
    await removeInstanceRecord(this.key)
  }

  record(): InstanceRecord {
    const state = this.landings?.agentState
    const agentId = state?.agentId ?? this.meta.agentId
    const endpointId = state?.endpointId ?? this.meta.endpointId
    const agentName = state?.agentName ?? this.meta.agentName
    return {
      key: this.key,
      dataDir: this.resolved.dataDir,
      statusPath: `/${this.key}/status`,
      configPath: `/${this.key}/config`,
      landing: state?.landing ?? this.resolved.landing,
      memory: state?.memory ?? this.resolved.memory,
      sessionId: this.landings?.sessionId ?? this.resolved.sessionId,
      ...(agentId === undefined ? {} : { agentId }),
      ...(endpointId === undefined ? {} : { endpointId }),
      ...(agentName === undefined || agentName === '' ? {} : { agentName }),
      updatedAt: new Date().toISOString(),
    }
  }

  snapshot(): PerchSnapshot {
    const fallback = emptySnapshot(this.resolved, this.store.agentPath)
    if (this.loop === undefined) return withProxyAvatar(fallback, this.key)
    return withProxyAvatar({
      enabled: this.resolved.token.length > 0,
      baseUrl: '',
      presetId: this.resolved.presetId,
      ring: this.ring?.status ?? (this.resolved.ringEnabled ? 'off' : 'disabled'),
      ...(this.ring?.lastFrameAtIso === undefined ? {} : { ringLastFrameAt: this.ring.lastFrameAtIso }),
      ...(this.ring?.lastErrorText === undefined ? {} : { ringLastError: this.ring.lastErrorText }),
      statePath: this.store.agentPath,
      ...this.loop.snapshot(),
    }, this.key)
  }

  statusPayload(warnings: readonly string[] = []): ReturnType<typeof statusPayload> {
    return statusPayload(PLUGIN_NAME, this.snapshot(), {
      tokenConfigured: this.resolved.token.length > 0,
      presetId: this.resolved.presetId,
    }, warnings)
  }

  private registerRoutes(): void {
    const register = (path: string, handler: (req: unknown, res: ServerResponse) => void, label: string): void => {
      this.disposers.push(this.ctx.webServer.register({ kind: 'exact', path, handler }))
      this.log.info(`${label}：${path}`)
    }
    register(`/${this.key}/status`, (_req, res) => {
      writeJson(res, 200, this.statusPayload())
    }, '状态端点')
    register(`/${this.key}/panel`, (_req, res) => {
      res.writeHead(200, {
        'Content-Type': 'text/html; charset=utf-8',
        'Cache-Control': 'no-store',
      })
      res.end(renderPanelHtml(this.snapshot()))
    }, '面板')
    register(`/${this.key}/config`, (req, res) => { void this.handleConfig(req, res) }, '落点写入')
    register(`/${this.key}/avatar`, (req, res) => {
      if (this.loop === undefined) {
        writeJson(res, 503, { ok: false, reason: '事件循环尚未启动' })
        return
      }
      void this.avatar.handle(req, res, async () => { await this.loop?.refreshProfile() })
    }, '头像代理')
  }

  /** 写接口串行执行：同一实例上的两次保存与切换不会交错修改落点与会话设置。 */
  private handleConfig(req: unknown, res: ServerResponse): Promise<void> {
    const run = this.configTail.then(
      () => this.applyConfig(req, res),
      () => this.applyConfig(req, res),
    )
    this.configTail = run.then(() => undefined, () => undefined)
    return run.catch((error: unknown) => {
      if (!res.headersSent) {
        writeJson(res, 500, { ok: false, reason: error instanceof Error ? error.message : String(error) })
      }
    })
  }

  private async applyConfig(req: unknown, res: ServerResponse): Promise<void> {
    if (this.disposed) {
      writeJson(res, 503, { ok: false, reason: '实例已停止' })
      return
    }
    let body: unknown
    try {
      body = await readJsonBody(req)
    } catch {
      writeJson(res, 400, { ok: false, reason: '请求体不是合法 JSON' })
      return
    }
    const parsed = parseLandingPatch(body)
    if (!parsed.ok) {
      writeJson(res, 400, { ok: false, reason: parsed.reason })
      return
    }
    const landings = this.landings
    if (landings === undefined) {
      writeJson(res, 503, { ok: false, reason: '事件循环尚未启动' })
      return
    }
    const patch = parsed.patch
    const currentMode = landings.agentState.landing
    const currentSession = landings.sessionId.trim()
    /**
     * 单会话落点已经在用一条会话，且请求指向另一条（含空串 = 新建）时走切换事务：
     * 暂停取数、继承或校验模式/权限/模型、写交接摘要，再提交落点。首次绑定某条
     * 单会话（当前没有会话）或切换落点模式时只更新落点，下一条事件按落点建会话。
     */
    const switchSession = currentMode === 'single'
      && currentSession !== ''
      && patch.mode === 'single'
      && patch.sessionId.trim() !== currentSession
    let warnings: string[] = []
    try {
      if (switchSession) {
        const outcome = await runSessionSwitch(this.switchDeps(landings), patch.sessionId)
        warnings = outcome.warnings
      } else {
        // 接入已有会话（单会话首次绑定）时解析并校验它的工作区，把工作区固化到状态；
        // 之后在这个工作区里新建会话。无法确认工作区时拒绝接入，落点保持原值。
        let workspace: SwitchWorkspaceLike | undefined
        if (patch.mode === 'single' && patch.sessionId.trim() !== '') {
          workspace = await resolveExistingSessionWorkspace(
            this.switchDeps(landings),
            patch.sessionId.trim(),
          )
        }
        await landings.reconfigure({ mode: patch.mode, sessionId: patch.sessionId }, workspace)
      }
    } catch (error) {
      if (error instanceof SessionSwitchError) {
        this.log.warn(`切换会话失败：${error.message}`)
        writeJson(res, error.status, {
          ok: false,
          reason: error.message,
          ...(error.createdSessionId === undefined ? {} : { createdSessionId: error.createdSessionId }),
        })
        return
      }
      this.log.warn(`落点写入失败：${error instanceof Error ? error.message : String(error)}`)
      writeJson(res, 500, { ok: false, reason: error instanceof Error ? error.message : String(error) })
      return
    }
    this.resolved.landing = landings.agentState.landing
    this.resolved.sessionId = landings.sessionId
    this.log.info(
      '落点切换：landing=' + landings.agentState.landing
      + (landings.sessionId === '' ? '' : ' sessionId=' + landings.sessionId)
      + (switchSession ? '（会话切换事务）' : ''),
    )
    try { await recordInstance(this.record()) } catch { /* 台账失败不影响落点生效 */ }
    writeJson(res, 200, this.statusPayload(warnings))
  }

  /** 装配切换事务需要的宿主服务；缺失权限预设或模型接口时由事务明确拒绝。 */
  private switchDeps(landings: Landings): SessionSwitchDeps {
    const loop = this.loop
    if (loop === undefined) throw new SessionSwitchError(503, '事件循环尚未启动')
    const getService = (name: string): unknown => {
      const ctx = this.ctx as unknown as { get?: (name: string) => unknown } & Record<string, unknown>
      try {
        if (typeof ctx.get === 'function') {
          const value = ctx.get(name)
          if (value !== undefined) return value
        }
      } catch { /* 服务未注册：继续按可选服务处理 */ }
      return ctx[name]
    }
    const permissionPresets = getService('permissionPresets') as SessionServicesLike['permissionPresets']
    const agentPresets = getService('agentPresets') as SessionServicesLike['agentPresets']
    const controller = this.ctx.sessionController
    const selectModel = controller.selectModel
    return {
      landings,
      loop: {
        pause: async () => {
          await loop.pause()
          if (this.disposed) throw new SessionSwitchError(503, '实例已停止')
        },
        resume: () => loop.resume(),
        recentEvents: () => loop.recentEvents(),
        detachSession: (sessionId) => { loop.detachSession(sessionId) },
      },
      workspaces: {
        resolveByPath: async (path: string): Promise<SwitchWorkspaceLike | undefined> => {
          const registry = this.ctx.workspaceRegistry
          if (typeof registry.resolveByPath !== 'function') {
            throw new SessionSwitchError(500, '宿主未提供按路径查询工作区的接口，无法确认新会话属于同一工作区')
          }
          return await registry.resolveByPath(path) as SwitchWorkspaceLike | undefined
        },
      },
      services: {
        resolveAgent: (sessionId) => controller.resolveAgent(sessionId),
        ...(typeof selectModel === 'function'
          ? { selectModel: (request) => selectModel.call(controller, request) }
          : {}),
        ...(typeof controller.list === 'function'
          ? {
              listSessions: async () => {
                const result = await controller.list!({})
                return result.items
                  .map((item) => {
                    const record = item as { sessionId?: unknown; cwd?: unknown }
                    return {
                      sessionId: typeof record.sessionId === 'string' ? record.sessionId : '',
                      ...(typeof record.cwd === 'string' ? { cwd: record.cwd } : {}),
                    }
                  })
                  .filter((item) => item.sessionId !== '')
              },
            }
          : {}),
        ...(permissionPresets === undefined ? {} : { permissionPresets }),
        ...(agentPresets === undefined ? {} : { agentPresets }),
      },
      log: (message) => this.log.info(message),
      state: {
        get cursor() { return landings.agentState.cursor },
        get agentId() { return landings.agentState.agentId },
        get endpointId() { return landings.agentState.endpointId },
        get agentName() { return landings.agentState.agentName },
      },
    }
  }
}

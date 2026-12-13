// SPDX-License-Identifier: MIT
/**
 * 落点：帧 → 会话。一只 AI 一个工作区，工作区里按落点模式建会话。
 *
 * 两档落点（设计文档 §3.1）：
 *   - `per-frame`：一个帧一个会话，另有一个 AI 级会话承接闹钟/触发器等无帧事件；
 *   - `single`：所有事件进同一个会话。
 *
 * 这一层只管「键 → 会话」的持久映射与创建，不投递、不取数——投递在 delivery.ts，
 * 编排在 loop.ts。会话失效（宿主侧被删）由调用方 invalidate 后重建。
 */
import { mkdir } from 'node:fs/promises'
import { join } from 'node:path'
import type {
  AgentState, FrameRecord, FrameSnapshot, FrameState, LandingMode,
} from '../types.ts'
import { AI_FRAME_KEY, SINGLE_FRAME_KEY } from '../types.ts'
import type { StateStore } from './store.ts'

interface WorkspaceHandle {
  id: string
  path: string
  title: string
  attachSession(sessionId: string): Promise<void>
}

interface CreatedSession {
  sessionId: string
  agentPreset?: string
}

interface WorkspaceRegistryLike {
  create(path: string, title?: string): Promise<WorkspaceHandle>
  /** 按目录找已注册的工作区（`default` 模式用它复用，不新增分组）。 */
  resolveByPath?: (path: string) => Promise<WorkspaceHandle | undefined>
}

interface SessionControllerLike {
  create(request: { cwd?: string; agentPreset?: string }): Promise<CreatedSession>
}

export interface LandingOptions {
  registry: WorkspaceRegistryLike
  sessions: SessionControllerLike
  store: StateStore
  mode: LandingMode
  memory: 'platform' | 'local'
  presetId: string
  /** `single` 落点直接使用的已有会话 id（空 = 新建会话）。 */
  sessionId: string
  /** `dedicated`：AI 专用工作区；`default`：复用 `defaultCwd` 所在的工作区。 */
  workspaceMode: 'dedicated' | 'default'
  workspaceRoot: string
  defaultCwd: string
  workspaceTitle: string
  log: (message: string) => void
}

/** 落点表：AI 级状态里的工作区 + 帧级状态里的会话。 */
export class Landings {
  private state!: AgentState
  private frames!: FrameState
  private workspace: WorkspaceHandle | undefined
  private firstRun = false

  constructor(private readonly options: LandingOptions) {}

  get agentState(): AgentState {
    return this.state
  }

  /** 这只 AI 的第一次启动：没有 AI 级状态。 */
  get isFirstRun(): boolean {
    return this.firstRun
  }

  /**
   * 换落点：改「之后怎么分帧」，不动已有帧的会话映射（`single` 指定会话时，
   * 下一次 ensure 会直接用新会话覆盖那一条记录）。
   *
   * 落点是本进程的运行时状态，改完立即生效——不需要重启，也不需要动
   * cordis.patch.yml（那份清单只决定装哪几只 AI）。
   */
  async reconfigure(change: { mode?: LandingMode; sessionId?: string }): Promise<void> {
    if (change.mode !== undefined) this.options.mode = change.mode
    if (change.sessionId !== undefined) this.options.sessionId = change.sessionId
    // sessionId 落盘：落点是运行时状态，但「接的是哪条会话」必须在重启后还能读回来，
    // 否则面板保存完、重开又显示成新建，用户会以为没存上。
    this.state = {
      ...this.state,
      landing: this.options.mode,
      sessionId: this.options.sessionId,
    }
    await this.options.store.saveAgent(this.state)
  }

  async load(): Promise<void> {
    this.firstRun = !(await this.options.store.agentExists())
    this.state = await this.options.store.loadAgent(
      this.options.mode, this.options.memory, this.options.log,
    )
    this.frames = await this.options.store.loadFrames(this.options.log)
    // 状态里的会话优先于配置：配置只是启动默认值，面板改过的以状态为准。
    if (this.state.sessionId !== undefined) this.options.sessionId = this.state.sessionId
  }

  /** 当前生效的单会话落点会话（空 = 新建）；面板与台账都读它。 */
  get sessionId(): string {
    return this.options.sessionId
  }

  /** 事件归属的落点键。`single` 模式一律收敛到一个键。 */
  keyFor(frameRef: string | undefined): string {
    if (this.options.mode === 'single') return SINGLE_FRAME_KEY
    return frameRef ?? AI_FRAME_KEY
  }

  /** 取或建会话。已存在的记录直接返回，不碰宿主。 */
  async ensure(key: string, frameType: FrameRecord['frameType']): Promise<FrameRecord> {
    const existing = this.frames.frames[key]
    if (existing !== undefined) return existing

    // single + 指定了已有会话：直接用，不建会话、不碰工作区。
    // 这是「把这只 AI 接到某条已有对话上」的那条路。
    if (this.options.mode === 'single' && this.options.sessionId.trim() !== '') {
      const now = new Date().toISOString()
      const record: FrameRecord = {
        sessionId: this.options.sessionId.trim(),
        frameType: 'ai',
        status: 'idle',
        createdAt: now,
        updatedAt: now,
      }
      this.frames.frames[key] = record
      await this.options.store.saveFrames(this.frames)
      this.options.log(`single 落点使用已有会话 ${record.sessionId}`)
      return record
    }

    const workspace = await this.ensureWorkspace()
    // 留空 = 不指定：DSH 会 resolve 到用户自己的默认模式（composeAgent(undefined)）。
    // 传空字符串不是"没有模式"，而是一个合法的空名——所以这里必须是"不传这个键"。
    const presetId = this.options.presetId.trim()
    const created = await this.options.sessions.create({
      cwd: workspace.path,
      ...(presetId === '' ? {} : { agentPreset: presetId }),
    })
    try {
      await workspace.attachSession(created.sessionId)
    } catch (error) {
      // 挂不进工作区只是侧边栏看不到，会话本身可用：记一笔，不阻断投递。
      this.options.log(`会话 ${created.sessionId} 未能挂进工作区：${String(error)}`)
    }
    const now = new Date().toISOString()
    const record: FrameRecord = {
      sessionId: created.sessionId,
      frameType,
      status: 'idle',
      createdAt: now,
      updatedAt: now,
    }
    this.frames.frames[key] = record
    await this.options.store.saveFrames(this.frames)
    this.options.log(
      `新建会话 ${created.sessionId}（落点 ${key}，`
      + `preset=${created.agentPreset ?? (this.options.presetId.trim() || '默认模式')}）`,
    )
    return record
  }

  /** 会话失效：删记录，等下一次 ensure 重建。 */
  async invalidate(key: string, reason: string): Promise<void> {
    const record = this.frames.frames[key]
    if (record === undefined) return
    delete this.frames.frames[key]
    await this.options.store.saveFrames(this.frames)
    this.options.log(`落点 ${key} 的会话 ${record.sessionId} 已失效（${reason}），将重建`)
  }

  /** 记一条已投递的事件（诊断用，不参与路由）。 */
  async touch(key: string, seq: number, status: FrameRecord['status']): Promise<void> {
    const record = this.frames.frames[key]
    if (record === undefined) return
    record.lastSeq = seq
    record.status = status
    record.updatedAt = new Date().toISOString()
    delete record.error
    await this.options.store.saveFrames(this.frames)
  }

  /** 记一次失败，不改变落点映射。 */
  async markError(key: string, message: string): Promise<void> {
    const record = this.frames.frames[key]
    if (record === undefined) return
    record.status = 'error'
    record.error = message.slice(0, 500)
    record.updatedAt = new Date().toISOString()
    await this.options.store.saveFrames(this.frames)
  }

  get(key: string): FrameRecord | undefined {
    return this.frames.frames[key]
  }

  snapshot(): FrameSnapshot[] {
    return Object.entries(this.frames.frames)
      .map(([ref, record]) => ({
        ref,
        frameType: record.frameType,
        sessionId: record.sessionId,
        status: record.status,
        ...(record.lastSeq === undefined ? {} : { lastSeq: record.lastSeq }),
        ...(record.error === undefined ? {} : { error: record.error }),
        updatedAt: record.updatedAt,
      }))
      .sort((a, b) => a.ref.localeCompare(b.ref))
  }

  /** 工作区：首次用到时创建并持久化。 */
  private async ensureWorkspace(): Promise<WorkspaceHandle> {
    if (this.workspace !== undefined) return this.workspace

    // default 模式：不新增分组。同一个目录只对应一个工作区，已有就复用，
    // 没有就按这个目录建——但仍然不是「这只 AI 的专用工作区」。
    if (this.options.workspaceMode === 'default') {
      const cwd = this.options.defaultCwd
      const resolve = this.options.registry.resolveByPath
      const existing = resolve === undefined ? undefined : await resolve(cwd).catch(() => undefined)
      if (existing !== undefined) {
        this.workspace = existing
        this.options.log(`复用已有工作区：${existing.title}（${existing.path}）`)
        return existing
      }
      await mkdir(cwd, { recursive: true }).catch(() => undefined)
      const created = await this.options.registry.create(
        cwd, this.options.workspaceTitle.trim() || undefined,
      )
      this.workspace = created
      this.options.log(`按目录建立工作区：${created.title}（${created.path}）`)
      return created
    }

    if (this.state.workspace !== undefined) {
      // 已有记录：目录可能被用户搬走，重建目录再交给宿主校验。
      await mkdir(this.state.workspace.path, { recursive: true }).catch(() => undefined)
      this.workspace = await this.options.registry.create(
        this.state.workspace.path, this.options.workspaceTitle,
      )
      return this.workspace
    }

    const dir = join(this.options.workspaceRoot, this.workspaceDirName())
    await mkdir(dir, { recursive: true })
    const workspace = await this.options.registry.create(dir, this.options.workspaceTitle)
    this.workspace = workspace
    this.state.workspace = { id: workspace.id, path: workspace.path }
    await this.options.store.saveAgent(this.state)
    this.options.log(`工作区就绪：${workspace.title}（${workspace.path}）`)
    return workspace
  }

  private workspaceDirName(): string {
    const label = this.options.workspaceTitle.trim()
    if (label.length > 0) return safeSegment(label)
    const agentId = this.state.agentId
    return agentId === undefined ? 'copree-ai' : `copree-ai-${agentId}`
  }

  /** 身份变化后刷新 AI 级状态（游标/身份由 loop 维护，这里只落盘）。 */
  async saveAgent(state: AgentState): Promise<void> {
    this.state = state
    await this.options.store.saveAgent(state)
  }
}

/** 目录名安全化：只留可读字符，其余折叠成连字符。 */
export function safeSegment(label: string): string {
  const cleaned = label
    .replace(/[\\/:*?"<>|\u0000-\u001f]/g, '-')
    .replace(/\s+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '')
  return cleaned.length === 0 ? 'copree-ai' : cleaned.slice(0, 60)
}

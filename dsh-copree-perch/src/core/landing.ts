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
  /**
   * 把落点写回管理器配置。状态文件供运行时读取，管理器配置供下次启动与面板展示；
   * 落点改动后需同时更新两份存储，否则重启后回到旧值。
   */
  persistConfig?: (change: { landing: LandingMode; sessionId: string }) => Promise<void>
  /**
   * 按会话 id 解析其所属工作区（只读会话列表与工作区注册表，不激活会话）。
   * 单会话落点接入已有会话或启动对齐时用它固化工作区；返回的工作区必须包含该会话。
   */
  resolveWorkspace?: (sessionId: string) => Promise<WorkspaceHandle>
}

/** 一次落点写盘前的完整内存快照，用于失败回滚。 */
interface SingleBinding {
  mode: LandingMode
  sessionId: string
  state: AgentState
  frames: FrameState
  workspace: WorkspaceHandle | undefined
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
   * 换落点：更新落点模式与单会话目标，并同步写回状态文件与管理器配置。
   * `single` 切换会话（包括清空为新会话）时删除 `*` 帧映射，下一次 ensure 按新设置
   * 重建映射；落点与记忆模式立即生效，无需重启，不修改 cordis.patch.yml。
   * 写盘失败时恢复内存、帧表、状态文件与管理器配置的旧值后抛错。
   */
  async reconfigure(
    change: { mode?: LandingMode; sessionId?: string },
    workspace?: WorkspaceHandle,
  ): Promise<void> {
    const previous = this.captureBinding()
    const mode = change.mode ?? this.options.mode
    const sessionId = change.sessionId ?? this.options.sessionId
    /**
     * 单会话落点更换会话（包括换成空串表示新建）时，旧的 `*` 帧映射必须一并清除。
     * ensure 先返回已有的帧记录；只修改 options.sessionId 而不清映射时，下一条事件仍会
     * 投递到旧会话。清空映射后，下一条事件按新设置重建映射。
     */
    const clearSingleFrame = mode === 'single'
      && this.frames.frames[SINGLE_FRAME_KEY] !== undefined
      && (sessionId !== this.options.sessionId || sessionId === '')
    try {
      this.options.mode = mode
      this.options.sessionId = sessionId
      this.state = {
        ...this.state,
        landing: mode,
        sessionId,
        ...(workspace === undefined ? {} : { workspace: { id: workspace.id, path: workspace.path } }),
      }
      if (workspace !== undefined) this.workspace = workspace
      if (clearSingleFrame) {
        const frames: FrameState = { ...this.frames, frames: { ...this.frames.frames } }
        delete frames.frames[SINGLE_FRAME_KEY]
        this.frames = frames
      }
      await this.persistBinding(this.frames, this.state, mode, sessionId)
    } catch (error) {
      this.restoreBinding(previous)
      await this.persistBinding(previous.frames, previous.state, previous.mode, previous.sessionId, false)
        .catch(() => undefined)
      throw error
    }
  }

  async load(): Promise<void> {
    this.firstRun = !(await this.options.store.agentExists())
    this.state = await this.options.store.loadAgent(
      this.options.mode, this.options.memory, this.options.log,
    )
    this.frames = await this.options.store.loadFrames(this.options.log)
    // 状态里的会话优先于配置：配置只是启动默认值，面板改过的以状态为准。
    if (this.state.sessionId !== undefined) this.options.sessionId = this.state.sessionId
    if (this.options.mode === 'single' && this.state.sessionId === undefined && this.options.sessionId.trim() !== '') {
      // 状态文件没有会话、配置已指定会话（首次接入或从旧版升级）：将配置值写入状态，
      // 使两份存储保持一致；后续切换失败回滚时有完整的旧值可恢复。
      this.state = { ...this.state, landing: 'single', sessionId: this.options.sessionId.trim() }
      await this.options.store.saveAgent(this.state)
      await this.persistConfig({ landing: 'single', sessionId: this.options.sessionId.trim() }, false)
    }
    if (this.options.mode === 'single') {
      await this.reconcileSingleFrame()
      const sessionId = this.options.sessionId.trim()
      if (sessionId !== '') await this.adoptSessionWorkspace(sessionId)
    }
  }

  /**
   * 单会话工作区对齐：当前会话已绑定已有会话时，按该会话的工作目录解析所属工作区，
   * 并覆盖状态中的旧记录。接入已有会话、启动恢复与切换提交后，后续新建会话均以该工作区
   * 为默认工作区；解析失败时保留已有记录并写入日志，不阻断当前会话处理事件。
   */
  private async adoptSessionWorkspace(sessionId: string): Promise<void> {
    const resolve = this.options.resolveWorkspace
    if (resolve === undefined) return
    try {
      const workspace = await resolve(sessionId)
      this.workspace = workspace
      const current = this.state.workspace
      if (current?.id === workspace.id && current.path === workspace.path) return
      this.state = { ...this.state, workspace: { id: workspace.id, path: workspace.path } }
      await this.options.store.saveAgent(this.state)
      this.options.log(`单会话落点工作区已对齐：${workspace.title || workspace.path}`)
    } catch (error) {
      this.options.log(
        `无法确认单会话所属工作区（保留已有工作区记录）：${error instanceof Error ? error.message : String(error)}`,
      )
    }
  }

  /**
   * 启动时对齐单会话落点与 `*` 帧映射。
   *
   * 旧版本在新建会话后未将实际会话写回状态，可能出现「sessionId 为空、映射中有会话」：
   * 这时采用映射里的会话，避免升级后无故新建会话。反过来，状态里明确指定了会话而映射
   * 指向另一条时，以状态为准清掉旧映射（旧版本切换会话时未清映射的遗留）。
   */
  private async reconcileSingleFrame(): Promise<void> {
    const record = this.frames.frames[SINGLE_FRAME_KEY]
    if (record === undefined) return
    if (this.options.sessionId === '') {
      this.options.sessionId = record.sessionId
      this.state = { ...this.state, landing: 'single', sessionId: record.sessionId }
      await this.options.store.saveAgent(this.state)
      await this.persistConfig({ landing: 'single', sessionId: record.sessionId }, false)
      return
    }
    if (record.sessionId !== this.options.sessionId) {
      const frames: FrameState = { ...this.frames, frames: { ...this.frames.frames } }
      delete frames.frames[SINGLE_FRAME_KEY]
      this.frames = frames
      await this.options.store.saveFrames(frames)
    }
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
    if (existing !== undefined) {
      // 单会话落点已指向另一条会话时，删除旧映射；否则设置已改，事件仍投递到旧会话。
      const wanted = this.options.sessionId.trim()
      if (this.options.mode === 'single' && wanted !== '' && existing.sessionId !== wanted) {
        const frames: FrameState = { ...this.frames, frames: { ...this.frames.frames } }
        delete frames.frames[key]
        this.frames = frames
        await this.options.store.saveFrames(frames)
      } else {
        return existing
      }
    }

    // single + 指定了已有会话：直接用，不建会话、不碰工作区。
    // 这是「把这只 AI 接到某条已有对话上」的那条路。
    if (this.options.mode === 'single' && this.options.sessionId.trim() !== '') {
      const sessionId = this.options.sessionId.trim()
      if (this.state.workspace === undefined) await this.adoptSessionWorkspace(sessionId)
      const record = this.frameRecord(sessionId, 'ai', new Date().toISOString())
      this.frames = { ...this.frames, frames: { ...this.frames.frames, [key]: record } }
      await this.options.store.saveFrames(this.frames)
      this.options.log(`single 落点使用已有会话 ${record.sessionId}`)
      return record
    }

    const created = await this.createSessionForSwitch(this.options.presetId)
    const record = this.frameRecord(created.sessionId, frameType, new Date().toISOString())
    if (this.options.mode === 'single') {
      await this.bindEnsuredSingle(key, record)
    } else {
      this.frames = { ...this.frames, frames: { ...this.frames.frames, [key]: record } }
      await this.options.store.saveFrames(this.frames)
    }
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
    const previous = this.captureBinding()
    const frames: FrameState = { ...this.frames, frames: { ...this.frames.frames } }
    delete frames.frames[key]
    this.frames = frames
    if (this.options.mode === 'single' && key === SINGLE_FRAME_KEY) {
      // 单会话失效后必须同时清空落点会话；否则下一次 ensure 会重新使用已删除的会话。
      this.options.sessionId = ''
      this.state = { ...this.state, sessionId: '' }
      try {
        await this.persistBinding(frames, this.state, 'single', '')
      } catch (error) {
        this.restoreBinding(previous)
        throw error
      }
    } else {
      await this.options.store.saveFrames(frames)
    }
    this.options.log(`落点 ${key} 的会话 ${record.sessionId} 已失效（${reason}），将重建`)
  }

  /**
   * 新建会话（不写落点映射）：供 ensure 与切换事务共用。
   *
   * 传空字符串或不传表示沿用 DSH 的默认模式；空字符串不是合法模式名，因此不写这个键。
   * 传入 `workspace` 时在该工作区创建会话：切换事务使用旧会话所属的工作区；无法挂入
   * 工作区时视为失败（错误携带新会话 id），不保留未挂入工作区的会话。
   */
  async createSessionForSwitch(
    agentPreset: string | undefined,
    workspace?: WorkspaceHandle,
  ): Promise<CreatedSession> {
    const target = workspace ?? await this.ensureWorkspace()
    const preset = (agentPreset ?? '').trim()
    const created = await this.options.sessions.create({
      cwd: target.path,
      ...(preset === '' ? {} : { agentPreset: preset }),
    })
    try {
      await target.attachSession(created.sessionId)
    } catch (error) {
      if (workspace !== undefined) {
        throw Object.assign(
          new Error(`新会话 ${created.sessionId} 挂入工作区「${target.title || target.path}」失败：${String(error)}`),
          { sessionId: created.sessionId },
        )
      }
      // ensure 路径下挂入工作区失败只影响侧边栏显示，会话本身可用；记录日志，不阻断投递。
      this.options.log(`会话 ${created.sessionId} 挂入工作区失败：${String(error)}`)
    }
    return created
  }

  /**
   * 提交单会话落点切换：将 `*` 帧映射、AI 级状态、状态文件与管理器配置一并切换到目标会话。
   *
   * 任一步写盘失败时恢复内存与已写文件（尽力回写旧值）后抛错，调用方据此保持旧落点。
   */
  async commitSingle(
    sessionId: string,
    workspace?: WorkspaceHandle,
    frame?: FrameRecord,
  ): Promise<FrameRecord> {
    const previous = this.captureBinding()
    const record = frame ?? this.frameRecord(sessionId, 'ai', new Date().toISOString())
    const frames: FrameState = {
      ...this.frames,
      frames: { ...this.frames.frames, [SINGLE_FRAME_KEY]: record },
    }
    const state: AgentState = {
      ...this.state,
      landing: 'single',
      sessionId,
      ...(workspace === undefined ? {} : { workspace: { id: workspace.id, path: workspace.path } }),
    }
    this.options.mode = 'single'
    this.options.sessionId = sessionId
    this.frames = frames
    this.state = state
    if (workspace !== undefined) this.workspace = workspace
    try {
      await this.persistBinding(frames, state, 'single', sessionId)
    } catch (error) {
      this.restoreBinding(previous)
      await this.persistBinding(
        previous.frames, previous.state, previous.mode, previous.sessionId, false,
      ).catch(() => undefined)
      throw error
    }
    return record
  }

  private frameRecord(
    sessionId: string,
    frameType: FrameRecord['frameType'],
    now: string,
  ): FrameRecord {
    return {
      sessionId,
      frameType,
      status: 'idle',
      createdAt: now,
      updatedAt: now,
    }
  }

  /** 单会话首次新建：将实际会话写入状态与管理器配置，使重启与面板读取到真实会话。 */
  private async bindEnsuredSingle(key: string, record: FrameRecord): Promise<void> {
    const previous = this.captureBinding()
    const frames: FrameState = { ...this.frames, frames: { ...this.frames.frames, [key]: record } }
    const state: AgentState = { ...this.state, landing: 'single', sessionId: record.sessionId }
    this.options.sessionId = record.sessionId
    this.frames = frames
    this.state = state
    try {
      await this.persistBinding(frames, state, 'single', record.sessionId, false)
    } catch (error) {
      this.restoreBinding(previous)
      await this.options.store.saveFrames(previous.frames).catch(() => undefined)
      await this.options.store.saveAgent(previous.state).catch(() => undefined)
      throw error
    }
  }

  private captureBinding(): SingleBinding {
    return {
      mode: this.options.mode,
      sessionId: this.options.sessionId,
      state: this.state,
      frames: this.frames,
      workspace: this.workspace,
    }
  }

  private restoreBinding(binding: SingleBinding): void {
    this.options.mode = binding.mode
    this.options.sessionId = binding.sessionId
    this.state = binding.state
    this.frames = binding.frames
    this.workspace = binding.workspace
  }

  /** 落点写盘：先帧表与状态文件，再回写管理器配置；strict=false 时配置回写失败只记日志。 */
  private async persistBinding(
    frames: FrameState,
    state: AgentState,
    mode: LandingMode,
    sessionId: string,
    strict = true,
  ): Promise<void> {
    await this.options.store.saveFrames(frames)
    await this.options.store.saveAgent(state)
    await this.persistConfig({ landing: mode, sessionId }, strict)
  }

  private async persistConfig(
    change: { landing: LandingMode; sessionId: string },
    strict: boolean,
  ): Promise<void> {
    if (this.options.persistConfig === undefined) return
    try {
      await this.options.persistConfig(change)
    } catch (error) {
      if (strict) throw error
      this.options.log(
        `回写管理器配置失败（下次启动仍以状态文件为准）：${error instanceof Error ? error.message : String(error)}`,
      )
    }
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

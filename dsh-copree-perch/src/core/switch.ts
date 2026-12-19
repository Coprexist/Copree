// SPDX-License-Identifier: MIT
/**
 * 单会话落点切换：把「读旧设置 → 建新会话并复制 → 校验 → 注入交接 → 切换」作为一次事务执行。
 *
 * 暂停取数由调用方（事件循环）保证：事务开始前暂停，结束后恢复；任一步失败都不修改
 * 落点映射与管理器配置，旧会话继续接收事件。新会话创建后若后续步骤失败，DSH 没有删除
 * 会话的接口，已创建的新会话保留，错误信息中给出其 id。
 *
 * 模型、模式与权限由宿主服务读取与复制；单会话记忆插件的状态按会话保存，没有统一迁移
 * 接口，本模块只在结果中给出提示，不迁移这些状态。
 */
import { buildCopreeEventMessage } from '../prompt/message.ts'
import type { LandingMode } from '../types.ts'

/** 宿主模型选择的实际字段：reasoningEffort 缺省表示沿用适配器默认值。 */
export interface AgentModelSelection {
  provider: string
  model: string
  reasoningEffort?: string
}

/** 事务需要的宿主 Agent 能力（结构由宿主实现，离线单测可用替身）。 */
export interface SessionAgentLike {
  id: string
  session?: unknown
  model?: { current(): AgentModelSelection | undefined }
  inject?: (message: unknown) => void
  whenIdle?: () => Promise<void>
}

type ResolvedAgent =
  | { agent: SessionAgentLike; error?: undefined }
  | { agent?: undefined; error: { code?: string; message?: string } }

export interface PermissionPresetsLike {
  current(session: unknown): string
  set(session: unknown, name: string): void
}

export interface AgentPresetsLike {
  presetForSession(session: unknown): string | null | undefined
}

export interface SessionListEntry {
  sessionId: string
  cwd?: string
}

export interface SessionServicesLike {
  resolveAgent(sessionId: string): Promise<ResolvedAgent | unknown>
  selectModel?: (request: { sessionId: string } & AgentModelSelection) => Promise<unknown>
  permissionPresets?: PermissionPresetsLike
  agentPresets?: AgentPresetsLike
  /** 只读会话列表（不含事件日志）；用于在不激活会话的情况下取得其 cwd。 */
  listSessions?: () => Promise<readonly SessionListEntry[]>
}

/** 一次切换读取到的会话设置。 */
export interface SessionSettings {
  agentPreset?: string
  permission?: string
  model?: AgentModelSelection
}

export interface RecentEventSummary {
  seq: number
  summary: string
}

export interface SwitchLoopPort {
  pause(): Promise<void>
  resume(): void
  recentEvents(): readonly RecentEventSummary[]
  detachSession?(sessionId: string): void
}

/** 宿主工作区：新建会话必须创建在旧会话所属的工作区内，并挂入该工作区。 */
export interface SwitchWorkspaceLike {
  id: string
  path: string
  title: string
  sessionIds: readonly string[]
  attachSession(sessionId: string): Promise<void>
}

export interface SwitchWorkspaceLookup {
  resolveByPath(path: string): Promise<SwitchWorkspaceLike | undefined>
}

export interface SwitchLandingsPort {
  readonly sessionId: string
  createSessionForSwitch(
    agentPreset: string | undefined,
    workspace?: SwitchWorkspaceLike,
  ): Promise<{ sessionId: string; agentPreset?: string }>
  commitSingle(sessionId: string, workspace?: SwitchWorkspaceLike): Promise<unknown>
}

export interface SessionSwitchDeps {
  landings: SwitchLandingsPort
  loop: SwitchLoopPort
  /** 按路径查询旧会话所属工作区；缺少该接口时拒绝创建新会话。 */
  workspaces: SwitchWorkspaceLookup
  services: SessionServicesLike
  log: (message: string) => void
  /** 平台事件游标与身份，用于交接说明。 */
  state: {
    cursor: number
    agentId?: number
    endpointId?: number
    agentName?: string
  }
  /** 等待旧会话空闲的上限；超时则保持原会话。 */
  idleTimeoutMs?: number
}

export interface SwitchOutcome {
  sessionId: string
  created: boolean
  warnings: string[]
}

/** 切换失败：携带 HTTP 状态码与已创建但未启用的新会话 id。 */
export class SessionSwitchError extends Error {
  readonly status: number
  readonly createdSessionId?: string

  constructor(status: number, message: string, createdSessionId?: string) {
    super(message)
    this.name = 'SessionSwitchError'
    this.status = status
    this.createdSessionId = createdSessionId
  }
}

const DEFAULT_IDLE_TIMEOUT_MS = 60_000

function reasonOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

function modelText(selection: AgentModelSelection | undefined): string {
  if (selection === undefined) return '默认模型'
  const effort = selection.reasoningEffort === undefined ? '' : `（推理强度：${selection.reasoningEffort}）`
  return `${selection.provider}/${selection.model}${effort}`
}

function presetText(preset: string | undefined): string {
  return preset === undefined || preset === '' ? '默认模式' : preset
}

function permissionText(permission: string | undefined): string {
  return permission === undefined || permission === '' ? '未知' : permission
}

/** 比较两个会话的模型选择：provider、model 与 reasoningEffort 均相等时视为相同。 */
export function sameModelSelection(
  left: AgentModelSelection | undefined,
  right: AgentModelSelection | undefined,
): boolean {
  if (left === undefined || right === undefined) return left === right
  return left.provider === right.provider
    && left.model === right.model
    && left.reasoningEffort === right.reasoningEffort
}

/**
 * 列出两台会话设置的差异。返回空数组表示模式、权限与模型完全一致。
 * 已有会话切换前用它校验；新建会话复制后再用它做最终核对。
 */
export function diffSessionSettings(current: SessionSettings, target: SessionSettings): string[] {
  const diffs: string[] = []
  if ((current.agentPreset ?? '') !== (target.agentPreset ?? '')) {
    diffs.push(`模式不一致（当前 ${presetText(current.agentPreset)}，目标 ${presetText(target.agentPreset)}）`)
  }
  if (current.permission !== target.permission) {
    diffs.push(`权限不一致（当前 ${permissionText(current.permission)}，目标 ${permissionText(target.permission)}）`)
  }
  if (!sameModelSelection(current.model, target.model)) {
    diffs.push(`模型不一致（当前 ${modelText(current.model)}，目标 ${modelText(target.model)}）`)
  }
  return diffs
}

/** 交接摘要：向新会话的模型说明接续的事件范围与记忆插件限制。 */
export function buildHandoffText(input: {
  fromSessionId: string
  cursor: number
  recentEvents: readonly RecentEventSummary[]
  lastEvent?: string
  agentId?: number
  agentName?: string
  endpointId?: number
  workspace?: { title: string; path: string }
}): string {
  const identity = input.agentId === undefined
    ? ''
    : `平台 AI #${input.agentId}${input.agentName === undefined || input.agentName === '' ? '' : `（${input.agentName}）`}`
    + (input.endpointId === undefined ? '' : `，外驻 #${input.endpointId}`)
  const workspace = input.workspace === undefined
    ? ''
    : `，沿用原会话所属工作区「${input.workspace.title || input.workspace.path}」（${input.workspace.path}）`
  const lines = [
    '【栖木会话交接】',
    `本会话接替原 DSH 会话 ${input.fromSessionId}${workspace}，继续处理 Copree 外驻事件。这是一条交接说明，仅作为后续事件的背景，不需要单独回应。`,
    `切换时平台事件游标：${input.cursor}${identity === '' ? '' : `；身份：${identity}`}`,
    '最近处理的事件：',
  ]
  const recent = input.recentEvents.slice(-5)
  if (recent.length > 0) {
    for (const item of recent) lines.push(`- #${item.seq} ${item.summary}`)
  } else if (input.lastEvent !== undefined && input.lastEvent !== '') {
    lines.push(`- ${input.lastEvent}`)
  } else {
    lines.push('- 暂无已处理事件记录。')
  }
  lines.push(
    '本会话的模式、权限与模型已按原会话设置复制；后续事件会继续投递到本会话。',
    '单会话记忆插件按会话保存状态，不随本次交接迁移；如需保留这些状态，在原会话中单独处理，或在本会话重新配置。',
  )
  return lines.join('\n')
}

function resolveResult(result: unknown): ResolvedAgent | undefined {
  if (result === null || typeof result !== 'object') return undefined
  const record = result as { agent?: unknown; error?: unknown }
  if (record.agent !== undefined && record.agent !== null) {
    return { agent: record.agent as SessionAgentLike }
  }
  const error = record.error
  if (error !== null && typeof error === 'object') {
    const detail = error as { code?: unknown; message?: unknown }
    return {
      error: {
        ...(typeof detail.code === 'string' ? { code: detail.code } : {}),
        ...(typeof detail.message === 'string' ? { message: detail.message } : {}),
      },
    }
  }
  return undefined
}

async function resolveAgentOrThrow(
  services: SessionServicesLike,
  sessionId: string,
  label: string,
): Promise<SessionAgentLike> {
  let result: unknown
  try {
    result = await services.resolveAgent(sessionId)
  } catch (error) {
    throw new SessionSwitchError(409, `无法读取${label} ${sessionId}：${reasonOf(error)}`)
  }
  const resolved = resolveResult(result)
  if (resolved !== undefined && resolved.agent !== undefined) return resolved.agent
  const detail = resolved?.error
  const code = detail?.code === undefined ? '' : `${detail.code}：`
  const message = detail?.message ?? '宿主返回的数据缺少会话对象'
  throw new SessionSwitchError(409, `${label} ${sessionId} 不可用（${code}${message}）`)
}

function sessionHeaderPreset(agent: SessionAgentLike): string | undefined {
  const session = agent.session as { header?: { agentPreset?: unknown } } | undefined
  const preset = session?.header?.agentPreset
  return typeof preset === 'string' && preset !== '' ? preset : undefined
}

/** 会话头记录的绝对工作目录；没有记录时无法确认工作区归属。 */
function sessionCwd(agent: SessionAgentLike): string | undefined {
  const session = agent.session as { header?: { cwd?: unknown } } | undefined
  const cwd = session?.header?.cwd
  return typeof cwd === 'string' && cwd.trim() !== '' ? cwd : undefined
}

function workspaceTitle(workspace: SwitchWorkspaceLike): string {
  return workspace.title === '' ? workspace.path : workspace.title
}

function workspaceHas(workspace: SwitchWorkspaceLike, sessionId: string): boolean {
  return Array.isArray(workspace.sessionIds) && workspace.sessionIds.includes(sessionId)
}

async function lookupSessionCwd(services: SessionServicesLike, sessionId: string): Promise<string | undefined> {
  if (typeof services.listSessions !== 'function') return undefined
  const items = await services.listSessions()
  const cwd = items.find((item) => item.sessionId === sessionId)?.cwd?.trim()
  return cwd === undefined || cwd === '' ? undefined : cwd
}

/** 由 cwd 解析工作区并确认会话属于该工作区；不满足“同一工作区”约束时抛出 409。 */
async function resolveWorkspaceFromCwd(
  workspaces: SwitchWorkspaceLookup,
  cwd: string,
  sessionId: string,
  action: '切换会话' | '接入单会话落点',
): Promise<SwitchWorkspaceLike> {
  if (typeof workspaces?.resolveByPath !== 'function') {
    throw new SessionSwitchError(500, '宿主未提供按路径查询工作区的接口，无法确认会话所属工作区')
  }
  let workspace: SwitchWorkspaceLike | undefined
  try {
    workspace = await workspaces.resolveByPath(cwd)
  } catch (error) {
    throw new SessionSwitchError(500, `查询会话所属工作区失败：${reasonOf(error)}`)
  }
  if (workspace === undefined) {
    throw new SessionSwitchError(
      409,
      `会话 ${sessionId} 的工作目录（${cwd}）不在任何已注册工作区中。需先将该会话挂入工作区，再执行${action}。`,
    )
  }
  if (!workspaceHas(workspace, sessionId)) {
    throw new SessionSwitchError(
      409,
      `会话 ${sessionId} 不属于工作区「${workspaceTitle(workspace)}」。新会话必须与该会话属于同一工作区，宿主已拒绝${action}。`,
    )
  }
  return workspace
}

/**
 * 解析旧会话所属的工作区并确认旧会话属于该工作区。
 *
 * 新会话必须沿用同一工作区：旧会话没有 cwd、cwd 不在任何已注册工作区，
 * 或旧会话不在该工作区成员中时，宿主拒绝切换，不另建 AI 专用工作区。
 */
async function resolveOldWorkspace(
  deps: SessionSwitchDeps,
  oldAgent: SessionAgentLike,
  fromSessionId: string,
): Promise<SwitchWorkspaceLike> {
  let cwd = sessionCwd(oldAgent)
  if (cwd === undefined) {
    try {
      cwd = await lookupSessionCwd(deps.services, fromSessionId)
    } catch (error) {
      throw new SessionSwitchError(500, `读取会话列表失败：${reasonOf(error)}`)
    }
  }
  if (cwd === undefined) {
    throw new SessionSwitchError(
      409,
      `会话 ${fromSessionId} 没有记录工作目录，无法确认所属工作区。需先将该会话挂入工作区，再切换会话。`,
    )
  }
  return resolveWorkspaceFromCwd(deps.workspaces, cwd, fromSessionId, '切换会话')
}

/**
 * 接入已有会话（单会话落点首次绑定）时解析并校验其工作区。
 *
 * 会话必须记录绝对工作目录、目录对应一个已注册工作区，并且会话已挂在该工作区中。
 * 任一条件不满足都拒绝接入：否则之后新建的会话无法确定属于哪个工作区。
 */
export async function resolveExistingSessionWorkspace(
  deps: { services: SessionServicesLike; workspaces: SwitchWorkspaceLookup },
  sessionId: string,
): Promise<SwitchWorkspaceLike> {
  if (typeof deps.services.listSessions !== 'function') {
    throw new SessionSwitchError(500, '宿主未提供会话列表接口，无法确认已有会话所属的工作区')
  }
  let cwd: string | undefined
  try {
    cwd = await lookupSessionCwd(deps.services, sessionId)
  } catch (error) {
    throw new SessionSwitchError(500, `读取会话列表失败：${reasonOf(error)}`)
  }
  if (cwd === undefined) {
    throw new SessionSwitchError(
      409,
      `会话 ${sessionId} 没有记录工作目录，或不在会话列表中，无法确认所属工作区；宿主已拒绝接入。`,
    )
  }
  return resolveWorkspaceFromCwd(deps.workspaces, cwd, sessionId, '接入单会话落点')
}

/** 读取会话设置；权限由宿主权限预设服务提供，无法读取时拒绝切换，不进行推断。 */
export function readSessionSettings(
  agent: SessionAgentLike,
  services: SessionServicesLike,
): SessionSettings {
  const servicePreset = services.agentPresets?.presetForSession(agent.session)
  const agentPreset = typeof servicePreset === 'string' && servicePreset !== ''
    ? servicePreset
    : sessionHeaderPreset(agent)
  if (services.permissionPresets === undefined) {
    throw new SessionSwitchError(500, '宿主未提供权限预设服务，无法读取与复制会话权限')
  }
  const permission = services.permissionPresets.current(agent.session)
  const current = agent.model?.current?.()
  const model = current === undefined
    ? undefined
    : {
        provider: current.provider,
        model: current.model,
        ...(current.reasoningEffort === undefined ? {} : { reasoningEffort: current.reasoningEffort }),
      }
  return {
    ...(agentPreset === undefined ? {} : { agentPreset }),
    permission,
    ...(model === undefined ? {} : { model }),
  }
}

async function waitIdle(agent: SessionAgentLike, timeoutMs: number, label: string): Promise<void> {
  if (typeof agent.whenIdle !== 'function') return
  let timer: ReturnType<typeof setTimeout> | undefined
  const timeout = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => {
      reject(new SessionSwitchError(
        409,
        `${label}仍在运行，未能在 ${Math.round(timeoutMs / 1000)} 秒内空闲；需等待当前回合结束后再切换。`,
      ))
    }, timeoutMs)
  })
  try {
    await Promise.race([agent.whenIdle(), timeout])
  } finally {
    if (timer !== undefined) clearTimeout(timer)
  }
}

async function copyPermission(
  deps: SessionSwitchDeps,
  targetAgent: SessionAgentLike,
  fromPermission: string,
): Promise<void> {
  const service = deps.services.permissionPresets
  if (service === undefined) {
    throw new SessionSwitchError(500, '宿主未提供权限预设服务，无法复制会话权限')
  }
  if (fromPermission === 'custom') {
    throw new SessionSwitchError(
      409,
      '当前会话的权限为自定义组合，宿主不提供自定义权限组合的复制接口。需先在原会话选择具名权限预设，再执行切换。',
    )
  }
  if (fromPermission === '' || fromPermission === undefined) {
    throw new SessionSwitchError(409, '当前会话没有可读取的权限预设，无法复制权限')
  }
  try {
    service.set(targetAgent.session, fromPermission)
  } catch (error) {
    throw new SessionSwitchError(500, `复制权限预设「${fromPermission}」失败：${reasonOf(error)}`)
  }
  const applied = service.current(targetAgent.session)
  if (applied !== fromPermission) {
    throw new SessionSwitchError(
      500,
      `复制权限预设失败：原会话为「${fromPermission}」，新会话实际为「${applied}」`,
    )
  }
}

async function copyModel(
  deps: SessionSwitchDeps,
  sessionId: string,
  fromModel: AgentModelSelection | undefined,
  warnings: string[],
): Promise<void> {
  if (fromModel === undefined) {
    warnings.push('原会话没有模型记录，新会话沿用 DSH 的默认模型。')
    return
  }
  const selectModel = deps.services.selectModel
  if (typeof selectModel !== 'function') {
    throw new SessionSwitchError(500, '宿主未提供模型选择接口，无法复制会话模型')
  }
  try {
    await selectModel({ sessionId, ...fromModel })
  } catch (error) {
    throw new SessionSwitchError(500, `复制模型 ${modelText(fromModel)} 失败：${reasonOf(error)}`)
  }
}

function handoffMessage(text: string, state: SessionSwitchDeps['state']): unknown {
  return buildCopreeEventMessage(
    { seq: state.cursor, kind: 'session_handoff' },
    text,
    {
      ...(state.endpointId === undefined ? {} : { endpointId: state.endpointId }),
      ...(state.agentId === undefined ? {} : { agentId: state.agentId }),
    },
  )
}

/**
 * 执行一次单会话落点切换。目标为空串表示新建会话并继承当前设置；目标非空表示切到
 * 一条已有会话，要求其模式、权限与模型与当前会话一致。失败时不修改落点并恢复取数。
 */
export async function runSessionSwitch(
  deps: SessionSwitchDeps,
  targetSessionId: string,
): Promise<SwitchOutcome> {
  const fromSessionId = deps.landings.sessionId.trim()
  if (fromSessionId === '') {
    throw new SessionSwitchError(409, '当前落点未绑定已有单会话；保存落点后按配置新建会话。')
  }
  const target = targetSessionId.trim()
  const warnings: string[] = []
  let createdSessionId: string | undefined
  let committed = false
  try {
    await deps.loop.pause()
    const oldAgent = await resolveAgentOrThrow(deps.services, fromSessionId, '当前会话')
    await waitIdle(oldAgent, deps.idleTimeoutMs ?? DEFAULT_IDLE_TIMEOUT_MS, '当前会话')
    const current = readSessionSettings(oldAgent, deps.services)
    // 先确认旧会话所属的工作区；新建会话与已有会话切换都必须留在同一工作区。
    const workspace = await resolveOldWorkspace(deps, oldAgent, fromSessionId)

    let nextSessionId: string
    let targetAgent: SessionAgentLike
    if (target === '') {
      let created: { sessionId: string; agentPreset?: string }
      try {
        created = await deps.landings.createSessionForSwitch(current.agentPreset, workspace)
      } catch (error) {
        const failedId = (error as { sessionId?: unknown }).sessionId
        if (typeof failedId === 'string' && failedId !== '') createdSessionId = failedId
        throw new SessionSwitchError(500, `新建会话失败：${reasonOf(error)}`)
      }
      createdSessionId = created.sessionId
      nextSessionId = created.sessionId
      if (!workspaceHas(workspace, nextSessionId)) {
        throw new SessionSwitchError(
          500,
          `新会话 ${nextSessionId} 未挂入原会话所属工作区「${workspaceTitle(workspace)}」（${workspace.path}）`,
        )
      }
      targetAgent = await resolveAgentOrThrow(deps.services, nextSessionId, '新会话')
      const createdSettings = readSessionSettings(targetAgent, deps.services)
      if ((createdSettings.agentPreset ?? '') !== (current.agentPreset ?? '')) {
        throw new SessionSwitchError(
          500,
          `新会话的模式与当前会话不一致：当前为 ${presetText(current.agentPreset)}，新会话为 ${presetText(createdSettings.agentPreset)}`,
        )
      }
      await copyPermission(deps, targetAgent, current.permission ?? '')
      await copyModel(deps, nextSessionId, current.model, warnings)
      targetAgent = await resolveAgentOrThrow(deps.services, nextSessionId, '新会话')
      const finalSettings = readSessionSettings(targetAgent, deps.services)
      const diffs = diffSessionSettings(current, finalSettings)
      if (diffs.length > 0) {
        throw new SessionSwitchError(500, `新会话设置核对失败：${diffs.join('；')}`)
      }
      if (typeof targetAgent.inject !== 'function') {
        throw new SessionSwitchError(500, '宿主未提供不唤醒的会话注入接口，无法写入交接摘要')
      }
      const text = buildHandoffText({
        fromSessionId,
        cursor: deps.state.cursor,
        recentEvents: deps.loop.recentEvents(),
        workspace: { title: workspace.title, path: workspace.path },
        ...(deps.state.agentId === undefined ? {} : { agentId: deps.state.agentId }),
        ...(deps.state.endpointId === undefined ? {} : { endpointId: deps.state.endpointId }),
        ...(deps.state.agentName === undefined ? {} : { agentName: deps.state.agentName }),
      })
      try {
        targetAgent.inject(handoffMessage(text, deps.state))
      } catch (error) {
        throw new SessionSwitchError(500, `写入交接摘要失败：${reasonOf(error)}`)
      }
    } else {
      nextSessionId = target
      if (nextSessionId === fromSessionId) {
        return { sessionId: nextSessionId, created: false, warnings }
      }
      if (!workspaceHas(workspace, nextSessionId)) {
        throw new SessionSwitchError(
          409,
          `目标会话不属于当前工作区「${workspaceTitle(workspace)}」（${workspace.path}）。同一只 AI 的会话必须属于同一工作区，宿主已停止切换。`,
        )
      }
      targetAgent = await resolveAgentOrThrow(deps.services, nextSessionId, '目标会话')
      const targetSettings = readSessionSettings(targetAgent, deps.services)
      const diffs = diffSessionSettings(current, targetSettings)
      if (diffs.length > 0) {
        throw new SessionSwitchError(
          409,
          `目标会话与当前会话的设置不一致：${diffs.join('；')}。需先在目标会话中调整为相同设置，或选择新建会话以自动继承当前设置。`,
        )
      }
    }

    try {
      await deps.landings.commitSingle(nextSessionId, workspace)
    } catch (error) {
      throw new SessionSwitchError(500, `保存落点失败：${reasonOf(error)}`)
    }
    committed = true
    try { deps.loop.detachSession?.(fromSessionId) } catch { /* 旧会话清理失败不影响新落点 */ }
    warnings.push('单会话记忆插件按会话保存状态，不随本次切换迁移；在新会话中重新配置，或在原会话中单独处理。')
    deps.log(`会话切换：${fromSessionId} → ${nextSessionId}（${createdSessionId === undefined ? '已有会话' : '新建会话'}）`)
    return { sessionId: nextSessionId, created: createdSessionId !== undefined, warnings }
  } catch (error) {
    if (error instanceof SessionSwitchError) {
      if (createdSessionId !== undefined && !committed && error.createdSessionId === undefined) {
        throw new SessionSwitchError(
          error.status,
          `${error.message}（新会话 ${createdSessionId} 已创建但未启用；落点保持原会话）`,
          createdSessionId,
        )
      }
      throw error
    }
    const message = reasonOf(error)
    if (createdSessionId !== undefined && !committed) {
      throw new SessionSwitchError(
        500,
        `${message}（新会话 ${createdSessionId} 已创建但未启用；落点保持原会话）`,
        createdSessionId,
      )
    }
    throw new SessionSwitchError(500, message)
  } finally {
    deps.loop.resume()
  }
}

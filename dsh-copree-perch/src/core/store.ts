// SPDX-License-Identifier: MIT
/**
 * 两层状态的持久化：AI 级一份，帧级一份。
 *
 * 为什么分两文件：两层的寿命不同。撤销驻外要清帧——帧会重新长出来；身份、游标、
 * 工作区不能清。混在一个文件里，清理就得靠「记住哪些键别删」，早晚出错。
 *
 * 写盘一律原子（同目录临时文件 + rename），串行由调用方保证：事件循环是单线程的，
 * 每处理完一条才写一次。
 */
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import type { AgentState, FrameState } from '../types.ts'
import { emptyAgentState, emptyFrameState } from '../types.ts'
import type { LandingMode, MemoryMode } from '../types.ts'

/** 台账里的群列表：只留形状对的，坏数据当没有。 */
function groupChips(value: unknown[]): { id: number; name: string }[] {
  return value
    .filter((item): item is { id: number; name: string } => (
      typeof item === 'object' && item !== null
      && typeof (item as { id?: unknown }).id === 'number'
      && typeof (item as { name?: unknown }).name === 'string'
    ))
    .map((item) => ({ id: item.id, name: item.name }))
}

export class StateStore {
  readonly agentPath: string
  readonly framesPath: string

  constructor(private readonly dir: string) {
    this.agentPath = join(dir, 'agent.json')
    this.framesPath = join(dir, 'frames.json')
  }

  /**
   * 读 AI 级状态。**配置是 landing/memory 的权威**：状态里的旧值只在配置缺失时
   * 兜底，避免「改了配置但旧状态把新配置盖回去」。
   */
  async loadAgent(landing: LandingMode, memory: MemoryMode, log?: (message: string) => void): Promise<AgentState> {
    const raw = await this.readJson(this.agentPath, log)
    const base = emptyAgentState(landing, memory)
    if (raw === undefined) return base
    return {
      ...base,
      cursor: numberOr(raw.cursor, 0),
      landing,
      memory,
      ...(numberOrNull(raw.endpointId) === undefined ? {} : { endpointId: numberOrNull(raw.endpointId) }),
      ...(numberOrNull(raw.agentId) === undefined ? {} : { agentId: numberOrNull(raw.agentId) }),
      ...(typeof raw.agentName === 'string' ? { agentName: raw.agentName } : {}),
      ...(typeof raw.agentAvatarUrl === 'string' ? { agentAvatarUrl: raw.agentAvatarUrl } : {}),
      ...(typeof raw.avatarEtag === 'string' ? { avatarEtag: raw.avatarEtag } : {}),
      ...(typeof raw.agentState === 'string' ? { agentState: raw.agentState } : {}),
      ...(numberOrNull(raw.agentUserId) === undefined ? {} : { agentUserId: numberOrNull(raw.agentUserId) }),
      ...(Array.isArray(raw.agentGroups) ? { agentGroups: groupChips(raw.agentGroups) } : {}),
      ...(isWorkspace(raw.workspace) ? { workspace: raw.workspace } : {}),
      // 与 landing/memory 相反：这一项以状态为准（配置里没有它，见 types.ts）
      ...(typeof raw.sessionId === 'string' ? { sessionId: raw.sessionId } : {}),
      ...(typeof raw.updatedAt === 'string' ? { updatedAt: raw.updatedAt } : {}),
    }
  }

  /** 是否已有 AI 级状态——没有就是这只 AI 的第一次启动（决定要不要跳过历史事件）。 */
  async agentExists(): Promise<boolean> {
    try {
      await readFile(this.agentPath, 'utf8')
      return true
    } catch {
      return false
    }
  }

  async saveAgent(state: AgentState): Promise<void> {
    await this.writeJson(this.agentPath, { ...state, version: 2, updatedAt: new Date().toISOString() })
  }

  async loadFrames(log?: (message: string) => void): Promise<FrameState> {
    const raw = await this.readJson(this.framesPath, log)
    if (raw === undefined || typeof raw.frames !== 'object' || raw.frames === null) return emptyFrameState()
    const frames: FrameState['frames'] = {}
    for (const [ref, value] of Object.entries(raw.frames as Record<string, unknown>)) {
      const record = sanitizeFrame(value)
      if (record !== undefined) frames[ref] = record
    }
    return { version: 2, frames }
  }

  async saveFrames(state: FrameState): Promise<void> {
    await this.writeJson(this.framesPath, { version: 2, frames: state.frames })
  }

  private async readJson(file: string, log?: (message: string) => void): Promise<Record<string, unknown> | undefined> {
    let raw: string
    try {
      raw = await readFile(file, 'utf8')
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'ENOENT') {
        log?.(`读取 ${file} 失败（按空状态处理）：${String(error)}`)
      }
      return undefined
    }
    try {
      const parsed: unknown = JSON.parse(raw)
      return typeof parsed === 'object' && parsed !== null ? parsed as Record<string, unknown> : undefined
    } catch (error) {
      log?.(`${file} 不是合法 JSON（按空状态处理）：${String(error)}`)
      return undefined
    }
  }

  private async writeJson(file: string, value: unknown): Promise<void> {
    await mkdir(this.dir, { recursive: true })
    const temp = `${file}.${process.pid}.${Date.now()}.tmp`
    await writeFile(temp, `${JSON.stringify(value, null, 2)}\n`, 'utf8')
    await rename(temp, file)
  }
}

function numberOr(value: unknown, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

function numberOrNull(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

function isWorkspace(value: unknown): value is { id: string; path: string } {
  if (typeof value !== 'object' || value === null) return false
  const candidate = value as { id?: unknown; path?: unknown }
  return typeof candidate.id === 'string' && typeof candidate.path === 'string'
}

function sanitizeFrame(value: unknown): FrameState['frames'][string] | undefined {
  if (typeof value !== 'object' || value === null) return undefined
  const candidate = value as Record<string, unknown>
  if (typeof candidate.sessionId !== 'string' || candidate.sessionId.length === 0) return undefined
  const frameType = candidate.frameType === 'group' || candidate.frameType === 'dm' || candidate.frameType === 'ai'
    ? candidate.frameType : 'ai'
  const status = candidate.status === 'running' || candidate.status === 'error' ? candidate.status : 'idle'
  return {
    sessionId: candidate.sessionId,
    frameType,
    status,
    createdAt: typeof candidate.createdAt === 'string' ? candidate.createdAt : new Date().toISOString(),
    updatedAt: typeof candidate.updatedAt === 'string' ? candidate.updatedAt : new Date().toISOString(),
    ...(typeof candidate.lastSeq === 'number' ? { lastSeq: candidate.lastSeq } : {}),
    ...(typeof candidate.error === 'string' ? { error: candidate.error } : {}),
  }
}

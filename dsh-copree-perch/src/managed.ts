// SPDX-License-Identifier: MIT
/**
 * 栖木实例配置：管理器自有存储。
 *
 * 实例配置写入插件自己的 JSON 文件，不写入 profile 的 cordis.patch.yml。原因有三项：
 * 写入 profile 会被宿主视为热更新并触发插件重载；手工拼装 YAML 会丢失字段类型；
 * 新增条目必须使用 insert 语法。管理器配置以 0600 权限保存，令牌仅存在于宿主进程与
 * 配置文件内，浏览器只接收实例身份与运行状态。
 */
import { chmod, mkdir, readFile, rename, writeFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'
import type { Config } from './config.ts'
import { normalizeCopreeBaseUrl, resolveConfig } from './paths.ts'

export const MANAGED_STORE_VERSION = 1 as const

export interface ManagedInstanceConfig {
  key: string
  baseUrl: string
  token: string
  landing: 'per-frame' | 'single'
  memory: 'platform' | 'local'
  ringEnabled: boolean
  presetId: string
  sessionId: string
  workspaceMode: 'dedicated' | 'default'
  workspaceRoot: string
  defaultCwd: string
  workspaceTitle: string
  pollIntervalMs: number
  toolRefreshMs: number
  dataDir?: string
  /** 平台侧身份缓存，用于面板展示与重复接入判定。 */
  agentId?: number
  endpointId?: number
  agentName?: string
}

export interface ManagedStoreFile {
  version: typeof MANAGED_STORE_VERSION
  instances: ManagedInstanceConfig[]
}

export const KEY_PATTERN = /^[a-z0-9][a-z0-9-]*$/

/** 管理器配置路径：`{DSH_HOME}/copree-perch/instances.json`，默认 `~/.dsh`。 */
export function managerStorePath(home: string = homedir(), dshHome?: string): string {
  const root = (dshHome ?? process.env.DSH_HOME ?? '').trim() || join(home, '.dsh')
  return join(root, 'copree-perch', 'instances.json')
}

/** 新接入实例的键：按平台 AI 编号生成，同一只 AI 的键保持不变。 */
export function instanceKeyForAgent(agentId: number): string {
  return `copree-perch-${agentId}`
}

/** 新实例的默认配置，与 Config schema 的默认值保持一致。 */
export function defaultManagedInstance(key: string, baseUrl: string, token: string): ManagedInstanceConfig {
  return {
    key,
    baseUrl: normalizeCopreeBaseUrl(baseUrl),
    token: token.trim(),
    landing: 'per-frame',
    memory: 'platform',
    ringEnabled: true,
    presetId: '',
    sessionId: '',
    workspaceMode: 'dedicated',
    workspaceRoot: '',
    defaultCwd: '',
    workspaceTitle: '',
    pollIntervalMs: 2000,
    toolRefreshMs: 60_000,
  }
}

/** 把实例配置转换为运行时 Config（pluginKey 取实例键）。 */
export function toRuntimeConfig(instance: ManagedInstanceConfig): Config {
  return {
    pluginKey: instance.key,
    baseUrl: instance.baseUrl,
    token: instance.token,
    dataDir: instance.dataDir ?? '',
    pollIntervalMs: instance.pollIntervalMs,
    ringEnabled: instance.ringEnabled,
    presetId: instance.presetId,
    landing: instance.landing,
    sessionId: instance.sessionId,
    memory: instance.memory,
    workspaceMode: instance.workspaceMode,
    workspaceRoot: instance.workspaceRoot,
    defaultCwd: instance.defaultCwd,
    workspaceTitle: instance.workspaceTitle,
    toolRefreshMs: instance.toolRefreshMs,
  }
}

/** 从旧版单实例 Cordis 配置构造首条记录，用于升级迁移。 */
export function instanceFromLegacyConfig(config: Config, home: string): ManagedInstanceConfig {
  const key = (config.pluginKey ?? '').trim() || 'copree-perch'
  const resolved = resolveConfig({ ...config, pluginKey: key }, home)
  return {
    key,
    baseUrl: resolved.baseUrl,
    token: resolved.token,
    landing: resolved.landing,
    memory: resolved.memory,
    ringEnabled: resolved.ringEnabled,
    presetId: resolved.presetId,
    sessionId: resolved.sessionId,
    workspaceMode: resolved.workspaceMode,
    workspaceRoot: config.workspaceRoot.trim(),
    defaultCwd: config.defaultCwd.trim(),
    workspaceTitle: resolved.workspaceTitle,
    pollIntervalMs: resolved.pollIntervalMs,
    toolRefreshMs: resolved.toolRefreshMs,
    ...(config.dataDir.trim() === '' ? {} : { dataDir: resolved.dataDir }),
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function optionalString(value: unknown): string | undefined | null {
  if (value === undefined) return undefined
  if (typeof value !== 'string') return null
  return value
}

function optionalNumber(value: unknown): number | undefined | null {
  if (value === undefined) return undefined
  if (typeof value !== 'number' || !Number.isFinite(value)) return null
  return value
}

/** 校验单条实例配置；非法返回 null，读取方据此拒绝整份配置。 */
export function parseManagedInstance(raw: unknown): ManagedInstanceConfig | null {
  if (!isRecord(raw)) return null
  if (typeof raw.key !== 'string' || !KEY_PATTERN.test(raw.key)) return null
  if (typeof raw.token !== 'string' || raw.token.trim() === '') return null
  if (typeof raw.baseUrl !== 'string' || raw.baseUrl.trim() === '') return null
  if (raw.landing !== 'per-frame' && raw.landing !== 'single') return null
  if (raw.memory !== 'platform' && raw.memory !== 'local') return null
  if (raw.workspaceMode !== 'dedicated' && raw.workspaceMode !== 'default') return null
  if (typeof raw.ringEnabled !== 'boolean') return null

  const { presetId, sessionId, workspaceRoot, defaultCwd, workspaceTitle } = raw
  if (
    typeof presetId !== 'string'
    || typeof sessionId !== 'string'
    || typeof workspaceRoot !== 'string'
    || typeof defaultCwd !== 'string'
    || typeof workspaceTitle !== 'string'
  ) {
    return null
  }
  const { pollIntervalMs, toolRefreshMs } = raw
  if (
    typeof pollIntervalMs !== 'number' || !Number.isFinite(pollIntervalMs)
    || typeof toolRefreshMs !== 'number' || !Number.isFinite(toolRefreshMs)
  ) {
    return null
  }

  const dataDir = optionalString(raw.dataDir)
  const agentId = optionalNumber(raw.agentId)
  const endpointId = optionalNumber(raw.endpointId)
  const agentName = optionalString(raw.agentName)
  if (dataDir === null || agentId === null || endpointId === null || agentName === null) return null

  const baseUrl = normalizeCopreeBaseUrl(raw.baseUrl)
  if (baseUrl === '') return null
  try {
    const parsed = new URL(baseUrl)
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null
    if (parsed.username !== '' || parsed.password !== '') return null
  } catch {
    return null
  }

  return {
    key: raw.key,
    baseUrl,
    token: raw.token.trim(),
    landing: raw.landing,
    memory: raw.memory,
    ringEnabled: raw.ringEnabled,
    presetId,
    sessionId,
    workspaceMode: raw.workspaceMode,
    workspaceRoot,
    defaultCwd,
    workspaceTitle,
    pollIntervalMs,
    toolRefreshMs,
    ...(dataDir === undefined || dataDir === '' ? {} : { dataDir }),
    ...(agentId === undefined ? {} : { agentId }),
    ...(endpointId === undefined ? {} : { endpointId }),
    ...(agentName === undefined || agentName === '' ? {} : { agentName }),
  }
}

/** 校验整份管理器配置；非法返回 null。 */
export function parseManagedStore(raw: unknown): ManagedStoreFile | null {
  if (!isRecord(raw) || raw.version !== MANAGED_STORE_VERSION || !Array.isArray(raw.instances)) return null
  const instances: ManagedInstanceConfig[] = []
  const seen = new Set<string>()
  for (const item of raw.instances) {
    const parsed = parseManagedInstance(item)
    if (parsed === null || seen.has(parsed.key)) return null
    seen.add(parsed.key)
    instances.push(parsed)
  }
  return { version: MANAGED_STORE_VERSION, instances }
}

export function serializeManagedStore(instances: ManagedInstanceConfig[]): string {
  const store: ManagedStoreFile = { version: MANAGED_STORE_VERSION, instances }
  return JSON.stringify(store, null, 2) + '\n'
}

/** 读取管理器配置。文件不存在时返回空清单；无法解析时改名留证后按空清单启动。 */
export async function readManagedStore(path: string): Promise<ManagedInstanceConfig[]> {
  let text: string
  try {
    text = await readFile(path, 'utf8')
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return []
    throw error
  }
  let raw: unknown = null
  try {
    raw = JSON.parse(text)
  } catch {
    raw = null
  }
  const parsed = parseManagedStore(raw)
  if (parsed !== null) return parsed.instances
  const backup = `${path}.corrupt-${Date.now()}`
  try { await rename(path, backup) } catch { /* 备份失败不阻塞启动 */ }
  return []
}

/** 原子写入管理器配置，权限固定为 0600。 */
export async function writeManagedStore(path: string, instances: ManagedInstanceConfig[]): Promise<void> {
  await mkdir(dirname(path), { recursive: true, mode: 0o700 })
  const temp = `${path}.${process.pid}.tmp`
  await writeFile(temp, serializeManagedStore(instances), { encoding: 'utf8', mode: 0o600 })
  await chmod(temp, 0o600)
  await rename(temp, path)
}

export type CopreeBaseUrlResult =
  | { ok: true; baseUrl: string }
  | { ok: false; reason: string }

/** 校验并归一一个 Copree 地址；接受后端根地址或外驻页面给出的 MCP 地址。 */
export function validateCopreeBaseUrl(raw: string): CopreeBaseUrlResult {
  const baseUrl = normalizeCopreeBaseUrl(raw)
  if (baseUrl === '') return { ok: false, reason: 'Copree 地址格式不正确' }
  try {
    const parsed = new URL(baseUrl)
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return { ok: false, reason: 'Copree 地址必须使用 http 或 https' }
    }
    if (parsed.username !== '' || parsed.password !== '') {
      return { ok: false, reason: 'Copree 地址不能包含用户名或密码' }
    }
  } catch {
    return { ok: false, reason: 'Copree 地址格式不正确' }
  }
  return { ok: true, baseUrl }
}

/** 校验面板提交的新增接入请求：地址可省略（用统一地址），也可粘贴外驻 MCP 地址。 */
export function parseAddInstanceRequest(body: unknown, defaultBaseUrl: string): AddRequestResult {
  if (!isRecord(body)) return { ok: false, reason: '请求体必须是一个对象' }
  const token = typeof body.token === 'string' ? body.token.trim() : ''
  if (token === '') return { ok: false, reason: '缺少外驻令牌' }
  if (token.length > 256) return { ok: false, reason: '外驻令牌过长' }
  if (body.baseUrl !== undefined && typeof body.baseUrl !== 'string') {
    return { ok: false, reason: 'Copree 地址格式不正确' }
  }
  const rawBase = typeof body.baseUrl === 'string' ? body.baseUrl.trim() : ''
  const validated = validateCopreeBaseUrl(rawBase === '' ? defaultBaseUrl : rawBase)
  if (!validated.ok) return validated
  if (body.presetId !== undefined && typeof body.presetId !== 'string') {
    return { ok: false, reason: '模式必须是字符串' }
  }
  if (body.workspaceTitle !== undefined && typeof body.workspaceTitle !== 'string') {
    return { ok: false, reason: '工作区名称必须是字符串' }
  }
  const presetId = typeof body.presetId === 'string' ? body.presetId.trim() : ''
  if (presetId.length > 120) return { ok: false, reason: '模式标识过长' }
  const workspaceTitle = typeof body.workspaceTitle === 'string' ? body.workspaceTitle.trim() : ''
  if (workspaceTitle.length > 80) return { ok: false, reason: '工作区名称过长（最多 80 字）' }
  return { ok: true, baseUrl: validated.baseUrl, token, presetId, workspaceTitle }
}

/** 管理器级设置：统一 Copree 地址（所有新接入实例与未单独配置地址的实例共用）。 */
export interface ManagerSettings {
  baseUrl: string
}

/** 管理器设置路径：`{DSH_HOME}/copree-perch/settings.json`。 */
export function managerSettingsPath(home: string = homedir(), dshHome?: string): string {
  const root = (dshHome ?? process.env.DSH_HOME ?? '').trim() || join(home, '.dsh')
  return join(root, 'copree-perch', 'settings.json')
}

export function parseManagerSettings(raw: unknown): ManagerSettings | null {
  if (!isRecord(raw) || typeof raw.baseUrl !== 'string') return null
  const validated = validateCopreeBaseUrl(raw.baseUrl)
  return validated.ok ? { baseUrl: validated.baseUrl } : null
}

export function serializeManagerSettings(settings: ManagerSettings): string {
  return JSON.stringify({ baseUrl: settings.baseUrl }, null, 2) + '\n'
}

/** 读取管理器设置；没有文件或内容非法时返回 null（由调用方回退到 Cordis 配置）。 */
export async function readManagerSettings(path: string): Promise<ManagerSettings | null> {
  let text: string
  try {
    text = await readFile(path, 'utf8')
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return null
    throw error
  }
  let raw: unknown = null
  try {
    raw = JSON.parse(text)
  } catch {
    raw = null
  }
  return parseManagerSettings(raw)
}

/** 原子写入管理器设置，权限固定为 0600。 */
export async function writeManagerSettings(path: string, settings: ManagerSettings): Promise<void> {
  await mkdir(dirname(path), { recursive: true, mode: 0o700 })
  const temp = `${path}.${process.pid}.tmp`
  await writeFile(temp, serializeManagerSettings(settings), { encoding: 'utf8', mode: 0o600 })
  await chmod(temp, 0o600)
  await rename(temp, path)
}

/** 同一只 AI、同一个外驻或同一令牌只允许接入一次。 */
export function findDuplicateInstance(
  instances: readonly ManagedInstanceConfig[],
  candidate: { token: string; agentId?: number; endpointId?: number },
): ManagedInstanceConfig | undefined {
  const token = candidate.token.trim()
  return instances.find((item) => (
    item.token === token
    || (candidate.agentId !== undefined && item.agentId === candidate.agentId)
    || (candidate.endpointId !== undefined && item.endpointId === candidate.endpointId)
  ))
}

/** 落点字段：单会话落点与它使用的会话 id，管理器配置与运行时状态共用这一份。 */
export interface InstanceLandingChange {
  landing: ManagedInstanceConfig['landing']
  sessionId: string
}

/** 把落点变更写入一条实例配置；返回新对象，不修改入参。 */
export function withInstanceLanding(
  instance: ManagedInstanceConfig,
  change: InstanceLandingChange,
): ManagedInstanceConfig {
  return { ...instance, landing: change.landing, sessionId: change.sessionId }
}

/**
 * 把落点变更持久化到管理器配置。
 *
 * 读改写由调用方串行保证：管理器所有写操作经 withMutation 排队，同一时刻只有一个
 * 调用会在此读写文件。实例不在配置里时抛错，由面板请求返回 500 并保持运行时原值。
 */
export async function persistInstanceLanding(
  path: string,
  key: string,
  change: InstanceLandingChange,
): Promise<void> {
  const instances = await readManagedStore(path)
  const index = instances.findIndex((item) => item.key === key)
  if (index < 0) throw new Error(`实例 ${key} 不在管理器配置中`)
  const next = instances.map((item, at) => at === index ? withInstanceLanding(item, change) : item)
  await writeManagedStore(path, next)
}

/** 校验删除请求：只接受实例键。 */
export function parseRemoveInstanceRequest(body: unknown): { key: string } | null {
  if (!isRecord(body) || typeof body.key !== 'string') return null
  const key = body.key.trim()
  if (!KEY_PATTERN.test(key)) return null
  return { key }
}

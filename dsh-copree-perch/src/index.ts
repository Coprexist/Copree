// SPDX-License-Identifier: MIT
/**
 * dsh-copree-perch —— 栖木宿主插件入口（单实例管理器）。
 *
 * 一个 Cordis 条目管理多只 AI：实例配置保存在插件自有 JSON（0600），面板通过宿主端点
 * 添加与移除实例；每只 AI 拥有独立的 EventLoop、响铃与四个端点，新增实例不需要修改
 * cordis.patch.yml，也不需要重启 dsh-web。
 *
 * 浏览器不持有令牌：新增接入只向宿主提交 Copree 地址与外驻令牌，响应与台账只返回身份
 * 与运行状态。旧版单实例 Cordis 配置在首次启动时自动迁入管理器；pluginKey 不是默认键的
 * 旧条目不再自行启动，避免同一只 AI 被两份循环处理。
 */
import os from 'node:os'
import type { ServerResponse } from 'node:http'
import type { Config } from './config.ts'
import { Config as ConfigSchema } from './config.ts'
import { normalizeBaseUrl, resolveConfig } from './paths.ts'
import { ProfileClient } from './platform/profile.ts'
import type { AgentProfile } from './platform/profile.ts'
import { listInstances, removeInstanceRecord } from './instances.ts'
import { summaryOfSession } from './sessions.ts'
import { SESSION_LIST_UNAVAILABLE } from './copy.ts'
import { PerchRuntime } from './runtime.ts'
import type { HostContextLike } from './runtime.ts'
import { readJsonBody, writeJson } from './http.ts'
import {
  defaultManagedInstance,
  findDuplicateInstance,
  instanceFromLegacyConfig,
  instanceKeyForAgent,
  managerStorePath,
  parseAddInstanceRequest,
  parseRemoveInstanceRequest,
  persistInstanceLanding,
  readManagedStore,
  toRuntimeConfig,
  writeManagedStore,
} from './managed.ts'
import type { ManagedInstanceConfig } from './managed.ts'

export const name = 'dsh-copree-perch'

/** 需要的宿主服务：会话、代理、工作区与 HTTP 载体。 */
export const inject = ['sessionController', 'agents', 'webServer', 'workspaceRegistry']

export { ConfigSchema as Config }

const DEFAULT_BASE_URL = 'http://127.0.0.1:5228'
const SESSION_ROUTE = '/copree-perch/sessions'
const INSTANCES_ROUTE = '/copree-perch/instances'

function reasonOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

function isJsonRequest(req: unknown): boolean {
  const headers = (req as { headers?: Record<string, string | string[] | undefined> }).headers
  const raw = headers?.['content-type']
  const value = Array.isArray(raw) ? raw[0] : raw
  return (String(value ?? '').split(';').at(0) ?? '').trim().toLowerCase() === 'application/json'
}

export function apply(ctx: HostContextLike, config: Config): void {
  const log = ctx.logger('copree-perch-manager')
  const entry = resolveConfig(config, os.homedir())

  // 旧版多实例条目（pluginKey 不是默认键）由管理器接管，不再单独启动。
  const entryKey = (config.pluginKey ?? '').trim() || 'copree-perch'
  if (entryKey !== 'copree-perch') {
    log.info(`条目 ${entryKey} 由管理器接管，不再单独启动。`)
    return
  }

  const baseUrl = normalizeBaseUrl(config.baseUrl.trim() || DEFAULT_BASE_URL)
  const storePath = managerStorePath(os.homedir())
  const runtimes = new Map<string, PerchRuntime>()
  let disposed = false
  // 管理写操作串行执行：并发添加与删除不会互相覆盖配置或留下半启动实例。
  let mutationTail: Promise<void> = Promise.resolve()
  const withMutation = <T>(task: () => Promise<T>): Promise<T> => {
    const run = mutationTail.then(task, task)
    mutationTail = run.then(() => undefined, () => undefined)
    return run
  }

  ctx.effect(() => ctx.logger.exporter({
    levels: { default: 2 },
    export: (message: { name: string; args: unknown[] }) => {
      if (!message.name.startsWith('copree-perch')) return
      const text = message.args
        .map((arg) => (typeof arg === 'string' ? arg : JSON.stringify(arg)))
        .join(' ')
      process.stdout.write(`[${message.name}] ${text}\n`)
    },
  }), 'copree-perch: console log')

  const createRuntime = (instance: ManagedInstanceConfig): PerchRuntime => new PerchRuntime(
    ctx,
    toRuntimeConfig(instance),
    ctx.logger(instance.key),
    {
      agentId: instance.agentId,
      endpointId: instance.endpointId,
      agentName: instance.agentName,
    },
    {
      // 与增删实例共用一条串行队列：落点回写不会覆盖同时进行的实例增删。
      persistConfig: (change) => withMutation(
        () => persistInstanceLanding(storePath, instance.key, change),
      ),
    },
  )

  const startInstance = async (instance: ManagedInstanceConfig): Promise<PerchRuntime> => {
    const runtime = createRuntime(instance)
    runtimes.set(instance.key, runtime)
    try {
      await runtime.start()
    } catch (error) {
      runtimes.delete(instance.key)
      await runtime.stop().catch(() => undefined)
      throw error
    }
    return runtime
  }

  /** 启动初始化：读取配置、迁移旧单实例配置、恢复实例并清理过期台账。 */
  const ready = (async (): Promise<void> => {
    let instances = await readManagedStore(storePath)
    if (instances.length === 0 && entry.token.length > 0) {
      const migrated = instanceFromLegacyConfig(config, os.homedir())
      const record = (await listInstances()).find((item) => item.key === migrated.key)
      if (record !== undefined) {
        if (record.agentId !== undefined) migrated.agentId = record.agentId
        if (record.endpointId !== undefined) migrated.endpointId = record.endpointId
        if (record.agentName !== undefined) migrated.agentName = record.agentName
      }
      instances = [migrated]
      await writeManagedStore(storePath, instances)
      log.info(`旧条目配置已迁入管理器：${migrated.key}`)
    } else if (instances.length > 0 && entry.token.length > 0) {
      log.info('管理器配置已存在，忽略 Cordis 配置中的旧 token 字段。')
    }
    for (const instance of instances) {
      if (disposed) return
      try {
        await startInstance(instance)
      } catch (error) {
        log.error(`恢复实例 ${instance.key} 失败：${reasonOf(error)}`)
      }
    }
    const active = new Set(instances.map((item) => item.key))
    const stale = (await listInstances()).filter((item) => !active.has(item.key))
    await Promise.all(stale.map((item) => removeInstanceRecord(item.key)))
  })().catch((error: unknown) => {
    log.error(`管理器初始化失败：${reasonOf(error)}`)
  })

  const handleAdd = (req: unknown, res: ServerResponse): Promise<void> => withMutation(async () => {
    await ready
    if (!isJsonRequest(req)) {
      writeJson(res, 415, { ok: false, reason: '请求体必须使用 application/json' })
      return
    }
    let body: unknown
    try {
      body = await readJsonBody(req)
    } catch {
      writeJson(res, 400, { ok: false, reason: '请求体不是合法 JSON' })
      return
    }
    const parsed = parseAddInstanceRequest(body, baseUrl)
    if (!parsed.ok) {
      writeJson(res, 400, { ok: false, reason: parsed.reason })
      return
    }
    const instances = await readManagedStore(storePath)
    let profile: AgentProfile
    try {
      profile = await new ProfileClient({ baseUrl: parsed.baseUrl, token: parsed.token }).fetch()
    } catch (error) {
      const message = reasonOf(error)
      const rejected = /HTTP (401|403)\b/.test(message)
      writeJson(res, rejected ? 401 : 502, {
        ok: false,
        reason: rejected ? '外驻令牌无效或已撤销' : `无法连接 Copree 服务：${message}`,
      })
      return
    }
    const duplicate = findDuplicateInstance(instances, {
      token: parsed.token,
      agentId: profile.identity.id,
      endpointId: profile.endpoint.id,
    })
    if (duplicate !== undefined) {
      writeJson(res, 409, {
        ok: false,
        reason: `这只 AI 已接入栖木（${duplicate.agentName ?? duplicate.key}）。需要更换令牌时，先移除该实例再重新添加。`,
      })
      return
    }
    const key = instanceKeyForAgent(profile.identity.id)
    const instance: ManagedInstanceConfig = {
      ...defaultManagedInstance(key, parsed.baseUrl, parsed.token),
      agentId: profile.identity.id,
      endpointId: profile.endpoint.id,
      agentName: profile.identity.name,
    }
    const next = [...instances, instance]
    try {
      await writeManagedStore(storePath, next)
      await startInstance(instance)
    } catch (error) {
      try { await writeManagedStore(storePath, instances) } catch { /* 保留原错误并上报 */ }
      const failed = runtimes.get(key)
      if (failed !== undefined) {
        runtimes.delete(key)
        await failed.stop().catch(() => undefined)
      }
      writeJson(res, 500, { ok: false, reason: `保存实例失败：${reasonOf(error)}` })
      return
    }
    log.info(`实例已添加：key=${key} agent=${profile.identity.id} endpoint=${profile.endpoint.id}`)
    writeJson(res, 201, { ok: true, key })
  })

  const handleRemove = (req: unknown, res: ServerResponse): Promise<void> => withMutation(async () => {
    await ready
    if (!isJsonRequest(req)) {
      writeJson(res, 415, { ok: false, reason: '请求体必须使用 application/json' })
      return
    }
    let body: unknown
    try {
      body = await readJsonBody(req)
    } catch {
      writeJson(res, 400, { ok: false, reason: '请求体不是合法 JSON' })
      return
    }
    const parsed = parseRemoveInstanceRequest(body)
    if (parsed === null) {
      writeJson(res, 400, { ok: false, reason: '缺少有效的实例标识' })
      return
    }
    const instances = await readManagedStore(storePath)
    if (!instances.some((item) => item.key === parsed.key)) {
      writeJson(res, 404, { ok: false, reason: '实例不存在' })
      return
    }
    const next = instances.filter((item) => item.key !== parsed.key)
    try {
      await writeManagedStore(storePath, next)
    } catch (error) {
      writeJson(res, 500, { ok: false, reason: `保存实例配置失败：${reasonOf(error)}` })
      return
    }
    const runtime = runtimes.get(parsed.key)
    if (runtime !== undefined) {
      runtimes.delete(parsed.key)
      await runtime.stop().catch((error: unknown) => {
        log.warn(`停止实例 ${parsed.key} 失败：${reasonOf(error)}`)
      })
    } else {
      await removeInstanceRecord(parsed.key)
    }
    log.info(`实例已移除：key=${parsed.key}（数据目录保留）`)
    writeJson(res, 200, { ok: true })
  })

  ctx.effect(() => ctx.webServer.register({
    kind: 'exact',
    path: INSTANCES_ROUTE,
    handler: (req: unknown, res: ServerResponse) => {
      const method = (req as { method?: string }).method ?? 'GET'
      if (method === 'GET') {
        void (async () => {
          await ready
          writeJson(res, 200, { instances: await listInstances() })
        })()
        return
      }
      if (method === 'POST') { void handleAdd(req, res); return }
      if (method === 'DELETE') { void handleRemove(req, res); return }
      writeJson(res, 405, { ok: false, reason: '只支持 GET、POST 与 DELETE' })
    },
  }), 'copree-perch: instances route')

  ctx.effect(() => ctx.webServer.register({
    kind: 'exact',
    path: SESSION_ROUTE,
    handler: async (_req: unknown, res: ServerResponse) => {
      const controller = ctx.sessionController
      if (controller === undefined || typeof controller.list !== 'function') {
        writeJson(res, 501, { ok: false, reason: SESSION_LIST_UNAVAILABLE })
        return
      }
      try {
        const items = (await controller.list({})).items
          .map(summaryOfSession)
          .filter((item) => item !== undefined)
        writeJson(res, 200, { sessions: items })
      } catch (error) {
        writeJson(res, 500, { ok: false, reason: reasonOf(error) })
      }
    },
  }), 'copree-perch: sessions route')

  ctx.effect(() => () => {
    disposed = true
    for (const runtime of runtimes.values()) void runtime.stop()
    runtimes.clear()
  }, 'copree-perch: runtimes')

  log.info(`管理器启动：配置 ${storePath}`)
}

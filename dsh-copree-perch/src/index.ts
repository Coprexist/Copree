// SPDX-License-Identifier: MIT
/**
 * dsh-copree-perch —— 栖木，宿主插件入口。
 *
 * 用 Copree「外驻」（agent endpoint）长期令牌接 MCP 工具面，按游标取事件，
 * 每帧一个会话（`per-frame`）或全部一个会话（`single`），模型通过 `copree_*`
 * 工具行动；处理完一条才写 `next_cursor`。
 *
 * 这里只做装配：配置解析、依赖、生命周期、HTTP 端点（状态 JSON、面板、落点写入、实例台账）。
 * 事件循环在 core/loop.ts，落点在 core/landing.ts，投递在 core/delivery.ts，
 * 工具面在 tools/catalog.ts。
 *
 * 宿主类型用本地最小接口描述（不 import DSH 内部包）：插件是 peer 依赖的消费者，
 * 不把宿主的实现类型拖进自己的编译单元。
 */
import os from 'node:os'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import type { ServerResponse } from 'node:http'
import type { Config } from './config.ts'
import { Config as ConfigSchema } from './config.ts'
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
import { listInstances, recordInstance } from './instances.ts'
import { summaryOfSession } from './sessions.ts'
import { SESSION_LIST_UNAVAILABLE } from './copy.ts'
import type { PerchSnapshot } from './types.ts'

export const name = 'dsh-copree-perch'

/** 会话列表端点：全局一条（会话归宿主所有，不分实例），面板「使用已有会话」用它。 */
const SESSION_ROUTE = '/copree-perch/sessions'

/**
 * 需要的宿主服务：
 * - sessionController —— 建/恢复帧会话；
 * - agents           —— 取 live agent；
 * - workspaceRegistry —— 一只 AI 一个工作区，会话要挂进去才在侧边栏可见；
 * - webServer        —— 状态与面板端点。
 */
export const inject = ['sessionController', 'agents', 'webServer', 'workspaceRegistry']

export { ConfigSchema as Config }

const MAX_EVENTS_PER_FETCH = 50
const MAX_RETRIES = 2

/** 写一段 JSON 回包；两个路由共用，别各自拼一遍头。 */
function writeJson(res: ServerResponse, status: number, body: unknown): void {
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  })
  res.end(JSON.stringify(body, null, 2))
}


/** 头像上限与平台一致（默认 10MB）；读超了直接断开，不把整段吞进内存。 */
const AVATAR_MAX_BYTES = 10 * 1024 * 1024

/** 读原始字节（上传用）：与 readJsonBody 分开，不解析、不拼字符串。 */
async function readRawBody(req: unknown, limit: number): Promise<Buffer> {
  const request = req as {
    on?: (event: 'data' | 'end' | 'error', handler: (chunk?: unknown) => void) => void
    destroy?: () => void
  }
  if (typeof request.on !== 'function') throw new Error('请求体不可读')
  const chunks: Buffer[] = []
  let size = 0
  return await new Promise<Buffer>((resolve, reject) => {
    request.on?.('data', (chunk) => {
      const buffer = Buffer.from(chunk as Buffer)
      size += buffer.byteLength
      if (size > limit) {
        request.destroy?.()
        reject(new Error('文件太大'))
        return
      }
      chunks.push(buffer)
    })
    request.on?.('error', (error) => {
      reject(error instanceof Error ? error : new Error(String(error)))
    })
    request.on?.('end', () => { resolve(Buffer.concat(chunks)) })
  })
}

/**
 * 读请求体并当作 JSON 解析。空体返回 undefined（调用方按「没带东西」处理）。
 *
 * DSH 的 webServer 只给原生 ServerResponse，请求侧是 node 的 IncomingMessage 形状；
 * 这里按事件流读，不引框架。
 */
async function readJsonBody(req: unknown): Promise<unknown> {
  const request = req as {
    on?: (event: 'data' | 'end' | 'error', handler: (chunk?: unknown) => void) => void
  }
  if (typeof request.on !== 'function') return undefined
  const chunks: Buffer[] = []
  return await new Promise<unknown>((resolve, reject) => {
    request.on?.('data', (chunk) => { chunks.push(Buffer.from(chunk as Buffer)) })
    request.on?.('error', (error) => { reject(error instanceof Error ? error : new Error(String(error))) })
    request.on?.('end', () => {
      const text = Buffer.concat(chunks).toString('utf8')
      if (text.trim() === '') { resolve(undefined); return }
      try {
        resolve(JSON.parse(text))
      } catch (error) {
        reject(error instanceof Error ? error : new Error(String(error)))
      }
    })
  })
}

interface LoggerLike {
  info: (message: string) => void
  warn: (message: string) => void
  error: (message: string) => void
}

interface LoggerFactory {
  (name: string): LoggerLike
  exporter: (options: {
    levels: { default: number }
    export: (message: { name: string; args: unknown[] }) => void
  }) => () => void
}

interface HostContextLike {
  logger: LoggerFactory
  effect: (fn: () => (() => void) | undefined, label?: string) => () => void
  on: (name: string, listener: (...args: never[]) => void) => () => void
  agents: { get: (sessionId: string) => unknown }
  sessionController: {
    create: (request: { cwd?: string; agentPreset?: string }) => Promise<{ sessionId: string; agentPreset?: string }>
    resolveAgent: (sessionId: string) => Promise<unknown>
    /** 列会话：面板「使用已有会话」下拉用；老版本 DSH 没有这个方法。 */
    list?: (query: Record<string, unknown>) => Promise<{ items: unknown[] }>
  }
  webServer: {
    register: (options: {
      kind: 'exact'
      path: string
      handler: (req: unknown, res: ServerResponse) => void
    }) => () => void
  }
  workspaceRegistry: {
    create: (path: string, title?: string) => Promise<unknown>
  }
}

/**
 * 头像一律换成同源代理路径：`/<key>/avatar?file=…`。
 *
 * 两条硬约束，都是真机踩出来的：
 * 1. 面板可能经 SSH 端口转发访问（浏览器在用户自己的电脑上），任何
 *    `127.0.0.1:<后端端口>` 的地址到那边指向的是**用户自己的电脑**，必然失败；
 * 2. `baseUrl` 是宿主连平台的地址，不是浏览器能访问的地址——两件事不能共用一个字段。
 *
 * 同时把 `baseUrl` 留空：旧版客户端的拼法是 `baseUrl + url`，空串拼相对路径仍是同源，
 * 于是面板即使还跑着旧代码也能显示头像。代理路径不以 `/download-avatar/` 出现，
 * 新版客户端会原样放行，两代代码不会互相打架。
 */
function withProxyAvatar(snapshot: PerchSnapshot, key: string): PerchSnapshot {
  const url = snapshot.agentAvatarUrl
  const marker = '/download-avatar/'
  const at = url === undefined ? -1 : url.indexOf(marker)
  if (url === undefined || at < 0) return { ...snapshot, baseUrl: '' }
  const filename = url.slice(at + marker.length)
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(filename)) return { ...snapshot, baseUrl: '' }
  // 版本参数跟着头像 etag 走：换头像 URL 就变，浏览器缓存与「坏地址黑名单」
  // 都会自然失效——不必再给黑名单另做一套版本迁移。
  const version = snapshot.agentAvatarVersion ?? ''
  const query = `file=${encodeURIComponent(filename)}${version === '' ? '' : '&v=' + encodeURIComponent(version)}`
  return {
    ...snapshot,
    baseUrl: '',
    agentAvatarUrl: `/${key}/avatar?${query}`,
  }
}

/** 按扩展名给缓存文件定 content-type（不信任上游头，落盘后只剩这个名字）。 */
function typeOfFilename(filename: string): string {
  const ext = filename.slice(filename.lastIndexOf('.') + 1).toLowerCase()
  if (ext === 'png') return 'image/png'
  if (ext === 'webp') return 'image/webp'
  if (ext === 'gif') return 'image/gif'
  return 'image/jpeg'
}

/** 未初始化时的快照：字段齐全，值说明「还没起来」。 */
function emptySnapshot(
  config: ReturnType<typeof resolveConfig>,
  statePath: string,
): PerchSnapshot {
  return {
    enabled: config.token.length > 0,
    starting: config.token.length > 0,
    // 浏览器用不到平台地址：头像走同源代理（见 withProxyAvatar）。
    // 留空还能让旧版客户端的「baseUrl + url」拼出来仍是同源相对路径。
    baseUrl: '',
    landing: config.landing,
    memory: config.memory,
    // 还没起来：显示配置里那条（空 = 新建），面板据此画出「新建会话」被选中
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

export function apply(ctx: HostContextLike, config: Config): void {
  const resolved = resolveConfig(config, os.homedir())
  // 一个实例一个 key：日志名与路由都按它分，多个实例才能并存。
  const key = resolved.pluginKey
  const log = ctx.logger(key)
  const statusPath = `/${key}/status`
  const panelPath = `/${key}/panel`
  const configPath = `/${key}/config`
  const avatarPath = `/${key}/avatar`
  const store = new StateStore(resolved.dataDir)
  // 头像上传也走平台：浏览器不碰令牌，宿主用同一把令牌转发。
  // 与事件循环里那个 ProfileClient 同源（同一个 baseUrl/token），只是不依赖循环是否就绪。
  const avatarClient = new ProfileClient({ baseUrl: resolved.baseUrl, token: resolved.token })
  // 落点对象在事件循环的 effect 里建，写接口要能改它：用引用传出去，不把整个循环重建成
  let landingsRef: Landings | undefined

  // dsh-web 默认只把 Cordis 日志收进内存缓冲，不落到 stdout。插件自己装一个
  // 只认本实例 key 的 exporter，启动/会话/事件/游标就都能在
  // journalctl -u dsh-web 里看到；多个实例日志按 key 区分。
  ctx.effect(() => ctx.logger.exporter({
    levels: { default: 2 },
    export: (message: { name: string; args: unknown[] }) => {
      if (message.name !== key) return
      const text = message.args
        .map((arg) => (typeof arg === 'string' ? arg : JSON.stringify(arg)))
        .join(' ')
      process.stdout.write(`[${key}] ${text}\n`)
    },
  }), `${key}: console log`)

  let loop: EventLoop | undefined
  let ring: RingClient | undefined

  const snapshot = (): PerchSnapshot => {
    const fallback = emptySnapshot(resolved, store.agentPath)
    if (loop === undefined) return withProxyAvatar(fallback, key)
    return withProxyAvatar({
      enabled: resolved.token.length > 0,
      baseUrl: '',
      presetId: resolved.presetId,
      ring: ring?.status ?? (resolved.ringEnabled ? 'off' : 'disabled'),
      ...(ring?.lastFrameAtIso === undefined ? {} : { ringLastFrameAt: ring.lastFrameAtIso }),
      ...(ring?.lastErrorText === undefined ? {} : { ringLastError: ring.lastErrorText }),
      statePath: store.agentPath,
      ...loop.snapshot(),
    }, key)
  }

  ctx.effect(() => {
    if (resolved.token.length === 0) {
      log.warn('未配置外驻令牌（token），插件不启动：事件循环与响铃都不会起来。')
      return () => undefined
    }

    const mcp = new McpClient({
      baseUrl: resolved.baseUrl,
      token: resolved.token,
      log: (message) => log.info(message),
    })
    const deliverer = new Deliverer({
      agents: ctx.agents as never,
      sessionController: ctx.sessionController as never,
    }, (message) => log.info(message))
    // 「我在跑谁」：面板要显示中文名与所在群，靠它从平台取
    const profile = new ProfileClient({ baseUrl: resolved.baseUrl, token: resolved.token })
    // 状态回传与工具面共用同一把令牌：平台按它认这个外驻，不必再配一套凭证
    const presence = new Presence({
      baseUrl: resolved.baseUrl,
      token: resolved.token,
      log: { warn: (message) => log.warn(message) },
    })
    const landings = new Landings({
      registry: ctx.workspaceRegistry as never,
      sessions: ctx.sessionController as never,
      store,
      mode: resolved.landing,
      memory: resolved.memory,
      presetId: resolved.presetId,
      sessionId: resolved.sessionId,
      workspaceMode: resolved.workspaceMode,
      workspaceRoot: resolved.workspaceRoot,
      defaultCwd: resolved.defaultCwd,
      workspaceTitle: resolved.workspaceTitle,
      log: (message) => log.info(message),
    })
    landingsRef = landings

    ring = resolved.ringEnabled
      ? new RingClient({
          baseUrl: resolved.baseUrl,
          token: resolved.token,
          log: (message) => log.info(message),
          onRing: (frame) => loop?.handleRing(frame),
        })
      : undefined

    loop = new EventLoop({
      ctx: ctx as never,
      mcp,
      profile,
      ring,
      store,
      landings,
      deliverer,
      presence,
      log,
      presetId: resolved.presetId,
      memory: resolved.memory,
      pollIntervalMs: resolved.pollIntervalMs,
      toolRefreshMs: resolved.toolRefreshMs,
      maxEventsPerFetch: MAX_EVENTS_PER_FETCH,
      maxRetries: MAX_RETRIES,
      allowWakeFrame: resolved.landing === 'per-frame',
    })

    log.info(
      `栖木插件加载：dataDir=${resolved.dataDir} workspaceRoot=${resolved.workspaceRoot} `
      + `preset=${resolved.presetId} landing=${resolved.landing} workspace=${resolved.workspaceMode} memory=${resolved.memory}`,
    )
    // 响铃在事件循环就绪之后再连：首次启动的「跳过历史事件」要先完成，
    // 否则刚到达的新事件会被当成历史一起跳过。
    void loop.start()
      .then((started) => {
        // 等待重试期间被 stop：没有循环可连，也不写实例台账
        if (!started) return
        ring?.start()
        return recordInstance({
          key,
          dataDir: resolved.dataDir,
          statusPath,
          configPath,
          landing: landings.agentState.landing,
          memory: landings.agentState.memory,
          // 台账写生效值：启动后 load() 可能已用状态里的会话覆盖配置默认值
          sessionId: landings.sessionId,
          ...(landings.agentState.agentId === undefined ? {} : { agentId: landings.agentState.agentId }),
          ...(landings.agentState.endpointId === undefined ? {} : { endpointId: landings.agentState.endpointId }),
          ...(landings.agentState.agentName === undefined ? {} : { agentName: landings.agentState.agentName }),
          updatedAt: new Date().toISOString(),
        })
      })
      .catch((error: unknown) => {
        log.error(`栖木启动异常：${error instanceof Error ? error.stack ?? error.message : String(error)}`)
      })

    return () => {
      const current = loop
      loop = undefined
      landingsRef = undefined
      void current?.stop()
      ring = undefined
    }
  }, `${key}: event loop`)

  ctx.effect(() => ctx.webServer.register({
    kind: 'exact',
    path: statusPath,
    handler: (_req: unknown, res: ServerResponse) => {
      const body = JSON.stringify(
        statusPayload(name, snapshot(), {
          tokenConfigured: resolved.token.length > 0,
          presetId: resolved.presetId,
        }),
        null,
        2,
      )
      res.writeHead(200, {
        'Content-Type': 'application/json; charset=utf-8',
        'Cache-Control': 'no-store',
      })
      res.end(body)
    },
  }), `${key}: status route`)

  ctx.effect(() => ctx.webServer.register({
    kind: 'exact',
    path: panelPath,
    handler: (_req: unknown, res: ServerResponse) => {
      res.writeHead(200, {
        'Content-Type': 'text/html; charset=utf-8',
        'Cache-Control': 'no-store',
      })
      res.end(renderPanelHtml(snapshot()))
    },
  }), `${key}: panel route`)

  // 落点写入：面板点保存走这里。只改运行时的落点，不碰 cordis.patch.yml——
  // 那份清单管「装哪几只 AI」，落点管「事件落到哪段会话」，两件事不该互相拖着重启。
  ctx.effect(() => ctx.webServer.register({
    kind: 'exact',
    path: configPath,
    handler: async (req: unknown, res: ServerResponse) => {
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
      const landings = landingsRef
      if (landings === undefined) {
        writeJson(res, 503, { ok: false, reason: '事件循环还没起来' })
        return
      }
      try {
        await landings.reconfigure(parsed.patch)
      } catch (error) {
        writeJson(res, 500, { ok: false, reason: error instanceof Error ? error.message : String(error) })
        return
      }
      log.info(
        '落点切换：landing=' + parsed.patch.mode
        + (parsed.patch.sessionId === '' ? '' : ' sessionId=' + parsed.patch.sessionId),
      )
      writeJson(res, 200, statusPayload(name, snapshot(), {
        tokenConfigured: resolved.token.length > 0,
        presetId: resolved.presetId,
      }))
    },
  }), `${key}: config route`)


  // 换头像：面板点头像 → 选图 → 走这里。浏览器不碰令牌，字节由宿主转发到平台的分片
  // 通道（与网页端同一套校验与重编码），成功后立刻重拉资料，面板下次刷新就换图。
  ctx.effect(() => ctx.webServer.register({
    kind: 'exact',
    path: avatarPath,
    handler: async (req: unknown, res: ServerResponse) => {
      const current = loop
      if (current === undefined) {
        writeJson(res, 503, { ok: false, reason: '事件循环还没起来' })
        return
      }
      const request = req as {
        headers?: Record<string, string | string[] | undefined>
        method?: string
        url?: string
      }
      // 同一条路径兼两个动作：GET 代理取图、POST 上传。
      // 为什么取图也要代理：面板跑在 DSH 域下，平台头像是站内相对路径
      // （/api/fs/download-avatar/…），直连平台端口或落到 DSH 自己的 /api 都拿不到
      // ——浏览器与平台之间的地址差异、令牌，全部由宿主这一层吸收。
      if (request.method === 'GET') {
        let filename = ''
        try {
          filename = new URL(request.url ?? '', 'http://localhost')
            .searchParams.get('file') ?? ''
        } catch {
          filename = ''
        }
        if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(filename)) {
          writeJson(res, 400, { ok: false, reason: '文件名不合法' })
          return
        }
        // 头像落盘缓存：插件自己就是前端的资源端，不该每次回源平台。
        // 文件名带平台的一次性 uuid，换头像必换文件名，所以缓存键用文件名就够。
        const cacheDir = join(resolved.dataDir, 'avatars')
        const cachePath = join(cacheDir, filename)
        try {
          const cached = await readFile(cachePath)
          log.info(`头像：命中本地缓存 ${filename}（${cached.byteLength} 字节）`)
          res.writeHead(200, {
            'content-type': typeOfFilename(filename),
            // 文件名不变内容就不变：可以长缓存，换头像时 URL 会变
            'cache-control': 'public, max-age=604800, immutable',
          })
          res.end(cached)
          return
        } catch {
          // 没缓存：回源取一次，落盘后回
        }
        try {
          const fetched = await avatarClient.fetchAvatarBytes(`/api/fs/download-avatar/${filename}`)
          const bytes = Buffer.from(fetched.bytes)
          await mkdir(cacheDir, { recursive: true })
          await writeFile(cachePath, bytes)
          log.info(`头像：回源并落盘 ${filename}（${bytes.byteLength} 字节）`)
          res.writeHead(200, {
            'content-type': fetched.type,
            'cache-control': 'public, max-age=604800, immutable',
          })
          res.end(bytes)
        } catch (error) {
          writeJson(res, 502, {
            ok: false,
            reason: error instanceof Error ? error.message : String(error),
          })
        }
        return
      }
      const rawType = request.headers?.['content-type']
      const contentType = String(rawType ?? '').split(';')[0]?.trim() ?? ''
      if (!contentType.startsWith('image/')) {
        writeJson(res, 415, { ok: false, reason: '只接受图片（PNG / JPEG / WebP / GIF）' })
        return
      }
      let bytes: Buffer
      try {
        bytes = await readRawBody(req, AVATAR_MAX_BYTES)
      } catch {
        writeJson(res, 413, { ok: false, reason: '图片太大（上限 10MB）' })
        return
      }
      if (bytes.byteLength === 0) {
        writeJson(res, 400, { ok: false, reason: '空文件' })
        return
      }
      try {
        await avatarClient.uploadAvatar(bytes, contentType)
        await current.refreshProfile().catch((error: unknown) => {
          log.warn('换头像后刷新资料失败：' + String(error))
        })
        writeJson(res, 200, { ok: true })
      } catch (error) {
        writeJson(res, 400, {
          ok: false,
          reason: error instanceof Error ? error.message : String(error),
        })
      }
    },
  }), key + ': avatar route')
  // 实例台账入口：面板是包级的，靠它发现这台机器上装了几只栖木。
  // 多实例共存时后注册的会失败，吞掉即可——各实例自己的 /{key}/status 才是实时值。
  ctx.effect(() => {
    try {
      return ctx.webServer.register({
        kind: 'exact',
        path: '/copree-perch/instances',
        handler: async (_req: unknown, res: ServerResponse) => {
          writeJson(res, 200, { instances: await listInstances() })
        },
      })
    } catch (error) {
      log.info('实例聚合入口未注册（可能已由另一实例占用）：' + String(error))
      return () => undefined
    }
  }, `${key}: instances route`)

  // 会话列表：面板「使用已有会话」要能检索 DSH 里现成的会话（标题 + 时间），
  // 而不是让人手抄一串 session id。数据来自宿主自己的 SessionController —— 与
  // Copree 侧的 DSH 会话列表同一个来源，所以两边看到的是同一批会话。
  // 全局路径，多实例时后注册的会失败，与台账入口同理：吞掉即可。
  ctx.effect(() => {
    try {
      return ctx.webServer.register({
        kind: 'exact',
        path: SESSION_ROUTE,
        handler: async (_req: unknown, res: ServerResponse) => {
          const controller = ctx.sessionController
          if (controller === undefined || typeof controller.list !== 'function') {
            writeJson(res, 501, { ok: false, reason: SESSION_LIST_UNAVAILABLE })
            return
          }
          try {
            // 必须走 controller.list(...)：解构成裸函数再调会把 this 弄丢
            // （真机上报过 "Cannot read properties of undefined (reading 'listState')"）
            const items = (await controller.list({})).items
              .map(summaryOfSession)
              .filter((item) => item !== undefined)
            writeJson(res, 200, { sessions: items })
          } catch (error) {
            writeJson(res, 500, {
              ok: false,
              reason: error instanceof Error ? error.message : String(error),
            })
          }
        },
      })
    } catch (error) {
      log.info('会话列表入口未注册（可能已由另一实例占用）：' + String(error))
      return () => undefined
    }
  }, `${key}: sessions route`)

  log.info(`状态端点：${statusPath}；落点写入：${configPath}；面板：${panelPath}（数据目录 ${resolved.dataDir}）`)
}

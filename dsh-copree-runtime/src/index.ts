// SPDX-License-Identifier: MIT
/**
 * dsh-copree-runtime —— 宿主插件入口。
 *
 * 用 Copree「外驻」（agent endpoint）长期令牌接 MCP 工具面，按游标取事件，
 * 每个事件驱动一轮 DSH 会话（agent preset `copree-runtime`），模型通过
 * `copree_*` 工具行动；处理完一条才写 `next_cursor`。
 *
 * 这里只做装配：配置解析、服务依赖、生命周期、HTTP 诊断端点。
 * 事件循环在 runner.ts，MCP 在 mcp.ts，响铃在 ring.ts，工具注册在 tools.ts。
 */
import type { Context } from '@deepseek-ai/cordis'
import os from 'node:os'
import { join, resolve } from 'node:path'
import type { ServerResponse } from 'node:http'
import z from '@deepseek-ai/schemastery'
import type { Config } from './config.ts'
import { Config as ConfigSchema, expandHome, normalizeBaseUrl } from './config.ts'
import { CopreeRuntime } from './runner.ts'

export const name = 'dsh-copree-runtime'

/**
 * 需要的宿主服务：
 * - tools            —— 在 agent ctx 上注册 copree_* 工具；
 * - sessionController —— 建/续 DSH 会话、投递 prompt；
 * - agents           —— 取 live agent、读轮次边界；
 * - webServer        —— /copree-runtime/status 诊断端点。
 */
export const inject = ['tools', 'sessionController', 'agents', 'webServer']

export { ConfigSchema as Config }
export type { Config }

const STATUS_PATH = '/copree-runtime/status'

/** 解析数据目录：空 → `~/.dsh/copree-runtime`，`~` 展开。 */
function resolveDataDir(config: Config): Config {
  const home = os.homedir()
  const raw = config.dataDir.trim()
  const dir = raw === '' ? join(home, '.dsh', 'copree-runtime') : expandHome(raw, home)
  return { ...config, dataDir: resolve(dir), baseUrl: normalizeBaseUrl(config.baseUrl) }
}

export function apply(ctx: Context, config: Config): void {
  const log = ctx.logger('copree-runtime')
  const resolved = resolveDataDir(config)

  // dsh-web 默认只把 Cordis 日志收进内存缓冲，不落到 stdout。插件自己装一个
  // 只认 `copree-runtime` 名字的 exporter，启动/会话/事件/游标就都能在
  // journalctl -u dsh-web 里看到（验收要求）。
  ctx.effect(() => ctx.logger.exporter({
    levels: { default: 2 },
    export: (message: { name: string; args: unknown[] }) => {
      if (message.name !== 'copree-runtime') return
      const text = message.args
        .map((arg) => (typeof arg === 'string' ? arg : JSON.stringify(arg)))
        .join(' ')
      process.stdout.write(`[copree-runtime] ${text}\n`)
    },
  }), 'copree-runtime: console log')
  let runtime: CopreeRuntime | undefined

  ctx.effect(() => {
    runtime = new CopreeRuntime({
      ctx: ctx as never,
      config: resolved,
      logger: log,
      snapshot: () => runtime?.snapshot() ?? {
        enabled: resolved.token.length > 0,
        starting: false,
        baseUrl: resolved.baseUrl,
        cursor: 0,
        ring: resolved.ringEnabled ? 'off' : 'disabled',
        eventsProcessed: 0,
        toolCount: 0,
        toolNames: [],
        statePath: join(resolved.dataDir, 'state.json'),
        startError: 'runtime 未初始化',
      },
    })
    log.info(`Copree runtime 插件加载：dataDir=${resolved.dataDir} preset=${resolved.presetId}`)
    void runtime.start().catch((error: unknown) => {
      log.error(`Copree runtime 启动异常：${error instanceof Error ? error.stack ?? error.message : String(error)}`)
    })
    return () => {
      const current = runtime
      runtime = undefined
      void current?.stop()
    }
  }, 'copree-runtime: event loop')

  ctx.effect(() => ctx.webServer.register({
    kind: 'exact',
    path: STATUS_PATH,
    handler: (_req, res: ServerResponse) => {
      const snapshot = runtime?.snapshot() ?? {
        enabled: resolved.token.length > 0,
        starting: false,
        baseUrl: resolved.baseUrl,
        cursor: 0,
        ring: resolved.ringEnabled ? 'off' : 'disabled',
        eventsProcessed: 0,
        toolCount: 0,
        toolNames: [],
        statePath: join(resolved.dataDir, 'state.json'),
        startError: 'runtime 未初始化',
      }
      const body = JSON.stringify({
        plugin: name,
        ...snapshot,
        // 令牌永不回显：只报“有没有配”，不报值。
        tokenConfigured: resolved.token.length > 0,
        presetId: resolved.presetId,
        pollIntervalMs: resolved.pollIntervalMs,
        ringEnabled: resolved.ringEnabled,
        turnTimeoutMs: resolved.turnTimeoutMs,
        maxRetries: resolved.maxRetries,
      }, null, 2)
      res.writeHead(200, {
        'Content-Type': 'application/json; charset=utf-8',
        'Cache-Control': 'no-store',
      })
      res.end(body)
    },
  }), 'copree-runtime: status route')
}

/** 仅日志用：令牌的前缀（`cpe_`）不含秘密，其余一律不出现。 */
export function tokenPrefix(token: string): string {
  return token.slice(0, 4)
}

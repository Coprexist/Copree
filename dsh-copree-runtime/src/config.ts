// SPDX-License-Identifier: MIT
/** 插件配置（Schemastery）。默认值与转接单 §6.1 一致；`token` 为空时插件不启动。 */
import z from '@deepseek-ai/schemastery'

export interface Config {
  /** Copree 后端地址。 */
  baseUrl: string
  /** 外驻长期令牌（`cpe_` 前缀）。空 = 插件不启动；不写进日志。 */
  token: string
  /** 游标与会话映射的存放目录；留空取 `~/.dsh/copree-runtime`。 */
  dataDir: string
  /** 轮询间隔（毫秒）。响铃连上时会放大到至少 30s，见 README。 */
  pollIntervalMs: number
  /** 是否接响铃长连接（WebSocket）。 */
  ringEnabled: boolean
  /** 事件驱动所用会话的 agent preset。 */
  presetId: string
  /** 会话工作目录；留空用 DSH 的默认工作目录。 */
  sessionCwd: string
  /** 单轮上限（毫秒）；超时取消该轮并按失败重试。 */
  turnTimeoutMs: number
  /** 单事件模型失败重试次数；超限前进游标并记录（不允许卡死一条事件）。 */
  maxRetries: number
}

export const Config: z<Config> = z.object({
  baseUrl: z.string().default('http://127.0.0.1:5228'),
  token: z.string().default(''),
  dataDir: z.string().default(''),
  pollIntervalMs: z.natural().min(250).default(2000),
  ringEnabled: z.boolean().default(true),
  presetId: z.string().default('copree-runtime'),
  sessionCwd: z.string().default(''),
  turnTimeoutMs: z.natural().min(1000).default(600_000),
  maxRetries: z.natural().max(10).default(2),
})

/** 去掉末尾斜杠，避免拼出 `//agent-endpoint/mcp`。 */
export function normalizeBaseUrl(baseUrl: string): string {
  return baseUrl.replace(/\/+$/, '')
}

/** 展开 `~`（插件配置里常写 `~/.dsh/...`）。 */
export function expandHome(dir: string, home: string): string {
  if (dir === '~') return home
  if (dir.startsWith('~/')) return `${home}/${dir.slice(2)}`
  return dir
}

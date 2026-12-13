// SPDX-License-Identifier: MIT
/**
 * 插件配置（Schemastery）。
 *
 * 分四组：接谁（baseUrl/token）、落到哪（landing/memory/presetId/workspaceRoot）、
 * 取数节奏（poll/ring）、诊断（dataDir/toolRefreshMs）。
 * `token` 为空时插件不启动：没有外驻就没有事件，起一个空循环只是噪音。
 */
import z from '@deepseek-ai/schemastery'

export interface Config {
  /**
   * 这个实例的键：日志名与 HTTP 路由前缀都用它。
   * 同一只 DSH 里接多只 AI 时，每个实例一个 key，避免抢同一条路由。
   */
  pluginKey: string
  /** Copree 后端地址。 */
  baseUrl: string
  /** 外驻长期令牌（`cpe_` 前缀）。空 = 插件不启动；不写进日志。 */
  token: string
  /** 状态目录；留空取 `~/.dsh/copree-perch`。 */
  dataDir: string
  /** 轮询间隔（毫秒）。响铃连上时会放大到至少 30s。 */
  pollIntervalMs: number
  /** 是否接响铃长连接（WebSocket）。 */
  ringEnabled: boolean
  /**
   * 帧会话使用的 agent preset；**留空 = 用 DSH 的默认模式**。
   *
   * 空是我们推荐的默认值：DSH 每条会话都必然挂一个模式，但"用哪个模式"是用户的决定，
   * 插件不该替他定（模式是枚举式包含，自己定义一套就等于把会话的能力面锁死）。
   * 只有在确实想给会话一个精简工具面时才填，例如 `copree-perch`。
   */
  presetId: string
  /** 帧落到会话的方式：一帧一会话，或所有帧共用一个会话。 */
  landing: 'per-frame' | 'single'
  /**
   * `single` 落点直接使用的已有会话 id；留空则新建一条会话。
   * 填了就跳过建会话与建工作区——事件投进这条会话。
   */
  sessionId: string
  /** 记忆归属：写平台，或留在本地。 */
  memory: 'platform' | 'local'
  /**
   * 工作区形态：
   * - `dedicated`：每只 AI 一个工作区（`workspaceRoot/<AI 名>`），侧边栏多一段；
   * - `default`：复用 DSH 已注册的目录（`defaultCwd`），不新增分组——只接一个会话时用它。
   */
  workspaceMode: 'dedicated' | 'default'
  /** 工作区根目录；留空取 `~/Copree`。 */
  workspaceRoot: string
  /** `default` 模式的会话目录；留空取当前用户主目录。 */
  defaultCwd: string
  /** 工作区标题；留空用「平台 AI #<agent_id>」。 */
  workspaceTitle: string
  /** 工具清单刷新间隔（毫秒）。 */
  toolRefreshMs: number
}

export const Config: z<Config> = z.object({
  pluginKey: z.string().pattern(/^[a-z0-9][a-z0-9-]*$/).default('copree-perch'),
  baseUrl: z.string().default('http://127.0.0.1:5228'),
  token: z.string().default(''),
  dataDir: z.string().default(''),
  pollIntervalMs: z.natural().min(250).default(2000),
  ringEnabled: z.boolean().default(true),
  presetId: z.string().default(''),
  landing: z.union([z.const('per-frame'), z.const('single')]).default('per-frame'),
  sessionId: z.string().default(''),
  memory: z.union([z.const('platform'), z.const('local')]).default('platform'),
  workspaceMode: z.union([z.const('dedicated'), z.const('default')]).default('dedicated'),
  workspaceRoot: z.string().default(''),
  defaultCwd: z.string().default(''),
  workspaceTitle: z.string().default(''),
  toolRefreshMs: z.natural().min(5_000).default(60_000),
})

/** 路径解析在 paths.ts：那一层不依赖 Schemastery，离线单测可以直接跑。 */
export { expandHome, normalizeBaseUrl, resolveConfig } from './paths.ts'
export type { ResolvedConfig } from './paths.ts'

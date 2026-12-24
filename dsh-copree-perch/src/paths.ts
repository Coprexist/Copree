// SPDX-License-Identifier: MIT
/**
 * 路径与配置解析（纯函数）。
 *
 * 单独一层：`config.ts` 要引 Schemastery（运行时依赖，打包时被 external），
 * 而这里的函数不依赖任何宿主包，离线单测可以直接跑。
 */
import type { Config } from './config.ts'

/** 去掉末尾斜杠，避免拼出 `//agent-endpoint/mcp`。 */
export function normalizeBaseUrl(baseUrl: string): string {
  return baseUrl.replace(/\/+$/, '')
}

/**
 * 统一的 Copree 服务地址。
 *
 * 接受后端根地址（`http://127.0.0.1:5228`、`https://站点/api`）与 Copree 外驻页面
 * 给出的 MCP 地址（`https://站点/agent-endpoint/mcp`）。MCP 地址去掉
 * `/agent-endpoint` 及之后的路径，得到同一服务根；各客户端再按自己的固定路径拼接。
 */
export function normalizeCopreeBaseUrl(raw: string): string {
  const trimmed = normalizeBaseUrl(raw.trim())
  return normalizeBaseUrl(trimmed.replace(/\/agent-endpoint(?:\/.*)?$/i, ''))
}

/** 展开 `~`（插件配置里常写 `~/.dsh/...`）。 */
export function expandHome(dir: string, home: string): string {
  if (dir === '~') return home
  if (dir.startsWith('~/')) return `${home}/${dir.slice(2)}`
  return dir
}

/** 解析后的配置：路径已展开、空值已落默认。 */
export interface ResolvedConfig extends Config {
  dataDir: string
  workspaceRoot: string
  defaultCwd: string
  baseUrl: string
}

/** 把 `~` 与空值落成绝对路径。纯函数，宿主路径由调用方给。 */
export function resolveConfig(config: Config, home: string): ResolvedConfig {
  const dataDir = config.dataDir.trim()
  const workspaceRoot = config.workspaceRoot.trim()
  // 默认目录跟着实例 key 走：多个实例共用 `~/.dsh/copree-perch` 会互相覆盖游标与帧表。
  const defaultDataDir = `${home}/.dsh/${(config.pluginKey ?? '').trim() || 'copree-perch'}`
  return {
    ...config,
    dataDir: dataDir === '' ? defaultDataDir : expandHome(dataDir, home),
    workspaceRoot: workspaceRoot === '' ? `${home}/Copree` : expandHome(workspaceRoot, home),
    defaultCwd: (config.defaultCwd ?? '').trim() === '' ? home : expandHome(config.defaultCwd.trim(), home),
    baseUrl: normalizeBaseUrl(config.baseUrl),
  }
}

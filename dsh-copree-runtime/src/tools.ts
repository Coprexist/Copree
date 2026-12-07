// SPDX-License-Identifier: MIT
/**
 * 把 Copree 的平台工具注册成 DSH 工具 `copree_<rawName>`。
 *
 * - 注册发生在**该 agent 的 ctx** 上（scope-local）：只有这条会话看得到，别的会话
 *   不受影响，agent 释放时注册自动回收。
 * - `fetch_events` 不注册：取事件是 runtime 的职责，不是模型的动作。
 * - 工具的 `inputSchema` 原样作为 DSH 工具的 `parameters`（schema 单一来源，不另写一份）。
 * - 业务失败（`isError: true`）抛错：DSH 把它转成 `isError: true` 的工具结果交回模型。
 *   纠正参数还是向用户解释，由模型判断；DSH 不自动重试工具调用。
 */
import type { McpToolInfo, McpToolResult } from './mcp.ts'

/** 模型侧工具名前缀。 */
export const TOOL_PREFIX = 'copree_'

/** 一条已注册工具的句柄。 */
interface Installed {
  name: string
  dispose: () => void
}

/** 调 Copree 工具的最小接口（由 runner 注入，便于单测）。 */
export interface ToolCaller {
  callTool(name: string, args: unknown, signal?: AbortSignal): Promise<McpToolResult>
}

export interface InstallOptions {
  /** 该会话的 sessionId；执行时用 `exec.agent.session.id` 交叉核对。 */
  sessionId: string
  /** 所属外驻的标识（日志用）。 */
  endpointLabel: string
  caller: ToolCaller
  log: (message: string) => void
}

/** 工具名映射：`send_gm` → `copree_send_gm`。 */
export function dshToolName(rawName: string): string {
  return `${TOOL_PREFIX}${rawName}`
}

/** 清单指纹：名字 + 描述 + schema 都算，任一变化就重装。 */
export function catalogSignature(tools: readonly McpToolInfo[]): string {
  return JSON.stringify(tools.map((tool) => [tool.name, tool.description ?? '', tool.inputSchema ?? null]))
}

/** 把一条 MCP 工具定义翻成 DSH ToolDefinition（普通对象，不用 defineTool 的 schema DSL）。 */
export function toToolDefinition(tool: McpToolInfo, options: InstallOptions): {
  name: string
  description: string
  parameters: Record<string, unknown>
  output: { schema: Record<string, unknown>; render: (args: unknown, value: unknown) => unknown[] }
  execute: (args: unknown, exec: { agent?: { session?: { id?: string } }; signal: AbortSignal }) => Promise<unknown>
} {
  const schema = tool.inputSchema ?? { type: 'object', properties: {} }
  const parameters = (typeof schema === 'object' && schema !== null)
    ? schema
    : { type: 'object', properties: {} }
  return {
    name: dshToolName(tool.name),
    description: tool.description ?? `Copree 平台工具 ${tool.name}（平台未提供描述）`,
    parameters: parameters as Record<string, unknown>,
    output: {
      // 输出不约束形状：Copree 的 structuredContent 各异，模型读的是渲染后的文本。
      schema: {},
      render: (_args: unknown, value: unknown) => [{ type: 'text', text: typeof value === 'string' ? value : JSON.stringify(value, null, 2) }],
    },
    async execute(args: unknown, exec: { agent?: { session?: { id?: string } }; signal: AbortSignal }): Promise<unknown> {
      const sessionId = exec.agent?.session?.id
      if (sessionId !== undefined && sessionId !== options.sessionId) {
        throw new Error(
          `Copree 工具 ${tool.name} 只对外驻会话开放：会话 ${sessionId} 不属于外驻 ${options.endpointLabel}，已拒绝执行。`,
        )
      }
      const result = await options.caller.callTool(tool.name, args ?? {}, exec.signal)
      if (result.isError) {
        // 业务失败回填模型（不是协议错误，不重试）。
        throw new Error(result.text.length > 0 ? result.text : `Copree 工具 ${tool.name} 返回失败`)
      }
      return result.text
    },
  }
}

/** 一条会话上的工具注册集合：可重装、可整体释放。 */
export class ToolInstaller {
  private installed: Installed[] = []
  private signature = ''

  constructor(private readonly options: InstallOptions) {}

  get currentSignature(): string {
    return this.signature
  }

  get size(): number {
    return this.installed.length
  }

  /** 全量重装（先释放旧注册，再注册新的）。catalog 里没有 fetch_events。 */
  install(agentCtx: { tools: { register: (definition: unknown) => () => void } }, catalog: readonly McpToolInfo[]): void {
    this.dispose()
    for (const tool of catalog) {
      if (tool.name === 'fetch_events') continue
      const definition = toToolDefinition(tool, this.options)
      try {
        const dispose = agentCtx.tools.register(definition)
        this.installed.push({ name: definition.name, dispose })
      } catch (error) {
        this.options.log(`注册 Copree 工具 ${definition.name} 失败，跳过：${String(error)}`)
      }
    }
    this.signature = catalogSignature(catalog)
    this.options.log(`已注册 ${this.installed.length} 个 Copree 工具（copree_*），fetch_events 不交给模型`)
  }

  dispose(): void {
    for (const entry of this.installed) {
      try {
        entry.dispose()
      } catch (error) {
        this.options.log(`释放工具 ${entry.name} 失败：${String(error)}`)
      }
    }
    this.installed = []
    this.signature = ''
  }

  names(): string[] {
    return this.installed.map((entry) => entry.name)
  }
}

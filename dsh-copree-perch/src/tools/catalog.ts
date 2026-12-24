// SPDX-License-Identifier: MIT
/**
 * 工具面：把 Copree 的平台工具注册成 DSH 工具 `copree_<rawName>`。
 *
 * 三条边界：
 * - 注册在**该会话的 agent ctx** 上（scope-local）：只有这条会话看得到，
 *   agent 释放时注册自动回收；
 * - `fetch_events` 不注册：取事件是栖木的职责，不是模型的动作；
 * - 不碰宿主全局工具：不 restrict、不注销别人的注册表。
 *
 * 记忆归属为 `local` 时裁掉平台记忆与结算工具（设计文档 §6.1）：记忆留在本地，
 * 就不该再把写平台的动作交给模型。
 */
import type { McpToolInfo, McpToolResult } from '../platform/mcp.ts'
import type { ImageAdmissionStore } from '../platform/attachments.ts'
import { admitMcpImages, attachmentStoreOf } from '../platform/attachments.ts'
import type { CopreeImageAttachment } from '../prompt/message.ts'
import type { MemoryMode } from '../types.ts'
import {
  WAKE_FRAME_DESCRIPTION, WAKE_FRAME_PARAMETERS, WAKE_FRAME_TOOL, parseWakeFrameArgs,
} from './wake-frame.ts'

/** 模型侧工具名前缀。 */
export const TOOL_PREFIX = 'copree_'

/** 平台侧不交给模型的工具。 */
export const INTERNAL_TOOLS = new Set(['fetch_events'])

/** `local` 记忆模式下裁掉的平台工具：记忆与轮末结算全部由本地承担。 */
export const LOCAL_MEMORY_TOOLS = new Set([
  'store_memory',
  'recall_memory',
  'forget_memory',
  'manage_records',
  'expand_context',
  'note_experience',
  'end_turn',
])

/** 调 Copree 工具的最小接口（由 loop 注入，便于单测）。 */
export interface ToolCaller {
  callTool(name: string, args: unknown, signal?: AbortSignal): Promise<McpToolResult>
}

interface Installed {
  name: string
  dispose: () => void
}

/* eslint-disable @typescript-eslint/no-explicit-any */
type ToolDefinitionLike = Record<string, any>
type ToolHostCtx = {
  tools?: { register?: (definition: ToolDefinitionLike) => () => void }
  get?: (name: string) => unknown
  attachments?: unknown
}

interface ImageToolValue {
  text: string
  images: CopreeImageAttachment[]
}

function isImageToolValue(value: unknown): value is ImageToolValue {
  if (typeof value !== 'object' || value === null) return false
  const candidate = value as { text?: unknown; images?: unknown }
  return typeof candidate.text === 'string'
    && Array.isArray(candidate.images)
    && candidate.images.every((item) => typeof item === 'object' && item !== null)
}

/** 工具输出渲染：有已保存图片时追加 DSH image 内容块，其余情况输出文本。 */
function renderToolContent(value: unknown): unknown[] {
  if (isImageToolValue(value)) {
    return [
      { type: 'text', text: value.text },
      ...value.images.map((attachment) => ({ type: 'image', attachment })),
    ]
  }
  return [{
    type: 'text',
    text: typeof value === 'string' ? value : JSON.stringify(value, null, 2),
  }]
}

export interface InstallOptions {
  /** 该会话的 sessionId；执行时用 `exec.agent.session.id` 交叉核对。 */
  sessionId: string
  /** 所属外驻的标识（日志用）。 */
  endpointLabel: string
  caller: ToolCaller
  memory: MemoryMode
  log: (message: string) => void
  /** `copree_wake_frame` 的执行回调；不提供则不注册该工具（single 落点）。 */
  wakeFrame?: (args: unknown) => Promise<string>
  /** 宿主附件存储；工具返回图片时用于保存图片并生成内联内容块。 */
  attachments?: ImageAdmissionStore
  /**
   * 某个平台工具**成功执行后**的钩子，用于「这次调用可能改了我的资料」。
   *
   * 只有 PROFILE_MUTATING_TOOLS 里的工具会触发：人设、名字、状态这类东西改了之后，
   * 宿主持有的事件前缀还停在旧版——等 5 分钟的资料轮询太迟，让调用方调用完就刷一次。
   * 不抛错（刷新失败不该把工具结果变成失败），由实现自己记日志。
   */
  onProfileMutated?: (rawToolName: string) => void
}

/**
 * 会改变资料（人设、名字、状态、简介）的工具：执行成功后立即刷新资料。
 *
 * 名单按平台的写入口列举：`update_self_config` 改人设与名字，`set_status` 改状态文案与颜色。
 * 其余工具（发言、写记忆、设闹钟）不写资料，刷新它们只会多一次无效请求。
 */
export const PROFILE_MUTATING_TOOLS: ReadonlySet<string> = new Set([
  'update_self_config',
  'set_status',
])

/** 工具名映射：`send_message` → `copree_send_message`。 */
export function dshToolName(rawName: string): string {
  return `${TOOL_PREFIX}${rawName}`
}

/** 这条工具在当前记忆模式下是否可见。 */
export function toolVisible(name: string, memory: MemoryMode): boolean {
  if (INTERNAL_TOOLS.has(name)) return false
  if (memory === 'local' && LOCAL_MEMORY_TOOLS.has(name)) return false
  return true
}

/** 清单指纹：名字 + 描述 + schema 都算，任一变化就重装。 */
export function catalogSignature(tools: readonly McpToolInfo[]): string {
  return JSON.stringify(tools.map((tool) => [tool.name, tool.description ?? '', tool.inputSchema ?? null]))
}

/** 把一条 MCP 工具定义翻成 DSH ToolDefinition（普通对象，不用 schema DSL）。 */
export function toToolDefinition(tool: McpToolInfo, options: InstallOptions): ToolDefinitionLike {
  const schema = tool.inputSchema
  const parameters = (typeof schema === 'object' && schema !== null)
    ? schema
    : { type: 'object', properties: {} }
  return {
    name: dshToolName(tool.name),
    description: tool.description ?? `Copree 平台工具 ${tool.name}`,
    parameters,
    output: {
      // 输出不约束形状：Copree 的 structuredContent 各异，模型读的是渲染后的文本。
      schema: {},
      render: (_args: unknown, value: unknown) => renderToolContent(value),
    },
    async execute(args: unknown, exec: {
      agent?: { session?: { id?: string }; ctx?: unknown }
      signal: AbortSignal
    }): Promise<unknown> {
      const sessionId = exec.agent?.session?.id
      if (sessionId !== undefined && sessionId !== options.sessionId) {
        throw new Error(
          `Copree 工具 ${tool.name} 被不属于外驻 ${options.endpointLabel} 的会话调用（${sessionId}）；拒绝执行。`,
        )
      }
      const result = await options.caller.callTool(tool.name, args ?? {}, exec.signal)
      if (result.isError) {
        // 业务失败回填模型（不是协议错误，不重试）。
        throw new Error(result.text.length > 0 ? result.text : `Copree 工具 ${tool.name} 返回失败`)
      }
      // 写资料成功即刷新：事件前缀取自资料，不应等到下一次轮询才更新
      if (PROFILE_MUTATING_TOOLS.has(tool.name)) options.onProfileMutated?.(tool.name)
      const images = result.images ?? []
      if (images.length === 0) return result.text
      const store = options.attachments ?? attachmentStoreOf(exec.agent?.ctx)
      if (store === undefined) {
        return result.text + '\n\n（工具返回 ' + String(images.length)
          + ' 张图片，但当前宿主没有附件存储，无法显示。）'
      }
      const structured = typeof result.structured === 'object' && result.structured !== null
        ? result.structured as { name?: unknown }
        : undefined
      const name = typeof structured?.name === 'string' && structured.name.length > 0
        ? structured.name
        : undefined
      const admitted = await admitMcpImages(images, store, {
        ...(name === undefined ? {} : { name }),
        ...(options.log === undefined ? {} : { log: options.log }),
      })
      if (admitted.refs.length === 0) {
        return result.text + '\n\n（工具返回的图片未能显示：' + admitted.notes.join('；') + '）'
      }
      const text = admitted.notes.length === 0
        ? result.text
        : result.text + '\n\n（部分图片未能显示：' + admitted.notes.join('；') + '）'
      return { text, images: admitted.refs }
    },
  }
}

/** 栖木自己的跨帧工具（不经过平台工具清单）。 */
export function wakeFrameDefinition(options: InstallOptions): ToolDefinitionLike {
  return {
    name: WAKE_FRAME_TOOL,
    description: WAKE_FRAME_DESCRIPTION,
    parameters: WAKE_FRAME_PARAMETERS,
    output: {
      schema: {},
      render: (_args: unknown, value: unknown) => [{
        type: 'text',
        text: typeof value === 'string' ? value : JSON.stringify(value, null, 2),
      }],
    },
    async execute(args: unknown): Promise<unknown> {
      const parsed = parseWakeFrameArgs(args)
      if (options.wakeFrame === undefined) {
        throw new Error('当前落点模式不支持跨帧唤醒')
      }
      return options.wakeFrame(parsed)
    },
  }
}

/** 一条会话上的工具注册集合：可重装、可整体释放。 */
export class ToolInstaller {
  private installed: Installed[] = []
  private signature = ''
  private visible = 0

  constructor(private readonly options: InstallOptions) {}

  get currentSignature(): string {
    return this.signature
  }

  get size(): number {
    return this.installed.length
  }

  /** 全量重装（先释放旧注册，再注册新的）。 */
  install(agentCtx: ToolHostCtx, catalog: readonly McpToolInfo[]): void {
    this.dispose()
    const tools = agentCtx.tools
    if (tools?.register === undefined) {
      throw new Error('agent 的 ctx 上没有 tools.register，无法注册 Copree 工具')
    }
    // 必须保留方法调用形态（不要解构成裸函数）：register 内部读 this，
    // 解构会把 this 丢掉，注册时抛 "Cannot read properties of undefined"。
    const register = (definition: ToolDefinitionLike) => tools.register!(definition)
    const store = attachmentStoreOf(agentCtx)
    const options: InstallOptions = store === undefined
      ? this.options
      : { ...this.options, attachments: this.options.attachments ?? store }
    for (const tool of catalog) {
      if (!toolVisible(tool.name, this.options.memory)) continue
      this.registerOne(register, toToolDefinition(tool, options))
    }
    if (this.options.wakeFrame !== undefined) {
      this.registerOne(register, wakeFrameDefinition(options))
    }
    this.signature = catalogSignature(catalog)
    this.options.log(
      `已注册 ${this.installed.length} 个工具（记忆模式 ${this.options.memory}，fetch_events 不交给模型）`,
    )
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
    this.visible = 0
  }

  names(): string[] {
    return this.installed.map((entry) => entry.name)
  }

  private registerOne(
    register: (definition: ToolDefinitionLike) => () => void,
    definition: ToolDefinitionLike,
  ): void {
    try {
      const dispose = register(definition)
      this.installed.push({ name: String(definition.name), dispose })
      this.visible += 1
    } catch (error) {
      this.options.log(`注册工具 ${String(definition.name)} 失败，跳过：${String(error)}`)
    }
  }
}

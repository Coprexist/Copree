// SPDX-License-Identifier: MIT
/**
 * 供离线自测使用的内部导出面。
 *
 * 这个入口只聚合纯逻辑（事件渲染、游标、MCP 客户端、工具映射、响铃帧解析），
 * 不 import schemastery，也不碰 Cordis，因此 `lib/internal.js` 可以脱离宿主进程
 * 直接 `node` 跑（scripts/unit.mjs）。
 */
export { renderEventPrompt, summarizeEvent, eventLabel, eventTitle } from './events.ts'
export { buildCopreeEventMessage } from './message.ts'
export type { CopreeUserMessage } from './message.ts'
export type { CopreeEvent } from './events.ts'
export { emptyState, StateStore } from './cursor.ts'
export type { RuntimeState } from './cursor.ts'
export { McpClient, McpHttpError, McpProtocolError } from './mcp.ts'
export type { McpToolInfo, McpToolResult } from './mcp.ts'
export { TOOL_PREFIX, catalogSignature, dshToolName, toToolDefinition, ToolInstaller } from './tools.ts'
export { parseRingFrame } from './ring.ts'
export type { RingFrame } from './ring.ts'

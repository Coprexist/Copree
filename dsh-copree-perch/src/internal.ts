// SPDX-License-Identifier: MIT
/**
 * 离线单测入口：只导出纯逻辑与不依赖 Cordis 的类。
 *
 * `scripts/unit.mjs` 用 node:test 直接跑这个 bundle：不需要 Copree 后端，
 * 也不需要 DSH 宿主。装配相关的 index.ts 不在这里。
 */
export { resolveConfig, normalizeBaseUrl, expandHome } from './paths.ts'
export { StateStore } from './core/store.ts'
export { Landings, safeSegment } from './core/landing.ts'
export { Deliverer, SessionGone } from './core/delivery.ts'
export { Presence } from './core/presence.ts'
export { EventLoop } from './core/loop.ts'
export {
  buildCopreeEventMessage,
} from './prompt/message.ts'
export {
  eventFrame, eventLabel, frameLabel, renderEventPrompt, summarizeEvent,
} from './prompt/render.ts'
export {
  LOCAL_MEMORY_TOOLS, TOOL_PREFIX, ToolInstaller, catalogSignature, dshToolName,
  toToolDefinition, toolVisible, wakeFrameDefinition,
} from './tools/catalog.ts'
export {
  WAKE_FRAME_TOOL, isFrameRef, parseWakeFrameArgs,
} from './tools/wake-frame.ts'
export { McpClient, McpHttpError, McpProtocolError } from './platform/mcp.ts'
export { RingClient, RingTicketError, parseRingFrame } from './platform/ring.ts'
export { renderPanelHtml, statusPayload } from './panel.ts'
export { summaryOfSession } from './sessions.ts'
export {
  AI_FRAME_KEY, SINGLE_FRAME_KEY, emptyAgentState, emptyFrameState,
} from './types.ts'
export type {
  AgentState, CopreeEvent, FramePointer, FrameRecord, FrameState, LandingMode,
  MemoryMode, PerchSnapshot, RingFrame,
} from './types.ts'
export type { SessionSummary } from './sessions.ts'

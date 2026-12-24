// SPDX-License-Identifier: MIT
/**
 * 栖木的契约类型：协议载荷、持久状态、对外快照。
 *
 * 只放类型与纯函数。任何会碰网络、磁盘、宿主的逻辑都在各自模块里——
 * 这样 `internal.ts` 能把这里的哨兵与判定原样交给离线单测。
 */

// ── 协议载荷（契约 §3） ──

/** 帧指针：唯一的会话定位。 */
export interface FramePointer {
  /** 唯一路由键：群 `group:<id>`，私聊 `dm:<session_id>`。 */
  ref: string
  type: 'group' | 'dm'
  group_id?: number
  session_id?: string
}

/** 发送者 / 申请人：两者同形（契约 §3）。 */
export interface ActorPointer {
  type?: string
  id?: number
  name?: string
}

/**
 * 消息附件在事件载荷里的形状。
 *
 * 平台输出 `kind`；旧平台没有该字段时，按 MIME 回退为 image / audio / file。
 * `name` 与 MIME 只用于展示；图片字节与文档正文由附件工具按需读取。
 */
export interface CopreeAttachment {
  file_id?: number
  name?: string
  mime_type?: string
  size?: number
  kind?: string
  [key: string]: unknown
}

const KNOWN_ATTACHMENT_KINDS = new Set(['image', 'audio', 'document', 'text', 'file'])

/** 附件类别：优先取平台字段；旧平台缺字段时按 MIME 回退为 image / audio / file。 */
export function attachmentKindOf(item: unknown): string {
  if (typeof item !== 'object' || item === null) return 'file'
  const raw = item as { kind?: unknown; mime_type?: unknown }
  if (typeof raw.kind === 'string' && KNOWN_ATTACHMENT_KINDS.has(raw.kind)) return raw.kind
  const mime = typeof raw.mime_type === 'string' ? raw.mime_type.toLowerCase() : ''
  if (mime.startsWith('image/')) return 'image'
  if (mime.startsWith('audio/')) return 'audio'
  return 'file'
}

/** `fetch_events` 返回的一条事件。未知字段保留，前向兼容。 */
export interface CopreeEvent {
  seq: number
  kind: string
  at?: string
  /** 展示时区的人读读数（附「约 N 小时前」），提示词直接用；旧平台没有。 */
  at_text?: string
  frame?: FramePointer | null
  [key: string]: unknown
}

/** 响铃帧：只带指针（契约 §4）。 */
export interface RingFrame {
  kind: 'ring'
  endpoint_id: number
  agent_id: number
  reason: string
  next_seq: number
}

// ── 落点与记忆（设计文档 §3.1 / §6.1） ──

/** 帧落到会话的方式。两档，按 AI 配置，不做第三档。 */
export type LandingMode = 'per-frame' | 'single'

/** 记忆归属。 */
export type MemoryMode = 'platform' | 'local'

/** 帧标识的形态：只有契约里的两种拼法（群 `group:<id>`、私聊 `dm:<id>`）。 */
export function isFrameRef(value: string): boolean {
  return /^(group|dm):.+$/.test(value)
}

/** `single` 落点在落点表里占的键。 */
export const SINGLE_FRAME_KEY = '*'

/** 没有帧的事件的归属键（闹钟、触发器、好友申请）。 */
export const AI_FRAME_KEY = '@ai'

// ── 持久状态 ──

/** AI 级状态：跟着这只 AI 走，撤销驻外也不清。 */
export interface AgentState {
  version: 2
  /** 外驻身份（首次响铃或 token 对应的 endpoint）。 */
  endpointId?: number
  agentId?: number
  /** 平台上的 AI 名（查到就更新；工作区标题用）。 */
  agentName?: string
  /** 平台侧头像地址（远端路径；没有就按名字首字画一个）。 */
  agentAvatarUrl?: string
  /** 头像版本：平台给 etag，变了才重新取字节；也是前端 URL 的缓存失效参数。 */
  avatarEtag?: string
  /** 平台侧状态：active / dnd / inactive … */
  agentState?: string
  /** 这个 AI 在 users 表里的虚拟账号 id（群里显示的那个数字）。 */
  agentUserId?: number
  /** 这个 AI 所在的群（面板展示「它在哪活动」）。 */
  agentGroups?: { id: number; name: string }[]
  /**
   * 平台持有的现役人设原文（`agents.current_system_prompt`）。
   *
   * 持久化在 agent.json 里：宿主重启后第一条事件就该知道「自己是谁」，不能等下一次
   * 资料轮询。人设变了由 `personaEtag` 判出来再整体替换。
   */
  personaSystemPrompt?: string
  /** 人设版本：平台给人设也算 etag，变了才替换，免得每轮重写同一段。 */
  personaEtag?: string
  /**
   * 整份资料的版本（平台指纹）：事件批次会带同一个值，
   * 不一样就说明人设/名字/头像被改过——先刷新再处理这一条事件。
   */
  profileEtag?: string
  /** 平台事件游标。 */
  cursor: number
  /** 工作区：id 与目录都由宿主返回。 */
  workspace?: { id: string; path: string }
  landing: LandingMode
  memory: MemoryMode
  /**
   * 单会话落点使用的已有会话；空串或没有 = 新建。
   *
   * 运行期以状态文件为准，管理器配置与它同步写入：面板保存、切换事务与单会话新建
   * 都将实际会话 id 写回两份存储。加载时状态优先于配置；旧版本遗留的不一致由
   * Landings.load 对齐（详见 docs/spec/perch.md §3.3）。
   */
  sessionId?: string
  updatedAt?: string
}

/** 帧级状态：一个帧一行。 */
export interface FrameRecord {
  sessionId: string
  frameType: 'group' | 'dm' | 'ai'
  /** 最后一次投进去的事件序号（诊断用；不是游标）。 */
  lastSeq?: number
  status: 'idle' | 'running' | 'error'
  error?: string
  createdAt: string
  updatedAt: string
}

/** 帧级状态文件。 */
export interface FrameState {
  version: 2
  frames: Record<string, FrameRecord>
}

export function emptyAgentState(landing: LandingMode, memory: MemoryMode): AgentState {
  return { version: 2, cursor: 0, landing, memory }
}

export function emptyFrameState(): FrameState {
  return { version: 2, frames: {} }
}

// ── 对外的快照（诊断端点与面板） ──

export interface PerchSnapshot {
  enabled: boolean
  starting: boolean
  baseUrl: string
  landing: LandingMode
  memory: MemoryMode
  /** 当前生效的会话（单会话落点）：空 = 新建。面板拿它判断是否保存过。 */
  sessionId: string
  cursor: number
  endpointId?: number
  agentId?: number
  agentName?: string
  agentAvatarUrl?: string
  /** 头像版本（拼进 <img src> 的 ?v=，换头像即失效缓存） */
  agentAvatarVersion?: string
  agentState?: string
  agentUserId?: number
  agentGroups?: { id: number; name: string }[]
  workspacePath?: string
  presetId: string
  ring: string
  ringLastFrameAt?: string
  ringLastError?: string
  lastFetchAt?: string
  lastEvent?: string
  lastError?: string
  eventsProcessed: number
  toolCount: number
  frames: FrameSnapshot[]
  statePath: string
  startError?: string
}

export interface FrameSnapshot {
  ref: string
  frameType: string
  sessionId: string
  status: string
  lastSeq?: number
  error?: string
  updatedAt: string
}

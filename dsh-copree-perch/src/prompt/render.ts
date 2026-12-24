// SPDX-License-Identifier: MIT
/**
 * 事件 → prompt 文本（纯函数，可单测）。
 *
 * 输入是 `fetch_events` 返回的一条事件，载荷形状见 runtime-integration.md §3：
 *   message        frame / message_id / message_type / content / sender / attachments?
 *   dm             frame / message_id / content / sender / attachments?
 *
 * 附件是可选的独立一面：发表情、甩文件时 content 是空的，只靠 attachments 才看得出来。
 *   alarm          alarm_id / task
 *   trigger        trigger_id / task
 *   world_event    frame? / world_id / name / title / payload / note
 *   friend_request requester(type/id/name) / message / request_id?
 *
 * 路由与渲染都只认 `frame.ref`：帧的拼法只有契约那一份，这里不重新拼。
 * 未知 kind 不丢：把整条载荷原样贴出来，保证前向兼容；但绝不替平台发明字段。
 */
import type { CopreeAttachment, CopreeEvent, FramePointer } from '../types.ts'
import { attachmentKindOf, isFrameRef } from '../types.ts'

/** 单个附件的预取结果；由事件循环在投递前取得，渲染层只负责排版。 */
export interface AttachmentHint {
  /** 图片已存入宿主附件存储，并内联在消息内容里。 */
  inline?: boolean
  /** 文档或文本附件的正文预览。 */
  preview?: string
  /** 预览后的续读说明。 */
  previewNote?: string
  /** 预取失败或宿主能力缺失时的说明。 */
  note?: string
}

function text(value: unknown): string | undefined {
  return typeof value === 'string' && value.length > 0 ? value : undefined
}

function num(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

/** 一行的字段渲染；缺值就省略，不写 `undefined`。 */
function field(label: string, value: string | number | undefined): string | undefined {
  return value === undefined ? undefined : `${label}：${value}`
}

/** 事件里的帧指针；形状不对就当没有（不猜）。 */
export function eventFrame(event: CopreeEvent): FramePointer | undefined {
  const frame = event.frame
  if (typeof frame !== 'object' || frame === null) return undefined
  const ref = (frame as { ref?: unknown }).ref
  const type = (frame as { type?: unknown }).type
  if (typeof ref !== 'string' || !isFrameRef(ref)) return undefined
  if (type !== 'group' && type !== 'dm') return undefined
  return frame as FramePointer
}

/** 帧的展示名：群 91 / 私聊 9。 */
export function frameLabel(frame: FramePointer | undefined): string | undefined {
  if (frame === undefined) return undefined
  if (frame.type === 'group') {
    return frame.group_id === undefined ? frame.ref : `群聊 ${frame.group_id}`
  }
  return frame.session_id === undefined ? frame.ref : `私聊 ${frame.session_id}`
}

function senderLine(sender: unknown): string | undefined {
  if (typeof sender !== 'object' || sender === null) return undefined
  const { type, id, name } = sender as { type?: unknown; id?: unknown; name?: unknown }
  const kind = text(type)
  const who = num(id)
  const display = text(name)
  if (kind === undefined && who === undefined && display === undefined) return undefined
  const head = display ?? (kind === undefined ? '未知' : kind)
  return `发送者：${head}${who === undefined ? '' : `（id=${who}）`}`
}

const ATTACHMENT_KIND_LABEL: Record<string, string> = {
  image: '图片',
  audio: '语音',
  document: '文档',
  text: '文本',
  file: '文件',
}

/** 附件类别显示名；类别口径与平台归一化层一致。 */
function attachmentKindLabel(item: unknown): string {
  return ATTACHMENT_KIND_LABEL[attachmentKindOf(item)] ?? '文件'
}

/** 文件大小按 B / KB / MB 显示；非正数不显示。 */
function sizeText(bytes: number | undefined): string | undefined {
  if (bytes === undefined || bytes <= 0) return undefined
  if (bytes < 1024) return String(bytes) + " B"
  if (bytes < 1024 * 1024) return Math.round(bytes / 1024) + " KB"
  return (bytes / 1024 / 1024).toFixed(1) + " MB"
}

/** 一条附件说成一行：`[图片] deyi.jpg（37 KB，file_id=212）`。 */
function attachmentLine(item: unknown): string | undefined {
  if (typeof item !== 'object' || item === null) return undefined
  const raw = item as Record<string, unknown>
  const name = text(raw.name) ?? '未命名文件'
  const fileId = num(raw.file_id)
  const facts = [
    sizeText(num(raw.size)),
    fileId === undefined ? undefined : 'file_id=' + String(fileId),
  ].filter((fact): fact is string => fact !== undefined)
  const detail = facts.length === 0 ? "" : "（" + facts.join("，") + "）"
  return "[" + attachmentKindLabel(item) + "] " + name + detail
}

/** 附件说明行：预取到的预览、内联标记与读取工具的续读提示。 */
function attachmentHintLines(item: unknown, hint: AttachmentHint | undefined): string[] {
  if (typeof item !== 'object' || item === null) return []
  const raw = item as CopreeAttachment
  const fileId = num(raw.file_id)
  const kind = attachmentKindOf(item)
  const lines: string[] = []
  if (hint?.inline === true) lines.push('    图片已内联在本条消息中。')
  if (hint?.preview !== undefined && hint.preview.length > 0) {
    lines.push('    正文预览：')
    for (const line of hint.preview.split('\n')) lines.push('      ' + line)
    if (hint.previewNote !== undefined && hint.previewNote.length > 0) {
      lines.push('    ' + hint.previewNote)
    } else if (fileId !== undefined) {
      lines.push('    完整正文用 copree_attachment_read(file_id=' + String(fileId) + ') 读取。')
    }
  } else if (fileId !== undefined && (kind === 'document' || kind === 'text')) {
    const document = kind === 'document'
      ? '；页面截图或内嵌图片用 copree_attachment_render(file_id=' + String(fileId) + ') 查看'
      : ''
    lines.push('    完整正文用 copree_attachment_read(file_id=' + String(fileId) + ') 读取' + document + '。')
  }
  if (hint?.note !== undefined && hint.note.length > 0) lines.push('    ' + hint.note)
  return lines
}

/** 附件块：没有附件就不占行。 */
function attachmentLines(event: CopreeEvent, hints: Readonly<Record<number, AttachmentHint>> | undefined): string[] {
  const raw = event.attachments
  if (!Array.isArray(raw)) return []
  const rows: string[] = []
  for (const item of raw) {
    const line = attachmentLine(item)
    if (line === undefined) continue
    rows.push('  ' + line)
    const fileId = typeof item === 'object' && item !== null
      ? num((item as CopreeAttachment).file_id)
      : undefined
    const hint = fileId === undefined ? undefined : hints?.[fileId]
    rows.push(...attachmentHintLines(item, hint))
  }
  return rows.length === 0 ? [] : ["附件：", ...rows]
}

/** 消息类事件的正文块：正文 + 附件。群消息与私信形状相同，只有帧不同。 */
function messageBodyLines(
  event: CopreeEvent,
  hints: Readonly<Record<number, AttachmentHint>> | undefined,
): string[] {
  const attachments = attachmentLines(event, hints)
  const body = text(event.content)
  const empty = attachments.length > 0 ? "（无正文，见附件）" : "（事件里没有 content 字段）"
  return ["内容：", body ?? empty, ...attachments]
}
/** 确定这条事件该叫什么。 */
export function eventLabel(kind: string): string {
  switch (kind) {
    case 'message': return '群消息'
    case 'dm': return '私信'
    case 'alarm': return '闹钟到点'
    case 'trigger': return '时间触发器到点'
    case 'world_event': return '世界事件'
    case 'friend_request': return '好友申请'
    default: return `未知事件（${kind}）`
  }
}

/** 单条事件的正文标题，例如 `【Copree 事件 #12 · 群消息】`。 */
export function eventTitle(event: CopreeEvent): string {
  return `【Copree 事件 #${event.seq} · ${eventLabel(event.kind)}】`
}

export interface RenderOptions {
  /** 当前会话的 agent preset（只用于诊断文本，可为空）。 */
  presetId?: string
  /** 记忆归属：local 时不引导模型去用平台记忆工具。 */
  memory?: 'platform' | 'local'
  /** 事件循环预取的附件结果，按 file_id 索引。 */
  attachmentHints?: Readonly<Record<number, AttachmentHint>>
  /**
   * 平台持有的现役人设（`agents.current_system_prompt`），仅用于回退路径。
   *
   * 正常情况下人设注册为 DSH 会话的系统提示段（见 `prompt/persona.ts`），事件正文不携带。
   * 宿主没有 systemPrompt 注册面时，调用方把这段放在事件提示最前。
   */
  persona?: string
}

/**
 * 回话口径。
 *
 * 这一侧输出的正文只留在本地会话里，不会进 Copree——平台只认投递过的消息。所以「回复」
 * 在这里是一个动作，不是一段文字。把工具名和目标直接写出来，比让模型从「需要行动就用
 * copree_ 工具」自己推断少一次失误（2026-12-09 实测：输出了正文就结束，对方什么都没收到）。
 *
 * 只给需要回话的两类事件：闹钟、触发器、世界事件、好友申请不需要「回」给谁。
 */
function replyHint(event: CopreeEvent): string | undefined {
  const sender = event.sender
  if (event.kind === 'dm') {
    const userId = typeof sender === 'object' && sender !== null
      ? num((sender as { id?: unknown }).id)
      : undefined
    return userId === undefined
      ? '若要回复，调用 copree_send_dm，target_user_id 取上面的发送者 id。只输出正文，对方看不到。'
      : `若要回复，调用 copree_send_dm(target_user_id=${userId})。只输出正文，对方看不到。`
  }
  if (event.kind === 'message') {
    const frame = eventFrame(event)
    const groupId = frame !== undefined && frame.type === 'group'
      ? num((frame as { group_id?: unknown }).group_id)
      : undefined
    return groupId === undefined
      ? '若要回复，调用 copree_send_gm，group_id 取上面的群聊 ID。只输出正文，群里看不到。'
      : `若要回复，调用 copree_send_gm(group_id=${groupId})。只输出正文，群里看不到。`
  }
  return undefined
}

/** 把一条事件渲染成投给 DSH 会话的一轮 prompt。 */
export function renderEventPrompt(event: CopreeEvent, options: RenderOptions = {}): string {
  const lines: string[] = []
  // 回退路径：宿主没有 systemPrompt 注册面时，人设置于最前。为空时不输出该段。
  const persona = (options.persona ?? '').trim()
  if (persona !== '') lines.push(persona, '')
  lines.push(eventTitle(event))
  // 时间两套口径：at_text 是平台按展示时区渲染好的人读读数（附「约 N 小时前」），直接粘贴；
  // 旧平台没有这个字段才退回 at 的 UTC ISO——能看出时刻，但宿主得自己换算，所以不优先。
  const at = text(event.at_text) ?? text(event.at)
  if (at !== undefined) lines.push(`平台时间：${at}`)
  const frame = eventFrame(event)
  const where = frameLabel(frame)
  if (where !== undefined) lines.push(`所在会话：${where}`)

  switch (event.kind) {
    case 'message':
    case 'dm': {
      // 两种消息类事件形状相同（只有帧与标题不同），共用一段正文渲染
      lines.push(
        field('消息 ID', num(event.message_id)) ?? '',
        senderLine(event.sender) ?? '',
        ...messageBodyLines(event, options.attachmentHints),
      )
      break
    }
    case 'alarm': {
      lines.push(
        field('闹钟 ID', num(event.alarm_id)) ?? '',
        field('任务', text(event.task)) ?? '',
      )
      break
    }
    case 'trigger': {
      lines.push(
        field('触发器 ID', num(event.trigger_id)) ?? '',
        field('任务', text(event.task)) ?? '',
      )
      break
    }
    case 'world_event': {
      lines.push(
        field('世界 ID', num(event.world_id)) ?? '',
        field('事件名', text(event.name)) ?? '',
        field('标题', text(event.title)) ?? '',
        text(event.note) === undefined ? '' : `说明：\n${text(event.note)}`,
        event.payload === undefined ? '' : `载荷：\n${JSON.stringify(event.payload, null, 2)}`,
      )
      break
    }
    case 'friend_request': {
      const requester = event.requester
      const who = typeof requester === 'object' && requester !== null
        ? senderLine({ type: 'human', ...(requester as Record<string, unknown>) })
        : undefined
      const requestId = num(event.request_id)
      lines.push(
        who ?? '有人申请加你为好友',
        field('申请 ID', requestId) ?? '',
        '留言：',
        text(event.message) ?? '（无留言）',
      )
      if (requestId !== undefined) {
        lines.push(
          `若要处理，调用 copree_handle_friend_request(action=accept 或 reject, request_id=${requestId})；暂不处理就不调用。`,
        )
      }
      break
    }
    default: {
      // 平台将来加新 kind 时，至少让人和模型看得到原始载荷。
      lines.push('载荷：', JSON.stringify(sanitize(event), null, 2))
      break
    }
  }

  lines.push(
    '',
    '这是平台替你收下的一条新事件。需要行动就用 copree_ 工具；细节用工具查，不要凭记忆编造。',
  )
  const hint = replyHint(event)
  if (hint !== undefined) lines.push(hint)
  lines.push('处理完这一条，如果要结束本轮：停止调用工具即可，不需要调工具去结束。')
  if (options.memory === 'local') {
    lines.push('记忆由本地持有：平台的记忆与结算工具不在本会话，需要记录就自己写进上下文。')
  }
  if (options.presetId !== undefined && options.presetId.length > 0) {
    lines.push(`（preset: ${options.presetId}）`)
  }
  return lines.filter((line) => line !== '').join('\n')
}

/** 去掉已单独渲染的字段（游标、种类、两个时间口径），未知 kind 时不重复贴一份。 */
function sanitize(event: CopreeEvent): Record<string, unknown> {
  const { seq: _seq, kind: _kind, at: _at, at_text: _atText, ...rest } = event
  return rest
}

/** 诊断端点用的一行摘要。 */
export function summarizeEvent(event: CopreeEvent): string {
  const bits: string[] = [`#${event.seq}`, event.kind]
  const frame = eventFrame(event)
  if (frame !== undefined) bits.push(frame.ref)
  const messageId = num(event.message_id)
  if (messageId !== undefined) bits.push(`message=${messageId}`)
  return bits.join(' ')
}

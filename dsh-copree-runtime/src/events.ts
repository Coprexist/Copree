// SPDX-License-Identifier: MIT
/**
 * 事件 → prompt 文本（纯函数，可单测）。
 *
 * 输入是 `fetch_events` 返回的一条事件；载荷字段见 runtime-integration.md §3：
 *   message   conversation_type(group) / group_id / message_id / content / sender_type / sender_id
 *   dm        conversation_type(dm) / session_id / message_id / content / sender_id
 *   alarm     alarm_id / task
 *   trigger   trigger_id / task
 *   world_event name / title / payload / note
 * 未知 kind 不丢：把整条载荷原样贴出来，保证前向兼容；但绝不替平台发明字段。
 */

export interface CopreeEvent {
  seq: number
  kind: string
  at?: string
  /** 展示时区的人读读数（附「约 N 小时前」），提示词直接用；旧平台没有。 */
  at_text?: string
  [key: string]: unknown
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

function senderLine(senderType: unknown, senderId: unknown): string | undefined {
  const type = text(senderType)
  const id = num(senderId)
  if (type === undefined && id === undefined) return undefined
  return `发送者：${type ?? '未知'}${id === undefined ? '' : `（id=${id}）`}`
}

/** 确定这条事件该叫什么。 */
export function eventLabel(kind: string): string {
  switch (kind) {
    case 'message': return '群消息'
    case 'dm': return '私信'
    case 'alarm': return '闹钟到点'
    case 'trigger': return '时间触发器到点'
    case 'world_event': return '世界事件'
    default: return `未知事件（${kind}）`
  }
}

/** 单条事件的正文标题，例如 `【Copree 事件 #12 · 群消息】`。 */
export function eventTitle(event: CopreeEvent): string {
  return `【Copree 事件 #${event.seq} · ${eventLabel(event.kind)}】`
}

/**
 * 回话口径。
 *
 * DSH 这一侧输出的正文只留在本地会话里，不会进 Copree——平台只认投递过的消息。
 * 所以「回复」在这里是一个动作，不是一段文字。把工具名和目标直接写出来，比让模型
 * 从「需要行动就用 copree_ 工具」自己推断少一次失误（2026-12-07 实测：输出了正文
 * 就结束，对方什么都没收到）。
 *
 * 只给需要回话的两类事件：闹钟、触发器、世界事件不需要「回」给谁。
 */
function replyHint(event: CopreeEvent): string | undefined {
  if (event.kind === 'dm') {
    const userId = num(event.sender_id)
    return userId === undefined
      ? '若要回复，调用 copree_send_dm，target_user_id 取上面的发送者 id。只输出正文，对方看不到。'
      : `若要回复，调用 copree_send_dm(target_user_id=${userId})。只输出正文，对方看不到。`
  }
  if (event.kind === 'message') {
    const groupId = num(event.group_id)
    return groupId === undefined
      ? '若要回复，调用 copree_send_gm，group_id 取上面的群聊 ID。只输出正文，群里看不到。'
      : `若要回复，调用 copree_send_gm(group_id=${groupId})。只输出正文，群里看不到。`
  }
  return undefined
}

/**
 * 把一条事件渲染成投给 DSH 会话的一轮 prompt。
 *
 * @param event - `fetch_events` 返回的一条事件。
 * @param presetId - 当前会话的 agent preset（只用于日志/诊断文本，可为空）。
 */
export function renderEventPrompt(event: CopreeEvent, presetId?: string): string {
  const lines: string[] = [eventTitle(event)]
  // 时间两套口径：at_text 是平台按展示时区渲染好的人读读数（附「约 N 小时前」），直接粘贴；
  // 旧平台没有这个字段才退回 at 的 UTC ISO——能看出时刻，但宿主得自己换算，所以不优先。
  const at = text(event.at_text) ?? text(event.at)
  if (at !== undefined) lines.push(`平台时间：${at}`)

  switch (event.kind) {
    case 'message': {
      lines.push(
        field('会话类型', text(event.conversation_type)) ?? '',
        field('群聊 ID', num(event.group_id)) ?? '',
        field('消息 ID', num(event.message_id)) ?? '',
        senderLine(event.sender_type, event.sender_id) ?? '',
        '内容：',
        text(event.content) ?? '（事件里没有 content 字段）',
      )
      break
    }
    case 'dm': {
      lines.push(
        field('会话类型', text(event.conversation_type)) ?? '',
        field('私信会话 ID', num(event.session_id)) ?? '',
        field('消息 ID', num(event.message_id)) ?? '',
        field('发送者', num(event.sender_id) === undefined ? undefined : `id=${num(event.sender_id)}`) ?? '',
        '内容：',
        text(event.content) ?? '（事件里没有 content 字段）',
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
        field('事件名', text(event.name)) ?? '',
        field('标题', text(event.title)) ?? '',
        text(event.note) === undefined ? '' : `说明：\n${text(event.note)}`,
        event.payload === undefined ? '' : `载荷：\n${JSON.stringify(event.payload, null, 2)}`,
      )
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
  if (presetId !== undefined && presetId.length > 0) {
    lines.push(`（runtime preset: ${presetId}）`)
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
  const groupId = num(event.group_id)
  if (groupId !== undefined) bits.push(`group=${groupId}`)
  const messageId = num(event.message_id)
  if (messageId !== undefined) bits.push(`message=${messageId}`)
  return bits.join(' ')
}

/**
 * 引用摘要的前端纯逻辑：摘要优先、本地回退、撤回同步、草稿引用解析与正文截断。
 *
 * 被引用消息的展示模型只在这里派生：气泡引用、输入框引用条与消息列表高度估算共用同一份。
 * 摘要字段与后端 message_serializer.build_reply_summary 保持同一口径。
 */
import type { Message, ReplySummary } from '../types/chat'
import { firstImageAttachment, type ImageAttachmentRef } from './mime'
import { renderMentions, type MentionNames } from './mentions'

/** 引用正文的字符上限：与后端 REPLY_CONTENT_LIMIT 保持一致 */
export const REPLY_CONTENT_LIMIT = 200

/** 一条引用的展示模型：revoked/missing 为 true 时 QuotedMessage 只显示占位文案 */
export interface ReplyPreview {
  id: number
  sender: string
  content: string
  image?: ImageAttachmentRef
  revoked: boolean
  missing: boolean
}

export interface ReplyLookup {
  /** 按消息 id 取本地已加载的消息 */
  findMessage: (id: number) => Message | undefined
  /** 成员 id → 显示名：把正文里的 <@!id> 令牌渲染成名字 */
  mentionNames?: MentionNames
}

type ReplySource = Pick<Message, 'reply_to' | 'reply'>

/**
 * 引用正文截断：按 Unicode 字符计数，不超过 limit 个字符，且不截断 <@!id> 令牌。
 * 截断点落在令牌内部时回退到令牌起点；与后端 truncate_reply_content 同口径。
 */
export function truncateReplyContent(content: string | null | undefined, limit = REPLY_CONTENT_LIMIT): string {
  const chars = Array.from(content || '')
  if (chars.length <= limit) return chars.join('')
  let cut = limit
  for (let i = 0; i < chars.length;) {
    if (chars[i] === '<' && chars[i + 1] === '@' && chars[i + 2] === '!') {
      let j = i + 3
      while (j < chars.length && chars[j] >= '0' && chars[j] <= '9') j += 1
      if (j > i + 3 && chars[j] === '>') {
        const end = j + 1
        if (i < cut && cut < end) {
          cut = i
          break
        }
        i = end
        continue
      }
    }
    i += 1
  }
  return chars.slice(0, cut).join('')
}

/**
 * 解析一条消息的引用展示模型：后端 reply 摘要优先（跨页可用），缺失时回退本地消息列表。
 * 非回复消息返回 null；摘要被标记为撤回或缺失时直接返回对应占位状态。
 */
export function resolveReply(msg: ReplySource, lookup: ReplyLookup): ReplyPreview | null {
  const summary = msg.reply ?? null
  if (summary) {
    if (summary.revoked) {
      return { id: summary.id, sender: summary.sender_name || '', content: '', revoked: true, missing: false }
    }
    if (summary.missing) {
      return { id: summary.id, sender: '', content: '', revoked: false, missing: true }
    }
    const preview: ReplyPreview = {
      id: summary.id,
      sender: summary.sender_name || '?',
      content: renderMentions(truncateReplyContent(summary.content), lookup.mentionNames || {}),
      revoked: false,
      missing: false,
    }
    if (summary.image) preview.image = summary.image
    return preview
  }
  if (msg.reply_to == null) return null
  const quoted = lookup.findMessage(msg.reply_to)
  if (!quoted) {
    return { id: msg.reply_to, sender: '', content: '', revoked: false, missing: true }
  }
  if (quoted.revoked) {
    return {
      id: quoted.id,
      sender: quoted.sender_name || `用户${quoted.sender_id}`,
      content: '',
      revoked: true,
      missing: false,
    }
  }
  const preview: ReplyPreview = {
    id: quoted.id,
    sender: quoted.sender_name || `用户${quoted.sender_id}`,
    content: renderMentions(truncateReplyContent(quoted.content), lookup.mentionNames || {}),
    revoked: false,
    missing: false,
  }
  const image = firstImageAttachment(quoted.attachments)
  if (image) preview.image = image
  return preview
}

/** 解析输入框引用的草稿：只按消息 id 实时派生，目标缺失或已撤回时返回对应占位状态。 */
export function resolveDraftReply(replyId: number | null | undefined, lookup: ReplyLookup): ReplyPreview | null {
  if (replyId == null) return null
  return resolveReply({ reply_to: replyId, reply: null }, lookup)
}

/** 发送时使用的 reply_to：目标已撤回或不存在时返回 undefined，正文仍正常发送。 */
export function replyIdToSend(preview: ReplyPreview | null | undefined): number | undefined {
  if (!preview || preview.revoked || preview.missing) return undefined
  return preview.id
}

/**
 * 实时撤回同步：目标消息置为撤回，所有引用它的消息把 reply 摘要更新为
 * revoked=true、content=''、image=null。没有变化时返回原数组。
 */
export function applyMessageRevoked(messages: Message[], revokedId: number): Message[] {
  let changed = false
  const next = messages.map((msg) => {
    let updated = msg
    if (msg.id === revokedId && !msg.revoked) {
      updated = { ...updated, revoked: true, content: '' }
    }
    const referencesRevoked = msg.reply_to === revokedId || msg.reply?.id === revokedId
    if (referencesRevoked) {
      const base: ReplySummary = updated.reply ?? {
        id: revokedId,
        sender_name: '',
        content: '',
        image: null,
        revoked: false,
        missing: false,
      }
      const alreadyRevoked = base.revoked && base.content === '' && base.image === null && !base.missing
      if (!alreadyRevoked) {
        updated = {
          ...updated,
          reply: { ...base, id: revokedId, revoked: true, content: '', image: null, missing: false },
        }
      }
    }
    if (updated !== msg) changed = true
    return updated
  })
  return changed ? next : messages
}

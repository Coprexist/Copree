/**
 * 聊天消息与附件的接口形状：与后端消息接口一致，只声明前端读取的字段。
 *
 * 附件字段全部可选：历史导入的消息可能只有元数据（available=false 且无 file_id）。
 */
export interface ChatAttachment {
  file_id?: number
  name?: string
  size?: number
  mime_type?: string
  type?: string
  transcript?: string
  invitation_id?: number
  group_name?: string
  inviter_name?: string
  status?: string
  available?: boolean
  reason?: string
  emoji?: { pack?: string; id?: string; name?: string; size?: 's' | 'm' | 'l' }
}

/** 被引用消息的摘要：由后端随消息接口返回，非回复消息为 null */
export interface ReplySummary {
  id: number
  sender_name: string
  /** 被引用消息正文；已撤回时为空串，最长 200 个字符 */
  content: string
  /** 被引用消息的第一张图片；已撤回或没有图片时为 null */
  image: { file_id: number; name?: string } | null
  /** 被引用消息已撤回：正文与缩略图不下发 */
  revoked: boolean
  /** 被引用消息不存在（删除、越界或不在同一会话范围） */
  missing: boolean
}

export interface Message {
  id: number
  group_id?: number
  session_id?: string
  sender_type: string
  sender_id: number
  sender_name: string | null
  sender_avatar_url?: string | null
  content: string
  reply_to: number | null
  /** 被引用消息的摘要：历史列表、发送响应与 WS 推送同口径；旧数据可能不带 */
  reply?: ReplySummary | null
  read_at?: string | null
  attachments?: ChatAttachment[] | null
  source_public_id?: string | null
  via?: string | null
  message_type?: string
  sender_state?: string | null
  /** 被撤回了：正文不再显示（后端只回 revoked 标记，不给原文） */
  revoked?: boolean
  created_at: string
}

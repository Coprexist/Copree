// SPDX-License-Identifier: MIT
/**
 * 把一条 Copree 事件包装成投给 DSH 会话的用户消息。
 *
 * 为什么不用 `sessionController.prompt()`：那条路把 `source` 固定写死成
 * `{ kind: 'user', rpcId }`，在会话日志里和真人发言同形。DSH 的来源类型是
 * 可扩展的联合（每个生产者声明自己的 kind），定时任务用 `{kind:'schedule'}`、
 * 目标轮次用 `{kind:'goal', ...}`；这里照同样的做法声明 `{kind:'copree', ...}`，
 * 并带 `form:'relay'`（UI 把这条当「转述内容」，不是用户输入）。
 *
 * 唤醒语义不变：DSH 没有「只唤醒不投消息」的原语，投递的是这条消息本身；
 * 这里改的只是它的**来源标注**，让它可鉴别、可审计。
 */
import { randomUUID } from 'node:crypto'
import type { CopreeEvent } from '../types.ts'

/** DSH 附件存储返回的图片引用；本包只声明用到的字段。 */
export interface CopreeImageAttachment {
  attachmentId: string
  mediaType: string
  bytes: number
  width: number
  height: number
  name?: string
  originalDimensions?: { width: number; height: number }
}

export type CopreeMessageContentBlock =
  | { type: 'text'; text: string }
  | { type: 'image'; attachment: CopreeImageAttachment }

export interface CopreeEventMessageOptions {
  endpointId?: number
  agentId?: number
  presetId?: string
  /** 帧标识（`group:91` / `dm:9`）；AI 级事件没有。 */
  frameRef?: string
  /** 测试用：固定 message id。正式路径留空，生成随机 id。 */
  id?: string
  /** 已存入宿主附件存储的图片；按附件顺序追加到消息内容。 */
  images?: CopreeImageAttachment[]
}

export interface CopreeUserMessage {
  id: string
  role: 'user'
  content: CopreeMessageContentBlock[]
  source: {
    kind: 'copree'
    /** 外驻与 AI 身份（来自令牌/响铃指针；未知时省略）。 */
    endpointId?: number
    agentId?: number
    /** 平台事件序号：同一条事件重复投递时可据此去重/审计。 */
    seq: number
    /** 事件种类（message / dm / alarm / trigger / world_event / friend_request）。 */
    eventKind: string
    /** 帧标识：一条事件属于哪段对话。 */
    frameRef?: string
    /** UI 呈现形式：转述的内容，而不是用户亲手输入的发言。 */
    form: 'relay'
  }
}

/** 构造一条来源为 Copree 的用户消息。 */
export function buildCopreeEventMessage(
  event: CopreeEvent,
  text: string,
  options: CopreeEventMessageOptions = {},
): CopreeUserMessage {
  return {
    id: options.id ?? randomUUID(),
    role: 'user',
    content: [
      { type: 'text', text },
      ...(options.images ?? []).map((attachment): CopreeMessageContentBlock => ({
        type: 'image', attachment,
      })),
    ],
    source: {
      kind: 'copree',
      ...(options.endpointId === undefined ? {} : { endpointId: options.endpointId }),
      ...(options.agentId === undefined ? {} : { agentId: options.agentId }),
      seq: event.seq,
      eventKind: event.kind,
      ...(options.frameRef === undefined ? {} : { frameRef: options.frameRef }),
      form: 'relay',
    },
  }
}

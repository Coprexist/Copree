// SPDX-License-Identifier: MIT
/**
 * `copree_wake_frame`：从这一侧向另一个帧投一次消息。
 *
 * 它不是平台工具，是栖木自己的入口。实现就是「查落点 → 确保会话 → 投递」——
 * 与平台投递同一件事，只是发起方换成了模型，所以不需要新增投递种类。
 *
 * 只在 `per-frame` 落点注册：`single` 模式下所有帧共用一个会话，
 * 「唤醒另一个帧」实际是往自己这条会话再投一条，没有意义。
 */

export interface WakeFrameArgs {
  /** 目标帧标识：`group:91` / `dm:9`。 */
  target: string
  /** 要投给目标帧的内容。 */
  message: string
}

/** 宿主执行回调：由 loop 注入（它知道落点表与会话）。 */
export type WakeFrameHandler = (args: WakeFrameArgs) => Promise<string>

export const WAKE_FRAME_TOOL = 'copree_wake_frame'

// 帧标识的形态定义在 types.ts（协议层），这里只做转出，避免引用方分两处找。
export { isFrameRef } from '../types.ts'

export const WAKE_FRAME_DESCRIPTION = [
  '向另一个会话（帧）投一条消息，让那边的你接着处理。',
  'target 用帧标识：群聊 group:<群 id>，私聊 dm:<私聊会话 id>。',
  '用于一件在本轮里做不完、需要另一个群或私聊接着推进的事。',
  '投递是排队完成的：目标会话在跑时消息进它的收件箱，跑完接着跑。',
].join('')

export const WAKE_FRAME_PARAMETERS = {
  type: 'object',
  properties: {
    target: {
      type: 'string',
      description: '目标帧标识，形如 group:91 或 dm:9。',
    },
    message: {
      type: 'string',
      description: '要投给目标帧的内容：说明发生了什么、需要那边做什么。',
    },
  },
  required: ['target', 'message'],
  additionalProperties: false,
}

/** 校验工具入参；不合法直接抛错（DSH 会把错误交回模型）。 */
export function parseWakeFrameArgs(raw: unknown): WakeFrameArgs {
  if (typeof raw !== 'object' || raw === null) {
    throw new Error('copree_wake_frame 需要对象入参：{target, message}')
  }
  const { target, message } = raw as { target?: unknown; message?: unknown }
  if (typeof target !== 'string' || target.trim().length === 0) {
    throw new Error('copree_wake_frame 缺少 target（帧标识，形如 group:91）')
  }
  if (typeof message !== 'string' || message.trim().length === 0) {
    throw new Error('copree_wake_frame 缺少 message（要投给目标帧的内容）')
  }
  return { target: target.trim(), message: message.trim() }
}


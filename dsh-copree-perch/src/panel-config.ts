// SPDX-License-Identifier: MIT
/**
 * 面板的写接口：只接受「落点」这一件事。
 *
 * 落点是本进程的运行时状态，改完立刻生效；`cordis.patch.yml` 那份加载清单只决定
 * 装哪几只 AI，与落点无关——所以这里不碰配置文件，也不需要重启。
 */
import type { LandingMode } from './types.ts'

export interface LandingPatch {
  mode: LandingMode
  /** `single` 落点使用的已有会话；空串 = 新建会话（写进状态的仍是空串）。 */
  sessionId: string
}

export type PatchResult =
  | { ok: true; patch: LandingPatch }
  | { ok: false; reason: string }

const MODES: readonly LandingMode[] = ['per-frame', 'single']

/**
 * 把请求体解析成一次落点变更。
 *
 * 只认 `landing` 与 `sessionId` 两个键：面板点保存就这两件事，多出来的键 ignored
 * 而不是报错——协议演进时旧面板不会因为服务端多了个键就崩。认不出的值一律拒绝，
 * 不猜（猜错会把一只 AI 的事件倒进另一段会话）。
 */
export function parseLandingPatch(body: unknown): PatchResult {
  if (typeof body !== 'object' || body === null || Array.isArray(body)) {
    return { ok: false, reason: '请求体必须是一个对象' }
  }
  const raw = body as { landing?: unknown; sessionId?: unknown }
  if (raw.landing === undefined) return { ok: false, reason: '缺少 landing' }
  if (typeof raw.landing !== 'string' || !MODES.includes(raw.landing as LandingMode)) {
    return { ok: false, reason: 'landing 只能是 per-frame 或 single' }
  }
  const mode = raw.landing as LandingMode
  if (raw.sessionId !== undefined && typeof raw.sessionId !== 'string') {
    return { ok: false, reason: 'sessionId 必须是字符串' }
  }
  const sessionId = typeof raw.sessionId === 'string' ? raw.sessionId.trim() : ''
  // per-frame 下 sessionId 无意义：清掉，免得下次切回 single 时悄悄落到一段旧会话
  if (mode === 'per-frame' && sessionId !== '') {
    return { ok: true, patch: { mode, sessionId: '' } }
  }
  return { ok: true, patch: { mode, sessionId } }
}

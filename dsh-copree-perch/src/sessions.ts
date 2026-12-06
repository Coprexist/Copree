// SPDX-License-Identifier: MIT
/**
 * 会话列表：把 DSH 宿主给的会话摘要收成面板能展示的四个字段。
 *
 * 口径与 Copree 侧那块「DSH 会话」列表一致（dsh-copree/src/bridge.ts 的 sessionSummary）：
 * 标题取 title 投影折出来的字符串（摘要顶层没有这个字段），时间保持 DSH 的毫秒量纲。
 * 只留展示字段，projections 这类内部结构不外传给浏览器。
 */

export interface SessionSummary {
  sessionId: string
  title: string
  cwd: string
  /** 毫秒时间戳；0 = 宿主没给。 */
  updatedAt: number
  running: boolean
}

/**
 * 一条宿主的会话摘要 → 面板用的四个字段。
 *
 * 认不出的形状返回 undefined 而不是抛：会话列表来自宿主内部服务，字段随版本变，
 * 坏掉一条不该把整张列表弄没（面板侧过滤掉即可）。
 */
export function summaryOfSession(item: unknown): SessionSummary | undefined {
  if (item === null || typeof item !== 'object') return undefined
  const record = item as Record<string, unknown>
  const sessionId = typeof record.sessionId === 'string' ? record.sessionId.trim() : ''
  if (sessionId === '') return undefined
  const projections = record.projections
  const projected = projections !== null && typeof projections === 'object'
    ? (projections as { values?: Record<string, unknown> }).values?.title
    : undefined
  const title = typeof projected === 'string' && projected.trim() !== ''
    ? projected
    : (typeof record.title === 'string' ? record.title : '')
  return {
    sessionId,
    title,
    cwd: typeof record.cwd === 'string' ? record.cwd : '',
    updatedAt: typeof record.updatedAt === 'number' && Number.isFinite(record.updatedAt)
      ? record.updatedAt
      : 0,
    running: record.running === true,
  }
}

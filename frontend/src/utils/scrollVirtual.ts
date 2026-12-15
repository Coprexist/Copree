/**
 * 虚拟列表的高度与视口计算：纯函数，DOM 由调用方提供。
 *
 * 为什么单独一个文件：这份计算就是「滚动跳不跳」的全部判据——估算公式、累计偏移、
 * 渲染窗口、实测值替换估算值时要不要挪视口。它不该埋在组件里靠肉眼试；
 * scripts/check-scroll-anchoring.mjs 用断言表把它钉住。
 *
 * 一条约定：**渲染过的条目以实测为准，估算只给还没渲染到的部分兜底**。
 * 2026-12-13 之前是「只估不量」：中文按 28 字一行（实际 14~18 字）、图片一律 88px
 * （实际随原图比例）、Markdown 表格与代码块不估。误差随条目数累积，长会话滚动时
 * 位置与真实内容对不上，而且图片迟到加载后还会再跳一次。
 */

/** 一条消息里影响高度的部分（不依赖具体的消息类型） */
export interface HeightInput {
  content?: string | null
  attachments?: Array<{ mime_type?: string; transcript?: string }> | null
  reply_to?: number | null
}

/** 一行放得下多少个「宽度单位」：中文算 2，其余算 1 */
export const LINE_UNITS = 28
export const LINE_HEIGHT = 20
/** 气泡 + 间距 */
export const BASE_HEIGHT = 44
/** 非图片附件的固定高度 */
export const ATTACHMENT_HEIGHT = 88
/** 图片按常见比例估：宽 280、4:3 ≈ 210（原图比例拿不到时用它，实测会很快覆盖） */
export const IMAGE_HEIGHT = 210
/** 回复引用：被引的是图时多一张缩略图 */
export const REPLY_HEIGHT = 26
export const REPLY_IMAGE_HEIGHT = 44

/** 消息条数超过这个值才虚拟化；以下交给浏览器原生滚动（它自带滚动锚定） */
export const VIRTUALIZE_FROM = 200

/** 这个字符占几个宽度单位：CJK、全角标点、emoji 算 2 */
export function charUnits(ch: string): number {
  const code = ch.codePointAt(0) ?? 0
  if (
    (code >= 0x1100 && code <= 0x115f) ||
    (code >= 0x2e80 && code <= 0xa4cf) ||
    (code >= 0xac00 && code <= 0xd7a3) ||
    (code >= 0xf900 && code <= 0xfaff) ||
    (code >= 0xfe30 && code <= 0xfe6f) ||
    (code >= 0xff00 && code <= 0xff60) ||
    (code >= 0xffe0 && code <= 0xffe6) ||
    (code >= 0x1f300 && code <= 0x1faff) ||
    (code >= 0x20000 && code <= 0x3fffd)
  ) {
    return 2
  }
  return 1
}

/** 整段文本占几个宽度单位（换行按最长的一段算，不累计） */
export function textUnits(text: string): number {
  let units = 0
  for (const ch of text) units += charUnits(ch)
  return units
}

/** 估算行数：按真实宽度单位算，中文一行只放得下 14 字，不再是 28 字 */
export function estimateLines(text: string): number {
  const paragraphs = (text || '').split('\n')
  let lines = 0
  for (const p of paragraphs) lines += Math.max(1, Math.ceil(textUnits(p) / LINE_UNITS))
  return Math.max(1, lines)
}

/** 一条消息的估算高度（未实测时的占位） */
export function estimateItemHeight(msg: HeightInput, replyHasImage = false): number {
  let height = BASE_HEIGHT + estimateLines(msg.content || '') * LINE_HEIGHT
  for (const att of msg.attachments || []) {
    const mime = String(att?.mime_type || '')
    height += mime.startsWith('image/') ? IMAGE_HEIGHT : ATTACHMENT_HEIGHT
    const transcript = typeof att?.transcript === 'string' ? att.transcript.trim() : ''
    if (transcript) height += Math.min(2, Math.ceil(transcript.length / 22)) * 16
  }
  if (msg.reply_to) height += replyHasImage ? REPLY_IMAGE_HEIGHT : REPLY_HEIGHT
  return height
}

/** 前缀和：cum[i] 是第 i 条的顶部偏移，cum[n] 是总高度 */
export function cumulativeHeights(heights: number[]): number[] {
  const out: number[] = [0]
  let sum = 0
  for (const h of heights) {
    sum += h
    out.push(sum)
  }
  return out
}

/** 条数少时全渲染：浏览器原生滚动 + scroll anchoring 比自己画的虚拟列表稳 */
export function shouldVirtualize(count: number): boolean {
  return count > VIRTUALIZE_FROM
}

/**
 * 进对话时是否定位到首条未读。
 *
 * 判据是首条未读落在最新 recentLimit 条之内。满足时把视口放到首条未读；否则保持视口在
 * 最新，由未读通知提示条数并提供跳转入口。
 */
export function shouldLocateUnread(
  firstUnreadIndex: number,
  count: number,
  recentLimit: number,
): boolean {
  return firstUnreadIndex >= 0 && count - firstUnreadIndex <= recentLimit
}

/** 渲染窗口 [start, end)：视口上下各多留 overscanPx 像素、overscanCount 条 */
export function visibleRange(
  cum: number[],
  scrollTop: number,
  viewportHeight: number,
  overscanPx: number,
  overscanCount: number,
): { start: number; end: number } {
  const count = Math.max(0, cum.length - 1)
  if (count === 0) return { start: 0, end: 0 }
  const from = Math.max(0, scrollTop - overscanPx)
  const to = scrollTop + viewportHeight + overscanPx
  let start = 0
  while (start < count && cum[start + 1] <= from) start++
  let end = start
  while (end < count && cum[end] < to) end++
  end = Math.min(count, end + overscanCount)
  start = Math.max(0, start - overscanCount)
  return { start, end }
}

/**
 * 实测高度替换估算值时，视口要不要跟着挪。
 *
 * 只有「这条完全在视口上方」才补：它变高会把下方内容整体推下去，不补就是画面下移。
 * 顶部在视口内或下方时不补——那里变高只是往下顶，用户正在看的那一块没有移动。
 * 这条判定是「过了一会儿才跳」的修复点：图片、字体、代码高亮都是迟到的。
 *
 * @param itemBottomOffset 条目底边相对**滚动容器顶边**的偏移：负数=在视口上方，
 *   0=正好齐平，正数=在视口内或下方（与 getBoundingClientRect 的差值同一坐标系）*/

export function measureCompensation(
  itemBottomOffset: number,
  delta: number,
): number {
  if (!delta) return 0
  return itemBottomOffset <= 0 ? delta : 0
}

/**
 * 加载旧页时的锚点补偿：同一个元素在加载后移动了 delta 像素，scrollTop 就补同样的量，
 * 把它拉回原来的屏幕位置。
 *
 * 不用 scrollHeight 差值——虚拟列表的 scrollHeight 是累计估算值，用估算补估算会越补越偏。
 */
export function anchorCompensation(beforeTop: number, afterTop: number): number {
  return afterTop - beforeTop
}

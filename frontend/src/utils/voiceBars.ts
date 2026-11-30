/**
 * 语音波形的条数：时长 → 条数。
 *
 * 为什么单独一个文件：这是「整条长度随时长变」的唯一算法，既被 VoiceMessage 用，
 * 也要能被 scripts/check-voice-bars.mjs 断言（仓库前端没有测试框架，纯函数 + 断言表
 * 是本仓库的既有做法，见 utils/chatSidebarMode.ts）。
 *
 * 条宽是固定的，所以**条数直接决定整条长度**：
 *   16 条（下限，1 秒以内）→ 25 条（4 秒）→ 34 条（16 秒）→ 47 条（2 分钟）→ 48 条（138 秒起触顶）
 */

/** 下限：再短的语音也给这么多条，低于这个数就不像波形了 */
export const MIN_BARS = 16
/** 上限：到顶以后整条不再变长 */
export const MAX_BARS = 48
/** 基准条数：一条的宽度取自「这个条数时的步长」（VoiceMessage 的 BAR_STEP_*） */
export const BASE_BARS = 32

/**
 * 触顶点：到这个时长才顶到上限，再长就一样长。
 *
 * **斜率不是手调的数，由它反推**——想换触顶点只改这一个数。手调斜率最容易调出
 * 「16 秒就顶住」的版本：那样 2 分钟的语音又和 16 秒的一样长，等于把档位换了地方。
 */
export const TOUCH_TOP_SECONDS = 138

const BARS_PER_OCTAVE = (MAX_BARS - MIN_BARS) / Math.log2(TOUCH_TOP_SECONDS)

/**
 * 时长（秒）→ 条数。对数曲线：每翻一倍时长加固定的条数，长语音不会失控变长。
 *
 * 时长拿不到（元数据未到、流式、文件损坏）时按 BASE_BARS 占位，
 * 与元数据到达前的默认形状完全一致，不会闪一下。
 */
export function barsForDuration(seconds: number): number {
  if (!Number.isFinite(seconds) || seconds <= 0) return BASE_BARS
  const bars = MIN_BARS + BARS_PER_OCTAVE * Math.log2(Math.max(1, seconds))
  return Math.round(Math.min(MAX_BARS, Math.max(MIN_BARS, bars)))
}

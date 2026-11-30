/**
 * 语音波形条数的自测（纯函数 + 断言表，与 check-chat-sidebar-mode.mjs 同一套做法）。
 *
 * 钉四件事：
 *   1. 上下限：再短的语音 16 条，再长的 48 条；
 *   2. 4 秒 = 25 条：动斜率或触顶点时这条立刻红（第二个锚点，第一个是 32 条的基准；
 *      这条曾经是 32 条，改成「2 分钟才触顶」之后必然降到 25 条——是有意的，不是坏）；
 *   3. 触顶点落在 100~140 秒：100 秒还没顶格、140 秒已经顶格。曾经有过 16 秒就顶住的
 *      版本，那样 2 分钟的语音又和 16 秒一样长，等于把档位从一处搬到另一处；
 *   4. 单调不减：不能出现「更长的语音反而更短」。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

const src = readFileSync(new URL('../src/utils/voiceBars.ts', import.meta.url), 'utf8')
const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
const mod = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const { barsForDuration, BASE_BARS, MAX_BARS, MIN_BARS } = mod

/** [秒, 期望条数] */
const CASES = [
  [0.3, 16], [1, 16], [2, 21], [3, 23], [4, 25], [6, 28], [8, 30],
  [10, 31], [16, 34], [30, 38], [60, 43], [100, 46], [120, 47], [138, 48], [600, 48],
]

let bad = 0
for (const [seconds, want] of CASES) {
  const got = barsForDuration(seconds)
  if (got !== want) {
    console.error(`✗ ${seconds}s → ${got} 条，期望 ${want}`)
    bad += 1
  }
}

// 拿不到时长时等于基准条数（元数据到达前的占位形状，不能跟之后闪一下）
for (const v of [0, -1, NaN, Infinity]) {
  const got = barsForDuration(v)
  if (got !== BASE_BARS) {
    console.error(`✗ 时长 ${v} → ${got} 条，期望基准 ${BASE_BARS}`)
    bad += 1
  }
}

// 触顶窗口
if (barsForDuration(100) >= MAX_BARS) {
  console.error(`✗ 100 秒就触顶了（${barsForDuration(100)} 条）：长语音又全是一个长度`)
  bad += 1
}
if (barsForDuration(140) !== MAX_BARS) {
  console.error(`✗ 140 秒还没触顶（${barsForDuration(140)} 条，上限 ${MAX_BARS}）`)
  bad += 1
}

// 单调不减 + 不越界
let prev = 0
for (let s = 0.1; s <= 400; s += 0.1) {
  const n = barsForDuration(s)
  if (n < prev) {
    console.error(`✗ ${s.toFixed(1)}s 比前一个还短：${n} < ${prev}`)
    bad += 1
    break
  }
  if (n < MIN_BARS || n > MAX_BARS) {
    console.error(`✗ ${s.toFixed(1)}s 越界：${n}`)
    bad += 1
    break
  }
  prev = n
}

if (bad) {
  console.error(`\n条数曲线：${bad} 处不对`)
  process.exit(1)
}
console.log(
  `条数曲线通过（1s=${barsForDuration(1)}、4s=${barsForDuration(4)}、` +
  `60s=${barsForDuration(60)}、138s+=${barsForDuration(600)}）`,
)

/**
 * 上传进度换算的自测（纯函数 + 断言表，与 check-scroll-anchoring.mjs 同一套做法）。
 *
 * 钉三件事：
 *   1. 取整：进度以整数百分比显示，0 与 100 两端不越界；
 *   2. 夹紧：sent 超过 total、total 为 0 或负数、输入非有限值时，结果落在 0–100；
 *   3. 单调：sent 递增时百分比不下降。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

const src = readFileSync(new URL('../src/utils/uploadProgress.ts', import.meta.url), 'utf8')
const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
const mod = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const { uploadPercent } = mod

let bad = 0
const check = (label, got, want) => {
  if (got !== want) {
    console.error(`✗ ${label}：得到 ${got}，期望 ${want}`)
    bad += 1
  }
}

// ── 1. 取整与两端 ──
check('起始 0', uploadPercent(0, 100), 0)
check('一半', uploadPercent(50, 100), 50)
check('三分之一', uploadPercent(1, 3), 33)
check('三分之二', uploadPercent(2, 3), 67)
check('完成', uploadPercent(100, 100), 100)

// ── 2. 越界与非有限值 ──
check('sent 超过 total 夹到 100', uploadPercent(120, 100), 100)
check('sent 为负夹到 0', uploadPercent(-5, 100), 0)
check('total 为 0 返回 0', uploadPercent(0, 0), 0)
check('total 为负返回 0', uploadPercent(5, -1), 0)
check('sent 为 NaN 返回 0', uploadPercent(NaN, 100), 0)
check('total 为 NaN 返回 0', uploadPercent(5, NaN), 0)
check('sent 为 Infinity 返回 0', uploadPercent(Infinity, 100), 0)

// ── 3. 单调不减 ──
let prev = 0
for (let sent = 0; sent <= 100; sent += 1) {
  const got = uploadPercent(sent, 100)
  if (got < prev) {
    console.error(`✗ sent=${sent} 时百分比回退：${got} < ${prev}`)
    bad += 1
  }
  prev = got
}

if (bad > 0) {
  console.error(`\n${bad} 项不符`)
  process.exit(1)
}
console.log('上传进度换算断言全部通过')

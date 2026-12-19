/**
 * 服务连接状态的自测（纯函数 + 断言表，与 check-upload-progress.mjs 同一套做法）。
 *
 * 钉四件事：
 *   1. 显示延迟固定为 1 秒，短暂失败不立即弹出状态条；
 *   2. Retry-After 非法值回落 10 秒，并夹在 1–60 秒；
 *   3. 探测退避从 1 秒起按 2 倍增长，封顶于 Retry-After 与 5 秒，且连续失败只增不减；
 *   4. 状态机：连续失败不重置显示等待与探测计时，探测可切换降级，成功响应或探测成功立即恢复。
 */
import { fileURLToPath } from 'node:url'
import { buildSync } from 'esbuild'

const entry = fileURLToPath(new URL('../src/utils/serviceStatus.ts', import.meta.url))
const bundled = buildSync({
  entryPoints: [entry],
  bundle: true,
  write: false,
  format: 'esm',
  platform: 'node',
}).outputFiles[0].text
const mod = await import('data:text/javascript;base64,' + Buffer.from(bundled).toString('base64'))
const { SHOW_DELAY_MS, MAX_PROBE_INTERVAL_MS, clampRetryAfterSeconds, nextProbeDelayMs } = mod

let bad = 0
const check = (label, got, want) => {
  if (got !== want) {
    console.error(`✗ ${label}：得到 ${got}，期望 ${want}`)
    bad += 1
  }
}

// ── 1. 显示延迟 ──
check('首次失败后等待 1 秒再显示', SHOW_DELAY_MS, 1000)

// ── 2. Retry-After 夹紧 ──
check('未提供时回落 10 秒', clampRetryAfterSeconds(undefined), 10)
check('0 回落 10 秒', clampRetryAfterSeconds(0), 10)
check('负数回落 10 秒', clampRetryAfterSeconds(-3), 10)
check('NaN 回落 10 秒', clampRetryAfterSeconds(NaN), 10)
check('Infinity 回落 10 秒', clampRetryAfterSeconds(Infinity), 10)
check('字符串数字可用', clampRetryAfterSeconds('5'), 5)
check('低于下限夹到 1 秒', clampRetryAfterSeconds(0.2), 1)
check('高于上限夹到 60 秒', clampRetryAfterSeconds(999), 60)

// ── 3. 退避：1s、2s、4s，封顶 5s ──
check('探测间隔上限为 5 秒', MAX_PROBE_INTERVAL_MS, 5000)
check('第 1 次失败后等 1 秒', nextProbeDelayMs(1, 10), 1000)
check('第 2 次失败后等 2 秒', nextProbeDelayMs(2, 10), 2000)
check('第 3 次失败后等 4 秒', nextProbeDelayMs(3, 10), 4000)
check('第 4 次失败后封顶 5 秒', nextProbeDelayMs(4, 10), 5000)
check('第 5 次失败后仍为 5 秒', nextProbeDelayMs(5, 10), 5000)
check('Retry-After 为 2 秒时封顶 2 秒', nextProbeDelayMs(3, 2), 2000)
check('Retry-After 为 60 秒时仍封顶 5 秒', nextProbeDelayMs(9, 60), 5000)
check('非法失败次数按 1 次处理', nextProbeDelayMs(0, 10), 1000)
check('NaN 失败次数按 1 次处理', nextProbeDelayMs(NaN, 10), 1000)
check('极大失败次数不溢出', nextProbeDelayMs(9999, 60), 5000)

let prev = 0
for (let failures = 1; failures <= 12; failures += 1) {
  const got = nextProbeDelayMs(failures, 10)
  if (got < prev || got > MAX_PROBE_INTERVAL_MS) {
    console.error(`✗ failures=${failures} 时退避越界或回退：${got}（上一次 ${prev}）`)
    bad += 1
  }
  prev = got
}

// ── 4. 状态机：延迟显示、连续失败不重置、成功立即恢复 ──
const { reportUnavailable, reportReachable, getServiceStatusSnapshot } = mod

Object.defineProperty(globalThis, 'localStorage', {
  value: { getItem: () => null },
  configurable: true,
})

let fakeNow = 0
let nextTimerId = 1
const fakeTimers = new Map()
globalThis.setTimeout = (fn, delay = 0, ...args) => {
  const id = nextTimerId++
  fakeTimers.set(id, { fn, at: fakeNow + Math.max(0, Number(delay) || 0), args })
  return id
}
globalThis.clearTimeout = (id) => { fakeTimers.delete(id) }

function advance(ms) {
  const target = fakeNow + ms
  for (;;) {
    let pickedId = null
    let picked = null
    for (const [id, timer] of fakeTimers) {
      if (timer.at <= target && (!picked || timer.at < picked.at)) {
        pickedId = id
        picked = timer
      }
    }
    if (!picked) break
    fakeTimers.delete(pickedId)
    fakeNow = picked.at
    picked.fn(...picked.args)
  }
  fakeNow = target
}

const flush = () => new Promise((resolve) => setImmediate(resolve))
const snapshot = () => getServiceStatusSnapshot()
const stateText = () => JSON.stringify(snapshot())

let healthMode = 'fail'
let fetchCalls = 0
globalThis.fetch = async (url) => {
  if (!String(url).endsWith('/health')) throw new Error(`unexpected fetch: ${url}`)
  fetchCalls += 1
  if (healthMode === 'ok') return { ok: true, status: 200 }
  if (healthMode === 'degraded') return { ok: false, status: 503, json: async () => ({ code: 'DEGRADED' }) }
  throw new Error('offline')
}

async function resetMachine() {
  reportReachable()
  advance(60000)
  await flush()
  fakeTimers.clear()
  fakeNow = 0
  fetchCalls = 0
  healthMode = 'fail'
}

await resetMachine()
reportUnavailable('unreachable')
advance(500)
reportUnavailable('degraded')
advance(499)
check('显示等待期间不展示状态条', snapshot().visible, false)
advance(1)
await flush()
check('满 1 秒后按最新问题类型显示', stateText(), JSON.stringify({ issue: 'degraded', visible: true }))
check('显示后立即探测一次 /health', fetchCalls, 1)

reportUnavailable('unreachable')
advance(999)
await flush()
check('重复失败不重置探测计时', fetchCalls, 1)
advance(1)
await flush()
check('退避 1 秒后再次探测', fetchCalls, 2)
advance(1999)
await flush()
check('第二次失败后按 2 秒退避', fetchCalls, 2)
advance(1)
await flush()
check('退避 2 秒到点后第三次探测', fetchCalls, 3)

healthMode = 'degraded'
advance(3999)
await flush()
check('探测间隔未到时不切换状态', snapshot().issue, 'unreachable')
advance(1)
await flush()
check('探测返回 DEGRADED 后切换为降级', stateText(), JSON.stringify({ issue: 'degraded', visible: true }))

healthMode = 'ok'
advance(4999)
await flush()
check('探测成功前保持显示', snapshot().visible, true)
advance(1)
await flush()
check('探测成功后立即隐藏', stateText(), JSON.stringify({ issue: null, visible: false }))
const callsAtRecovery = fetchCalls
advance(20000)
await flush()
check('恢复后不再探测', fetchCalls, callsAtRecovery)

await resetMachine()
reportUnavailable('unreachable')
advance(500)
reportReachable()
advance(5000)
await flush()
check('显示等待期间恢复会取消展示', stateText(), JSON.stringify({ issue: null, visible: false }))
check('取消展示后不发起探测', fetchCalls, 0)

await resetMachine()
reportUnavailable('unreachable')
advance(1000)
await flush()
check('探测失败时保持显示', snapshot().visible, true)
reportReachable()
await flush()
check('成功响应立即隐藏', stateText(), JSON.stringify({ issue: null, visible: false }))
const callsAfterImmediateRecovery = fetchCalls
advance(15000)
await flush()
check('立即恢复后不再探测', fetchCalls, callsAfterImmediateRecovery)

if (bad > 0) {
  console.error(`\n${bad} 项不符`)
  process.exit(1)
}
console.log('服务连接状态断言全部通过')

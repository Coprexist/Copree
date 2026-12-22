/**
 * 消息定位滚动位置断言表。
 *
 * 钉住四件事：
 *   1. 可见区扣掉顶部头部让位与底部输入区，居中位置以可见区为准；
 *   2. 短消息居中，超过可见区 72% 的长消息改为顶部对齐并留 8px；
 *   3. top 模式一律顶部对齐；
 *   4. 滚动位置夹在 [0, scrollHeight - containerHeight]，已居中时不变；
 *   5. 定位到达判定：到达目标、超时或滚动停住都算结束，启动宽限内不误判停止。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

const src = readFileSync(new URL('../src/utils/scrollLocate.ts', import.meta.url), 'utf8')
const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
const mod = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const { resolveLocatePosition, isLocateSettled, LOCATE_TOP_GAP, LOCATE_LONG_RATIO } = mod

let bad = 0
const check = (label, got, want) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) {
    console.error('✗ ' + label + '：得到 ' + JSON.stringify(got) + '，期望 ' + JSON.stringify(want))
    bad += 1
  }
}

// 视口 600，头部让位 72，输入区 112：可见区 72..488，高度 416，中心 280
const base = {
  currentScrollTop: 1000,
  targetOffsetTop: 300,
  targetHeight: 60,
  containerHeight: 600,
  scrollHeight: 5000,
  paddingTop: 72,
  composerHeight: 112,
  mode: 'center',
}

// 1. 短消息居中：目标中心落在可见区中心（72 + 416/2 = 280）
// 目标内容顶部 = 1000 + 300 = 1300；期望顶部 = 280 - 30 = 250；滚动后 1050
const centered = resolveLocatePosition(base)
check('短消息滚动位置', centered.scrollTop, 1050)
check('短消息目标顶部落到可见区中央', centered.targetTop, 250)
check('短消息按居中处理', centered.centered, true)

// 底部输入区必须计入可见区：输入区 0 时中心下移到 336，顶部应为 306，scrollTop 变小
const noComposer = resolveLocatePosition({ ...base, composerHeight: 0 })
check('输入区为 0 时居中位置下移', noComposer.targetTop, 306)
check('扣除输入区后滚动位置不同', noComposer.scrollTop, 994)

// 2. 长消息：高度超过 416 * 0.72 ≈ 299.5 时改为顶部对齐（72 + 8 = 80）
const longTarget = { ...base, targetHeight: 400 }
const long = resolveLocatePosition(longTarget)
check('长消息顶部对齐到 80', long.targetTop, 80)
check('长消息滚动位置', long.scrollTop, 1220)
check('长消息不居中', long.centered, false)
check('恰好等于阈值仍居中', resolveLocatePosition({ ...base, targetHeight: 416 * LOCATE_LONG_RATIO }).centered, true)
check('超过阈值一个像素改顶部对齐', resolveLocatePosition({ ...base, targetHeight: 416 * LOCATE_LONG_RATIO + 1 }).centered, false)

// 3. top 模式：无论高度都顶部对齐
const topMode = resolveLocatePosition({ ...base, targetHeight: 40, mode: 'top' })
check('top 模式目标顶部在 80', topMode.targetTop, 80)
check('top 模式不居中', topMode.centered, false)
check('顶部对齐留白常量', LOCATE_TOP_GAP, 8)

// 4. 边界与夹紧
check('目标已在居中位置时滚动位置不变', resolveLocatePosition({
  ...base,
  currentScrollTop: 1050,
  targetOffsetTop: 300 - 50,
}).scrollTop, 1050)
check('滚到最顶部时夹到 0', resolveLocatePosition({
  ...base, currentScrollTop: 0, targetOffsetTop: 20, targetHeight: 60,
}).scrollTop, 0)
check('滚到最底部时夹到最大滚动位置', resolveLocatePosition({
  ...base, currentScrollTop: 4300, targetOffsetTop: 400, targetHeight: 60,
}).scrollTop, 4400)
check('内容不足一屏时滚动位置为 0', resolveLocatePosition({
  ...base, scrollHeight: 400, containerHeight: 600,
}).scrollTop, 0)
check('输入区占满可见区时不产生负位置', resolveLocatePosition({
  ...base, composerHeight: 600, currentScrollTop: 0, targetOffsetTop: 0, targetHeight: 60,
}).scrollTop, 0)
check('未知高度按顶部对齐', resolveLocatePosition({ ...base, targetHeight: 0 }).centered, false)
const fallback = resolveLocatePosition({ ...base, targetHeight: 0 })
check('未知高度目标顶部在 80', fallback.targetTop, 80)

// 5. 定位到达判定
check('到达目标立即结束', isLocateSettled({ elapsedMs: 0, sinceMoveMs: 0, distance: 0 }), true)
check('距离在容差内算到达', isLocateSettled({ elapsedMs: 100, sinceMoveMs: 100, distance: 2 }), true)
check('仍在移动不算结束', isLocateSettled({ elapsedMs: 500, sinceMoveMs: 40, distance: 80 }), false)
check('启动宽限内静止不误判', isLocateSettled({ elapsedMs: 120, sinceMoveMs: 120, distance: 80 }), false)
check('启动宽限后静止达到阈值算停住', isLocateSettled({ elapsedMs: 400, sinceMoveMs: 180, distance: 80 }), true)
check('刚过启动宽限但仍在移动不算停住', isLocateSettled({ elapsedMs: 400, sinceMoveMs: 60, distance: 80 }), false)
check('超时视为结束', isLocateSettled({ elapsedMs: 1500, sinceMoveMs: 10, distance: 80 }), true)
check('未到超时且持续移动不结束', isLocateSettled({ elapsedMs: 1499, sinceMoveMs: 10, distance: 80 }), false)
check('可自定义容差与超时', isLocateSettled({ elapsedMs: 0, sinceMoveMs: 0, distance: 6, tolerance: 8 }), true)
check('可自定义停住阈值', isLocateSettled({ elapsedMs: 300, sinceMoveMs: 100, distance: 80, stallMs: 100 }), true)

if (bad > 0) {
  console.error('\n' + bad + ' 项不符')
  process.exit(1)
}
console.log('消息定位滚动断言全部通过')

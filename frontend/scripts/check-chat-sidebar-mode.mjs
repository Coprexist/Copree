/**
 * 会话列表形态判定的自测。
 *
 * 仓库前端没有测试框架（只有 check-ui / check-i18n 这类脚本），这张表是纯输入输出，
 * 用断言表钉住就够。重点钉四件事：
 *   1. 窄屏永远没有 rail（没有「收起成头像列」这回事）；
 *   2. 有第二栏时收起就是 rail（平板默认就该有这一条）；
 *   3. expand=auto 按宽度选形态：>=1024 推挤、更窄浮层；选 overlay/push 则无视宽度；
 *   4. **列表页（/chat 没有选中会话）放不下两栏时整页铺满**，收起态与偏好都不生效——
 *      这一条曾经漏算，表现是平板列表页「铺满的容器里一条居中的头像列」。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

const src = readFileSync(new URL('../src/utils/chatSidebarMode.ts', import.meta.url), 'utf8')
const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
const mod = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const { resolveSidebarMode } = mod

/** [有第二栏, 够并排, 显示偏好, 展开方式, 是否展开, 列表页, 期望形态] */
const CASES = [
  // 对话页 · 窄屏：抽屉开/关，没有 rail
  [false, false, 'auto', 'auto', false, false, 'hidden'],
  [false, false, 'auto', 'auto', true, false, 'overlay'],
  [false, false, 'always', 'auto', false, false, 'overlay'],
  [false, false, 'never', 'auto', true, false, 'hidden'],

  // 对话页 · 有第二栏：收起=头像列（平板默认就是这一条）
  [true, false, 'auto', 'auto', false, false, 'rail'],
  [true, true, 'auto', 'auto', false, false, 'rail'],

  // 对话页 · expand=auto：按宽度选形态
  [true, false, 'auto', 'auto', true, false, 'overlay'],
  [true, true, 'auto', 'auto', true, false, 'push'],

  // 对话页 · 显式偏好无视宽度
  [true, true, 'auto', 'overlay', true, false, 'overlay'],
  [true, false, 'auto', 'overlay', true, false, 'overlay'],
  [true, false, 'auto', 'push', true, false, 'push'],

  [true, true, 'never', 'auto', true, false, 'hidden'],

  // 列表页 · 放不下两栏（<1024）= 整页铺满，收起态、偏好、"永不显示"都不生效
  [true, false, 'auto', 'auto', false, true, 'full'],   // ← 平板进 /chat 的默认态，曾经错成 rail
  [true, false, 'auto', 'auto', true, true, 'full'],
  [false, false, 'auto', 'auto', false, true, 'full'],  // 手机进 /chat
  [true, false, 'never', 'auto', false, true, 'full'],  // 否则列表页会变一片空白
  [true, false, 'auto', 'overlay', true, true, 'full'],
  [true, false, 'auto', 'push', true, true, 'full'],

  // 列表页 · 桌面（>=1024）保持「列表 + 右侧空态」两栏，走的还是下面这套
  [true, true, 'auto', 'auto', false, true, 'rail'],
  [true, true, 'auto', 'auto', true, true, 'push'],
]

let failed = 0
for (const [resident, roomy, visibility, expand, open, listPage, expected] of CASES) {
  const got = resolveSidebarMode({ resident, roomy, visibility, expand, open, listPage })
  if (got !== expected) {
    console.error('✗ resident=' + resident + ' roomy=' + roomy + ' ' + visibility + '/' + expand +
      ' open=' + open + ' 列表页=' + listPage + ' → ' + got + '，期望 ' + expected)
    failed += 1
  }
}

if (failed) {
  console.error('形态判定：' + failed + ' 条不符')
  process.exit(1)
}
console.log('形态判定通过（' + CASES.length + ' 条）')


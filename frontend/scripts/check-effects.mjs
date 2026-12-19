/**
 * 特效编译纯逻辑断言表（纯函数 + esbuild 打包加载）。
 *
 * 钉住四件事：
 *   1. keyframes 名称带插件与事件前缀，动画引用同步改名；
 *   2. 规则限定在 [data-fx-active="<插件>|<事件>"] 上，并包在减少动效媒体查询内；
 *   3. 只编译当前绑定且生效、声明了该事件的插件；
 *   4. 编译输出不含外部资源或表达式。
 */
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const entry = fileURLToPath(new URL('../src/utils/effects/css.ts', import.meta.url))
const result = await build({
  entryPoints: [entry],
  bundle: true,
  write: false,
  format: 'esm',
  platform: 'node',
  logLevel: 'silent',
})
const js = result.outputFiles[0].text
const { compileEffect, compileBoundEffects, buildEffectStylesheet } = await import(
  'data:text/javascript;base64,' + Buffer.from(js).toString('base64')
)

let bad = 0
const check = (label, condition, detail) => {
  if (!condition) {
    console.error('✗ ' + label + (detail ? '：' + detail : ''))
    bad += 1
  }
}
const normalize = (value) => {
  if (Array.isArray(value)) return value.map(normalize)
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map((key) => [key, normalize(value[key])]))
  }
  return value
}
const same = (label, got, want) => {
  const a = JSON.stringify(normalize(got))
  const b = JSON.stringify(normalize(want))
  check(label, a === b, '得到 ' + a + '，期望 ' + b)
}

const appear = {
  keyframes: '@keyframes soft-in { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }',
  animation: 'soft-in 280ms cubic-bezier(0.22, 1, 0.36, 1) both',
  duration_ms: 280,
}
const pulse = {
  keyframes: '@keyframes pulse { 0% { box-shadow: 0 0 0 0 rgb(var(--tw-primary-500) / 0); } 100% { box-shadow: 0 0 0 0 rgb(var(--tw-primary-500) / 0); } }',
  animation: 'pulse 520ms ease-out both',
  duration_ms: 520,
}

const compiled = compileEffect('effect-motion', 'message:appear', appear)
same('key 组成', compiled.key, 'effect-motion|message:appear')
same('时长', compiled.durationMs, 280)
check('减少动效包裹', compiled.css.startsWith('@media (prefers-reduced-motion: no-preference) { '))
check('关键帧重命名', compiled.css.includes('@keyframes fx-effect-motion-message_appear-soft-in {'))
check('动画名同步', compiled.css.includes('[data-fx-active="effect-motion|message:appear"] { animation: fx-effect-motion-message_appear-soft-in 280ms cubic-bezier(0.22, 1, 0.36, 1) both; }'))
check('不含外部资源', !/url\(|@import|expression/i.test(compiled.css), compiled.css)

const plugin = (id, events, effective = true) => ({
  id, name: id, description: '', category: 'effect', version: '1.0.0', author: '', icon: '',
  builtin: true, global_enabled: true, user_enabled: effective, effective, is_admin: false,
  effect: { events, runtime: '', config_schema: {}, errors: [] },
})
const plugins = [
  plugin('effect-motion', { 'message:appear': appear, 'message:mention': pulse }),
  plugin('effect-off', { typing: pulse }, false),
  plugin('effect-empty', {}),
]
const prefs = (effects) => ({ density: 'cozy', color_mode: 'default', effects })

const bound = compileBoundEffects(prefs({
  'message:appear': 'effect-motion',
  'message:mention': 'off',
  typing: 'effect-off',
}), plugins)
same('只编译生效且绑定的声明事件', bound.map((item) => item.event), ['message:appear'])
same('绑定关闭不编译', compileBoundEffects(prefs({ 'message:appear': 'off' }), plugins).length, 0)
same('插件未生效不编译', compileBoundEffects(prefs({ typing: 'effect-off' }), plugins).length, 0)
same('插件未声明事件不编译', compileBoundEffects(prefs({ 'message:mention': 'effect-empty' }), plugins).length, 0)
same('整套选择多事件', compileBoundEffects(prefs({
  'message:appear': 'effect-motion', 'message:mention': 'effect-motion',
}), plugins).map((item) => item.event), ['message:appear', 'message:mention'])

const sheet = buildEffectStylesheet(bound)
check('样式表包含编译规则', sheet.includes('[data-fx-active="effect-motion|message:appear"]'))
check('空样式表为空串', buildEffectStylesheet([]) === '')

if (bad > 0) {
  console.error('特效断言失败：' + bad + ' 项')
  process.exit(1)
}
console.log('特效断言全部通过')

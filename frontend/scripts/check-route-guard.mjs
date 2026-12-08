/**
 * 布局跳转判定的自测（纯函数 + 断言表，与 check-voice-bars.mjs 同一套做法）。
 *
 * 钉四件事：
 *   1. 尾斜杠不算差别：/setup/ 与 /setup 是同一处，不能因为多一个斜杠就弹回向导；
 *   2. 前缀按「段」匹配：/agents/create/step2 算向导内部，/agents/create-other 不算；
 *   3. 三种跳转的条件与优先级：未登录先于向导，向导先于桌面配置；
 *   4. 存储读不到（隐私模式抛 SecurityError）时当作没配过，不能把异常抛给渲染层。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

const src = readFileSync(new URL('../src/utils/routeGuard.ts', import.meta.url), 'utf8')
const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
const mod = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const { isWithinPath, resolveLayoutRedirect, readInstanceUrl, WIZARD_PATHS } = mod

let bad = 0
const check = (label, got, want) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) {
    console.error(`✗ ${label}：得到 ${JSON.stringify(got)}，期望 ${JSON.stringify(want)}`)
    bad += 1
  }
}

// ── 1. 前缀按段比较，尾斜杠不算差别 ──
/** [pathname, base, 是否命中] */
const WITHIN = [
  ['/setup', '/setup', true],
  ['/setup/', '/setup', true],
  ['/setup/step2', '/setup', true],
  ['/setup2', '/setup', false],
  ['/setup-other', '/setup', false],
  ['/agents/create', '/agents/create', true],
  ['/agents/create/step2', '/agents/create', true],
  ['/agents/create-other', '/agents/create', false],
  ['/agents', '/agents/create', false],
  ['/', '/setup', false],
  ['/', '/', true],
]
for (const [pathname, base, want] of WITHIN) {
  check(`isWithinPath(${pathname}, ${base})`, isWithinPath(pathname, base), want)
}

// ── 2. 跳转条件与优先级 ──
const notReady = { setup_completed: false }
const ready = { setup_completed: true }
/** [说明, 输入, 期望跳转（null = 就地渲染）] */
const REDIRECTS = [
  ['未登录先去登录',
    { pathname: '/chat', user: null, isTauri: false, instanceUrl: null }, '/login'],
  ['未登录时不判向导',
    { pathname: '/setup', user: null, isTauri: false, instanceUrl: null }, '/login'],
  ['向导没走完跳向导',
    { pathname: '/chat', user: notReady, isTauri: false, instanceUrl: null }, '/setup'],
  ['向导内部放行',
    { pathname: '/setup', user: notReady, isTauri: false, instanceUrl: null }, null],
  ['向导内部带尾斜杠也放行',
    { pathname: '/setup/', user: notReady, isTauri: false, instanceUrl: null }, null],
  ['创建 AI 那一步放行',
    { pathname: '/agents/create', user: notReady, isTauri: false, instanceUrl: null }, null],
  ['创建流程的子步骤放行',
    { pathname: '/agents/create/step2', user: notReady, isTauri: false, instanceUrl: null }, null],
  ['只是名字像创建页的不放行',
    { pathname: '/agents/create-other', user: notReady, isTauri: false, instanceUrl: null }, '/setup'],
  ['向导走完不再拦',
    { pathname: '/chat', user: ready, isTauri: false, instanceUrl: null }, null],
  ['桌面端没配实例去配置页',
    { pathname: '/chat', user: ready, isTauri: true, instanceUrl: null }, '/instance-setup'],
  ['配置页自身放行',
    { pathname: '/instance-setup', user: ready, isTauri: true, instanceUrl: null }, null],
  ['配置页带尾斜杠也放行',
    { pathname: '/instance-setup/', user: ready, isTauri: true, instanceUrl: null }, null],
  ['配过实例就不再拦',
    { pathname: '/chat', user: ready, isTauri: true, instanceUrl: 'http://127.0.0.1:8080' }, null],
  ['浏览器里不判实例',
    { pathname: '/chat', user: ready, isTauri: false, instanceUrl: null }, null],
  ['向导优先于实例配置',
    { pathname: '/chat', user: notReady, isTauri: true, instanceUrl: null }, '/setup'],
]
for (const [label, input, want] of REDIRECTS) {
  check(`redirect ${label}`, resolveLayoutRedirect(input), want)
}

// ── 3. 存储读不到时不能抛 ──
const throwing = { getItem() { throw new Error('SecurityError: 该环境禁用了存储') } }
check('禁用存储时返回 null', readInstanceUrl(throwing), null)
check('没有存储对象时返回 null', readInstanceUrl(null), null)
check('正常读取', readInstanceUrl({ getItem: () => 'http://127.0.0.1:8080' }), 'http://127.0.0.1:8080')
check('未配置时返回 null', readInstanceUrl({ getItem: () => null }), null)

// ── 4. 向导白名单本身不许空 ──
if (!Array.isArray(WIZARD_PATHS) || WIZARD_PATHS.length === 0) {
  console.error('✗ WIZARD_PATHS 为空：向导内部就无处可去了')
  bad += 1
}

if (bad > 0) {
  console.error(`\n✗ 跳转判定有 ${bad} 处不符合预期`)
  process.exit(1)
}
console.log(`✓ 布局跳转判定：${WITHIN.length + REDIRECTS.length + 4} 条断言通过`)

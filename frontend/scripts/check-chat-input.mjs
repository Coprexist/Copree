/**
 * 聊天输入纯逻辑自测（纯函数 + 断言表）：输入法组合态判定与草稿存取规则。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

async function load(path) {
  const src = readFileSync(new URL(path, import.meta.url), 'utf8')
  const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const { isImeComposing, shouldSubmitOnEnter } = await load('../src/utils/chatKeys.ts')
const { draftKey, loadDraft, saveDraft, clearDraft } = await load('../src/utils/draftStorage.ts')

let bad = 0
const check = (label, got, want) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) {
    console.error(`✗ ${label}：得到 ${JSON.stringify(got)}，期望 ${JSON.stringify(want)}`)
    bad += 1
  }
}

const key = (over = {}) => ({
  key: 'Enter', shiftKey: false, ctrlKey: false, metaKey: false, isComposing: false, keyCode: 13, ...over,
})

// 输入法组合态
check('isComposing 判定为组合态', isImeComposing({ isComposing: true }), true)
check('keyCode 229 判定为组合态', isImeComposing({ keyCode: 229 }), true)
check('普通按键不是组合态', isImeComposing({ isComposing: false, keyCode: 13 }), false)
check('组合态 Enter 不发送', shouldSubmitOnEnter(key({ isComposing: true })), false)
check('Safari 229 Enter 不发送', shouldSubmitOnEnter(key({ keyCode: 229 })), false)
check('普通 Enter 发送', shouldSubmitOnEnter(key()), true)
check('Shift+Enter 换行不发送', shouldSubmitOnEnter(key({ shiftKey: true })), false)
check('Ctrl+Enter 默认不发送', shouldSubmitOnEnter(key({ ctrlKey: true })), false)
check('启用修饰键时 Ctrl+Enter 发送', shouldSubmitOnEnter(key({ ctrlKey: true, allowModifier: true })), true)
check('启用修饰键时 Meta+Enter 发送', shouldSubmitOnEnter(key({ metaKey: true, allowModifier: true })), true)
check('启用修饰键时 Shift+Enter 仍不发送', shouldSubmitOnEnter(key({ shiftKey: true, allowModifier: true })), false)
check('非 Enter 键不发送', shouldSubmitOnEnter(key({ key: 'a' })), false)

// 草稿存取（内存版 localStorage）
const store = new Map()
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => { store.set(k, String(v)) },
  removeItem: (k) => { store.delete(k) },
}
check('key 按会话隔离', draftKey('group', 7) !== draftKey('dm', 7), true)
saveDraft('group', 7, '  你好  ')
check('保存时去首尾空白', loadDraft('group', 7), '你好')
check('读写按 key 隔离', loadDraft('dm', 7), '')
clearDraft('group', 7)
check('清除后为空串', loadDraft('group', 7), '')
saveDraft('group', 7, '')
check('空内容删除键', store.has('draft_group_7'), false)
saveDraft('group', 7, 'x'.repeat(100_001))
check('超过上限不保存', store.has('draft_group_7'), false)
const throwing = globalThis.localStorage
globalThis.localStorage = { getItem() { throw new Error('denied') }, setItem() { throw new Error('denied') }, removeItem() { throw new Error('denied') } }
check('存储异常读取回落空串', loadDraft('group', 8), '')
let threw = false
try { saveDraft('group', 8, '草稿'); clearDraft('group', 8) } catch { threw = true }
check('存储异常保存/清除不抛错', threw, false)
globalThis.localStorage = throwing

if (bad > 0) {
  console.error(`\n${bad} 项不符`)
  process.exit(1)
}
console.log('聊天输入断言全部通过')

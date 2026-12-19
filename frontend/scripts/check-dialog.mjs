#!/usr/bin/env node
/**
 * 弹窗栈、滚动锁与确认队列的断言（纯函数 + 断言表，与 check-route-guard.mjs 同一套做法）。
 *
 * 钉四件事：
 *   1. 嵌套与乱序关闭时，滚动锁只在引用计数归零时恢复，重复释放幂等；
 *   2. ESC 只由栈顶消费，同一事件对象只消费一次，输入法合成中的 ESC 不处理；
 *   3. 非字符串 message 未显式给 key 时按请求唯一建键，字符串 message 按 title + message 去重；
 *   4. dispose() 把所有 pending（当前 + 排队）resolve(false) 并清空。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

async function loadTs(rel) {
  const src = readFileSync(new URL(rel, import.meta.url), 'utf8')
  const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const { createDialogStack } = await loadTs('../src/utils/dialogStack.ts')
const { createConfirmQueue } = await loadTs('../src/utils/confirmQueue.ts')

let total = 0
let bad = 0
const check = (label, got, want) => {
  total += 1
  if (JSON.stringify(got) !== JSON.stringify(want)) {
    console.error(`✗ ${label}：得到 ${JSON.stringify(got)}，期望 ${JSON.stringify(want)}`)
    bad += 1
  }
}

/** Promise 超时保护：实现回归成不 resolve 时脚本报错退出，不挂起 */
const wait = (promise) => Promise.race([
  promise,
  new Promise((_, reject) => setTimeout(() => reject(new Error('Promise 在 200ms 内未 resolve')), 200)),
])

const makeBody = (overflow = '') => ({ style: { overflow }, dataset: {} })

// ── 1. 嵌套计数恢复 ──
{
  const body = makeBody('scroll')
  const stack = createDialogStack({ getBody: () => body })
  const release = stack.open()
  check('打开时 body 滚动锁定为 hidden', body.style.overflow, 'hidden')
  check('打开时设置 body.dataset.modalOpen', body.dataset.modalOpen, '1')
  release()
  check('单层关闭后恢复进入前的 overflow', body.style.overflow, 'scroll')
  check('单层关闭后移除 body.dataset.modalOpen', body.dataset.modalOpen, undefined)
  check('单层关闭后计数归零', stack.count(), 0)
}

{
  const body = makeBody('scroll')
  const stack = createDialogStack({ getBody: () => body })
  const releaseOuter = stack.open()
  const releaseInner = stack.open()
  releaseOuter()
  check('先关外层时滚动仍锁定', body.style.overflow, 'hidden')
  check('先关外层时 dataset 标记保留', body.dataset.modalOpen, '1')
  releaseInner()
  check('最后关闭时恢复进入前的 overflow', body.style.overflow, 'scroll')
  check('最后关闭时移除 dataset 标记', body.dataset.modalOpen, undefined)
}

{
  const body = makeBody('auto')
  const stack = createDialogStack({ getBody: () => body })
  const releaseOuter = stack.open()
  const releaseInner = stack.open()
  releaseInner()
  check('先关内层时滚动仍锁定', body.style.overflow, 'hidden')
  check('先关内层时计数剩 1', stack.count(), 1)
  releaseOuter()
  check('再关外层时恢复 overflow', body.style.overflow, 'auto')
}

{
  const body = makeBody('auto')
  const stack = createDialogStack({ getBody: () => body })
  const release1 = stack.open()
  const release2 = stack.open()
  const release3 = stack.open()
  release2()
  check('三层乱序关闭中间层后仍锁定', body.style.overflow, 'hidden')
  release1()
  check('三层乱序关闭底层后仍锁定', body.style.overflow, 'hidden')
  check('三层乱序关闭时不提前移除 dataset 标记', body.dataset.modalOpen, '1')
  release3()
  check('三层全部关闭后恢复 overflow', body.style.overflow, 'auto')
  check('三层全部关闭后计数归零', stack.count(), 0)
}

{
  const body = makeBody('scroll')
  const stack = createDialogStack({ getBody: () => body })
  const releaseOuter = stack.open()
  const releaseInner = stack.open()
  releaseInner()
  releaseInner()
  check('重复释放内层不减少其他层的计数', stack.count(), 1)
  check('重复释放内层不提前解锁', body.style.overflow, 'hidden')
  releaseOuter()
  check('重复释放后最后关闭仍恢复 overflow', body.style.overflow, 'scroll')
  check('重复释放后计数归零', stack.count(), 0)
  releaseOuter()
  check('关闭后再次释放不把计数减成负数', stack.count(), 0)
}

{
  const body = makeBody('')
  const stack = createDialogStack({ getBody: () => body })
  const first = stack.open()
  first()
  check('进入前 overflow 为空串时恢复为空串', body.style.overflow, '')
  const second = stack.open()
  check('关闭后重新打开再次锁定', body.style.overflow, 'hidden')
  second()
  check('重新打开再关闭仍恢复为空串', body.style.overflow, '')
}

// ── 2. 栈顶 ESC ──
{
  const stack = createDialogStack({ getBody: () => makeBody() })
  const calls = []
  const release = stack.open(() => calls.push('only'))
  check('单层 ESC 返回已处理', stack.handleEscape({ key: 'Escape' }), true)
  check('单层 ESC 调用 onClose 一次', calls, ['only'])
  release()
}

{
  const stack = createDialogStack({ getBody: () => makeBody() })
  const calls = []
  const releaseLower = stack.open(() => calls.push('lower'))
  const releaseUpper = stack.open(() => calls.push('upper'))
  const upperId = stack.topId()
  const ev = { key: 'Escape' }
  check('嵌套时 ESC 由栈顶处理', stack.handleEscape(ev), true)
  check('嵌套时只有栈顶 onClose 被调用', calls, ['upper'])
  check('同一事件对象第二次处理返回 false', stack.handleEscape(ev), false)
  check('同一事件对象不会关闭下层', calls, ['upper'])
  check('onClose 未释放前顶层仍在栈顶', stack.topId(), upperId)
  check('新事件对象再次由当前栈顶响应', stack.handleEscape({ key: 'Escape' }), true)
  check('新事件只调用当前栈顶 onClose', calls, ['upper', 'upper'])
  releaseUpper()
  check('顶层关闭后 ESC 轮到下层', stack.handleEscape({ key: 'Escape' }), true)
  check('顶层关闭后下层 onClose 被调用', calls, ['upper', 'upper', 'lower'])
  releaseLower()
}

{
  const stack = createDialogStack({ getBody: () => makeBody() })
  const calls = []
  const releaseLower = stack.open(() => calls.push('lower'))
  const releaseUpper = stack.open()
  check('栈顶无 onClose 时消费 ESC', stack.handleEscape({ key: 'Escape' }), true)
  check('栈顶无 onClose 时不穿透下层', calls, [])
  releaseUpper()
  releaseLower()
}

{
  const stack = createDialogStack({ getBody: () => makeBody() })
  const calls = []
  const release = stack.open(() => calls.push('top'))
  check('非 Escape 键不处理', stack.handleEscape({ key: 'Enter' }), false)
  check('输入法合成中的 ESC 不处理', stack.handleEscape({ key: 'Escape', isComposing: true }), false)
  check('输入法合成中的 ESC 不调用 onClose', calls, [])
  check('普通 ESC 仍响应', stack.handleEscape({ key: 'Escape' }), true)
  check('普通 ESC 调用 onClose', calls, ['top'])
  release()
}

{
  const stack = createDialogStack({ getBody: () => makeBody() })
  check('空栈 ESC 返回 false', stack.handleEscape({ key: 'Escape' }), false)
  check('空栈 topId 为 null', stack.topId(), null)
  const release1 = stack.open()
  const id1 = stack.topId()
  const release2 = stack.open()
  const id2 = stack.topId()
  check('每个弹窗注册唯一 id', id1 !== id2 && id1 !== null && id2 !== null, true)
  release2()
  check('关闭顶层后 topId 回到下层', stack.topId(), id1)
  release1()
  check('全部关闭后 topId 为 null', stack.topId(), null)
}

// ── 3. 非字符串去重键 ──
{
  const q = createConfirmQueue()
  const message = { type: 'div', props: { children: '不可恢复' } }
  const p1 = q.request({ title: '删除？', message })
  const p2 = q.request({ title: '删除？', message: { type: 'div', props: { children: '清除' } } })
  const p3 = q.request({ title: '删除？', message })
  check('非字符串 message 同 title 不合并', p1 === p2, false)
  check('非字符串 message 同一引用两次请求也不合并', p1 === p3, false)
  check('第一个请求立即展示', q.getCurrent()?.options.message === message, true)
  q.resolveCurrent(true)
  check('第一个请求 resolve(true)', await wait(p1), true)
  check('第二个请求随后成为 current', q.getCurrent()?.options.title, '删除？')
  q.resolveCurrent(false)
  check('第二个请求 resolve(false)', await wait(p2), false)
  check('第三个请求成为 current', q.getCurrent() !== null, true)
  q.resolveCurrent(false)
  check('第三个请求 resolve(false)', await wait(p3), false)
  check('全部完成后 current 为空', q.getCurrent(), null)
}

{
  const q = createConfirmQueue()
  const a = q.request({ title: '删除？', message: '不可恢复' })
  const b = q.request({ title: '删除？', message: '不可恢复' })
  check('字符串 message 同 title 去重复用 Promise', a === b, true)
  const c = q.request({ title: '删除？', message: '另一个确认' })
  check('不同字符串 message 不合并', a === c, false)
  q.resolveCurrent(true)
  check('合并请求只 resolve 一次', await wait(a), true)
  check('合并请求共享返回值', await wait(b), true)
  q.resolveCurrent(false)
  check('不同 message 的请求独立 resolve', await wait(c), false)
}

{
  const q = createConfirmQueue()
  const k1 = q.request({ title: 'A', message: '一', key: 'same' })
  const k2 = q.request({ title: 'B', message: '二', key: 'same' })
  check('显式相同 key 合并为同一 Promise', k1 === k2, true)
  const k3 = q.request({ title: 'A', message: { type: 'div' }, key: 'explicit' })
  const k4 = q.request({ title: 'B', message: { type: 'span' }, key: 'explicit' })
  check('非字符串 message 显式相同 key 仍合并', k3 === k4, true)
  const k5 = q.request({ title: 'A', message: '一', key: 'other' })
  check('显式不同 key 不合并', k1 === k5, false)
  q.resolveCurrent(true)
  await wait(k1)
  q.resolveCurrent(false)
  await wait(k3)
  q.resolveCurrent(false)
  await wait(k5)
}

{
  const q = createConfirmQueue()
  const order = []
  const a = q.request({ title: 'A', message: 'a' })
  const b = q.request({ title: 'B', message: 'b' })
  const c = q.request({ title: 'C', message: 'c' })
  a.then((v) => order.push(['a', v]))
  b.then((v) => order.push(['b', v]))
  c.then((v) => order.push(['c', v]))
  check('第一个请求先展示', q.getCurrent()?.options.title, 'A')
  q.resolveCurrent(true)
  await wait(a)
  check('resolve 后推进到队列下一个', q.getCurrent()?.options.title, 'B')
  q.resolveCurrent(false)
  await wait(b)
  check('再次推进到队尾', q.getCurrent()?.options.title, 'C')
  q.resolveCurrent(true)
  await wait(c)
  await Promise.resolve()
  check('按请求顺序依次完成', order, [['a', true], ['b', false], ['c', true]])
}

// ── 4. 卸载 resolve(false) ──
{
  const q = createConfirmQueue()
  const p1 = q.request({ title: 'A', message: 'a' })
  const p2 = q.request({ title: 'B', message: 'b' })
  const p3 = q.request({ title: 'C', message: 'c' })
  let notified = 0
  const unsubscribe = q.subscribe(() => { notified += 1 })
  q.dispose()
  check('dispose 清空 current', q.getCurrent(), null)
  check('dispose 通知订阅者一次', notified, 1)
  check('dispose 后当前请求 resolve(false)', await wait(p1), false)
  check('dispose 后排队请求 1 resolve(false)', await wait(p2), false)
  check('dispose 后排队请求 2 resolve(false)', await wait(p3), false)
  q.dispose()
  check('重复 dispose 不报错且 current 仍为空', q.getCurrent(), null)
  const p4 = q.request({ title: 'D', message: 'd' })
  check('dispose 后仍可发起新请求', q.getCurrent()?.options.title, 'D')
  q.resolveCurrent(true)
  check('dispose 后新请求正常 resolve(true)', await wait(p4), true)
  unsubscribe()
}

if (bad > 0) {
  console.error(`\n✗ 弹窗栈与确认队列有 ${bad} 条断言不符合预期`)
  process.exit(1)
}
console.log(`✓ 弹窗栈与确认队列：${total} 条断言通过`)

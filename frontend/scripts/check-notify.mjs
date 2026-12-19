#!/usr/bin/env node
/**
 * 全局轻提示与输入弹窗的断言（纯函数 + 断言表，与 check-dialog.mjs 同一套做法）。
 *
 * 钉五件事：
 *   1. toast 队列对同文案同 tone 去重并重置计时器，不同 tone 的相同文案互不覆盖；
 *   2. toast 队列超过上限时移除最早一条，并清掉被移除条目的计时器；
 *   3. toast 自动过期、手动关闭与 dispose() 清理计时器；
 *   4. promptAsync 取消返回 null，提交返回输入值，dispose() 把所有 pending 请求 resolve(null)；
 *   5. 输入队列同 key 复用 Promise 且不覆盖已有条目，不同 key 与无 key 请求互不合并。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

async function loadTs(rel) {
  const src = readFileSync(new URL(rel, import.meta.url), 'utf8')
  const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const toast = await loadTs('../src/utils/toast.ts')
const prompt = await loadTs('../src/utils/promptQueue.ts')
const { createToastStore, toastStore, notify, notifyOk, notifyFail } = toast
const { createPromptQueue, promptQueue, promptAsync } = prompt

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

/** 假计时器：记录调度与取消次数，fireAll 只触发当前仍活跃的回调 */
function makeClock() {
  let nextId = 0
  const tasks = new Map()
  const scheduled = []
  const cancelled = []
  return {
    schedule(callback, ms) {
      nextId += 1
      const id = nextId
      tasks.set(id, { callback, ms })
      scheduled.push({ id, ms })
      return id
    },
    cancel(handle) {
      cancelled.push(handle)
      tasks.delete(handle)
    },
    fireAll() {
      const entries = [...tasks.entries()]
      for (const [id, task] of entries) {
        if (!tasks.has(id)) continue
        tasks.delete(id)
        task.callback()
      }
    },
    activeCount() {
      return tasks.size
    },
    scheduled,
    cancelled,
  }
}

// ── 1. toast 去重与 tone 隔离 ──
{
  const clock = makeClock()
  const store = createToastStore({ durationMs: 3200, maxItems: 4, schedule: clock.schedule, cancel: clock.cancel })
  const first = store.notify('保存成功', 'success')
  const second = store.notify('保存成功', 'success')
  check('同文案同 tone 复用已有条目', second, first)
  check('同文案同 tone 只保留一条', store.getItems().length, 1)
  check('去重后重置计时器：取消旧计时器一次', clock.cancelled.length, 1)
  check('去重后重置计时器：重新调度一次', clock.scheduled.length, 2)
  check('计时器时长使用 durationMs', clock.scheduled[1].ms, 3200)

  const sameTextOtherTone = store.notify('保存成功', 'error')
  check('同文案不同 tone 分配新 id', sameTextOtherTone !== first, true)
  check('同文案不同 tone 不互相覆盖', store.getItems().map((i) => i.tone), ['success', 'error'])

  const emptyId = store.notify('')
  check('空文案不入队', emptyId, null)
  check('空文案不改变队列长度', store.getItems().length, 2)

  let notified = 0
  const unsubscribe = store.subscribe(() => { notified += 1 })
  store.notify('保存成功', 'success')
  check('去重命中不触发订阅通知', notified, 0)
  store.notify('新提示', 'info')
  check('新增条目触发订阅通知', notified, 1)
  unsubscribe()
  store.notify('另一条', 'info')
  check('取消订阅后不再通知', notified, 1)
}

// ── 2. toast 上限与淘汰 ──
{
  const clock = makeClock()
  const store = createToastStore({ maxItems: 3, durationMs: 3200, schedule: clock.schedule, cancel: clock.cancel })
  store.notify('A')
  store.notify('B')
  store.notify('C')
  check('未超上限时保留全部条目', store.getItems().map((i) => i.text), ['A', 'B', 'C'])
  store.notify('D')
  check('超过上限时移除最早一条', store.getItems().map((i) => i.text), ['B', 'C', 'D'])
  check('被移除条目的计时器已取消', clock.cancelled.length, 1)
  check('活跃计时器数量等于条目数', clock.activeCount(), 3)
  const oldestId = store.getItems()[0].id
  store.dismiss(oldestId)
  check('手动关闭移除指定条目', store.getItems().map((i) => i.text), ['C', 'D'])
  check('手动关闭清理对应计时器', clock.activeCount(), 2)
  store.dismiss(999)
  check('关闭不存在的 id 不改变队列', store.getItems().map((i) => i.text), ['C', 'D'])
}

// ── 3. toast 自动过期与 dispose 清理 ──
{
  const clock = makeClock()
  const store = createToastStore({ durationMs: 1000, schedule: clock.schedule, cancel: clock.cancel })
  store.notify('会过期', 'info')
  check('入队后计时器活跃', clock.activeCount(), 1)
  clock.fireAll()
  check('计时器到期后条目消失', store.getItems(), [])
  check('到期后计时器已清理', clock.activeCount(), 0)

  store.notify('卸载前', 'info')
  store.notify('卸载前2', 'error')
  let notified = 0
  store.subscribe(() => { notified += 1 })
  store.dispose()
  check('dispose 清空全部条目', store.getItems(), [])
  check('dispose 清理全部计时器', clock.activeCount(), 0)
  check('dispose 通知订阅者一次', notified, 1)
  store.dispose()
  check('重复 dispose 不重复通知', notified, 1)
  check('dispose 后可继续入队', store.notify('卸载后') !== null, true)
  check('dispose 后新条目有计时器', clock.activeCount(), 1)
}

// ── 4. 模块级导出 API 与 tone ──
{
  toastStore.dispose()
  notify('普通提示')
  notifyOk('成功提示')
  notifyFail('失败提示')
  check('notify / notifyOk / notifyFail 使用对应 tone', toastStore.getItems().map((i) => [i.text, i.tone]), [
    ['普通提示', 'info'],
    ['成功提示', 'success'],
    ['失败提示', 'error'],
  ])
  toastStore.dispose()
  check('清理后全局队列为空', toastStore.getItems(), [])
}

// ── 5. 输入队列：提交、取消与顺序 ──
{
  const q = createPromptQueue()
  const first = q.request({ title: 'A', message: '第一项', defaultValue: 'x' })
  check('第一个请求立即展示', q.getCurrent()?.options.title, 'A')
  check('展示内容保留默认值', q.getCurrent()?.options.defaultValue, 'x')
  q.resolveCurrent('新值')
  check('提交后 resolve 输入值', await wait(first), '新值')
  check('提交后当前请求为空', q.getCurrent(), null)

  const cancelled = q.request({ title: '需要取消' })
  q.resolveCurrent(null)
  check('取消后 resolve(null)', await wait(cancelled), null)

  const order = []
  const a = q.request({ title: 'A' })
  const b = q.request({ title: 'B' })
  const c = q.request({ title: 'C' })
  a.then((v) => order.push(['a', v]))
  b.then((v) => order.push(['b', v]))
  c.then((v) => order.push(['c', v]))
  check('排队期间当前请求保持 A', q.getCurrent()?.options.title, 'A')
  q.resolveCurrent('1')
  await wait(a)
  check('resolve 后推进到 B', q.getCurrent()?.options.title, 'B')
  q.resolveCurrent('2')
  await wait(b)
  check('再次推进到 C', q.getCurrent()?.options.title, 'C')
  q.resolveCurrent('3')
  await wait(c)
  await Promise.resolve()
  check('按请求顺序依次完成', order, [['a', '1'], ['b', '2'], ['c', '3']])
}

// ── 6. 输入队列：key 去重与不覆盖 ──
{
  const q = createPromptQueue()
  const a = q.request({ title: '先来的', message: '保留我', key: 'same' })
  const b = q.request({ title: '后来的', message: '不覆盖', key: 'same' })
  check('显式同 key 复用同一个 Promise', a === b, true)
  check('后来请求不覆盖当前条目', q.getCurrent()?.options.title, '先来的')
  check('后来请求不覆盖当前文案', q.getCurrent()?.options.message, '保留我')
  const c = q.request({ title: '另一个', key: 'other' })
  check('不同 key 分配独立 Promise', a !== c, true)
  const noKey1 = q.request({ title: '无 key' })
  const noKey2 = q.request({ title: '无 key' })
  check('未给 key 的相同标题不合并', noKey1 !== noKey2, true)
  q.resolveCurrent('值')
  check('同 key 合并请求共享返回值 1', await wait(a), '值')
  check('同 key 合并请求共享返回值 2', await wait(b), '值')
  check('不同 key 请求随后成为当前项', q.getCurrent()?.options.title, '另一个')
  q.resolveCurrent(null)
  check('不同 key 请求独立 resolve(null)', await wait(c), null)
  q.resolveCurrent('无 key 一')
  await wait(noKey1)
  q.resolveCurrent('无 key 二')
  await wait(noKey2)
  check('全部完成后当前请求为空', q.getCurrent(), null)
}

// ── 7. 输入队列：Host 卸载清理 ──
{
  const q = createPromptQueue()
  const p1 = q.request({ title: '当前', key: 'k1' })
  const p2 = q.request({ title: '排队一', key: 'k2' })
  const p3 = q.request({ title: '排队二' })
  let notified = 0
  const unsubscribe = q.subscribe(() => { notified += 1 })
  q.dispose()
  check('dispose 清空当前请求', q.getCurrent(), null)
  check('dispose 通知订阅者一次', notified, 1)
  check('dispose 后当前请求 resolve(null)', await wait(p1), null)
  check('dispose 后排队请求一 resolve(null)', await wait(p2), null)
  check('dispose 后排队请求二 resolve(null)', await wait(p3), null)
  q.dispose()
  check('重复 dispose 通知次数不增加', notified, 1)
  const after = q.request({ title: '卸载后' })
  check('dispose 后可继续发起请求', q.getCurrent()?.options.title, '卸载后')
  q.resolveCurrent('继续')
  check('dispose 后新请求正常提交', await wait(after), '继续')
  unsubscribe()
}

// ── 8. 全局 promptAsync 单例与取消 ──
{
  promptQueue.dispose()
  const cancelled = promptAsync({ title: '全局取消', placeholder: '请输入' })
  check('promptAsync 请求进入全局队列', promptQueue.getCurrent()?.options.title, '全局取消')
  promptQueue.resolveCurrent(null)
  check('全局 promptAsync 取消返回 null', await wait(cancelled), null)
  const submitted = promptAsync({ title: '全局提交' })
  promptQueue.resolveCurrent('输入值')
  check('全局 promptAsync 提交返回输入值', await wait(submitted), '输入值')
}

// ── 9. Host 卸载调用清理入口 ──
{
  const toastHost = readFileSync(new URL('../src/components/ui/ToastHost.tsx', import.meta.url), 'utf8')
  const promptHost = readFileSync(new URL('../src/components/ui/PromptHost.tsx', import.meta.url), 'utf8')
  check('ToastHost 卸载时调用 toastStore.dispose()', /toastStore\.dispose\(\)/.test(toastHost), true)
  check('PromptHost 卸载时调用 promptQueue.dispose()', /promptQueue\.dispose\(\)/.test(promptHost), true)
}

if (bad > 0) {
  console.error(`\n✗ 全局提示与输入弹窗有 ${bad} 条断言不符合预期`)
  process.exit(1)
}
console.log(`✓ 全局提示与输入弹窗：${total} 条断言通过`)

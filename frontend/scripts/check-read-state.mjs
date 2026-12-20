/**
 * 会话已读状态纯逻辑断言表。
 *
 * 钉住四件事：
 *   1. 消息 id 边界取有效消息的最小值与最大值，不依赖数组首尾，负数的临时消息不参与；
 *   2. 服务端已读快照必须具备四个字段且类型合法，旧后端的响应解析为 null；
 *   3. 本地已有更新消息时拒绝过期快照，避免把新到的未读覆盖成旧值；
 *   4. 实时消息按 id 与会话最后消息比较分类，同一条消息不重复累计未读；
 *   5. 同一会话的已读目标合并取最大值，服务端最新目标优先于具体消息 id。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

const src = readFileSync(new URL('../src/utils/chatReadState.ts', import.meta.url), 'utf8')
const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
const mod = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const {
  messageIdBounds, normalizeReadSnapshot, shouldApplyReadSnapshot, incomingMessageRelation,
  mergeReadTarget,
} = mod

let bad = 0
const check = (label, got, want) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) {
    console.error('✗ ' + label + '：得到 ' + JSON.stringify(got) + '，期望 ' + JSON.stringify(want))
    bad += 1
  }
}

// 1. 消息 id 边界
check('空消息列表没有边界', messageIdBounds([]), { oldestId: null, newestId: null })
check('单条消息同时是最旧与最新', messageIdBounds([{ id: 7 }]), { oldestId: 7, newestId: 7 })
check('乱序消息按 id 取边界而不是数组首尾', messageIdBounds([{ id: 9 }, { id: 2 }, { id: 7 }]), { oldestId: 2, newestId: 9 })
check('同时间戳消息不按展示顺序决定已读目标', messageIdBounds([{ id: 12 }, { id: 10 }, { id: 11 }]), { oldestId: 10, newestId: 12 })
check('负数的临时公告占位不参与边界', messageIdBounds([{ id: -1730000000000 }, { id: 15 }, { id: 13 }]), { oldestId: 13, newestId: 15 })
check('只有临时消息时没有有效边界', messageIdBounds([{ id: -1 }]), { oldestId: null, newestId: null })

// 2. 已读快照解析
const validSnapshot = {
  unread_count: 0,
  first_unread_message_id: null,
  last_read_message_id: 12,
  last_message_id: 12,
}
check('合法快照原样保留四个字段', normalizeReadSnapshot({ ...validSnapshot, ok: true, read_count: 2 }), validSnapshot)
check('合法快照保留非空首条未读', normalizeReadSnapshot({
  unread_count: 1,
  first_unread_message_id: 13,
  last_read_message_id: 12,
  last_message_id: 14,
}), { unread_count: 1, first_unread_message_id: 13, last_read_message_id: 12, last_message_id: 14 })
check('空会话的已读位与最新消息可以为 null', normalizeReadSnapshot({
  unread_count: 0, first_unread_message_id: null, last_read_message_id: null, last_message_id: null,
}), { unread_count: 0, first_unread_message_id: null, last_read_message_id: null, last_message_id: null })
check('旧后端只返回 ok 与 read_count 时解析失败', normalizeReadSnapshot({ ok: true, read_count: 2 }), null)
check('缺少最后已读位时解析失败', normalizeReadSnapshot({
  unread_count: 0, first_unread_message_id: null, last_message_id: 12,
}), null)
check('未读数为负数时解析失败', normalizeReadSnapshot({ ...validSnapshot, unread_count: -1 }), null)
check('未读数为小数时解析失败', normalizeReadSnapshot({ ...validSnapshot, unread_count: 1.5 }), null)
check('未读数为字符串时解析失败', normalizeReadSnapshot({ ...validSnapshot, unread_count: '0' }), null)
check('消息 id 为 0 时解析失败', normalizeReadSnapshot({ ...validSnapshot, last_message_id: 0 }), null)
check('消息 id 为字符串时解析失败', normalizeReadSnapshot({ ...validSnapshot, last_read_message_id: '12' }), null)
check('响应为 null 时解析失败', normalizeReadSnapshot(null), null)

// 3. 快照覆盖判据
check('本地没有最后消息 id 时采用快照', shouldApplyReadSnapshot(null, validSnapshot), true)
check('本地最后消息等于快照最后消息时采用快照', shouldApplyReadSnapshot(12, validSnapshot), true)
check('本地最后消息早于快照时采用快照', shouldApplyReadSnapshot(11, validSnapshot), true)
check('本地已有更新的实时消息时拒绝过期快照', shouldApplyReadSnapshot(13, validSnapshot), false)
check('本地有最后消息而快照没有时拒绝快照', shouldApplyReadSnapshot(12, {
  unread_count: 0, first_unread_message_id: null, last_read_message_id: null, last_message_id: null,
}), false)
check('双方都没有最后消息时采用快照', shouldApplyReadSnapshot(null, {
  unread_count: 0, first_unread_message_id: null, last_read_message_id: null, last_message_id: null,
}), true)

// 4. 实时消息关系
check('缺少消息 id 时为未知', incomingMessageRelation(undefined, 12), 'unknown')
check('本地没有最后消息 id 时按新消息处理', incomingMessageRelation(13, null), 'newer')
check('消息 id 大于最后消息时为新消息', incomingMessageRelation(13, 12), 'newer')
check('消息 id 等于最后消息时为同一条', incomingMessageRelation(12, 12), 'same')
check('消息 id 小于最后消息时为旧消息', incomingMessageRelation(11, 12), 'older')

// 5. 已读目标合并
check('两个具体目标取较大的消息 id', mergeReadTarget(10, 12), 12)
check('较小目标不覆盖较大目标', mergeReadTarget(12, 10), 12)
check('服务端最新目标覆盖具体消息 id', mergeReadTarget(12, null), null)
check('具体消息 id 不覆盖服务端最新目标', mergeReadTarget(null, 12), null)
check('两个服务端最新目标仍为最新', mergeReadTarget(null, null), null)

if (bad > 0) {
  console.error('\n' + bad + ' 项不符')
  process.exit(1)
}
console.log('会话已读状态断言全部通过')

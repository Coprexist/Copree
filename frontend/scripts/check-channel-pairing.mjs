/**
 * 通道配对名单刷新纯逻辑断言表。
 *
 * 钉住三件事：
 *   1. 刷新只合并配对字段，视图中的其他字段保持刷新前的值；
 *   2. 最新视图缺少某条通道时，该通道保持原对象；
 *   3. 合并返回新数组，不修改刷新前的数组与视图对象。
 */
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const entry = fileURLToPath(new URL('../src/utils/channelPairing.ts', import.meta.url))
const result = await build({
  entryPoints: [entry],
  bundle: true,
  write: false,
  format: 'esm',
  platform: 'node',
  logLevel: 'silent',
})
const js = result.outputFiles[0].text
const { mergePairingSnapshots } = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

let bad = 0
const check = (label, got, want) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) {
    console.error(`✗ ${label}：得到 ${JSON.stringify(got)}，期望 ${JSON.stringify(want)}`)
    bad += 1
  }
}

const view = (over = {}) => ({
  plugin_id: 'qq-channel',
  owner: null,
  pending: [],
  approved: [],
  blocked: [],
  schema: { app_id: { title: 'AppID' } },
  values: { app_id: 'old' },
  secrets: { client_secret: true },
  running: true,
  detail: { channel_state: 'connected' },
  group_options: [{ id: 1, name: '群' }],
  ...over,
})

const previous = [view(), view({ plugin_id: 'napcat', pending: [{ id: 9, origin: 'x' }] })]
const latest = [{
  plugin_id: 'qq-channel',
  owner: { origin: 'o1', nickname: '甲', approved_at: null },
  pending: [{ id: 2, origin: 'o2', nickname: '乙', code: 'ABC123', created_at: null }],
  approved: [{ id: 3, origin: 'o3', nickname: '丙', approved_at: null }],
  blocked: [{ id: 4, origin: 'o4', nickname: '丁' }],
}]
const merged = mergePairingSnapshots(previous, latest)

check('待批准名单更新', merged[0].pending, latest[0].pending)
check('已批准名单更新', merged[0].approved, latest[0].approved)
check('已拉黑名单更新', merged[0].blocked, latest[0].blocked)
check('当前配对对象更新', merged[0].owner, latest[0].owner)
check('表单值保持不变', merged[0].values, previous[0].values)
check('表单结构保持不变', merged[0].schema, previous[0].schema)
check('机密标记保持不变', merged[0].secrets, previous[0].secrets)
check('运行状态保持不变', merged[0].running, previous[0].running)
check('连接详情保持不变', merged[0].detail, previous[0].detail)
check('落点群选项保持不变', merged[0].group_options, previous[0].group_options)
check('缺失通道保持原对象', merged[1] === previous[1], true)
check('刷新前数组不被修改', previous[0].pending, [])
check('返回新数组', merged !== previous, true)

if (bad > 0) {
  console.error(`通道配对名单刷新检查失败：${bad} 项`)
  process.exit(1)
}
console.log('通道配对名单刷新检查通过：13 项')

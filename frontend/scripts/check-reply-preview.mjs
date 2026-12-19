/**
 * 引用摘要纯逻辑断言表（纯函数 + esbuild 打包加载）。
 *
 * 钉住七件事：
 *   1. 后端 reply 摘要优先，跨页引用在本地没有目标消息时仍能渲染；
 *   2. 摘要缺失时回退本地消息列表；
 *   3. 摘要或本地消息标记为已撤回时，展示撤销摘要并清空原文与缩略图；
 *   4. 摘要缺失或本地找不到目标时，展示 missing 状态；
 *   5. 输入框草稿引用只按 id 实时派生，撤回或缺失时发送自动去掉 reply_to；
 *   6. 实时撤回同步更新目标消息与所有引用它的消息的 reply 摘要；
 *   7. 引用正文截断到 200 字符且不截断 <@!id> 令牌。
 */
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const entry = fileURLToPath(new URL('../src/utils/replyPreview.ts', import.meta.url))
const result = await build({
  entryPoints: [entry],
  bundle: true,
  write: false,
  format: 'esm',
  platform: 'node',
  logLevel: 'silent',
})
const js = result.outputFiles[0].text
const {
  applyMessageRevoked, replyIdToSend, resolveDraftReply, resolveReply, truncateReplyContent,
} = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

let bad = 0
const normalize = (value) => {
  if (Array.isArray(value)) return value.map(normalize)
  if (value && typeof value === 'object') {
    return Object.fromEntries(
      Object.keys(value).sort().map((key) => [key, normalize(value[key])]),
    )
  }
  return value
}
const check = (label, got, want) => {
  if (JSON.stringify(normalize(got)) !== JSON.stringify(normalize(want))) {
    console.error(`✗ ${label}：得到 ${JSON.stringify(got)}，期望 ${JSON.stringify(want)}`)
    bad += 1
  }
}

const message = (over = {}) => ({
  id: 1,
  sender_type: 'human',
  sender_id: 1,
  sender_name: '群主',
  content: '',
  reply_to: null,
  reply: null,
  created_at: '2026-12-17T00:00:00Z',
  ...over,
})

const summary = (over = {}) => ({
  id: 10,
  sender_name: '小明',
  content: '被引用的原文',
  image: null,
  revoked: false,
  missing: false,
  ...over,
})

// 1. 摘要优先（跨页可用）
const summaryMsg = message({
  id: 11,
  reply_to: 10,
  reply: summary({ image: { file_id: 101, name: 'p.png' } }),
})
check('摘要优先：本地无目标仍返回摘要', resolveReply(summaryMsg, { findMessage: () => undefined }), {
  id: 10,
  sender: '小明',
  content: '被引用的原文',
  image: { file_id: 101, name: 'p.png' },
  revoked: false,
  missing: false,
})
const staleLocal = message({
  id: 10,
  sender_name: '旧名字',
  content: '旧内容',
  attachments: [{ file_id: 999, name: 'old.png', mime_type: 'image/png' }],
})
const preferred = resolveReply(summaryMsg, { findMessage: (id) => (id === 10 ? staleLocal : undefined) })
check('摘要优先：覆盖本地旧正文', preferred.content, '被引用的原文')
check('摘要优先：覆盖本地旧图片', preferred.image, { file_id: 101, name: 'p.png' })
check('摘要优先：覆盖本地旧名字', preferred.sender, '小明')
check(
  '摘要正文渲染 mention 令牌',
  resolveReply(
    message({ id: 12, reply_to: 10, reply: summary({ content: '<@!7> 你好' }) }),
    { findMessage: () => undefined, mentionNames: { 7: '小明' } },
  ).content,
  '@小明 你好',
)

// 2. 本地回退
const localTarget = message({
  id: 20,
  sender_name: '小红',
  sender_id: 9,
  content: '本地原文',
  attachments: [{ file_id: 201, name: 'a.png', mime_type: 'image/png' }],
})
const findLocal = (id) => (id === 20 ? localTarget : undefined)
check('本地回退：reply 为 null 时取本地消息', resolveReply(message({ id: 21, reply_to: 20, reply: null }), { findMessage: findLocal }), {
  id: 20,
  sender: '小红',
  content: '本地原文',
  image: { file_id: 201, name: 'a.png' },
  revoked: false,
  missing: false,
})
check('本地回退：reply 未提供时取本地消息', resolveReply(message({ id: 22, reply_to: 20 }), { findMessage: findLocal }).content, '本地原文')
check('本地回退：缺名字时回退用户 id', resolveReply(message({ id: 22, reply_to: 20 }), { findMessage: () => message({ id: 20, sender_name: null, sender_id: 9, content: 'x' }) }).sender, '用户9')
const longLocal = message({ id: 23, content: '甲'.repeat(250) })
check('本地回退：正文截断到 200', resolveReply(message({ id: 24, reply_to: 23, reply: null }), { findMessage: () => longLocal }).content.length, 200)

// 3. 撤回覆盖
const revokedSummary = summary({ content: '', image: null, revoked: true })
check(
  '撤回覆盖：摘要 revoked 优先于本地未撤回消息',
  resolveReply(message({ id: 13, reply_to: 10, reply: revokedSummary }), { findMessage: () => localTarget }),
  { id: 10, sender: '小明', content: '', revoked: true, missing: false },
)
const localRevoked = message({ id: 25, sender_name: '小明', content: '旧正文', revoked: true })
check(
  '撤回覆盖：本地目标已撤回',
  resolveReply(message({ id: 26, reply_to: 25, reply: null }), { findMessage: () => localRevoked }),
  { id: 25, sender: '小明', content: '', revoked: true, missing: false },
)
const longRevoked = '甲'.repeat(198) + '<@!7>' + '尾'
const revokedLong = resolveReply(
  message({ id: 27, reply_to: 10, reply: summary({ content: longRevoked }) }),
  { findMessage: () => undefined, mentionNames: { 7: '小明' } },
)
check('截断：摘要正文不破坏 mention 令牌', revokedLong.content, '甲'.repeat(198))

// 4. 缺失
check(
  '缺失：摘要 missing',
  resolveReply(message({ id: 14, reply_to: 999, reply: summary({ id: 999, sender_name: '', content: '', missing: true }) }), { findMessage: () => undefined }),
  { id: 999, sender: '', content: '', revoked: false, missing: true },
)
check(
  '缺失：本地找不到目标',
  resolveReply(message({ id: 15, reply_to: 999, reply: null }), { findMessage: () => undefined }),
  { id: 999, sender: '', content: '', revoked: false, missing: true },
)
check('非回复消息返回 null', resolveReply(message({ id: 16 }), { findMessage: () => undefined }), null)

// 5. 草稿引用解析与发送去掉 reply_to
const draftLookup = { findMessage: (id) => (id === 20 ? localTarget : id === 25 ? localRevoked : undefined) }
check('草稿引用：本地目标正常', resolveDraftReply(20, draftLookup), {
  id: 20,
  sender: '小红',
  content: '本地原文',
  image: { file_id: 201, name: 'a.png' },
  revoked: false,
  missing: false,
})
check('草稿引用：目标已撤回', resolveDraftReply(25, draftLookup), {
  id: 25, sender: '小明', content: '', revoked: true, missing: false,
})
check('草稿引用：目标不存在', resolveDraftReply(999, draftLookup), {
  id: 999, sender: '', content: '', revoked: false, missing: true,
})
check('草稿引用：空 id 返回 null', resolveDraftReply(null, draftLookup), null)
check('发送：正常引用保留 id', replyIdToSend(resolveDraftReply(20, draftLookup)), 20)
check('发送：已撤回引用自动去掉', replyIdToSend(resolveDraftReply(25, draftLookup)), undefined)
check('发送：缺失引用自动去掉', replyIdToSend(resolveDraftReply(999, draftLookup)), undefined)
check('发送：没有引用返回 undefined', replyIdToSend(null), undefined)

// 6. 实时撤回同步
const list = [
  message({ id: 1, content: '原话', reply_to: null, reply: null }),
  message({
    id: 2,
    content: '引用 1',
    reply_to: 1,
    reply: summary({ id: 1, sender_name: '群主', content: '原话', image: { file_id: 5, name: 'x.png' } }),
  }),
  message({ id: 3, content: '引用 2', reply_to: 1, reply: null }),
  message({ id: 4, content: '无关', reply_to: null, reply: null }),
]
const synced = applyMessageRevoked(list, 1)
check('撤回同步：目标消息置为撤回', [synced[0].revoked, synced[0].content], [true, ''])
check('撤回同步：引用摘要更新为已撤回', synced[1].reply, {
  id: 1, sender_name: '群主', content: '', image: null, revoked: true, missing: false,
})
check('撤回同步：无摘要的引用补上已撤回摘要', synced[2].reply, {
  id: 1, sender_name: '', content: '', image: null, revoked: true, missing: false,
})
check('撤回同步：无关消息保持原对象', synced[3] === list[3], true)
check('撤回同步：不修改原消息对象', [list[0].revoked, list[0].content], [undefined, '原话'])
check('撤回同步：重复撤回返回原数组', applyMessageRevoked(synced, 1) === synced, true)
const crossPage = [message({ id: 5, content: '跨页引用', reply_to: 1, reply: null })]
check('撤回同步：目标不在列表仍更新引用摘要', applyMessageRevoked(crossPage, 1)[0].reply.revoked, true)

// 7. 截断不破坏 mention 令牌
check('截断：短文本不变', truncateReplyContent('短文本'), '短文本')
check('截断：空值返回空串', truncateReplyContent(null), '')
check('截断：普通长文本截到 200', truncateReplyContent('甲'.repeat(205)), '甲'.repeat(200))
const exact = '甲'.repeat(193) + '<@!123>'
check('截断：令牌恰好结束在截断点完整保留', truncateReplyContent(exact), exact)
const crossing = '甲'.repeat(198) + '<@!123>' + '尾'
const cut = truncateReplyContent(crossing)
check('截断：令牌跨过截断点回退到令牌起点', cut, '甲'.repeat(198))
check('截断：结果不含残缺令牌', cut.includes('<@!'), false)
const earlier = '<@!1>' + '甲'.repeat(192) + '<@!2>' + '尾'
check('截断：保留截断点前的完整令牌', truncateReplyContent(earlier), '<@!1>' + '甲'.repeat(192))
check('截断：按 Unicode 字符计数', truncateReplyContent('😀'.repeat(250)), '😀'.repeat(200))

if (bad > 0) {
  console.error(`\n${bad} 项不符`)
  process.exit(1)
}
console.log('引用摘要断言全部通过')

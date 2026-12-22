/**
 * 聊天内消息搜索纯逻辑断言表。
 *
 * 钉住五件事：
 *   1. 高亮区间按字面、大小写不敏感、从左到右不重叠，空关键词不产生高亮；
 *   2. 片段切分后拼回原文，命中片段带 hit 标记；
 *   3. 结果分页合并按消息 id 去重并保持顺序；
 *   4. 命中步进在未定位、首尾与空列表上的返回；
 *   5. 搜索响应归一化过滤无效条目，并保证 total 不小于当前结果数。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

const src = readFileSync(new URL('../src/utils/messageSearch.ts', import.meta.url), 'utf8')
const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
const mod = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const {
  highlightRanges, splitHighlights, mergeSearchHits, searchStepTarget, normalizeSearchResponse,
} = mod

let bad = 0
const check = (label, got, want) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) {
    console.error('✗ ' + label + '：得到 ' + JSON.stringify(got) + '，期望 ' + JSON.stringify(want))
    bad += 1
  }
}

// 1. 高亮区间
check('空关键词没有高亮', highlightRanges('今天进度不错', '   '), [])
check('空文本没有高亮', highlightRanges('', '进度'), [])
check('中文命中返回起止下标', highlightRanges('今天进度不错', '进度'), [{ start: 2, end: 4 }])
check('英文大小写不敏感', highlightRanges('Progress and progress', 'PROGRESS'), [{ start: 0, end: 8 }, { start: 13, end: 21 }])
check('重叠关键词只取最左不重叠区间', highlightRanges('aaa', 'aa'), [{ start: 0, end: 2 }])
check('通配符按字面高亮', highlightRanges('100% 完成', '%'), [{ start: 3, end: 4 }])
check('无命中返回空数组', highlightRanges('今天进度不错', '天气'), [])
check('关键词首尾空白被去掉', highlightRanges('今天进度不错', ' 进度 '), [{ start: 2, end: 4 }])

// 2. 片段切分
check('无命中时保留整段普通文本', splitHighlights('今天进度不错', '天气'), [{ text: '今天进度不错', hit: false }])
check('空文本不产生片段', splitHighlights('', '进度'), [])
check('命中位于片段中间', splitHighlights('今天进度不错', '进度'), [
  { text: '今天', hit: false }, { text: '进度', hit: true }, { text: '不错', hit: false },
])
check('命中位于片段开头', splitHighlights('进度更新', '进度'), [
  { text: '进度', hit: true }, { text: '更新', hit: false },
])
check('多处命中按顺序切分', splitHighlights('进度和进度', '进度'), [
  { text: '进度', hit: true }, { text: '和', hit: false }, { text: '进度', hit: true },
])
check('切分后拼回原文', splitHighlights('A 100% done, 100% ok', '100%').map((p) => p.text).join(''), 'A 100% done, 100% ok')

// 3. 分页合并
const hit = (id) => ({ id, created_at: '', sender_type: 'human', sender_id: 1, sender_name: '甲', snippet: '', matched_in: 'content' })
check('追加下一页结果', mergeSearchHits([hit(9), hit(8)], [hit(7)]).map((h) => h.id), [9, 8, 7])
check('重复 id 不重复追加', mergeSearchHits([hit(9), hit(8)], [hit(8), hit(7)]).map((h) => h.id), [9, 8, 7])
const existingHits = [hit(9)]
check('空的新页保持原数组引用', mergeSearchHits(existingHits, []) === existingHits, true)
check('全部重复时保持原数组引用', mergeSearchHits(existingHits, [hit(9)]) === existingHits, true)
check('新页内部重复也去重', mergeSearchHits([], [hit(9), hit(9), hit(8)]).map((h) => h.id), [9, 8])

// 4. 命中步进
check('空结果无法步进', searchStepTarget(0, 1, 0), null)
check('未定位时下一条跳到第一条', searchStepTarget(null, 1, 3), 0)
check('未定位时上一条不动作', searchStepTarget(null, -1, 3), null)
check('中间位置向下一条', searchStepTarget(1, 1, 3), 2)
check('中间位置向上一条', searchStepTarget(1, -1, 3), 0)
check('首条向上越界', searchStepTarget(0, -1, 3), null)
check('末条向下越界', searchStepTarget(2, 1, 3), null)

// 5. 响应归一化
check('空响应归一化为空结果', normalizeSearchResponse(null), { query: '', total: 0, has_more: false, results: [] })
check('非数组 results 归一化为空结果', normalizeSearchResponse({ results: 'bad', total: 5 }), { query: '', total: 5, has_more: false, results: [] })
const normalized = normalizeSearchResponse({
  query: '进度',
  total: 3,
  has_more: true,
  results: [
    { id: 9, created_at: '2026-12-20T10:00:00Z', sender_type: 'human', sender_id: 1, sender_name: '甲', snippet: '进度', matched_in: 'content' },
    { id: 0, snippet: '无效 id' },
    { id: '10', snippet: '字符串 id' },
    { id: 8, snippet: 42 },
    { id: 7, created_at: null, sender_type: 'ai', sender_id: 41, sender_name: '浮生', snippet: '[附件] 季度报告.pdf', matched_in: 'attachment', attachments: [] },
  ],
})
check('无效结果被过滤且总数不小于结果数', normalized.total, 3)
check('过滤后的消息 id', normalized.results.map((h) => h.id), [9, 7])
check('缺失字段补齐默认值', {
  created_at: normalized.results[1].created_at,
  sender_type: normalized.results[1].sender_type,
  sender_id: normalized.results[1].sender_id,
  sender_name: normalized.results[1].sender_name,
  matched_in: normalized.results[1].matched_in,
}, { created_at: '', sender_type: 'ai', sender_id: 41, sender_name: '浮生', matched_in: 'attachment' })
check('total 小于结果数时提升为结果数', normalizeSearchResponse({
  total: 1,
  results: [hit(9), hit(8)],
}).total, 2)
check('非数值 total 取结果数', normalizeSearchResponse({ total: '5', results: [hit(9)] }).total, 1)
check('has_more 只认布尔真值', normalizeSearchResponse({ has_more: 'yes', results: [] }).has_more, false)

if (bad > 0) {
  console.error('\n' + bad + ' 项不符')
  process.exit(1)
}
console.log('聊天消息搜索断言全部通过')

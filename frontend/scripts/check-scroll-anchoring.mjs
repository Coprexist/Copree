/**
 * 虚拟列表高度与滚动补偿的自测（纯函数 + 断言表，与 check-voice-bars.mjs / check-route-guard.mjs 同一套做法）。
 *
 * 钉五件事：
 *   1. 宽度单位：中文算 2、英文算 1——旧实现按 28 个字符算一行，中文行数少算一半，
 *      这是长会话滚动位置偏掉的根因；
 *   2. 高度估算：图片按比例占 210（旧实现一律 88），语音稿另加，回复块按被引内容区分；
 *   3. 虚拟化阈值：200 条以下不虚拟化（交给浏览器原生锚定），201 条才开；
 *   4. 渲染窗口：边界不越界，滚到哪就渲染哪，上下 overscan 都留；
 *   5. 补偿规则：**只有完全在视口上方的条目变高才挪 scrollTop**，视口内或下方不挪。
 *      图片迟到加载后「过了一会儿才跳」，就是因为这条当时不存在。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

const src = readFileSync(new URL('../src/utils/scrollVirtual.ts', import.meta.url), 'utf8')
const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
const mod = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const {
  charUnits, textUnits, estimateLines, estimateItemHeight, cumulativeHeights,
  shouldVirtualize, visibleRange, measureCompensation, anchorCompensation,
  shouldLocateUnread,
  LINE_UNITS, LINE_HEIGHT, BASE_HEIGHT, ATTACHMENT_HEIGHT, IMAGE_HEIGHT, VIRTUALIZE_FROM,
} = mod

let bad = 0
const check = (label, got, want) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) {
    console.error(`✗ ${label}：得到 ${JSON.stringify(got)}，期望 ${JSON.stringify(want)}`)
    bad += 1
  }
}

// ── 1. 宽度单位 ──
check('中文两个字', textUnits('猫猫'), 4)
check('英文两个字符', textUnits('ab'), 2)
check('emoji 算 2', charUnits('🐟'), 2)
check('全角逗号算 2', charUnits('，'), 2)
check('空串 0 单位', textUnits(''), 0)

// ── 2. 行数与高度 ──
// 一行 28 单位 = 14 个中文；28 个英文 = 一行
check('14 个中文一行', estimateLines('一'.repeat(14)), 1)
check('15 个中文两行', estimateLines('一'.repeat(15)), 2)
check('28 个英文一行', estimateLines('a'.repeat(LINE_UNITS)), 1)
check('换行各算一行', estimateLines('a\nb'), 2)
check('空文本一行', estimateLines(''), 1)

check('纯一行文本高度', estimateItemHeight({ content: '你好' }), BASE_HEIGHT + LINE_HEIGHT)
check(
  '一张图按比例 210',
  estimateItemHeight({ content: '', attachments: [{ mime_type: 'image/png' }] }),
  BASE_HEIGHT + LINE_HEIGHT + IMAGE_HEIGHT,
)
check(
  '文档按固定 88',
  estimateItemHeight({ content: '', attachments: [{ mime_type: 'application/pdf' }] }),
  BASE_HEIGHT + LINE_HEIGHT + ATTACHMENT_HEIGHT,
)
check(
  '语音稿另加最多两行',
  estimateItemHeight({ content: '', attachments: [{ mime_type: 'audio/mpeg', transcript: '念一段话' }] }),
  BASE_HEIGHT + LINE_HEIGHT + ATTACHMENT_HEIGHT + 16,
)
check('回复纯文本 +26', estimateItemHeight({ content: '', reply_to: 1 }), BASE_HEIGHT + LINE_HEIGHT + 26)
check('回复带图 +44', estimateItemHeight({ content: '', reply_to: 1 }, true), BASE_HEIGHT + LINE_HEIGHT + 44)

// ── 3. 累计高度 ──
check('空列表只有 0', cumulativeHeights([]), [0])
check('累计前缀和', cumulativeHeights([10, 20, 30]), [0, 10, 30, 60])

// ── 4. 虚拟化阈值 ──
check('阈值本身不虚拟化', shouldVirtualize(VIRTUALIZE_FROM), false)
check('阈值 +1 才虚拟化', shouldVirtualize(VIRTUALIZE_FROM + 1), true)
check('空列表不虚拟化', shouldVirtualize(0), false)

// ── 5. 渲染窗口 ──
const cum = cumulativeHeights(Array.from({ length: 100 }, () => 100))  // 每条 100px，共 10000px
check('空列表窗口', visibleRange([0], 0, 600, 0, 0), { start: 0, end: 0 })
check('顶部：首条起点', visibleRange(cum, 0, 600, 0, 0).start, 0)
// 滚到 5000：视口 5000~5600 → 第 50~56 条
check('中间窗口', visibleRange(cum, 5000, 600, 0, 0), { start: 50, end: 56 })
check('到底不越界', visibleRange(cum, 10000, 600, 0, 10).end, 100)
check('overscan 像素向前扩', visibleRange(cum, 1000, 600, 200, 0).start, 8)
check('overscan 条数向前扩', visibleRange(cum, 1000, 600, 0, 3).start, 7)

// ── 6. 补偿规则 ──
// 偏移是「条目底边相对滚动容器顶边」：负数=视口上方，0=齐平，正数=视口内/下方
check('视口上方变高要补', measureCompensation(-100, 40), 40)
check('正好齐平也补', measureCompensation(0, 40), 40)
check('视口内不补', measureCompensation(300, 40), 0)
check('视口下方不补', measureCompensation(900, 40), 0)
check('差值 0 不补', measureCompensation(-100, 0), 0)
check('变矮也补（负值）', measureCompensation(-100, -30), -30)

// 锚点：加载后元素下移 120px → scrollTop 补 120，屏幕位置不变
check('锚点下移补正', anchorCompensation(10, 130), 120)
check('锚点上移补负', anchorCompensation(130, 10), -120)
check('锚点不动补 0', anchorCompensation(50, 50), 0)

// ── 7. 进对话的默认定位 ──
// 首条未读落在最新 10 条内才跳过去；更早或没有未读时停在最新
check('未读恰在最新 10 条内：定位', shouldLocateUnread(10, 20, 10), true)
check('未读只在最新 1 条：定位', shouldLocateUnread(19, 20, 10), true)
check('未读在最新 11 条：停最新', shouldLocateUnread(9, 20, 10), false)
check('首条未读是最旧一条：停最新', shouldLocateUnread(0, 20, 10), false)
check('没有首条未读：停最新', shouldLocateUnread(-1, 20, 10), false)
check('只有一条未读且它就是最新', shouldLocateUnread(0, 1, 10), true)

if (bad > 0) {
  console.error(`\n${bad} 项不符`)
  process.exit(1)
}
console.log('滚动锚定断言全部通过')

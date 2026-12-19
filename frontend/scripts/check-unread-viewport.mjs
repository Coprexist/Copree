/**
 * 未读线模型的断言表（纯函数，与 check-scroll-anchoring.mjs 同一套做法）。
 *
 * 钉住九件事：
 *   1. 候选消息的区间与本人消息口径和 unread.py 一致；
 *   2. 首条未读未加载时不能定位未读线；
 *   3. 线指向最旧的未打勾候选，勾选较新的消息不移动线；
 *   4. 主线移动或消失时，淡色残留线保留移动前的旧位置；
 *   5. 距离提示只在线不在消息区可见范围内时出现，方向与条数按消息索引计算；
 *   6. 首条未读未加载时给出向上提示，数量为 null；
 *   7. 消息区可见范围以滚动容器内容坐标计算，扣除顶部头部、提示条与底部输入区；
 *   8. 消息可见高度达到自身高度与消息区可见高度较小值的一半才视为可见，长消息按覆盖消息区一半计算；
 *   9. 未读线目标消息相对消息区可见范围的关系按同一坐标系判定；目标消息可见时不显示提示。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

const src = readFileSync(new URL('../src/utils/unreadViewport.ts', import.meta.url), 'utf8')
const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
const mod = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const {
  isOwnUnreadMessage, entryUnreadCandidates, isFirstUnreadLoaded,
  resolveUnreadLine, resolveResidualLine, resolveUnreadHint,
  MESSAGE_VISIBLE_RATIO, resolveMessageViewport, measureMessageVisibility, resolveUnreadTargetRelation,
} = mod

let bad = 0
const check = (label, got, want) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) {
    console.error(`✗ ${label}：得到 ${JSON.stringify(got)}，期望 ${JSON.stringify(want)}`)
    bad += 1
  }
}

// 1. 候选消息的区间与本人口径
const msgs = [
  { id: 9, sender_type: 'human', sender_id: 2 },
  { id: 10, sender_type: 'human', sender_id: 2 },
  { id: 11, sender_type: 'human', sender_id: 1 },
  { id: 12, sender_type: 'ai', sender_id: 8 },
  { id: 13, sender_type: 'system', sender_id: 0 },
  { id: 14, sender_type: 'human', sender_id: 2 },
  { id: 15, sender_type: 'human', sender_id: 2 },
]
const entry = { firstUnreadId: 10, lastUnreadId: 14 }
check('区间内排除自己发出的群消息', entryUnreadCandidates(msgs, entry, 'group', 1), [10, 12, 13, 14])
check('私信只按发送者判断本人消息', isOwnUnreadMessage({ sender_type: 'ai', sender_id: 1 }, 'dm', 1), true)
check('群聊里 AI 的 id 与当前用户相同也不算本人消息', isOwnUnreadMessage({ sender_type: 'ai', sender_id: 1 }, 'group', 1), false)
check('没有入场快照时没有候选', entryUnreadCandidates(msgs, null, 'group', 1), [])

// 2. 首条未读加载判定
check('首条未读已加载', isFirstUnreadLoaded(msgs, entry), true)
check('首条未读未加载', isFirstUnreadLoaded(msgs.slice(2), entry), false)
check('快照为空时不加载', isFirstUnreadLoaded(msgs, null), false)

// 3. 未读线目标
const candidates = [10, 12, 13, 14]
check('首条未读未加载时不定位未读线', resolveUnreadLine(candidates, new Set(), false), null)
check('线指向最旧的未打勾候选', resolveUnreadLine(candidates, new Set(), true), 10)
check('最旧未读打勾后推进到下一条', resolveUnreadLine(candidates, new Set([10]), true), 12)
check('勾选较新的消息不移动线', resolveUnreadLine(candidates, new Set([12, 13]), true), 10)
check('跳着打勾后线仍取最旧的未打勾候选', resolveUnreadLine(candidates, new Set([10, 13]), true), 12)
check('候选全部打勾后没有未读线', resolveUnreadLine(candidates, new Set(candidates), true), null)

// 4. 淡色残留线
check('线推进：残留留在上一条线位置', resolveResidualLine(10, 12, null), 10)
check('线再次推进：残留跟着上一条线移动', resolveResidualLine(12, 13, 10), 12)
check('线消失：残留留在最后一条线位置', resolveResidualLine(14, null, 13), 14)
check('线未移动：残留不变', resolveResidualLine(10, 10, 5), 5)
check('线首次出现：没有残留', resolveResidualLine(null, 10, null), null)

// 5. 距离提示
const hintBase = {
  hasEntry: true,
  firstUnreadLoaded: true,
  lineId: 10,
  lineIndex: 2,
  lineRelation: 'above',
  firstVisibleIndex: 6,
  lastVisibleIndex: 9,
}
check('没有未读快照时不提示', resolveUnreadHint({ ...hintBase, hasEntry: false }), null)
check('未读线在视口内时不提示', resolveUnreadHint({ ...hintBase, lineRelation: 'visible' }), null)
check('区间全部看完时不提示', resolveUnreadHint({ ...hintBase, lineId: null }), null)
check('线在视口上方：向上并给出到线的条数', resolveUnreadHint(hintBase), { direction: 'up', count: 4 })
check('线在视口下方：向下并给出到线的条数', resolveUnreadHint({
  ...hintBase, lineIndex: 10, lineRelation: 'below', firstVisibleIndex: 4, lastVisibleIndex: 7,
}), { direction: 'down', count: 3 })
check('线紧邻视口边缘时条数为 1', resolveUnreadHint({
  ...hintBase, lineIndex: 5, lineRelation: 'above', firstVisibleIndex: 6,
}), { direction: 'up', count: 1 })
check('线在视口上方且目标消息不可见时仍计 1 条', resolveUnreadHint({
  ...hintBase, lineIndex: 7, lineRelation: 'above', firstVisibleIndex: 6,
}), { direction: 'up', count: 1 })
check('线目标不可见且无法取索引时不给出条数', resolveUnreadHint({
  ...hintBase, lineIndex: -1, firstVisibleIndex: 6,
}), { direction: 'up', count: null })

// 6. 首条未读未加载
check('首条未读未加载：向上提示且不给出条数', resolveUnreadHint({
  ...hintBase, firstUnreadLoaded: false, lineId: null, lineIndex: -1,
}), { direction: 'up', count: null })

// 7. 消息区可见范围
check('可见比例阈值为一半', MESSAGE_VISIBLE_RATIO, 0.5)
const viewport = resolveMessageViewport({
  scrollTop: 100, clientHeight: 500, paddingTop: 64, composerHeight: 100, headerGap: 8,
})
check('消息区可见范围按滚动容器的 scrollTop 与 clientHeight 计算', viewport, { top: 156, bottom: 500 })
check('顶部遮挡覆盖容器时可见范围为空', resolveMessageViewport({
  scrollTop: 0, clientHeight: 100, paddingTop: 200, composerHeight: 10, headerGap: 8,
}), { top: 100, bottom: 100 })
check('底部输入区覆盖容器时可见范围为空', resolveMessageViewport({
  scrollTop: 0, clientHeight: 100, paddingTop: 64, composerHeight: 120, headerGap: 8,
}), { top: 56, bottom: 56 })

// 8. 消息可见比例
const area = { top: 100, bottom: 400 }
check('完整可见的消息视为可见', measureMessageVisibility({ top: 150, bottom: 200 }, area), { inViewport: true, visible: true, ratio: 1 })
check('短消息露出一半即视为可见', measureMessageVisibility({ top: 380, bottom: 420 }, area), { inViewport: true, visible: true, ratio: 0.5 })
check('短消息露出不足一半时不视为可见', measureMessageVisibility({ top: 381, bottom: 421 }, area), { inViewport: true, visible: false, ratio: 19 / 40 })
check('长消息覆盖消息区一半即视为可见', measureMessageVisibility({ top: 250, bottom: 1250 }, area), { inViewport: true, visible: true, ratio: 0.5 })
check('长消息覆盖消息区不足一半时不视为可见', measureMessageVisibility({ top: 251, bottom: 1251 }, area), { inViewport: true, visible: false, ratio: 149 / 300 })
check('消息区可见范围之外的消息不可见', measureMessageVisibility({ top: 450, bottom: 500 }, area), { inViewport: false, visible: false, ratio: 0 })
check('与消息区可见范围边缘相切不算可见', measureMessageVisibility({ top: 400, bottom: 440 }, area), { inViewport: false, visible: false, ratio: 0 })
check('消息区可见范围为空时消息不可见', measureMessageVisibility({ top: 100, bottom: 200 }, { top: 200, bottom: 200 }), { inViewport: false, visible: false, ratio: 0 })

// 9. 未读线目标消息与消息区可见范围的关系
check('目标消息在消息区可见范围上方', resolveUnreadTargetRelation({ top: 0, bottom: 99 }, area), 'above')
check('目标消息与消息区可见范围有交集即视为可见', resolveUnreadTargetRelation({ top: 50, bottom: 120 }, area), 'visible')
check('目标消息顶部在头部上方但仍有内容可见时视为可见', resolveUnreadTargetRelation({ top: 0, bottom: 150 }, area), 'visible')
check('目标消息在消息区可见范围下方', resolveUnreadTargetRelation({ top: 401, bottom: 450 }, area), 'below')
check('目标消息与消息区可见范围边缘相切不算可见', resolveUnreadTargetRelation({ top: 400, bottom: 450 }, area), 'below')
check('消息区可见范围为空时目标消息不判为可见', resolveUnreadTargetRelation({ top: 100, bottom: 200 }, { top: 100, bottom: 100 }), 'below')
check('目标消息可见时不显示未读距离提示', resolveUnreadHint({
  ...hintBase,
  lineIndex: 7,
  lineRelation: resolveUnreadTargetRelation({ top: 0, bottom: 150 }, area),
  firstVisibleIndex: 6,
}), null)

if (bad > 0) {
  console.error(`\n${bad} 项不符`)
  process.exit(1)
}
console.log('未读视口断言全部通过')

/**
 * 免打扰与未读呈现断言表（纯函数 + esbuild 打包加载）。
 *
 * 钉住：
 *   1. 免打扰是否生效按到期时间判断，字段非空不等于生效（取消后的哨兵值、过期时间）；
 *   2. 群看 dnd_until，私信看 my_dnd_until；
 *   3. 免打扰会话的未读只显示红点，不显示数字；
 *   4. 免打扰会话不计入分组合计与标题未读。
 */
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

async function loadModule(relative) {
  const entry = fileURLToPath(new URL(relative, import.meta.url))
  const result = await build({
    entryPoints: [entry],
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'node',
    logLevel: 'silent',
  })
  const js = result.outputFiles[0].text
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const dnd = await loadModule('../src/utils/dnd.ts')

let bad = 0
const check = (label, condition, detail) => {
  if (!condition) {
    console.error('✗ ' + label + (detail ? '：' + detail : ''))
    bad += 1
  }
}

const future = new Date(Date.now() + 60_000).toISOString()
const past = new Date(Date.now() - 60_000).toISOString()

check('空值不算免打扰', dnd.isDndActive(null) === false && dnd.isDndActive(undefined) === false && dnd.isDndActive('') === false)
check('未来时间算免打扰', dnd.isDndActive(future) === true)
check('过期时间不算免打扰', dnd.isDndActive(past) === false, past)
check('永久免打扰的两种写法都生效', dnd.isDndActive('permanent') === true && dnd.isDndActive('永久') === true)
check('无法解析的非空值按生效处理', dnd.isDndActive('not-a-date') === true)

check('群看 dnd_until', dnd.isConversationMuted({ dnd_until: future }) === true && dnd.isConversationMuted({ dnd_until: past }) === false)
check('私信看 my_dnd_until', dnd.isConversationMuted({ my_dnd_until: future }) === true && dnd.isConversationMuted({ my_dnd_until: past }) === false)
check('无未读不显示角标', dnd.unreadIndicator({ unread_count: 0 }) === 'none' && dnd.unreadIndicator({}) === 'none')
check('普通会话显示数字', dnd.unreadIndicator({ unread_count: 3 }) === 'count')
check('免打扰会话显示红点', dnd.unreadIndicator({ unread_count: 3, dnd_until: future }) === 'dot')
check('过期免打扰恢复数字', dnd.unreadIndicator({ unread_count: 3, dnd_until: past }) === 'count')
check('免打扰且无未读不显示红点', dnd.unreadIndicator({ unread_count: 0, dnd_until: future }) === 'none')

check('免打扰未读不计入合计', dnd.countedUnread({ unread_count: 5, dnd_until: future }) === 0)
check('普通会话未读计入合计', dnd.countedUnread({ unread_count: 5 }) === 5)
check('合计跳过免打扰并夹掉异常值', dnd.totalUnread([
  { unread_count: 2 },
  { unread_count: 9, dnd_until: future },
  { unread_count: 4, my_dnd_until: past },
  { unread_count: -3 },
  {},
]) === 6)

if (bad > 0) {
  console.error(`免打扰断言失败：${bad} 条`)
  process.exit(1)
}
console.log('免打扰与未读呈现断言通过')

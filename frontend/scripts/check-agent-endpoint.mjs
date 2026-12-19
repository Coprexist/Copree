/**
 * 外驻纯逻辑断言表。
 *
 * 钉住三件事：
 *   1. MCP 地址以站点 origin 为根，末尾斜杠不重复拼接；
 *   2. 生效外驻只认第一条未撤销的记录；
 *   3. 判定不修改入参数组。
 */
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const entry = fileURLToPath(new URL('../src/utils/agentEndpoint.ts', import.meta.url))
const result = await build({
  entryPoints: [entry],
  bundle: true,
  write: false,
  format: 'esm',
  platform: 'node',
  logLevel: 'silent',
})
const js = result.outputFiles[0].text
const { mcpEndpointUrl, findActiveEndpoint } = await import(
  'data:text/javascript;base64,' + Buffer.from(js).toString('base64')
)

let bad = 0
const check = (label, got, want) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) {
    console.error(`✗ ${label}：得到 ${JSON.stringify(got)}，期望 ${JSON.stringify(want)}`)
    bad += 1
  }
}

check('无末尾斜杠的地址', mcpEndpointUrl('https://chat.example.com'), 'https://chat.example.com/agent-endpoint/mcp')
check('带末尾斜杠的地址', mcpEndpointUrl('https://chat.example.com/'), 'https://chat.example.com/agent-endpoint/mcp')
check('多个末尾斜杠的地址', mcpEndpointUrl('http://127.0.0.1:5227///'), 'http://127.0.0.1:5227/agent-endpoint/mcp')

const revoked = { id: 1, revoked_at: '2026-12-05T02:21:26' }
const active = { id: 2, revoked_at: null }
const another = { id: 3, revoked_at: null }
const list = [revoked, active, another]
check('空列表没有生效外驻', findActiveEndpoint([]), null)
check('跳过已撤销的记录', findActiveEndpoint(list), active)
check('返回原对象引用', findActiveEndpoint(list) === active, true)
check('全部已撤销时没有生效外驻', findActiveEndpoint([revoked]), null)
check('入参数组长度不变', list.length, 3)

if (bad > 0) {
  console.error(`外驻纯逻辑检查失败：${bad} 项`)
  process.exit(1)
}
console.log('外驻纯逻辑检查通过：8 项')

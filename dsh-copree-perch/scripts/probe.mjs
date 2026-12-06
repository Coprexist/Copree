// SPDX-License-Identifier: MIT
/**
 * 联调探针：对着真实 Copree 后端验证外驻契约的形状。
 * 不启动插件、不改 profile；只读 + 可选地发一条测试群消息。
 *
 *   node scripts/probe.mjs
 *
 * 环境变量：
 *   COPREE_BASE_URL    默认 http://127.0.0.1:5228
 *   COPREE_TOKEN_FILE  默认 /tmp/test-endpoint.token
 *   COPREE_JWT_FILE    默认 /tmp/admin.jwt（缺省则跳过「发消息触发事件」）
 *   COPREE_GROUP_ID    默认 91
 */
import { readFile } from 'node:fs/promises'
import {
  McpClient, McpHttpError, McpProtocolError, isFrameRef,
} from '../lib/internal.js'

const BASE = (process.env.COPREE_BASE_URL ?? 'http://127.0.0.1:5228').replace(/\/+$/, '')
const TOKEN_FILE = process.env.COPREE_TOKEN_FILE ?? '/tmp/test-endpoint.token'
const JWT_FILE = process.env.COPREE_JWT_FILE ?? '/tmp/admin.jwt'
const GROUP_ID = Number(process.env.COPREE_GROUP_ID ?? '91')

const results = []

function record(name, fn) {
  try {
    fn()
    results.push({ name, ok: true })
    console.log('  ✔ ' + name)
  } catch (error) {
    results.push({ name, ok: false, error })
    console.log('  ✘ ' + name + ': ' + (error instanceof Error ? error.message : String(error)))
  }
}

async function recordAsync(name, fn) {
  try {
    await fn()
    results.push({ name, ok: true })
    console.log('  ✔ ' + name)
  } catch (error) {
    results.push({ name, ok: false, error })
    console.log('  ✘ ' + name + ': ' + (error instanceof Error ? error.message : String(error)))
  }
}

async function readOptional(path) {
  try {
    return (await readFile(path, 'utf8')).trim()
  } catch {
    return undefined
  }
}

const token = await readOptional(TOKEN_FILE)
if (token === undefined || token.length === 0) {
  console.error('找不到外驻令牌：' + TOKEN_FILE)
  process.exit(2)
}

const mcp = new McpClient({ baseUrl: BASE, token, log: () => undefined })

console.log('\n== 凭据 ==')
record('令牌前缀是 cpe_', () => {
  if (!token.startsWith('cpe_')) throw new Error('前缀不是 cpe_：' + token.slice(0, 4))
})

console.log('\n== MCP 工具面 ==')
await recordAsync('initialize 完成（版本协商不抛错）', () => mcp.initialize())

let tools = []
await recordAsync('tools/list 第一项是 fetch_events', async () => {
  tools = await mcp.listTools()
  if (tools[0]?.name !== 'fetch_events') throw new Error('第一项是 ' + String(tools[0]?.name))
})
record('工具清单非空且名字唯一', () => {
  if (tools.length === 0) throw new Error('清单为空')
  const names = new Set(tools.map((tool) => tool.name))
  if (names.size !== tools.length) throw new Error('有重名工具')
})

console.log('\n== 事件流 ==')
let events = []
await recordAsync('fetch_events 返回 {events, next_cursor}', async () => {
  const batch = await mcp.fetchEvents(0, 20)
  if (!Array.isArray(batch.events)) throw new Error('events 不是数组')
  if (typeof batch.nextCursor !== 'number') throw new Error('next_cursor 不是数字')
  events = batch.events
})

record('事件按 seq 升序且都有 kind', () => {
  for (let i = 1; i < events.length; i += 1) {
    if (events[i].seq <= events[i - 1].seq) throw new Error('seq 不单调')
  }
  for (const event of events) {
    if (typeof event.kind !== 'string') throw new Error('seq=' + event.seq + ' 缺 kind')
  }
})

record('消息类事件的帧指针符合契约（group:<id> / dm:<id>）', () => {
  const withFrame = events.filter((event) => event.kind === 'message' || event.kind === 'dm')
  for (const event of withFrame) {
    const frame = event.frame
    if (typeof frame !== 'object' || frame === null) throw new Error('seq=' + event.seq + ' 没有 frame')
    if (!isFrameRef(frame.ref)) throw new Error('seq=' + event.seq + ' 的 frame.ref 不合契约：' + String(frame.ref))
    if (event.group_id !== undefined) throw new Error('seq=' + event.seq + ' 还有扁平 group_id（应只在 frame 里）')
  }
  if (withFrame.length === 0) console.log('    （暂时没有消息事件，形状校验跳过）')
})

record('没有会话定位的事件不带 frame', () => {
  for (const event of events) {
    if (event.kind === 'alarm' || event.kind === 'trigger') {
      if (event.frame !== undefined && event.frame !== null) {
        throw new Error('seq=' + event.seq + ' 的 ' + event.kind + ' 不该带 frame')
      }
    }
  }
})

console.log('\n== 错误分类 ==')
await recordAsync('协议错误抛 McpProtocolError（不是 HTTP 错误）', async () => {
  let caught
  try {
    await mcp.request('no_such_method', {})
  } catch (error) {
    caught = error
  }
  if (!(caught instanceof McpProtocolError)) {
    throw new Error('收到的是 ' + (caught instanceof Error ? caught.constructor.name : String(caught)))
  }
})
await recordAsync('坏令牌得到 McpHttpError 401', async () => {
  const bad = new McpClient({ baseUrl: BASE, token: 'cpe_invalid_token_for_probe' })
  let caught
  try {
    await bad.initialize()
  } catch (error) {
    caught = error
  }
  if (!(caught instanceof McpHttpError) || caught.status !== 401) {
    throw new Error('收到的是 ' + (caught instanceof Error ? caught.message : String(caught)))
  }
})

console.log('\n== 响铃换票 ==')
await recordAsync('connect-token 返回可用 url', async () => {
  const response = await fetch(BASE + '/agent-endpoint/connect-token', {
    method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: '{}',
    signal: AbortSignal.timeout(15_000),
  })
  if (!response.ok) throw new Error('HTTP ' + response.status)
  const body = await response.json()
  if (typeof body.url !== 'string' || !body.url.startsWith('ws')) throw new Error('url 形状不对：' + String(body.url))
})

const jwt = await readOptional(JWT_FILE)
if (jwt !== undefined && jwt.length > 0) {
  console.log('\n== 触发一条新事件（可选） ==')
  await recordAsync('往群 ' + GROUP_ID + ' 发消息', async () => {
    const response = await fetch(BASE + '/gm/' + GROUP_ID + '/messages', {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + jwt, 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: '栖木探针：这是一条自测消息' }),
      signal: AbortSignal.timeout(20_000),
    })
    if (!response.ok) throw new Error('HTTP ' + response.status)
  })
  await recordAsync('新事件能被取到，且带帧指针', async () => {
    const after = events.at(-1)?.seq ?? 0
    await new Promise((resolve) => setTimeout(resolve, 1500))
    const batch = await mcp.fetchEvents(after, 20)
    if (batch.events.length === 0) throw new Error('没有等到新事件')
    const message = batch.events.find((event) => event.kind === 'message')
    if (message === undefined) throw new Error('新事件里没有 message')
    if (message.frame?.ref !== 'group:' + GROUP_ID) {
      throw new Error('frame.ref=' + String(message.frame?.ref) + '，期望 group:' + GROUP_ID)
    }
  })
}

const failed = results.filter((item) => !item.ok)
console.log('\n探针结果：' + (results.length - failed.length) + ' 通过，' + failed.length + ' 失败')
process.exit(failed.length === 0 ? 0 : 1)

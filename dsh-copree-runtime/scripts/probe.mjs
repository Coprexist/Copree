// SPDX-License-Identifier: MIT
/**
 * 联调探针：对着真实 Copree 后端验证外部 runtime 依赖的契约形状。
 * 不启动插件、不改 profile；只读 + 发一条测试群消息触发响铃。
 *
 *   node scripts/probe.mjs
 *
 * 环境变量：
 *   COFREE_BASE_URL   默认 http://127.0.0.1:5228
 *   COFREE_TOKEN_FILE 默认 /tmp/test-endpoint.token
 *   COFREE_JWT_FILE   默认 /tmp/admin.jwt（缺省则跳过“发消息触发响铃”那一步）
 *   COFREE_GROUP_ID   默认 91
 */
import { readFile } from 'node:fs/promises'
import { McpClient, McpHttpError, McpProtocolError } from '../lib/internal.js'

const BASE = (process.env.COPREE_BASE_URL ?? 'http://127.0.0.1:5228').replace(/\/+$/, '')
const TOKEN_FILE = process.env.COPREE_TOKEN_FILE ?? '/tmp/test-endpoint.token'
const JWT_FILE = process.env.COPREE_JWT_FILE ?? '/tmp/admin.jwt'
const GROUP_ID = Number(process.env.COPREE_GROUP_ID ?? '91')

const results = []
function check(name, fn) {
  try {
    fn()
    results.push({ name, ok: true })
    console.log(`  ✔ ${name}`)
  } catch (error) {
    results.push({ name, ok: false, error })
    console.log(`  ✘ ${name}: ${error instanceof Error ? error.message : String(error)}`)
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
if (token === undefined) {
  console.error(`找不到外驻令牌：${TOKEN_FILE}`)
  process.exit(2)
}
const jwt = await readOptional(JWT_FILE)

console.log(`Copree runtime 契约探针\n  base=${BASE}\n  token=${token.slice(0, 4)}…（${token.length} 字符）\n  group=${GROUP_ID}\n`)

// 0. 后端可达
try {
  const health = await fetch(`${BASE}/health`, { signal: AbortSignal.timeout(3000) })
  console.log(`后端健康检查：HTTP ${health.status}`)
} catch (error) {
  console.error(`后端不可达：${error instanceof Error ? error.message : String(error)}`)
  process.exit(2)
}

const client = new McpClient({ baseUrl: BASE, token, log: (message) => console.log(`  · ${message}`) })

// 1. initialize + 版本协商
let negotiated
try {
  await client.initialize()
  negotiated = true
  check('initialize 成功（版本协商）', () => {})
} catch (error) {
  check('initialize 成功（版本协商）', () => { throw error })
}

// 2. tools/list：第一项固定 fetch_events，其后是平台工具
let tools = []
try {
  tools = await client.listTools()
  check(`tools/list 返回 ${tools.length} 个工具`, () => {
    if (tools.length === 0) throw new Error('工具清单为空')
    if (tools[0]?.name !== 'fetch_events') throw new Error(`第一项不是 fetch_events，而是 ${tools[0]?.name}`)
  })
  check('工具名合规（1–128，只含 A-Za-z0-9_.-）', () => {
    for (const tool of tools) {
      if (!/^[A-Za-z0-9_.-]{1,128}$/.test(tool.name)) throw new Error(`不合规工具名：${tool.name}`)
    }
  })
} catch (error) {
  check('tools/list', () => { throw error })
}

// 3. fetch_events(after=0)
let firstBatch
try {
  firstBatch = await client.fetchEvents(0, 50)
  check(`fetch_events(after=0) → ${firstBatch.events.length} 条，next_cursor=${firstBatch.nextCursor}`, () => {
    if (firstBatch.nextCursor < 0) throw new Error('next_cursor 非法')
    let last = 0
    for (const event of firstBatch.events) {
      if (event.seq <= last) throw new Error(`seq 不单调：${event.seq} 在 ${last} 之后`)
      last = event.seq
    }
  })
  check('next_cursor 等于最后一条事件的 seq（没有事件时等于入参）', () => {
    const expected = firstBatch.events.length === 0
      ? 0
      : firstBatch.events[firstBatch.events.length - 1].seq
    if (firstBatch.nextCursor !== expected) throw new Error(`next_cursor=${firstBatch.nextCursor}，期望 ${expected}`)
  })
} catch (error) {
  check('fetch_events(after=0)', () => { throw error })
}

// 4. 游标不回头：after=next_cursor 不再返回旧事件
if (firstBatch !== undefined) {
  try {
    const second = await client.fetchEvents(firstBatch.nextCursor, 50)
    check('after=已存游标不再返回旧事件', () => {
      for (const event of second.events) {
        if (event.seq <= firstBatch.nextCursor) throw new Error(`重复投递旧事件 seq=${event.seq}`)
      }
    })
  } catch (error) {
    check('after=已存游标不再返回旧事件', () => { throw error })
  }
}

// 5. 业务失败（isError:true）是合法 result
try {
  const failure = await client.callTool('send_gm', {})
  check('业务失败返回 isError:true 的合法 result（不是 JSON-RPC error）', () => {
    if (!failure.isError) throw new Error('缺必填参数却没有 isError:true')
    if (failure.text.length === 0) throw new Error('失败结果没有文本')
  })
} catch (error) {
  check('业务失败返回 isError:true 的合法 result（不是 JSON-RPC error）', () => { throw error })
}

// 6. 协议错误：坏请求（tools/call 缺 name）→ JSON-RPC error 对象（HTTP 仍是 200）
//    注意：平台把“未知工具名”算业务失败（isError:true），不算协议错误——
//    协议错误只看请求形状。这条差异记在 README 的偏差记录里。
try {
  await client.request('tools/call', {})
  check('坏请求（tools/call 缺 name）→ JSON-RPC error', () => { throw new Error('没有抛协议错误') })
} catch (error) {
  check('坏请求（tools/call 缺 name）→ JSON-RPC error', () => {
    if (!(error instanceof McpProtocolError)) throw new Error(`抛的是 ${error?.constructor?.name}，不是 McpProtocolError`)
  })
}

// 6b. 未知工具名是业务失败，不是协议错误
try {
  const unknown = await client.callTool('definitely_not_a_tool', {})
  check('未知工具名 → isError:true（业务失败，不是协议错误）', () => {
    if (!unknown.isError) throw new Error('未知工具没有 isError:true')
  })
} catch (error) {
  check('未知工具名 → isError:true（业务失败，不是协议错误）', () => { throw error })
}

// 7. 401：坏令牌
try {
  await new McpClient({ baseUrl: BASE, token: 'cpe_invalid_token_for_probe' }).initialize()
  check('坏令牌 → HTTP 401', () => { throw new Error('坏令牌竟然通了') })
} catch (error) {
  check('坏令牌 → HTTP 401', () => {
    if (!(error instanceof McpHttpError) || error.status !== 401) {
      throw new Error(`抛的是 ${error?.constructor?.name}${error?.status === undefined ? '' : ` status=${error.status}`}`)
    }
  })
}

// 8. 响铃：换票 → 连 WS → 发一条群消息 → 收到只带指针的帧 → 取数能取到
if (jwt !== undefined) {
  await probeRing(tools.length)
} else {
  console.log('  ↷ 跳过响铃探针：没有登录态文件')
}

async function probeRing(toolCount) {
  let ticketUrl
  try {
    const response = await fetch(`${BASE}/agent-endpoint/connect-token`, {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: '{}',
      signal: AbortSignal.timeout(10_000),
    })
    check('connect-token 换票成功', () => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`)
    })
    const body = await response.json()
    ticketUrl = body.url
    check('票据 URL 带 ticket 且 expires_in 是 5 分钟量级', () => {
      if (typeof ticketUrl !== 'string' || !ticketUrl.includes('ticket=')) throw new Error('URL 里没有 ticket')
      if (typeof body.expires_in !== 'number' || body.expires_in < 60 || body.expires_in > 3600) {
        throw new Error(`expires_in=${body.expires_in}`)
      }
    })
  } catch (error) {
    check('connect-token 换票成功', () => { throw error })
    return
  }

  const frames = []
  const ws = new WebSocket(ticketUrl)
  const opened = new Promise((resolve, reject) => {
    ws.addEventListener('open', () => resolve(true))
    ws.addEventListener('close', (event) => reject(new Error(`WS 提前关闭 code=${event.code}`)))
  })
  ws.addEventListener('message', (event) => {
    try {
      frames.push(JSON.parse(String(event.data)))
    } catch { /* 忽略非 JSON */ }
  })

  try {
    await opened
    check('响铃 WS 连上', () => {})
  } catch (error) {
    check('响铃 WS 连上', () => { throw error })
    return
  }

  const before = firstBatch?.nextCursor ?? 0
  const content = `@Runtime 测试 AI 这是 dsh-copree-runtime 的自测消息（${new Date().toISOString()}）`
  const posted = await fetch(`${BASE}/gm/${GROUP_ID}/messages`, {
    method: 'POST',
    headers: { 'Authorization': `Bearer ${jwt}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ content }),
    signal: AbortSignal.timeout(10_000),
  })
  check('测试群消息已发出', () => {
    if (posted.status !== 201 && posted.status !== 200) throw new Error(`HTTP ${posted.status}`)
  })

  const deadline = Date.now() + 8_000
  while (frames.length === 0 && Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 100))
  }
  ws.close()

  check('收到响铃帧', () => {
    if (frames.length === 0) throw new Error('8 秒内没有帧')
    const frame = frames[0]
    if (frame.kind !== 'ring') throw new Error(`kind=${frame.kind}`)
    for (const key of ['endpoint_id', 'agent_id', 'reason', 'next_seq']) {
      if (typeof frame[key] !== 'number' && typeof frame[key] !== 'string') throw new Error(`缺指针字段 ${key}`)
    }
  })
  check('响铃帧只带指针（没有 content/message 等正文）', () => {
    const frame = frames[0] ?? {}
    for (const forbidden of ['content', 'text', 'message', 'payload', 'events']) {
      if (forbidden in frame) throw new Error(`帧里出现了 ${forbidden} 字段`)
    }
  })

  try {
    const after = await client.fetchEvents(before, 50)
    check('响铃后 fetch_events 能取到新消息（内容走工具面）', () => {
      if (after.events.length === 0) throw new Error(`after=${before} 没取到事件`)
      const hit = after.events.find((event) => event.kind === 'message' && event.group_id === GROUP_ID)
      if (hit === undefined) throw new Error('新事件里没有这条群消息')
    })
  } catch (error) {
    check('响铃后 fetch_events 能取到新消息（内容走工具面）', () => { throw error })
  }
}

const failed = results.filter((result) => !result.ok)
console.log(`\n探针结果：${results.length - failed.length}/${results.length} 通过`)
if (failed.length > 0) {
  for (const result of failed) console.error(`  ✘ ${result.name}: ${result.error?.message ?? result.error}`)
  process.exit(1)
}

// SPDX-License-Identifier: MIT
/**
 * 离线自测：只跑纯逻辑，不需要 Copree 后端、不需要 DSH 宿主。
 * 运行：node --test scripts/unit.mjs
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import http from 'node:http'
import { mkdtemp, readFile, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import {
  McpClient,
  McpHttpError,
  McpProtocolError,
  StateStore,
  ToolInstaller,
  catalogSignature,
  dshToolName,
  emptyState,
  buildCopreeEventMessage,
  parseRingFrame,
  renderEventPrompt,
  toToolDefinition,
} from '../lib/internal.js'

// ── 事件渲染 ─────────────────────────────────────────────────────────

test('群消息事件渲染出群/消息/发送者/正文，不出现 undefined', () => {
  const text = renderEventPrompt({
    seq: 12,
    kind: 'message',
    at: '2026-12-03T14:23:58',
    conversation_type: 'group',
    group_id: 91,
    message_id: 5936,
    content: '@Runtime 测试 AI 你好',
    sender_type: 'human',
    sender_id: 1,
  })
  assert.match(text, /Copree 事件 #12 · 群消息/)
  assert.match(text, /群聊 ID：91/)
  assert.match(text, /消息 ID：5936/)
  assert.match(text, /发送者：human（id=1）/)
  assert.match(text, /@Runtime 测试 AI 你好/)
  assert.doesNotMatch(text, /undefined/)
})

test('私信/闹钟/触发器/世界事件都渲染成可读文本', () => {
  assert.match(renderEventPrompt({ seq: 1, kind: 'dm', session_id: 7, message_id: 8, content: 'hi', sender_id: 9 }), /私信会话 ID：7/)
  assert.match(renderEventPrompt({ seq: 2, kind: 'alarm', alarm_id: 3, task: '喝水' }), /闹钟 ID：3[\s\S]*任务：喝水/)
  assert.match(renderEventPrompt({ seq: 3, kind: 'trigger', trigger_id: 4, task: '日报' }), /触发器 ID：4[\s\S]*任务：日报/)
  assert.match(renderEventPrompt({ seq: 4, kind: 'world_event', name: 'rain', title: '下雨了', payload: { mm: 5 } }), /世界事件[\s\S]*标题：下雨了[\s\S]*"mm": 5/)
})

test('回话口径：私信事件点名 copree_send_dm 与发送者 id', () => {
  const text = renderEventPrompt({ seq: 6, kind: 'dm', session_id: 7, message_id: 8, content: 'hi', sender_id: 9 })
  assert.match(text, /copree_send_dm\(target_user_id=9\)/)
  assert.match(text, /只输出正文，对方看不到/)
  // 条件式：不回复时整条提示依然成立，不逼模型每条都发消息。
  assert.match(text, /若要回复/)
  assert.match(text, /停止调用工具即可，不需要调工具去结束/)
})

test('回话口径：群消息事件点名 copree_send_gm 与群 id，不混用私信工具', () => {
  const text = renderEventPrompt({ seq: 7, kind: 'message', group_id: 91, message_id: 1, content: 'hi' })
  assert.match(text, /copree_send_gm\(group_id=91\)/)
  assert.doesNotMatch(text, /copree_send_dm/)
})

test('回话口径：闹钟/触发器/世界事件不追加回话指令（没有对象可回）', () => {
  for (const event of [
    { seq: 8, kind: 'alarm', alarm_id: 3, task: '喝水' },
    { seq: 9, kind: 'trigger', trigger_id: 4, task: '日报' },
    { seq: 10, kind: 'world_event', name: 'rain', title: '下雨了' },
  ]) {
    assert.doesNotMatch(renderEventPrompt(event), /copree_send_/)
  }
})

test('未知 kind 不丢信息：原样贴出载荷', () => {
  const text = renderEventPrompt({ seq: 5, kind: 'future_kind', foo: 'bar' })
  assert.match(text, /未知事件（future_kind）/)
  assert.match(text, /"foo": "bar"/)
})

test('事件消息的来源是 copree（不是 user），并带指针字段与 relay 形式', () => {
  const message = buildCopreeEventMessage(
    { seq: 6, kind: 'message' },
    '【Copree 事件 #6 · 群消息】\n内容：hi',
    { endpointId: 2, agentId: 72, presetId: 'copree-runtime', id: 'fixed-id' },
  )
  assert.deepEqual(message, {
    id: 'fixed-id',
    role: 'user',
    content: [{ type: 'text', text: '【Copree 事件 #6 · 群消息】\n内容：hi' }],
    source: { kind: 'copree', endpointId: 2, agentId: 72, seq: 6, eventKind: 'message', form: 'relay' },
  })
  // 身份未知时省略字段，不写 undefined
  const anonymous = buildCopreeEventMessage({ seq: 7, kind: 'dm' }, 'x', { id: 'm2' })
  assert.deepEqual(anonymous.source, { kind: 'copree', seq: 7, eventKind: 'dm', form: 'relay' })
  assert.equal('endpointId' in anonymous.source, false)
})

// ── 游标持久化 ───────────────────────────────────────────────────────

test('state.json 原子落盘并可续读；损坏文件退回空状态', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'copree-runtime-'))
  const store = new StateStore(dir)
  assert.deepEqual(await store.load(), emptyState())

  await store.save({ version: 1, cursor: 42, sessionId: 's-1', endpointId: 2, agentId: 72 })
  const loaded = await store.load()
  assert.equal(loaded.cursor, 42)
  assert.equal(loaded.sessionId, 's-1')
  assert.equal(loaded.endpointId, 2)
  assert.equal(loaded.agentId, 72)
  assert.match(await readFile(store.path, 'utf8'), /"cursor": 42/)

  await writeFile(store.path, '{ not json', 'utf8')
  assert.deepEqual(await store.load(), emptyState())
})

// ── 响铃帧：只读指针 ────────────────────────────────────────────────

test('响铃帧只解析指针字段，多余字段不外泄', () => {
  const frame = parseRingFrame(JSON.stringify({
    kind: 'ring',
    endpoint_id: 2,
    agent_id: 72,
    reason: 'message',
    next_seq: 1044,
    content: '这条内容必须被忽略',
  }))
  assert.deepEqual(frame, { kind: 'ring', endpoint_id: 2, agent_id: 72, reason: 'message', next_seq: 1044 })
  assert.equal(JSON.stringify(frame).includes('必须被忽略'), false)
  assert.equal(parseRingFrame('not json'), undefined)
  assert.equal(parseRingFrame(JSON.stringify({ kind: 'ring', endpoint_id: 2 })), undefined)
  assert.equal(parseRingFrame(JSON.stringify({ kind: 'other' })), undefined)
})

// ── 工具映射 ─────────────────────────────────────────────────────────

test('工具名与清单指纹', () => {
  assert.equal(dshToolName('send_gm'), 'copree_send_gm')
  const a = catalogSignature([{ name: 'x', description: 'd' }])
  assert.notEqual(a, catalogSignature([{ name: 'x', description: 'd2' }]))
  assert.equal(a, catalogSignature([{ name: 'x', description: 'd' }]))
})

test('工具定义：正常返回文本；isError 抛错（回填模型）；跨会话拒绝执行', async () => {
  const calls = []
  const definition = toToolDefinition(
    { name: 'send_gm', description: '发群消息', inputSchema: { type: 'object', properties: { content: { type: 'string' } }, required: ['content'] } },
    {
      sessionId: 's-1',
      endpointLabel: 'endpoint_id=2',
      caller: { callTool: async (name, args) => { calls.push([name, args]); return { isError: false, text: 'ok' } } },
      log: () => undefined,
    },
  )
  assert.equal(definition.name, 'copree_send_gm')
  assert.equal(definition.description, '发群消息')
  assert.deepEqual(definition.parameters.required, ['content'])
  assert.equal(await definition.execute({ content: 'hi' }, { agent: { session: { id: 's-1' } }, signal: new AbortController().signal }), 'ok')
  assert.deepEqual(calls, [['send_gm', { content: 'hi' }]])
  // 渲染：字符串原样
  assert.deepEqual(definition.output.render({}, 'ok'), [{ type: 'text', text: 'ok' }])

  const failing = toToolDefinition(
    { name: 'send_gm' },
    {
      sessionId: 's-1',
      endpointLabel: 'endpoint_id=2',
      caller: { callTool: async () => ({ isError: true, text: '工具不在当前可用范围内' }) },
      log: () => undefined,
    },
  )
  await assert.rejects(
    failing.execute({}, { agent: { session: { id: 's-1' } }, signal: new AbortController().signal }),
    /工具不在当前可用范围内/,
  )
  await assert.rejects(
    failing.execute({}, { agent: { session: { id: 'other' } }, signal: new AbortController().signal }),
    /拒绝执行/,
  )
})

test('ToolInstaller：跳过 fetch_events，重装换签名', () => {
  const registered = []
  const agentCtx = {
    tools: {
      register: (definition) => {
        registered.push(definition.name)
        return () => {
          const index = registered.indexOf(definition.name)
          if (index >= 0) registered.splice(index, 1)
        }
      },
    },
  }
  const installer = new ToolInstaller({
    sessionId: 's-1',
    endpointLabel: 'endpoint_id=2',
    caller: { callTool: async () => ({ isError: false, text: '' }) },
    log: () => undefined,
  })
  installer.install(agentCtx, [{ name: 'fetch_events' }, { name: 'send_gm' }, { name: 'end_turn' }])
  assert.deepEqual(registered, ['copree_send_gm', 'copree_end_turn'])
  assert.equal(installer.size, 2)
  installer.install(agentCtx, [{ name: 'send_gm' }])
  assert.deepEqual(registered, ['copree_send_gm'])
  installer.dispose()
  assert.deepEqual(registered, [])
})

// ── MCP 客户端（用本地假 server 验证协议分类） ──────────────────────

function startFakeMcp() {
  const server = http.createServer((req, res) => {
    let raw = ''
    req.on('data', (chunk) => { raw += chunk })
    req.on('end', () => {
      if (req.headers.authorization !== 'Bearer cpe_test') {
        res.writeHead(401, { 'Content-Type': 'application/json' })
        res.end('{"detail":"bad token"}')
        return
      }
      const body = JSON.parse(raw)
      if (body.id === undefined) {
        res.writeHead(202)
        res.end()
        return
      }
      const method = body.method
      if (method === 'initialize') {
        res.writeHead(200, { 'Content-Type': 'application/json' })
        res.end(JSON.stringify({ jsonrpc: '2.0', id: body.id, result: { protocolVersion: '2025-11-25', capabilities: { tools: {} } } }))
        return
      }
      if (method === 'tools/list') {
        res.writeHead(200, { 'Content-Type': 'text/event-stream' })
        res.end(`event: message\ndata: ${JSON.stringify({ jsonrpc: '2.0', id: body.id, result: { tools: [{ name: 'fetch_events' }, { name: 'send_gm' }] } })}\n\n`)
        return
      }
      if (method === 'tools/call') {
        if (body.params.name === 'boom') {
          res.writeHead(200, { 'Content-Type': 'application/json' })
          res.end(JSON.stringify({ jsonrpc: '2.0', id: body.id, error: { code: -32602, message: '参数形状不对' } }))
          return
        }
        if (body.params.name === 'business_fail') {
          res.writeHead(200, { 'Content-Type': 'application/json' })
          res.end(JSON.stringify({
            jsonrpc: '2.0',
            id: body.id,
            result: { content: [{ type: 'text', text: '没权限' }], isError: true },
          }))
          return
        }
        res.writeHead(200, { 'Content-Type': 'application/json' })
        res.end(JSON.stringify({
          jsonrpc: '2.0',
          id: body.id,
          result: { content: [{ type: 'text', text: '取了 0 条' }], isError: false, structuredContent: { events: [], next_cursor: 7 } },
        }))
        return
      }
      res.writeHead(400)
      res.end('{}')
    })
  })
  return new Promise((resolve) => server.listen(0, '127.0.0.1', () => resolve(server)))
}

test('MCP：initialize / SSE tools-list / fetch_events 游标', async () => {
  const server = await startFakeMcp()
  const port = server.address().port
  const client = new McpClient({ baseUrl: `http://127.0.0.1:${port}`, token: 'cpe_test', log: () => undefined })
  await client.initialize()
  const tools = await client.listTools()
  assert.deepEqual(tools.map((tool) => tool.name), ['fetch_events', 'send_gm'])
  const batch = await client.fetchEvents(0, 10)
  assert.deepEqual(batch, { events: [], nextCursor: 7 })
  server.close()
})

test('MCP：JSON-RPC error 归协议错误，不混业务失败', async () => {
  const server = await startFakeMcp()
  const port = server.address().port
  const client = new McpClient({ baseUrl: `http://127.0.0.1:${port}`, token: 'cpe_test', log: () => undefined })
  await assert.rejects(client.callTool('boom', {}), (error) => error instanceof McpProtocolError && error.code === -32602)
  const failed = await client.callTool('business_fail', {})
  assert.equal(failed.isError, true)
  assert.equal(failed.text, '没权限')
  await assert.rejects(
    new McpClient({ baseUrl: `http://127.0.0.1:${port}`, token: 'cpe_wrong' }).initialize(),
    (error) => error instanceof McpHttpError && error.status === 401,
  )
  server.close()
})

// SPDX-License-Identifier: MIT
/**
 * 离线自测：只跑纯逻辑，不需要 Copree 后端、不需要 DSH 宿主。
 * 运行：node --test scripts/unit.mjs
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import {
  AI_FRAME_KEY,
  Deliverer,
  EventLoop,
  Landings,
  Presence,
  SINGLE_FRAME_KEY,
  StateStore,
  buildCopreeEventMessage,
  catalogSignature,
  dshToolName,
  eventFrame,
  isFrameRef,
  parseWakeFrameArgs,
  renderEventPrompt,
  renderPanelHtml,
  resolveConfig,
  safeSegment,
  statusPayload,
  summaryOfSession,
  summarizeEvent,
  toToolDefinition,
  toolVisible,
  WAKE_FRAME_TOOL,
  wakeFrameDefinition,
} from '../lib/internal.js'

// ── 会话列表 ─────────────────────────────────────────────────────────

test('会话摘要：标题取 title 投影，时间保持毫秒，缺字段不炸', () => {
  const projected = summaryOfSession({
    sessionId: 'session-abc',
    cwd: '/tmp/work',
    updatedAt: 1_763_000_000_000,
    projections: { values: { title: '群里那只 AI' } },
  })
  assert.equal(projected?.title, '群里那只 AI')
  assert.equal(projected?.updatedAt, 1_763_000_000_000)
  assert.equal(projected?.sessionId, 'session-abc')

  // 没有投影时退回顶层 title；没有 sessionId 的条目直接丢掉（列表不该出现空行）
  assert.equal(summaryOfSession({ sessionId: 's-1', title: '顶层标题' })?.title, '顶层标题')
  assert.equal(summaryOfSession({ title: '没有 id' }), undefined)
  assert.equal(summaryOfSession(null), undefined)
  // updatedAt 不是数字时落 0，而不是 NaN（前端按 0 显示空时间）
  assert.equal(summaryOfSession({ sessionId: 's-2', updatedAt: 'x' })?.updatedAt, 0)
})

// ── 事件渲染 ─────────────────────────────────────────────────────────

test('群消息事件渲染出帧/消息/发送者/正文，不出现 undefined', () => {
  const text = renderEventPrompt({
    seq: 12,
    kind: 'message',
    at: '2026-12-03T14:23:58',
    frame: { ref: 'group:91', type: 'group', group_id: 91 },
    message_id: 5936,
    message_type: 'normal',
    content: '@栖木 你好',
    sender: { type: 'human', id: 1 },
  })
  assert.match(text, /Copree 事件 #12 · 群消息/)
  assert.match(text, /所在会话：群聊 91/)
  assert.match(text, /消息 ID：5936/)
  assert.match(text, /发送者：human（id=1）/)
  assert.match(text, /@栖木 你好/)
  assert.doesNotMatch(text, /undefined/)
})

test('私信/闹钟/触发器/世界事件/好友申请都渲染成可读文本', () => {
  assert.match(renderEventPrompt({
    seq: 1, kind: 'dm', frame: { ref: 'dm:7', type: 'dm', session_id: '7' },
    message_id: 8, content: 'hi', sender: { id: 9 },
  }), /私信[\s\S]*私聊 7[\s\S]*hi/)
  assert.match(renderEventPrompt({ seq: 2, kind: 'alarm', alarm_id: 3, task: '喝水' }), /闹钟 ID：3[\s\S]*任务：喝水/)
  assert.match(renderEventPrompt({ seq: 3, kind: 'trigger', trigger_id: 4, task: '日报' }), /触发器 ID：4[\s\S]*任务：日报/)
  assert.match(renderEventPrompt({ seq: 4, kind: 'world_event', name: 'rain', title: '下雨了', payload: { mm: 5 } }), /世界事件[\s\S]*标题：下雨了[\s\S]*"mm": 5/)
  const friend = renderEventPrompt({ seq: 5, kind: 'friend_request', requester: { id: 5, name: '小王' }, message: '想加你' })
  assert.match(friend, /好友申请/)
  assert.match(friend, /小王/)
  assert.match(friend, /想加你/)
})

test('消息类事件点名回复工具：只输出正文对方看不到', () => {
  const dm = renderEventPrompt({
    seq: 1, kind: 'dm', frame: { ref: 'dm:7', type: 'dm', session_id: '7' },
    message_id: 8, content: '在？', sender: { id: 9 },
  })
  assert.match(dm, /若要回复，调用 copree_send_dm\(target_user_id=9\)/)
  assert.match(dm, /只输出正文，对方看不到/)

  const group = renderEventPrompt({
    seq: 2, kind: 'message', frame: { ref: 'group:91', type: 'group', group_id: 91 },
    message_id: 9, content: 'hi', sender: { type: 'human', id: 1 },
  })
  assert.match(group, /若要回复，调用 copree_send_gm\(group_id=91\)/)
  assert.match(group, /只输出正文，群里看不到/)

  // 唤醒类不需要「回」给谁：提示里不该出现发送工具
  assert.doesNotMatch(renderEventPrompt({ seq: 3, kind: 'alarm', alarm_id: 3, task: '喝水' }), /copree_send_/)
})

test('平台人设放在事件提示最前：先给身份再给事件', () => {
  const withPersona = renderEventPrompt(
    { seq: 1, kind: 'dm', frame: { ref: 'dm:7', type: 'dm', session_id: '7' }, message_id: 8, content: '在？', sender: { id: 9 } },
    { persona: '你是大肥鱼，住在 Copree 上。' },
  )
  assert.ok(withPersona.startsWith('你是大肥鱼'), '第一行就是人设')
  assert.match(withPersona, /你是大肥鱼[\s\S]*【Copree 事件 #1 · 私信】/, '人设之后紧跟事件标题')

  // 每轮字节相同是前缀缓存的前提：同一条事件 + 同一份人设，两次渲染必须完全一致
  const again = renderEventPrompt(
    { seq: 1, kind: 'dm', frame: { ref: 'dm:7', type: 'dm', session_id: '7' }, message_id: 8, content: '在？', sender: { id: 9 } },
    { persona: '你是大肥鱼，住在 Copree 上。' },
  )
  assert.equal(withPersona, again)
})

test('没有人设时不占位置：首行仍是事件标题', () => {
  for (const persona of [undefined, '', '   ']) {
    const text = renderEventPrompt({ seq: 2, kind: 'dm', message_id: 9, content: 'hi', sender: { id: 1 } }, { persona })
    assert.ok(text.startsWith('【Copree 事件 #2'), `persona=${JSON.stringify(persona)} 时首行应是标题`)
  }
})

test('未知 kind 不丢信息：原样贴出载荷', () => {
  const text = renderEventPrompt({ seq: 6, kind: 'future_kind', foo: 'bar' })
  assert.match(text, /未知事件（future_kind）/)
  assert.match(text, /"foo": "bar"/)
})

test('平台时间优先用 at_text：人读读数直接粘贴，旧平台才退回 at 的 UTC ISO', () => {
  const both = renderEventPrompt({
    seq: 1, kind: 'alarm', alarm_id: 1, task: 't',
    at: '2026-12-13T12:46:40.897176+00:00',
    at_text: '2026-12-13 20:46 Asia/Shanghai（周六），约 0.2 小时前',
  })
  assert.match(both, /平台时间：2026-12-13 20:46 Asia\/Shanghai（周六），约 0\.2 小时前/)
  // 两套口径不会同时出现：给了 at_text 就把 at 让开，模型不该同时看到两个时间
  assert.doesNotMatch(both, /T12:46:40/)

  // 旧平台只给 at：照旧显示，至少时刻是准的
  const legacy = renderEventPrompt({ seq: 2, kind: 'alarm', alarm_id: 2, task: 't', at: '2026-12-13T12:46:40+00:00' })
  assert.match(legacy, /平台时间：2026-12-13T12:46:40\+00:00/)
})

test('未知 kind 的原样载荷里不重复贴时间：信封已渲染过', () => {
  const text = renderEventPrompt({ seq: 7, kind: 'future_kind', at: 'T', at_text: '人读时间', foo: 'bar' })
  assert.match(text, /"foo": "bar"/)
  // at / at_text 各只出现一次：上面「平台时间」那一行
  assert.equal(text.split('人读时间').length - 1, 1)
})

test('local 记忆模式在提示里说明平台记忆工具不在本会话', () => {
  const text = renderEventPrompt({ seq: 1, kind: 'alarm', alarm_id: 1, task: 't' }, { memory: 'local' })
  assert.match(text, /记忆由本地持有/)
  const platform = renderEventPrompt({ seq: 1, kind: 'alarm', alarm_id: 1, task: 't' }, { memory: 'platform' })
  assert.doesNotMatch(platform, /记忆由本地持有/)
})

test('帧指针只认契约里的两种拼法', () => {
  assert.equal(eventFrame({ seq: 1, kind: 'message', frame: { ref: 'group:91', type: 'group' } })?.ref, 'group:91')
  assert.equal(eventFrame({ seq: 1, kind: 'message', frame: { ref: 'x:1', type: 'group' } }), undefined)
  assert.equal(eventFrame({ seq: 1, kind: 'alarm' }), undefined)
  assert.match(summarizeEvent({ seq: 9, kind: 'message', frame: { ref: 'group:91', type: 'group' }, message_id: 2 }), /#9 message group:91 message=2/)
})

test('消息来源带帧标识，和真人发言可区分', () => {
  const message = buildCopreeEventMessage(
    { seq: 3, kind: 'message', frame: { ref: 'group:91', type: 'group' } },
    '正文',
    { endpointId: 2, agentId: 72, frameRef: 'group:91' },
  )
  assert.equal(message.source.kind, 'copree')
  assert.equal(message.source.form, 'relay')
  assert.equal(message.source.frameRef, 'group:91')
  assert.equal(message.source.seq, 3)
})

// ── 工具面 ───────────────────────────────────────────────────────────

const catalog = [
  { name: 'fetch_events', description: '取事件' },
  { name: 'send_message', description: '发言', inputSchema: { type: 'object', properties: { content: { type: 'string' } } } },
  { name: 'store_memory', description: '写记忆' },
  { name: 'end_turn', description: '结算' },
]

test('工具名加前缀，fetch_events 不交给模型', () => {
  assert.equal(dshToolName('send_message'), 'copree_send_message')
  assert.equal(toolVisible('fetch_events', 'platform'), false)
  assert.equal(toolVisible('send_message', 'platform'), true)
})

test('local 记忆模式裁掉平台记忆与结算工具', () => {
  assert.equal(toolVisible('store_memory', 'platform'), true)
  assert.equal(toolVisible('store_memory', 'local'), false)
  assert.equal(toolVisible('end_turn', 'local'), false)
  assert.equal(toolVisible('send_message', 'local'), true)
})

test('DSH 工具定义沿用平台 inputSchema，业务失败抛错给模型', async () => {
  const definition = toToolDefinition(catalog[1], {
    sessionId: 's1',
    endpointLabel: 'endpoint_id=2',
    memory: 'platform',
    caller: {
      callTool: async () => ({ isError: true, text: '参数不对' }),
    },
    log: () => undefined,
  })
  assert.equal(definition.name, 'copree_send_message')
  assert.deepEqual(definition.parameters, catalog[1].inputSchema)
  await assert.rejects(
    () => definition.execute({ content: 'x' }, { agent: { session: { id: 's1' } }, signal: AbortSignal.timeout(1000) }),
    /参数不对/,
  )
  await assert.rejects(
    () => definition.execute({}, { agent: { session: { id: 'other' } }, signal: AbortSignal.timeout(1000) }),
    /拒绝执行/,
  )
})

test('改了资料的调用之后立刻刷新：别的工具不刷、失败也不刷', async () => {
  const mutations = []
  const options = {
    sessionId: 's1',
    endpointLabel: 'endpoint_id=2',
    memory: 'platform',
    log: () => undefined,
    onProfileMutated: (name) => mutations.push(name),
  }
  const okCaller = { callTool: async () => ({ isError: false, text: 'ok' }) }
  const exec = { agent: { session: { id: 's1' } }, signal: AbortSignal.timeout(1000) }

  const selfConfig = toToolDefinition({ name: 'update_self_config', description: '改自己', inputSchema: {} }, { ...options, caller: okCaller })
  await selfConfig.execute({}, exec)
  assert.deepEqual(mutations, ['update_self_config'], '改资料后要刷新')

  const sendMessage = toToolDefinition({ name: 'send_message', description: '发言', inputSchema: {} }, { ...options, caller: okCaller })
  await sendMessage.execute({}, exec)
  assert.deepEqual(mutations, ['update_self_config'], '普通工具不刷新')

  // 状态文案与颜色也属于资料：改完同样要刷新
  const setStatus = toToolDefinition({ name: 'set_status', description: '改状态', inputSchema: {} }, { ...options, caller: okCaller })
  await setStatus.execute({}, exec)
  assert.deepEqual(mutations, ['update_self_config', 'set_status'], '改状态也刷新')

  const failing = toToolDefinition(
    { name: 'update_self_config', description: '改自己', inputSchema: {} },
    { ...options, caller: { callTool: async () => ({ isError: true, text: '被拒' }) } },
  )
  await assert.rejects(() => failing.execute({}, exec), /被拒/)
  assert.deepEqual(mutations, ['update_self_config', 'set_status'], '失败不刷新')
})

test('清单指纹随 schema 变化', () => {
  assert.equal(catalogSignature(catalog), catalogSignature(catalog))
  assert.notEqual(catalogSignature(catalog), catalogSignature([...catalog, { name: 'x' }]))
})

test('跨帧唤醒工具校验入参，single 落点不注册', async () => {
  const definition = wakeFrameDefinition({
    sessionId: 's1',
    endpointLabel: 'endpoint_id=2',
    memory: 'platform',
    caller: { callTool: async () => ({ isError: false, text: '' }) },
    log: () => undefined,
    wakeFrame: async ({ target, message }) => 'ok ' + target + ' ' + message,
  })
  assert.equal(definition.name, WAKE_FRAME_TOOL)
  assert.equal(await definition.execute({ target: 'group:91', message: 'hi' }), 'ok group:91 hi')
  await assert.rejects(() => definition.execute({ target: 'group:91' }), /message/)
  await assert.rejects(() => definition.execute({ message: 'hi' }), /target/)

  const singleLanding = wakeFrameDefinition({
    sessionId: 's1', endpointLabel: '', memory: 'platform',
    caller: { callTool: async () => ({ isError: false, text: '' }) }, log: () => undefined,
  })
  await assert.rejects(() => singleLanding.execute({ target: 'group:91', message: 'hi' }), /不支持跨帧唤醒/)

  assert.equal(isFrameRef('group:91'), true)
  assert.equal(isFrameRef('dm:9'), true)
  assert.equal(isFrameRef('ai'), false)
  assert.deepEqual(parseWakeFrameArgs({ target: ' group:91 ', message: ' hi ' }), { target: 'group:91', message: 'hi' })
})

// ── 落点与持久化 ─────────────────────────────────────────────────────

function fakeHost() {
  const created = []
  const attached = []
  return {
    created,
    attached,
    registry: {
      create: async (path, title) => ({
        id: 'w1',
        path,
        title: title ?? 'w',
        attachSession: async (sessionId) => { attached.push(sessionId) },
      }),
    },
    sessions: {
      create: async (request) => {
        const sessionId = 's' + (created.length + 1)
        created.push({ sessionId, ...request })
        return { sessionId, agentPreset: request.agentPreset }
      },
    },
  }
}

async function landingsFor(mode) {
  const dir = await mkdtemp(join(tmpdir(), 'perch-test-'))
  const host = fakeHost()
  const store = new StateStore(dir)
  const landings = new Landings({
    registry: host.registry,
    sessions: host.sessions,
    store,
    mode,
    memory: 'platform',
    presetId: 'copree-perch',
    sessionId: '',
    workspaceMode: 'dedicated',
    workspaceRoot: join(dir, 'Copree'),
    defaultCwd: dir,
    workspaceTitle: '小A',
    log: () => undefined,
  })
  await landings.load()
  return { landings, store, host, dir }
}

test('per-frame：一帧一会话，重复投递不再建会话', async () => {
  const { landings, host } = await landingsFor('per-frame')
  assert.equal(landings.keyFor('group:91'), 'group:91')
  assert.equal(landings.keyFor(undefined), AI_FRAME_KEY)

  const first = await landings.ensure('group:91', 'group')
  const again = await landings.ensure('group:91', 'group')
  assert.equal(first.sessionId, again.sessionId)
  assert.equal(host.created.length, 1)
  assert.equal(host.created[0].agentPreset, 'copree-perch')
  assert.deepEqual(host.attached, ['s1'])

  const ai = await landings.ensure(AI_FRAME_KEY, 'ai')
  assert.notEqual(ai.sessionId, first.sessionId)
  assert.equal(host.created.length, 2)
})

test('single + 指定会话：直接落到该会话，不建会话、不建工作区', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'perch-test-'))
  const host = fakeHost()
  const store = new StateStore(dir)
  const landings = new Landings({
    registry: host.registry,
    sessions: host.sessions,
    store,
    mode: 'single',
    memory: 'platform',
    presetId: 'copree-perch',
    sessionId: 'session-existing',
    workspaceMode: 'default',
    workspaceRoot: join(dir, 'Copree'),
    defaultCwd: dir,
    workspaceTitle: '',
    log: () => undefined,
  })
  await landings.load()
  const record = await landings.ensure(landings.keyFor('group:91'), 'group')
  assert.equal(record.sessionId, 'session-existing')
  assert.equal(host.created.length, 0, '不该新建会话')
})

test('single：所有帧收敛到一个会话', async () => {
  const { landings, host } = await landingsFor('single')
  assert.equal(landings.keyFor('group:91'), SINGLE_FRAME_KEY)
  assert.equal(landings.keyFor('dm:9'), SINGLE_FRAME_KEY)
  const record = await landings.ensure(landings.keyFor('group:91'), 'group')
  await landings.ensure(landings.keyFor('dm:9'), 'dm')
  assert.equal(host.created.length, 1)
  assert.equal(record.sessionId, 's1')
})

test('落点失效后重建会话，映射保留在同一键下', async () => {
  const { landings, host } = await landingsFor('per-frame')
  const first = await landings.ensure('dm:9', 'dm')
  await landings.invalidate('dm:9', '测试')
  assert.equal(landings.get('dm:9'), undefined)
  const second = await landings.ensure('dm:9', 'dm')
  assert.notEqual(first.sessionId, second.sessionId)
  assert.equal(host.created.length, 2)
})

test('工作区记录写进 AI 级状态，目录名安全化', async () => {
  const { landings, store } = await landingsFor('per-frame')
  await landings.ensure('group:1', 'group')
  const state = await store.loadAgent('per-frame', 'platform')
  assert.equal(state.workspace.path, join(store.agentPath.replace('/agent.json', ''), 'Copree', '小A'))
  assert.equal(safeSegment('小 A/栖木'), '小-A-栖木')
  assert.equal(safeSegment('   '), 'copree-ai')
})

test('配置解析：~ 展开、空值落默认、末尾斜杠去掉', () => {
  const config = resolveConfig({
    pluginKey: 'copree-perch',
    baseUrl: 'http://127.0.0.1:5228/',
    token: '',
    dataDir: '',
    pollIntervalMs: 2000,
    ringEnabled: true,
    presetId: 'copree-perch',
    landing: 'per-frame',
    memory: 'platform',
    workspaceMode: 'dedicated',
    workspaceRoot: '',
    defaultCwd: '',
    workspaceTitle: '',
    toolRefreshMs: 60000,
  }, '/home/tester')
  assert.equal(config.baseUrl, 'http://127.0.0.1:5228')
  assert.equal(config.dataDir, '/home/tester/.dsh/copree-perch')
  assert.equal(config.workspaceRoot, '/home/tester/Copree')
  const explicit = resolveConfig({ ...config, dataDir: '~/x' }, '/home/tester')
  assert.equal(explicit.dataDir, '/home/tester/x')
})

// ── 投递 ─────────────────────────────────────────────────────────────

test('投递走 steer：消息进会话，不等轮次结束', () => {
  const delivered = []
  const agent = {
    id: 's1',
    steer: (message) => delivered.push(message),
    cancel: () => undefined,
    whenIdle: async () => undefined,
  }
  const deliverer = new Deliverer({
    agents: { get: () => agent },
    sessionController: { resolveAgent: async () => ({ agent }) },
  }, () => undefined)
  const message = buildCopreeEventMessage({ seq: 1, kind: 'alarm' }, '正文')
  const resolved = deliverer.resolve('s1')
  assert.ok(resolved instanceof Promise)
  deliverer.deliver(agent, message)
  assert.equal(delivered.length, 1)
  assert.equal(delivered[0].source.seq, 1)
})

// ── 面板 ─────────────────────────────────────────────────────────────

test('面板快照转义用户可见文本，令牌不回显', () => {
  const snapshot = {
    enabled: true, starting: false, baseUrl: 'http://x', landing: 'per-frame', memory: 'platform',
    cursor: 3, endpointId: 2, agentId: 72, presetId: 'copree-perch',
    ring: 'open', eventsProcessed: 1, toolCount: 2, statePath: '/tmp/a',
    frames: [{ ref: 'group:91', frameType: 'group', sessionId: 's1', status: 'idle', updatedAt: 'now' }],
    lastError: '<script>',
  }
  const html = renderPanelHtml(snapshot)
  assert.match(html, /group:91/)
  assert.match(html, /&lt;script&gt;/)
  assert.doesNotMatch(html, /<script>/)
  const payload = statusPayload('dsh-copree-perch', snapshot, { tokenConfigured: true, presetId: 'copree-perch' })
  assert.equal(payload.tokenConfigured, true)
  assert.doesNotMatch(JSON.stringify(payload), /cpe_/)
})

test('纯附件消息：正文空，附件照常渲染成一行，file_id 留给模型去收', () => {
  const text = renderEventPrompt({
    seq: 28,
    kind: 'dm',
    frame: { ref: 'dm:1_253', type: 'dm', session_id: '1_253' },
    message_id: 6209,
    content: '',
    sender: { type: 'human', id: 1 },
    attachments: [
      { file_id: 212, name: 'deyi.jpg', mime_type: 'image/jpeg', size: 37750 },
    ],
  })
  assert.match(text, /（无正文，见附件）/)
  assert.doesNotMatch(text, /事件里没有 content 字段/)
  assert.match(text, /附件：/)
  assert.match(text, /\[图片\] deyi\.jpg（37 KB，file_id=212）/)
})

test('没有附件时不写附件块、不留空行', () => {
  const text = renderEventPrompt({
    seq: 1,
    kind: 'message',
    frame: { ref: 'group:91', type: 'group', group_id: 91 },
    content: '你好',
  })
  assert.doesNotMatch(text, /附件/)
  assert.doesNotMatch(text, /无正文/)
})


// ── 状态回传 ─────────────────────────────────────────────────────────

test('状态回传：begin 发 thinking，end 发 idle，重复 end 不再发', async () => {
  const calls = []
  const original = globalThis.fetch
  globalThis.fetch = async (url, init) => {
    calls.push({ url, auth: init.headers.Authorization, body: JSON.parse(init.body) })
    return { ok: true, status: 200 }
  }
  try {
    const presence = new Presence({
      baseUrl: 'http://perch.test',
      token: 'cpe_secret',
      log: { warn: () => undefined },
    })
    presence.begin('group:91')
    await new Promise((resolve) => setTimeout(resolve, 10))
    presence.begin('group:91')      // 幂等：同一条状态重复报只续期
    presence.end('group:91')
    presence.end('group:91')        // 已经收过，不该再发一条结束
    await new Promise((resolve) => setTimeout(resolve, 10))
    presence.stop()

    assert.deepEqual(calls.map((call) => call.body.state), ['thinking', 'idle'])
    assert.equal(calls[0].url, 'http://perch.test/agent-endpoint/activity')
    assert.equal(calls[0].auth, 'Bearer cpe_secret')
    assert.equal(calls[0].body.frame_ref, 'group:91')
  } finally {
    globalThis.fetch = original
  }
})

test('状态回传失败只记日志，不抛异常也不回显令牌', async () => {
  const warnings = []
  const original = globalThis.fetch
  globalThis.fetch = async () => {
    throw new Error('ECONNREFUSED 127.0.0.1:5228')
  }
  try {
    const presence = new Presence({
      baseUrl: 'http://perch.test',
      token: 'cpe_secret',
      log: { warn: (message) => warnings.push(message) },
    })
    presence.begin('dm:1_2')
    await new Promise((resolve) => setTimeout(resolve, 10))
    presence.stop()

    assert.equal(warnings.length, 1)
    assert.match(warnings[0], /状态回传失败/)
    assert.ok(!warnings[0].includes('cpe_secret'), '日志里不该出现令牌')
  } finally {
    globalThis.fetch = original
  }
})

// ── 启动重试 ─────────────────────────────────────────────────────────

/** 构造只够跑启动流程的 EventLoop 替身：MCP 按脚本成功或失败，其余依赖都是空实现。 */
function makeStartLoop({ initialize, log, startRetryInitialMs, startRetryMaxMs }) {
  return new EventLoop({
    ctx: { logger: () => log, on: () => () => undefined, agents: { get: () => undefined } },
    mcp: {
      initialize,
      listTools: async () => [],
      fetchEvents: async () => ({ events: [], nextCursor: 0 }),
    },
    profile: {
      fetch: async () => ({
        identity: { name: '大肥鱼', state: 'active', id: 73, user_id: 253 },
        groups: [],
        avatar: { url: '', etag: '' },
        endpoint: { id: 3 },
      }),
    },
    ring: undefined,
    store: {},
    landings: {
      isFirstRun: false,
      agentState: { landing: 'single', memory: 'platform', cursor: 0 },
      sessionId: '',
      load: async () => {},
      saveAgent: async () => {},
      keyFor: () => 'single',
      advance: async () => {},
      touch: async () => {},
      snapshot: () => [],
    },
    deliverer: { clear: () => undefined, deliver: () => undefined },
    presence: { stop: () => undefined },
    log,
    presetId: 'copree-perch',
    memory: 'platform',
    pollIntervalMs: 60_000,
    toolRefreshMs: 60_000,
    maxEventsPerFetch: 50,
    maxRetries: 0,
    allowWakeFrame: false,
    startRetryInitialMs,
    startRetryMaxMs,
  })
}

function captureLogs() {
  const logs = []
  const push = (message) => { logs.push(message) }
  return { logs, info: push, warn: push, error: push }
}

test('启动失败后按退避重试，后端恢复后进入轮询', async () => {
  const log = captureLogs()
  let attempts = 0
  const loop = makeStartLoop({
    initialize: async () => {
      attempts += 1
      if (attempts === 1) throw new Error('fetch failed')
    },
    log,
    startRetryInitialMs: 5,
    startRetryMaxMs: 20,
  })
  try {
    assert.equal(await loop.start(), true)
    assert.equal(attempts, 2)
    assert.ok(
      log.logs.some((line) => line.includes('栖木启动失败（5 毫秒后重试）：fetch failed')),
      log.logs.join('\n'),
    )
    assert.ok(log.logs.some((line) => line.includes('栖木启动：')))
    const snap = loop.snapshot()
    assert.equal(snap.starting, false)
    assert.equal(snap.startError, undefined)
  } finally {
    await loop.stop()
  }
})

test('启动重试等待期间 stop 立即结束，不再重试', async () => {
  const log = captureLogs()
  let attempts = 0
  const loop = makeStartLoop({
    initialize: async () => {
      attempts += 1
      throw new Error('fetch failed')
    },
    log,
    startRetryInitialMs: 60_000,
    startRetryMaxMs: 60_000,
  })
  const started = loop.start()
  await new Promise((resolve) => setTimeout(resolve, 30))
  await loop.stop()
  assert.equal(await started, false)
  assert.equal(attempts, 1)
})

test('启动重试间隔逐次翻倍并封顶', async () => {
  const log = captureLogs()
  let attempts = 0
  const loop = makeStartLoop({
    initialize: async () => {
      attempts += 1
      if (attempts <= 4) throw new Error('fetch failed')
    },
    log,
    startRetryInitialMs: 10,
    startRetryMaxMs: 25,
  })
  try {
    assert.equal(await loop.start(), true)
    assert.equal(attempts, 5)
    const retries = log.logs.filter((line) => line.includes('后重试'))
    assert.deepEqual(
      retries.map((line) => line.match(/（(.+?)后重试）/)?.[1]),
      ['10 毫秒', '20 毫秒', '25 毫秒', '25 毫秒'],
    )
  } finally {
    await loop.stop()
  }
})
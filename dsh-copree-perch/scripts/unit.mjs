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
  PERSONA_SECTION_NAME,
  PERSONA_SECTION_ORDER,
  PERSONA_VARIABLE_NAME,
  PersonaSections,
  Presence,
  SINGLE_FRAME_KEY,
  SessionSwitchError,
  StateStore,
  buildCopreeEventMessage,
  buildHandoffText,
  diffSessionSettings,
  persistInstanceLanding,
  resolveExistingSessionWorkspace,
  runSessionSwitch,
  sameModelSelection,
  withInstanceLanding,
  catalogSignature,
  dshToolName,
  attachmentKindOf,
  attachmentStoreOf,
  prepareEventAttachments,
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
  assert.match(renderEventPrompt({ seq: 4, kind: 'world_event', world_id: 2, name: 'rain', title: '下雨了', payload: { mm: 5 } }), /世界事件[\s\S]*世界 ID：2[\s\S]*标题：下雨了[\s\S]*"mm": 5/)
  const friend = renderEventPrompt({
    seq: 5, kind: 'friend_request', requester: { type: 'ai', id: 5, name: '小王' },
    message: '想加你', request_id: 58,
  })
  assert.match(friend, /好友申请/)
  assert.match(friend, /发送者：小王（id=5）/)
  assert.match(friend, /申请 ID：58/)
  assert.match(friend, /想加你/)
  assert.match(friend, /copree_handle_friend_request\(action=accept 或 reject, request_id=58\)/)

  // 旧平台事件没有 request_id：不显示处理提示，避免模型编造一个 ID
  const legacy = renderEventPrompt({ seq: 6, kind: 'friend_request', requester: { id: 5, name: '小王' }, message: '想加你' })
  assert.doesNotMatch(legacy, /申请 ID：/)
  assert.doesNotMatch(legacy, /copree_handle_friend_request/)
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

test('回退路径：平台人设放在事件提示最前：先给身份再给事件', () => {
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

test('人设注册为系统提示段：新会话注册一次，更新只改变量值', () => {
  const sections = new Map()
  const variables = new Map()
  const disposed = []
  const ctx = {
    systemPrompt: {
      section(section) {
        sections.set(section.name, section)
        return () => { disposed.push('section'); sections.delete(section.name) }
      },
      variable(name, provider) {
        variables.set(name, provider)
        return () => { disposed.push('variable'); variables.delete(name) }
      },
    },
  }
  const logs = []
  const personas = new PersonaSections((message) => logs.push(message))
  assert.equal(personas.sync('s1', ctx, '你是大肥鱼。'), true)
  assert.equal(sections.size, 1)
  assert.equal(variables.size, 1)
  const section = sections.get(PERSONA_SECTION_NAME)
  assert.equal(section.order, PERSONA_SECTION_ORDER)
  assert.equal(section.text, `{{${PERSONA_VARIABLE_NAME}}}`)
  const provider = variables.get(PERSONA_VARIABLE_NAME)
  assert.equal(provider(), '你是大肥鱼。')

  // 人设更新不重复注册。人设里的花括号交给变量替换，避免被系统提示模板解析
  assert.equal(personas.sync('s1', ctx, '你是大肥鱼 {{不是变量}}。'), true)
  assert.equal(sections.size, 1)
  assert.equal(variables.size, 1)
  assert.equal(provider(), '你是大肥鱼 {{不是变量}}。')

  // 清空人设释放注册；再次设置会重新注册
  assert.equal(personas.sync('s1', ctx, '   '), true)
  assert.equal(sections.size, 0)
  assert.equal(variables.size, 0)
  assert.equal(personas.sync('s1', ctx, '你是大肥鱼。'), true)
  assert.equal(sections.size, 1)
  assert.deepEqual(disposed, ['section', 'variable'])
  personas.clear()
  assert.equal(sections.size, 0)
  assert.equal(variables.size, 0)

  // 宿主没有 systemPrompt 时返回 false，由事件正文回退携带
  assert.equal(personas.sync('s2', {}, '你是大肥鱼。'), false)
  assert.match(logs.at(-1), /systemPrompt/)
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
  const renames = []
  return {
    created,
    attached,
    renames,
    registry: {
      create: async (path, title) => {
        const workspace = {
          id: 'w1',
          path,
          title: title ?? 'w',
          attachSession: async (sessionId) => { attached.push(sessionId) },
          setTitle: async (nextTitle) => { workspace.title = nextTitle },
        }
        return workspace
      },
    },
    sessions: {
      create: async (request) => {
        const sessionId = 's' + (created.length + 1)
        created.push({ sessionId, ...request })
        return { sessionId, agentPreset: request.agentPreset }
      },
      rename: async (request) => {
        renames.push(request)
        return { title: request.title, seq: 1 }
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

test('工作区与会话默认命名：工作区用 AI 名，会话用 AI 名 · 帧标签', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'perch-names-'))
  const host = fakeHost()
  const store = new StateStore(dir)
  const landings = new Landings({
    registry: host.registry,
    sessions: host.sessions,
    store,
    mode: 'per-frame',
    memory: 'platform',
    presetId: '',
    sessionId: '',
    workspaceMode: 'dedicated',
    workspaceRoot: join(dir, 'Copree'),
    defaultCwd: dir,
    workspaceTitle: '',
    agentId: 78,
    agentName: '少宇老师',
    log: () => undefined,
  })
  await landings.load()
  const group = await landings.ensure('group:91', 'group')
  const ai = await landings.ensure(AI_FRAME_KEY, 'ai')
  assert.equal(landings.agentState.workspace?.path, join(dir, 'Copree', '少宇老师'))
  assert.equal(host.created[0].agentPreset, undefined, '模式留空时不传 agentPreset，沿用 DSH 默认')
  assert.deepEqual(host.renames, [
    { sessionId: group.sessionId, title: '少宇老师 · 群聊 91' },
    { sessionId: ai.sessionId, title: '少宇老师 · AI 级' },
  ])
})

test('启动时只给空标题工作区补 AI 名，自定义标题保持不变', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'perch-title-repair-'))
  const path = join(dir, 'Copree', 'copree-ai-78')
  for (const [initial, expected] of [['', ['少宇老师']], ['自定义工作区', []]]) {
    const touched = []
    const workspace = {
      id: 'w-old',
      path,
      title: initial,
      attachSession: async () => undefined,
      setTitle: async (title) => { touched.push(title); workspace.title = title },
    }
    const store = new StateStore(await mkdtemp(join(tmpdir(), 'perch-title-store-')))
    await store.saveAgent({
      version: 2,
      cursor: 0,
      landing: 'per-frame',
      memory: 'platform',
      workspace: { id: 'w-old', path },
    })
    const registry = {
      marker: true,
      create: async (target, title) => ({ ...workspace, path: target, title: title ?? '' }),
      resolveByPath: function (target) {
        if (this.marker !== true) throw new TypeError('resolveByPath lost this')
        return target === path ? workspace : undefined
      },
    }
    const landings = new Landings({
      registry,
      sessions: { create: async () => ({ sessionId: 's1' }) },
      store,
      mode: 'per-frame',
      memory: 'platform',
      presetId: '',
      sessionId: '',
      workspaceMode: 'dedicated',
      workspaceRoot: join(dir, 'Copree'),
      defaultCwd: dir,
      workspaceTitle: '',
      agentId: 78,
      agentName: '少宇老师',
      log: () => undefined,
    })
    await landings.load()
    assert.deepEqual(touched, expected)
  }
})

test('启动时补齐专用工作区里的空标题会话，不动已有标题', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'perch-session-repair-'))
  const path = join(dir, 'Copree', 'copree-ai-72')
  const renames = []
  const workspace = {
    id: 'w-old',
    path,
    title: '文档评审',
    sessionIds: ['s-blank', 's-named'],
    attachSession: async () => undefined,
    setTitle: async () => undefined,
  }
  const store = new StateStore(await mkdtemp(join(tmpdir(), 'perch-session-store-')))
  await store.saveAgent({
    version: 2,
    cursor: 0,
    landing: 'single',
    memory: 'platform',
    workspace: { id: 'w-old', path },
  })
  const landings = new Landings({
    registry: {
      create: async (target, title) => ({ ...workspace, path: target, title: title ?? '' }),
      resolveByPath: async () => workspace,
    },
    sessions: {
      create: async () => ({ sessionId: 's-new' }),
      rename: async (request) => { renames.push(request); return { title: request.title, seq: 1 } },
      list: async () => ({
        items: [
          { sessionId: 's-blank', projections: { values: { title: '' } } },
          { sessionId: 's-named', projections: { values: { title: '已有标题' } } },
        ],
      }),
    },
    store,
    mode: 'single',
    memory: 'platform',
    presetId: '',
    sessionId: '',
    workspaceMode: 'dedicated',
    workspaceRoot: join(dir, 'Copree'),
    defaultCwd: dir,
    workspaceTitle: '',
    agentId: 72,
    agentName: '文档评审',
    log: () => undefined,
  })
  await landings.load()
  assert.deepEqual(renames, [{ sessionId: 's-blank', title: '文档评审 · 对话' }])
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
})// ── 管理器实例配置：增删、校验与重复接入判定 ─────────────────────────

test('管理器配置：默认实例可往返序列化，令牌不被改写', async () => {
  const { defaultManagedInstance, serializeManagedStore, parseManagedStore } = await import('../lib/internal.js')
  const one = defaultManagedInstance('copree-perch-73', 'http://127.0.0.1:5228/', ' cpe_test ')
  assert.equal(one.baseUrl, 'http://127.0.0.1:5228')
  assert.equal(one.token, 'cpe_test')
  one.agentId = 73
  one.endpointId = 3
  one.agentName = '大肥鱼'
  const parsed = parseManagedStore(JSON.parse(serializeManagedStore([one])))
  assert.equal(parsed?.instances.length, 1)
  assert.equal(parsed?.instances[0].key, 'copree-perch-73')
  assert.equal(parsed?.instances[0].token, 'cpe_test')
  assert.equal(parsed?.instances[0].agentName, '大肥鱼')
})

test('管理器配置：坏版本、重复键与非法字段整份拒绝', async () => {
  const { defaultManagedInstance, parseManagedStore } = await import('../lib/internal.js')
  const one = defaultManagedInstance('copree-perch-73', 'http://127.0.0.1:5228', 'cpe_test')
  assert.equal(parseManagedStore({ version: 2, instances: [one] }), null)
  assert.equal(parseManagedStore({ version: 1, instances: [one, one] }), null)
  assert.equal(parseManagedStore({ version: 1, instances: [{ ...one, key: 'Bad Key' }] }), null)
  assert.equal(parseManagedStore({ version: 1, instances: [{ ...one, baseUrl: 'ftp://x' }] }), null)
  assert.equal(parseManagedStore({ version: 1, instances: [{ ...one, token: '  ' }] }), null)
})

test('新增接入请求：只接受 http(s) 地址与令牌，拒绝带凭据的地址', async () => {
  const { parseAddInstanceRequest } = await import('../lib/internal.js')
  const ok = parseAddInstanceRequest({ baseUrl: 'http://127.0.0.1:5228/', token: ' cpe_abc ' }, 'http://127.0.0.1:5228')
  assert.deepEqual(ok, { ok: true, baseUrl: 'http://127.0.0.1:5228', token: 'cpe_abc', presetId: '', workspaceTitle: '' })
  assert.equal(parseAddInstanceRequest({ token: '' }, 'http://127.0.0.1:5228').ok, false)
  assert.equal(parseAddInstanceRequest({ baseUrl: 'ftp://x', token: 'cpe_abc' }, 'http://127.0.0.1:5228').ok, false)
  assert.equal(parseAddInstanceRequest({ baseUrl: 'http://u:p@x', token: 'cpe_abc' }, 'http://127.0.0.1:5228').ok, false)
  assert.equal(parseAddInstanceRequest({ baseUrl: 'http://x:5228', token: 'cpe_abc' }, 'http://127.0.0.1:5228').ok, true)
})

test('统一地址与导入参数：接受 MCP 地址并归一到服务根，模式与工作区名随请求保存', async () => {
  const {
    managerSettingsPath,
    normalizeCopreeBaseUrl,
    parseAddInstanceRequest,
    parseManagerSettings,
    serializeManagerSettings,
    validateCopreeBaseUrl,
  } = await import('../lib/internal.js')
  assert.equal(normalizeCopreeBaseUrl('https://site.example/agent-endpoint/mcp'), 'https://site.example')
  assert.equal(normalizeCopreeBaseUrl('https://site.example/api/agent-endpoint/mcp'), 'https://site.example/api')
  assert.equal(normalizeCopreeBaseUrl('http://127.0.0.1:5228/'), 'http://127.0.0.1:5228')
  const parsed = parseAddInstanceRequest({
    token: ' cpe_abc ',
    baseUrl: 'https://site.example/agent-endpoint/mcp',
    presetId: ' ptc ',
    workspaceTitle: ' 小A ',
  }, 'http://127.0.0.1:5228')
  assert.deepEqual(parsed, {
    ok: true,
    baseUrl: 'https://site.example',
    token: 'cpe_abc',
    presetId: 'ptc',
    workspaceTitle: '小A',
  })
  assert.deepEqual(
    parseAddInstanceRequest({ token: 'cpe_abc' }, 'http://127.0.0.1:5228/agent-endpoint/mcp'),
    { ok: true, baseUrl: 'http://127.0.0.1:5228', token: 'cpe_abc', presetId: '', workspaceTitle: '' },
  )
  assert.equal(parseAddInstanceRequest({ token: 'cpe_abc', presetId: 3 }, 'http://x').ok, false)
  assert.equal(parseAddInstanceRequest({ token: 'cpe_abc', workspaceTitle: 'x'.repeat(81) }, 'http://x').ok, false)
  assert.equal(validateCopreeBaseUrl('ftp://x').ok, false)
  assert.deepEqual(parseManagerSettings({ baseUrl: 'https://site.example/agent-endpoint/mcp' }), { baseUrl: 'https://site.example' })
  assert.equal(parseManagerSettings({ baseUrl: 'ftp://x' }), null)
  assert.equal(JSON.parse(serializeManagerSettings({ baseUrl: 'https://site.example' })).baseUrl, 'https://site.example')
  assert.ok(managerSettingsPath('/home/a', '/home/a/.dsh').endsWith('/copree-perch/settings.json'))
})

test('重复接入判定：同令牌、同 AI 或同外驻都拒绝；按 AI 编号生成实例键', async () => {
  const { defaultManagedInstance, findDuplicateInstance, instanceKeyForAgent } = await import('../lib/internal.js')
  const one = { ...defaultManagedInstance('copree-perch-73', 'http://127.0.0.1:5228', 'cpe_a'), agentId: 73, endpointId: 3 }
  assert.equal(findDuplicateInstance([one], { token: 'cpe_a' })?.key, 'copree-perch-73')
  assert.equal(findDuplicateInstance([one], { token: 'cpe_b', agentId: 73 })?.key, 'copree-perch-73')
  assert.equal(findDuplicateInstance([one], { token: 'cpe_b', endpointId: 3 })?.key, 'copree-perch-73')
  assert.equal(findDuplicateInstance([one], { token: 'cpe_b', agentId: 74, endpointId: 4 }), undefined)
  assert.equal(instanceKeyForAgent(73), 'copree-perch-73')
})

test('旧单实例配置迁移：保留地址、落点、会话与数据目录', async () => {
  const { instanceFromLegacyConfig, managerStorePath, resolveConfig, toRuntimeConfig } = await import('../lib/internal.js')
  const legacy = instanceFromLegacyConfig({
    pluginKey: 'copree-perch',
    baseUrl: 'http://127.0.0.1:5228/',
    token: 'cpe_old',
    dataDir: '',
    pollIntervalMs: 2000,
    ringEnabled: true,
    presetId: '',
    landing: 'single',
    sessionId: 'session-1',
    memory: 'platform',
    workspaceMode: 'dedicated',
    workspaceRoot: '~/Copree',
    defaultCwd: '',
    workspaceTitle: '',
    toolRefreshMs: 60000,
  }, '/home/test')
  assert.equal(legacy.key, 'copree-perch')
  assert.equal(legacy.baseUrl, 'http://127.0.0.1:5228')
  assert.equal(legacy.landing, 'single')
  assert.equal(legacy.sessionId, 'session-1')
  assert.equal(legacy.dataDir, undefined)
  const resolved = resolveConfig(toRuntimeConfig(legacy), '/home/test')
  assert.equal(resolved.dataDir, '/home/test/.dsh/copree-perch')
  assert.equal(resolved.workspaceRoot, '/home/test/Copree')
  assert.equal(managerStorePath('/home/test', '/home/test/.dsh'), '/home/test/.dsh/copree-perch/instances.json')
})

test('删除请求只接受安全实例键', async () => {
  const { parseRemoveInstanceRequest } = await import('../lib/internal.js')
  assert.deepEqual(parseRemoveInstanceRequest({ key: 'copree-perch-73' }), { key: 'copree-perch-73' })
  assert.equal(parseRemoveInstanceRequest({ key: '../x' }), null)
  assert.equal(parseRemoveInstanceRequest({}), null)
})


// ── 落点持久化与会话切换 ─────────────────────────────────────────────

async function persistentLandings(options = {}) {
  const dir = await mkdtemp(join(tmpdir(), 'perch-switch-'))
  const host = fakeHost()
  const store = new StateStore(dir)
  const changes = []
  const landings = new Landings({
    registry: host.registry,
    sessions: host.sessions,
    store,
    mode: 'single',
    memory: 'platform',
    presetId: 'copree-perch',
    sessionId: 'session-old',
    workspaceMode: 'default',
    workspaceRoot: join(dir, 'Copree'),
    defaultCwd: dir,
    workspaceTitle: '',
    log: () => undefined,
    persistConfig: async (change) => {
      changes.push(change)
      if (options.failConfig === true) throw new Error('配置写入失败')
    },
  })
  await landings.load()
  return { landings, host, store, changes, dir }
}

test('单会话换会话：清掉旧的 * 映射，保存配置与状态；新建后写回实际会话 id', async () => {
  const { landings, host, store, changes } = await persistentLandings()
  const first = await landings.ensure(SINGLE_FRAME_KEY, 'ai')
  assert.equal(first.sessionId, 'session-old')
  assert.equal(host.created.length, 0)

  await landings.reconfigure({ mode: 'single', sessionId: 'session-new' })
  assert.equal(landings.get(SINGLE_FRAME_KEY), undefined, '* 映射必须清掉，否则事件仍进旧会话')
  assert.equal(landings.sessionId, 'session-new')
  assert.equal(changes.at(-1).sessionId, 'session-new')
  const second = await landings.ensure(SINGLE_FRAME_KEY, 'ai')
  assert.equal(second.sessionId, 'session-new')
  assert.equal(host.created.length, 0)

  // 选择新建：清映射后由 ensure 建会话，并把实际会话写回状态、帧表与配置
  await landings.reconfigure({ mode: 'single', sessionId: '' })
  assert.equal(landings.get(SINGLE_FRAME_KEY), undefined)
  const created = await landings.ensure(SINGLE_FRAME_KEY, 'ai')
  assert.equal(created.sessionId, 's1')
  assert.equal(host.created.length, 1)
  assert.equal(landings.sessionId, 's1')
  assert.equal(landings.agentState.sessionId, 's1')
  assert.equal(changes.at(-1).sessionId, 's1')
  assert.equal((await store.loadAgent('single', 'platform')).sessionId, 's1')
})

test('单会话失效：清掉落点会话并重建新会话；失效不清会一直接回已删会话', async () => {
  const { landings, host, store } = await persistentLandings()
  await landings.ensure(SINGLE_FRAME_KEY, 'ai')
  await landings.invalidate(SINGLE_FRAME_KEY, '测试')
  assert.equal(landings.get(SINGLE_FRAME_KEY), undefined)
  assert.equal(landings.sessionId, '')
  assert.equal((await store.loadAgent('single', 'platform')).sessionId, '')
  const rebuilt = await landings.ensure(SINGLE_FRAME_KEY, 'ai')
  assert.equal(rebuilt.sessionId, 's1')
  assert.equal(host.created.length, 1)
})

test('启动对齐：映射有会话而状态为空时沿用映射，不无故新建会话', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'perch-reconcile-'))
  const host = fakeHost()
  const store = new StateStore(dir)
  await store.saveAgent({
    version: 2, cursor: 0, landing: 'single', memory: 'platform', sessionId: '',
  })
  await store.saveFrames({
    version: 2,
    frames: {
      '*': {
        sessionId: 'session-from-frame', frameType: 'ai', status: 'idle',
        createdAt: new Date().toISOString(), updatedAt: new Date().toISOString(),
      },
    },
  })
  const changes = []
  const landings = new Landings({
    registry: host.registry,
    sessions: host.sessions,
    store,
    mode: 'single',
    memory: 'platform',
    presetId: 'copree-perch',
    sessionId: '',
    workspaceMode: 'default',
    workspaceRoot: join(dir, 'Copree'),
    defaultCwd: dir,
    workspaceTitle: '',
    log: () => undefined,
    persistConfig: async (change) => { changes.push(change) },
  })
  await landings.load()
  assert.equal(landings.sessionId, 'session-from-frame')
  assert.equal(changes.at(-1).sessionId, 'session-from-frame')
  const record = await landings.ensure(SINGLE_FRAME_KEY, 'ai')
  assert.equal(record.sessionId, 'session-from-frame')
  assert.equal(host.created.length, 0)
})

test('切换提交：写盘失败时恢复落点映射与内存状态', async () => {
  const { landings, store } = await persistentLandings({ failConfig: true })
  const before = await landings.ensure(SINGLE_FRAME_KEY, 'ai')
  await assert.rejects(
    () => landings.commitSingle('session-new'),
    /配置写入失败/,
  )
  assert.equal(landings.sessionId, 'session-old')
  assert.equal(landings.agentState.sessionId, 'session-old')
  assert.equal(landings.get(SINGLE_FRAME_KEY)?.sessionId, before.sessionId)
  assert.equal((await store.loadAgent('single', 'platform')).sessionId, 'session-old')
  assert.equal((await store.loadFrames()).frames['*']?.sessionId, 'session-old')
})

test('管理器落点回写：更新目标实例并保留其他字段与其他实例', async () => {
  const { readFile, writeFile } = await import('node:fs/promises')
  const dir = await mkdtemp(join(tmpdir(), 'perch-managed-'))
  const path = join(dir, 'instances.json')
  const { defaultManagedInstance, serializeManagedStore } = await import('../lib/internal.js')
  const one = { ...defaultManagedInstance('copree-perch-73', 'http://127.0.0.1:5228', 'cpe_a'), agentId: 73, endpointId: 3, landing: 'single', sessionId: 'session-old' }
  const two = defaultManagedInstance('copree-perch-74', 'http://127.0.0.1:5228', 'cpe_b')
  await writeFile(path, serializeManagedStore([one, two]))
  const updated = withInstanceLanding(one, { landing: 'single', sessionId: 'session-new' })
  assert.equal(updated.sessionId, 'session-new')
  assert.equal(updated.token, 'cpe_a')
  assert.equal(one.sessionId, 'session-old', '不修改入参')
  await persistInstanceLanding(path, 'copree-perch-73', { landing: 'single', sessionId: 'session-new' })
  const parsed = JSON.parse(await readFile(path, 'utf8'))
  assert.equal(parsed.instances[0].sessionId, 'session-new')
  assert.equal(parsed.instances[0].agentId, 73)
  assert.equal(parsed.instances[1].sessionId, '')
  await assert.rejects(
    () => persistInstanceLanding(path, 'copree-perch-99', { landing: 'single', sessionId: '' }),
    /不在管理器配置中/,
  )
})

test('设置对照：模式、权限、模型三项逐项比较，模型含推理强度', () => {
  const base = {
    agentPreset: 'ptc',
    permission: 'workspace-write',
    model: { provider: 'deepseek', model: 'deepseek-chat', reasoningEffort: 'high' },
  }
  assert.deepEqual(diffSessionSettings(base, { ...base, model: { ...base.model } }), [])
  assert.equal(diffSessionSettings(base, { ...base, agentPreset: 'create' }).length, 1)
  assert.equal(diffSessionSettings(base, { ...base, permission: 'danger-full-access' }).length, 1)
  assert.equal(diffSessionSettings(base, { ...base, model: { ...base.model, reasoningEffort: 'low' } }).length, 1)
  assert.equal(diffSessionSettings(base, { ...base, model: undefined }).length, 1)
  assert.equal(sameModelSelection(undefined, undefined), true)
  assert.equal(sameModelSelection(undefined, base.model), false)
  assert.equal(sameModelSelection({ provider: 'p', model: 'm' }, { provider: 'p', model: 'm' }), true)
})

test('交接摘要：带上原会话、游标、最近事件与记忆插件限制', () => {
  const text = buildHandoffText({
    fromSessionId: 'session-old',
    cursor: 42,
    recentEvents: [
      { seq: 40, summary: '群消息：先看看文档' },
      { seq: 41, summary: '私聊：再说一下' },
    ],
    agentId: 73,
    endpointId: 3,
    agentName: '大肥鱼',
  })
  assert.match(text, /session-old/)
  assert.match(text, /游标：42/)
  assert.match(text, /AI #73（大肥鱼）/)
  assert.match(text, /#41 私聊：再说一下/)
  assert.match(text, /单会话记忆插件按会话保存状态/)
  assert.match(text, /不需要单独回应/)
  assert.match(
    buildHandoffText({ fromSessionId: 'x', cursor: 0, recentEvents: [] }),
    /暂无已处理事件记录/,
  )
})

function switchHarness(overrides = {}) {
  const order = []
  const createdPresets = []
  const createdWorkspaces = []
  const committedWorkspaces = []
  const commits = []
  const detached = []
  const injected = []
  const selectedModels = []
  let currentSession = 'old'
  const workspace = {
    id: 'w1',
    path: '/work/copree',
    title: 'Copree',
    sessionIds: ['old'],
    attachSession: async (sessionId) => {
      order.push('attach:' + sessionId)
      workspace.sessionIds.push(sessionId)
    },
  }
  const oldSession = { id: 'old-session', header: { cwd: workspace.path } }
  const newSession = { id: 'new-session', header: { cwd: workspace.path } }
  const permissionState = new Map([[oldSession, 'workspace-write'], [newSession, 'default']])
  let oldModel = { provider: 'deepseek', model: 'deepseek-chat', reasoningEffort: 'high' }
  let newModel = { provider: 'deepseek', model: 'deepseek-mini' }
  const oldAgent = {
    id: 'old',
    session: oldSession,
    model: { current: () => oldModel },
    whenIdle: async () => { order.push('idle') },
  }
  const newAgent = {
    id: 'new',
    session: newSession,
    model: { current: () => newModel },
    inject: (message) => { injected.push(message) },
    whenIdle: async () => {},
  }
  const agents = new Map([['old', oldAgent], ['new', newAgent]])
  const deps = {
    landings: {
      get sessionId() { return currentSession },
      createSessionForSwitch: async (preset, targetWorkspace) => {
        createdPresets.push(preset)
        createdWorkspaces.push(targetWorkspace?.id)
        order.push('create')
        if (targetWorkspace !== undefined) await targetWorkspace.attachSession('new')
        return { sessionId: 'new', agentPreset: preset }
      },
      commitSingle: async (sessionId, targetWorkspace) => {
        commits.push(sessionId)
        committedWorkspaces.push(targetWorkspace?.id)
        order.push('commit')
        currentSession = sessionId
        return {}
      },
    },
    workspaces: {
      resolveByPath: async (path) => (path === workspace.path ? workspace : undefined),
    },
    loop: {
      pause: async () => { order.push('pause') },
      resume: () => { order.push('resume') },
      recentEvents: () => [{ seq: 41, summary: '群消息：继续' }],
      detachSession: (sessionId) => { detached.push(sessionId) },
    },
    services: {
      resolveAgent: async (sessionId) => {
        const agent = agents.get(sessionId)
        return agent === undefined ? { error: { code: 'session/not-found', message: '没有这条会话' } } : { agent }
      },
      selectModel: async (request) => {
        selectedModels.push(request)
        newModel = { provider: request.provider, model: request.model, ...(request.reasoningEffort === undefined ? {} : { reasoningEffort: request.reasoningEffort }) }
        return { selected: newModel }
      },
      permissionPresets: {
        current: (session) => permissionState.get(session) ?? 'custom',
        set: (session, name) => { permissionState.set(session, name) },
      },
      agentPresets: {
        presetForSession: (session) => (session === oldSession || session === newSession ? 'ptc' : null),
      },
    },
    log: () => undefined,
    state: { cursor: 42, agentId: 73, endpointId: 3, agentName: '大肥鱼' },
    idleTimeoutMs: 20,
    ...overrides,
  }
  return {
    deps, order, createdPresets, createdWorkspaces, committedWorkspaces, commits, detached, injected, selectedModels,
    oldSession, newSession, oldAgent, newAgent, workspace,
    get currentSession() { return currentSession },
    setCurrentSession: (id) => { currentSession = id },
    setOldPermission: (name) => { permissionState.set(oldSession, name) },
    setOldModel: (model) => { oldModel = model },
    setOldPreset: () => {},
    agents,
  }
}

test('切换到新会话：暂停取得旧设置 → 新建并复制权限/模型 → 校验 → 注入交接 → 提交 → 恢复', async () => {
  const h = switchHarness()
  const outcome = await runSessionSwitch(h.deps, '')
  assert.equal(outcome.sessionId, 'new')
  assert.equal(outcome.created, true)
  assert.equal(h.currentSession, 'new')
  assert.deepEqual(h.createdPresets, ['ptc'])
  assert.deepEqual(h.createdWorkspaces, ['w1'], '新会话必须创建在旧会话所属的工作区')
  assert.deepEqual(h.committedWorkspaces, ['w1'])
  assert.ok(h.workspace.sessionIds.includes('new'), '新会话必须挂入同一个工作区')
  assert.deepEqual(h.selectedModels, [
    { sessionId: 'new', provider: 'deepseek', model: 'deepseek-chat', reasoningEffort: 'high' },
  ])
  assert.deepEqual(h.commits, ['new'])
  assert.deepEqual(h.detached, ['old'])
  assert.equal(h.injected.length, 1)
  const text = h.injected[0].content[0].text
  assert.match(text, /原 DSH 会话 old/)
  assert.match(text, /工作区「Copree」/)
  assert.match(text, /游标：42/)
  assert.match(text, /#41 群消息：继续/)
  assert.match(text, /单会话记忆插件按会话保存状态/)
  assert.equal(h.order[0], 'pause')
  assert.equal(h.order[h.order.length - 1], 'resume')
  assert.ok(h.order.indexOf('idle') < h.order.indexOf('create'), '先等旧会话空闲再建新会话')
  assert.ok(outcome.warnings.some((line) => line.includes('单会话记忆插件')))
})

test('切换失败：目标已有会话设置不一致时拒绝，落点不变且恢复取数', async () => {
  const h = switchHarness()
  const otherSession = { id: 'other-session', header: { cwd: h.workspace.path } }
  h.workspace.sessionIds.push('other')
  h.agents.set('other', {
    id: 'other', session: otherSession, model: { current: () => ({ provider: 'deepseek', model: 'deepseek-chat', reasoningEffort: 'high' }) },
  })
  // 目标权限与模式跟当前不同：当前 workspace-write，目标只能是 custom
  const failure = await assert.rejects(() => runSessionSwitch(h.deps, 'other'), (error) => {
    assert.ok(error instanceof SessionSwitchError)
    assert.equal(error.status, 409)
    assert.match(error.message, /设置不一致/)
    return true
  })
  assert.equal(h.currentSession, 'old')
  assert.deepEqual(h.commits, [])
  assert.deepEqual(h.injected, [])
  assert.equal(h.order[h.order.length - 1], 'resume')
})

test('切换失败：自定义权限不能复制，新会话已创建时在错误中报告且不提交', async () => {
  const h = switchHarness()
  h.setOldPermission('custom')
  await assert.rejects(() => runSessionSwitch(h.deps, ''), (error) => {
    assert.ok(error instanceof SessionSwitchError)
    assert.match(error.message, /自定义组合/)
    assert.match(error.message, /新会话 new 已创建但未启用/)
    assert.equal(error.createdSessionId, 'new')
    return true
  })
  assert.equal(h.currentSession, 'old')
  assert.deepEqual(h.commits, [])
  assert.deepEqual(h.detached, [])
  assert.deepEqual(h.injected, [])
  assert.equal(h.order[h.order.length - 1], 'resume')
})

test('切换失败：旧会话未在超时内空闲时拒绝，不建新会话', async () => {
  const h = switchHarness()
  h.oldAgent.whenIdle = () => new Promise(() => {})
  await assert.rejects(() => runSessionSwitch(h.deps, ''), (error) => {
    assert.ok(error instanceof SessionSwitchError)
    assert.equal(error.status, 409)
    assert.match(error.message, /未能在/)
    return true
  })
  assert.deepEqual(h.createdPresets, [])
  assert.deepEqual(h.commits, [])
  assert.equal(h.currentSession, 'old')
  assert.equal(h.order[h.order.length - 1], 'resume')
})

test('切换失败：旧会话不属于任何工作区时拒绝，不创建新会话', async () => {
  const h = switchHarness()
  h.workspace.sessionIds.splice(0)
  await assert.rejects(() => runSessionSwitch(h.deps, ''), (error) => {
    assert.ok(error instanceof SessionSwitchError)
    assert.equal(error.status, 409)
    assert.match(error.message, /不属于工作区/)
    return true
  })
  assert.deepEqual(h.createdPresets, [])
  assert.deepEqual(h.commits, [])
  assert.equal(h.currentSession, 'old')
  assert.equal(h.order[h.order.length - 1], 'resume')
})

test('切换失败：旧会话没有记录工作目录时拒绝，不创建新会话', async () => {
  const h = switchHarness()
  h.oldAgent.session = { id: 'old-session', header: {} }
  await assert.rejects(() => runSessionSwitch(h.deps, ''), (error) => {
    assert.ok(error instanceof SessionSwitchError)
    assert.equal(error.status, 409)
    assert.match(error.message, /没有记录工作目录/)
    return true
  })
  assert.deepEqual(h.createdPresets, [])
  assert.deepEqual(h.commits, [])
  assert.equal(h.order[h.order.length - 1], 'resume')
})

test('切换失败：新会话未挂入原工作区时拒绝并报告新会话 id', async () => {
  const h = switchHarness()
  // 模拟 createSessionForSwitch 返回了会话却没有挂入工作区（绕过 attach）
  h.deps.landings.createSessionForSwitch = async (preset) => {
    h.createdPresets.push(preset)
    return { sessionId: 'new', agentPreset: preset }
  }
  await assert.rejects(() => runSessionSwitch(h.deps, ''), (error) => {
    assert.ok(error instanceof SessionSwitchError)
    assert.equal(error.status, 500)
    assert.match(error.message, /未挂入原会话所属工作区/)
    assert.match(error.message, /新会话 new 已创建但未启用/)
    assert.equal(error.createdSessionId, 'new')
    return true
  })
  assert.deepEqual(h.commits, [])
  assert.equal(h.currentSession, 'old')
  assert.equal(h.order[h.order.length - 1], 'resume')
})

test('切换失败：已有目标会话不在同一工作区时拒绝，不加载其设置', async () => {
  const h = switchHarness()
  const otherSession = { id: 'other-session', header: { cwd: h.workspace.path } }
  h.agents.set('other', {
    id: 'other', session: otherSession,
    model: { current: () => ({ provider: 'deepseek', model: 'deepseek-chat', reasoningEffort: 'high' }) },
  })
  await assert.rejects(() => runSessionSwitch(h.deps, 'other'), (error) => {
    assert.ok(error instanceof SessionSwitchError)
    assert.equal(error.status, 409)
    assert.match(error.message, /目标会话不属于当前工作区「Copree」/)
    return true
  })
  assert.deepEqual(h.commits, [])
  assert.deepEqual(h.injected, [])
  assert.equal(h.currentSession, 'old')
  assert.equal(h.order[h.order.length - 1], 'resume')
})

test('交接摘要：包含工作区名称与路径', () => {
  const text = buildHandoffText({
    fromSessionId: 'old',
    cursor: 1,
    recentEvents: [],
    workspace: { title: 'Copree', path: '/work/copree' },
  })
  assert.match(text, /工作区「Copree」（\/work\/copree）/)
})

test('接入已有会话：启动时固化会话所属工作区，单会话新建沿用该工作区', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'perch-adopt-'))
  const host = fakeHost()
  const store = new StateStore(dir)
  const targetWorkspace = {
    id: 'w-copree',
    path: '/work/copree',
    title: 'Copree',
    attachSession: async (sessionId) => { host.attached.push(sessionId) },
  }
  const changes = []
  const landings = new Landings({
    registry: host.registry,
    sessions: host.sessions,
    store,
    mode: 'single',
    memory: 'platform',
    presetId: 'copree-perch',
    sessionId: 'session-old',
    workspaceMode: 'dedicated',
    workspaceRoot: join(dir, 'Copree'),
    defaultCwd: dir,
    workspaceTitle: '小A',
    log: () => undefined,
    persistConfig: async (change) => { changes.push(change) },
    resolveWorkspace: async (sessionId) => {
      assert.equal(sessionId, 'session-old')
      return targetWorkspace
    },
  })
  await landings.load()
  assert.deepEqual(landings.agentState.workspace, { id: 'w-copree', path: '/work/copree' })

  const existing = await landings.ensure(SINGLE_FRAME_KEY, 'ai')
  assert.equal(existing.sessionId, 'session-old')
  await landings.invalidate(SINGLE_FRAME_KEY, '测试')
  assert.equal(landings.sessionId, '')
  const rebuilt = await landings.ensure(SINGLE_FRAME_KEY, 'ai')
  assert.equal(rebuilt.sessionId, 's1')
  assert.equal(host.created.length, 1)
  assert.equal(host.created[0].cwd, '/work/copree', '单会话新建必须沿用接入会话所属工作区')
  assert.equal(host.created[0].agentPreset, 'copree-perch')
  assert.deepEqual(landings.agentState.workspace, { id: 'w-copree', path: '/work/copree' })
  assert.equal(changes.at(-1).sessionId, 's1')
})

test('接入已有会话：reconfigure 传入工作区时写入状态并立即生效', async () => {
  const { landings, store } = await persistentLandings()
  const workspace = {
    id: 'w-copree',
    path: '/work/copree',
    title: 'Copree',
    attachSession: async () => {},
  }
  await landings.reconfigure({ mode: 'single', sessionId: 'session-new' }, workspace)
  assert.deepEqual(landings.agentState.workspace, { id: 'w-copree', path: '/work/copree' })
  assert.deepEqual((await store.loadAgent('single', 'platform')).workspace, { id: 'w-copree', path: '/work/copree' })
  assert.equal(landings.get(SINGLE_FRAME_KEY), undefined)
})

test('接入已有会话的工作区解析：会话必须在工作区成员中，cwd 必须对应已注册工作区', async () => {
  const workspace = {
    id: 'w1',
    path: '/work/copree',
    title: 'Copree',
    sessionIds: ['session-ok'],
    attachSession: async () => {},
  }
  const workspaces = { resolveByPath: async (path) => (path === workspace.path ? workspace : undefined) }
  const listed = [{ sessionId: 'session-ok', cwd: '/work/copree' }, { sessionId: 'session-other', cwd: '/work/other' }, { sessionId: 'session-nocwd' }]
  const services = { listSessions: async () => listed }

  const resolved = await resolveExistingSessionWorkspace({ services, workspaces }, 'session-ok')
  assert.equal(resolved.id, 'w1')

  await assert.rejects(
    () => resolveExistingSessionWorkspace({ services, workspaces }, 'session-other'),
    (error) => {
      assert.ok(error instanceof SessionSwitchError)
      assert.equal(error.status, 409)
      assert.match(error.message, /不在任何已注册工作区中/)
      return true
    },
  )
  // cwd 匹配工作区但会话不在成员列表中：拒绝，防止后续新建落到错误的工作区
  listed.push({ sessionId: 'session-unattached', cwd: '/work/copree' })
  await assert.rejects(
    () => resolveExistingSessionWorkspace({ services, workspaces }, 'session-unattached'),
    (error) => {
      assert.ok(error instanceof SessionSwitchError)
      assert.equal(error.status, 409)
      assert.match(error.message, /不属于工作区「Copree」/)
      return true
    },
  )
  await assert.rejects(
    () => resolveExistingSessionWorkspace({ services, workspaces }, 'session-nocwd'),
    (error) => {
      assert.ok(error instanceof SessionSwitchError)
      assert.equal(error.status, 409)
      assert.match(error.message, /没有记录工作目录/)
      return true
    },
  )
  await assert.rejects(
    () => resolveExistingSessionWorkspace({ services: { listSessions: async () => listed }, workspaces: {} }, 'session-ok'),
    (error) => {
      assert.ok(error instanceof SessionSwitchError)
      assert.equal(error.status, 500)
      assert.match(error.message, /按路径查询工作区/)
      return true
    },
  )
  await assert.rejects(
    () => resolveExistingSessionWorkspace({ services: {}, workspaces }, 'session-ok'),
    (error) => {
      assert.ok(error instanceof SessionSwitchError)
      assert.equal(error.status, 500)
      assert.match(error.message, /会话列表/)
      return true
    },
  )
})


// ── 附件：类别、预览与图片内联 ─────────────────────────────────────

const DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
const IMAGE_REF = {
  attachmentId: 'att-1', mediaType: 'image/png', bytes: 3, width: 1, height: 1, name: 'deyi.png',
}

function attachmentEvent(attachments, content = '看附件') {
  return {
    seq: 7,
    kind: 'dm',
    frame: { ref: 'dm:1_253', type: 'dm', session_id: '1_253' },
    message_id: 88,
    content,
    sender: { type: 'human', id: 1, name: '主人' },
    attachments,
  }
}

function fakeImageStore() {
  const saved = []
  return {
    saved,
    store: {
      saveImage: async (input) => {
        saved.push(input)
        return { ...IMAGE_REF, mediaType: input.mediaType, bytes: input.data.byteLength }
      },
    },
  }
}

test('附件类别优先取平台 kind，旧平台按 MIME 回退，未知 kind 归为文件', () => {
  assert.equal(attachmentKindOf({ kind: 'document', mime_type: 'application/pdf' }), 'document')
  assert.equal(attachmentKindOf({ kind: 'text', mime_type: 'text/plain' }), 'text')
  assert.equal(attachmentKindOf({ mime_type: 'image/jpeg' }), 'image')
  assert.equal(attachmentKindOf({ mime_type: 'audio/ogg' }), 'audio')
  assert.equal(attachmentKindOf({ mime_type: 'video/mp4' }), 'file')
  assert.equal(attachmentKindOf({ kind: 'future-kind', mime_type: 'image/png' }), 'image')
  assert.equal(attachmentKindOf(null), 'file')
})

test('文档附件渲染类别、正文预览与续读提示', () => {
  const text = renderEventPrompt(attachmentEvent([
    { file_id: 613, name: '报告.docx', mime_type: DOCX_MIME, size: 13900, kind: 'document' },
  ]), {
    attachmentHints: {
      613: {
        preview: '第一段正文\n第二段正文',
        previewNote: '已显示前 30 行预览；完整正文用 copree_attachment_read(file_id=613) 读取。',
      },
    },
  })
  assert.match(text, /\[文档\] 报告\.docx（14 KB，file_id=613）/)
  assert.match(text, /正文预览：/)
  assert.match(text, /第一段正文/)
  assert.match(text, /已显示前 30 行预览；完整正文用 copree_attachment_read\(file_id=613\) 读取。/)
})

test('文档没有预览时仍给出读取与渲染工具提示', () => {
  const text = renderEventPrompt(attachmentEvent([
    { file_id: 613, name: '报告.pdf', mime_type: 'application/pdf', size: 1024, kind: 'document' },
  ]))
  assert.match(text, /\[文档\] 报告\.pdf/)
  assert.match(text, /copree_attachment_read\(file_id=613\)/)
  assert.match(text, /copree_attachment_render\(file_id=613\)/)
})

test('图片内联提示与预取失败说明出现在附件行下', () => {
  const inline = renderEventPrompt(attachmentEvent([
    { file_id: 212, name: 'deyi.jpg', mime_type: 'image/jpeg', size: 37750, kind: 'image' },
  ]), { attachmentHints: { 212: { inline: true } } })
  assert.match(inline, /\[图片\] deyi\.jpg（37 KB，file_id=212）/)
  assert.match(inline, /图片已内联在本条消息中。/)

  const failed = renderEventPrompt(attachmentEvent([
    { file_id: 213, name: 'big.png', mime_type: 'image/png', size: 1024, kind: 'image' },
  ]), { attachmentHints: { 213: { note: '图片未内联：宿主没有附件存储。' } } })
  assert.match(failed, /图片未内联：宿主没有附件存储。/)
})

test('旧平台没有 kind 时图片与音频仍能渲染', () => {
  const text = renderEventPrompt(attachmentEvent([
    { file_id: 212, name: 'deyi.jpg', mime_type: 'image/jpeg', size: 37750 },
    { file_id: 213, name: 'voice.ogg', mime_type: 'audio/ogg', size: 1024 },
  ]))
  assert.match(text, /\[图片\] deyi\.jpg/)
  assert.match(text, /\[语音\] voice\.ogg/)
})

test('事件消息按附件顺序追加 image 内容块', () => {
  const second = { ...IMAGE_REF, attachmentId: 'att-2', name: 'page.png' }
  const message = buildCopreeEventMessage(attachmentEvent([]), '正文', { images: [IMAGE_REF, second] })
  assert.equal(message.role, 'user')
  assert.deepEqual(message.content[0], { type: 'text', text: '正文' })
  assert.deepEqual(message.content[1], { type: 'image', attachment: IMAGE_REF })
  assert.deepEqual(message.content[2], { type: 'image', attachment: second })
})

test('事件附件预取：图片内联、文档取预览、音频不请求', async () => {
  const calls = []
  const { store, saved } = fakeImageStore()
  const caller = {
    callTool: async (name, args) => {
      calls.push({ name, args })
      if (name === 'attachment_render') {
        return {
          isError: false,
          text: '',
          structured: { name: 'deyi.png' },
          images: [{ data: Buffer.from([1, 2, 3]).toString('base64'), mediaType: 'image/png' }],
        }
      }
      if (name === 'attachment_read') {
        return {
          isError: false,
          text: '',
          structured: {
            file_id: 2, name: 'b.docx', content: '第一行\n第二行',
            total_lines: 50, start_line: 1, end_line: 2, truncated: false,
          },
          images: [],
        }
      }
      throw new Error('不应调用 ' + name)
    },
  }
  const event = attachmentEvent([
    { file_id: 1, name: 'deyi.png', mime_type: 'image/png', size: 3, kind: 'image' },
    { file_id: 2, name: 'b.docx', mime_type: DOCX_MIME, size: 100, kind: 'document' },
    { file_id: 3, name: 'c.mp3', mime_type: 'audio/mpeg', size: 100, kind: 'audio' },
  ])
  const prepared = await prepareEventAttachments(event, { caller, store })
  assert.equal(prepared.images.length, 1)
  assert.deepEqual(prepared.images[0], { ...IMAGE_REF, name: 'deyi.png' })
  assert.equal(saved.length, 1)
  assert.deepEqual(Array.from(saved[0].data), [1, 2, 3])
  assert.equal(saved[0].mediaType, 'image/png')
  assert.equal(saved[0].name, 'deyi.png')
  assert.equal(prepared.hints[1].inline, true)
  assert.equal(prepared.hints[2].preview, '第一行\n第二行')
  assert.match(prepared.hints[2].previewNote, /已显示前 2 行预览；完整正文用 copree_attachment_read\(file_id=2\) 读取。/)
  assert.equal(prepared.hints[3], undefined)
  assert.equal(calls.filter((call) => call.name === 'attachment_render').length, 1)
  const readCall = calls.find((call) => call.name === 'attachment_read')
  assert.deepEqual(readCall.args, { file_id: 2, start_line: 1, end_line: 30 })
})

test('事件附件预取：正文预览按字符上限截断并写明截断原因', async () => {
  const caller = {
    callTool: async () => ({
      isError: false,
      text: '',
      structured: {
        file_id: 2, name: 'long.txt', content: '字'.repeat(100),
        total_lines: 1, start_line: 1, end_line: 1, truncated: false,
      },
      images: [],
    }),
  }
  const event = attachmentEvent([
    { file_id: 2, name: 'long.txt', mime_type: 'text/plain', size: 300, kind: 'text' },
  ])
  const prepared = await prepareEventAttachments(event, { caller, previewMaxChars: 20 })
  assert.equal(prepared.hints[2].preview, '字'.repeat(20) + '…')
  assert.match(prepared.hints[2].previewNote, /预览已截断（最多 20 字）/)
  assert.match(prepared.hints[2].previewNote, /copree_attachment_read\(file_id=2\)/)
})

test('事件附件预取：单条失败写说明，不阻断其余附件', async () => {
  const { store } = fakeImageStore()
  const caller = {
    callTool: async (name) => ({
      isError: true,
      text: name === 'attachment_render' ? '找不到这个附件' : '无法读取正文',
      images: [],
    }),
  }
  const event = attachmentEvent([
    { file_id: 1, name: 'deyi.png', mime_type: 'image/png', size: 3, kind: 'image' },
    { file_id: 2, name: 'b.docx', mime_type: DOCX_MIME, size: 100, kind: 'document' },
  ])
  const prepared = await prepareEventAttachments(event, { caller, store })
  assert.deepEqual(prepared.images, [])
  assert.match(prepared.hints[1].note, /图片未内联：找不到这个附件/)
  assert.match(prepared.hints[2].note, /正文预取失败：无法读取正文/)
})

test('事件附件预取：宿主没有附件存储时不请求图片并说明原因', async () => {
  let calls = 0
  const caller = { callTool: async () => { calls += 1; throw new Error('不应调用') } }
  const prepared = await prepareEventAttachments(attachmentEvent([
    { file_id: 1, name: 'deyi.png', mime_type: 'image/png', size: 3, kind: 'image' },
  ]), { caller })
  assert.deepEqual(prepared.images, [])
  assert.match(prepared.hints[1].note, /当前宿主没有附件存储/)
  assert.equal(calls, 0)
})

test('宿主附件存储解析：优先 ctx.get，其次 ctx.attachments，缺少 saveImage 视为不可用', () => {
  const store = { saveImage: async () => IMAGE_REF }
  assert.equal(attachmentStoreOf({ get: () => store }), store)
  assert.equal(attachmentStoreOf({ attachments: store }), store)
  assert.equal(attachmentStoreOf({ get: () => ({}) }), undefined)
  assert.equal(attachmentStoreOf(undefined), undefined)
})

test('工具返回图片时存入宿主附件并渲染成 image 内容块', async () => {
  const { store, saved } = fakeImageStore()
  const definition = toToolDefinition(
    { name: 'attachment_render', description: '查看图片', inputSchema: {} },
    {
      sessionId: 's1', endpointLabel: 'endpoint_id=2', memory: 'platform',
      caller: {
        callTool: async () => ({
          isError: false,
          text: '已返回图片 deyi.png 的原图。',
          structured: { name: 'deyi.png' },
          images: [{ data: Buffer.from([1, 2, 3]).toString('base64'), mediaType: 'image/png' }],
        }),
      },
      attachments: store,
      log: () => undefined,
    },
  )
  const value = await definition.execute({ file_id: 1 }, {
    agent: { session: { id: 's1' } }, signal: AbortSignal.timeout(1000),
  })
  assert.deepEqual(value, { text: '已返回图片 deyi.png 的原图。', images: [IMAGE_REF] })
  assert.equal(saved.length, 1)
  assert.equal(saved[0].name, 'deyi.png')
  assert.deepEqual(Array.from(saved[0].data), [1, 2, 3])
  const content = definition.output.render({}, value)
  assert.equal(content[0].type, 'text')
  assert.match(content[0].text, /已返回图片 deyi\.png 的原图/)
  assert.deepEqual(content[1], { type: 'image', attachment: IMAGE_REF })
})

test('工具返回图片但宿主没有附件存储时保留文本并说明图片未显示', async () => {
  const definition = toToolDefinition(
    { name: 'attachment_render', description: '查看图片', inputSchema: {} },
    {
      sessionId: 's1', endpointLabel: 'endpoint_id=2', memory: 'platform',
      caller: {
        callTool: async () => ({
          isError: false,
          text: '已返回 1 张图片。',
          images: [{ data: Buffer.from([1, 2, 3]).toString('base64'), mediaType: 'image/png' }],
        }),
      },
      log: () => undefined,
    },
  )
  const value = await definition.execute({ file_id: 1 }, {
    agent: { session: { id: 's1' } }, signal: AbortSignal.timeout(1000),
  })
  assert.equal(typeof value, 'string')
  assert.match(value, /已返回 1 张图片。/)
  assert.match(value, /当前宿主没有附件存储，无法显示/)
})

test('事件循环：图片附件内联到消息，文档预览进入事件提示', async () => {
  const delivered = []
  const { store } = fakeImageStore()
  const logs = captureLogs()
  const agent = {
    id: 's1',
    session: { id: 's1' },
    ctx: { get: (name) => name === 'attachments' ? store : undefined },
    steer: (message) => delivered.push(message),
    cancel: () => undefined,
    whenIdle: async () => undefined,
  }
  const event = attachmentEvent([
    { file_id: 1, name: 'deyi.png', mime_type: 'image/png', size: 3, kind: 'image' },
    { file_id: 2, name: 'b.docx', mime_type: DOCX_MIME, size: 100, kind: 'document' },
  ])
  const loop = new EventLoop({
    ctx: {
      logger: () => logs,
      on: () => () => undefined,
      agents: { get: (id) => id === 's1' ? agent : undefined },
    },
    mcp: {
      initialize: async () => undefined,
      listTools: async () => [],
      callTool: async (name, args) => {
        if (name === 'attachment_render') {
          return {
            isError: false, text: '', structured: { name: 'deyi.png' },
            images: [{ data: Buffer.from([1, 2, 3]).toString('base64'), mediaType: 'image/png' }],
          }
        }
        if (name === 'attachment_read' && args.file_id === 2) {
          return {
            isError: false, text: '',
            structured: {
              file_id: 2, name: 'b.docx', content: '文档第一行',
              total_lines: 1, start_line: 1, end_line: 1, truncated: false,
            },
            images: [],
          }
        }
        throw new Error('不应调用 ' + name)
      },
      fetchEvents: async (after) => after === 0
        ? { events: [event], nextCursor: 1 }
        : { events: [], nextCursor: 1 },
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
      agentState: { landing: 'single', memory: 'platform', cursor: 0, endpointId: 3, agentId: 73 },
      sessionId: '',
      load: async () => undefined,
      saveAgent: async () => undefined,
      keyFor: () => 'single',
      ensure: async () => ({ sessionId: 's1' }),
      touch: async () => undefined,
      get: () => ({ sessionId: 's1', frameType: 'group', lastSeq: 7, status: 'running', createdAt: '', updatedAt: '' }),
      snapshot: () => [],
    },
    deliverer: {
      clear: () => undefined,
      resolve: async () => agent,
      deliver: (_agent, message) => delivered.push(message),
    },
    presence: { begin: () => undefined, end: () => undefined, stop: () => undefined },
    log: logs,
    presetId: 'copree-perch',
    memory: 'platform',
    pollIntervalMs: 10,
    toolRefreshMs: 60_000,
    maxEventsPerFetch: 50,
    maxRetries: 0,
    allowWakeFrame: false,
  })
  try {
    assert.equal(await loop.start(), true)
    const deadline = Date.now() + 2000
    while (delivered.length === 0 && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 10))
    }
    assert.equal(delivered.length, 1, '事件应在超时前投递')
    const message = delivered[0]
    assert.equal(message.content[0].type, 'text')
    assert.match(message.content[0].text, /\[文档\] b\.docx/)
    assert.match(message.content[0].text, /正文预览：/)
    assert.match(message.content[0].text, /文档第一行/)
    assert.match(message.content[0].text, /图片已内联在本条消息中。/)
    assert.equal(message.content[1].type, 'image')
    assert.equal(message.content[1].attachment.attachmentId, 'att-1')
  } finally {
    await loop.stop()
  }
})

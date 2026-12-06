# dsh-copree-runtime 转接单

> **给谁**：在 DSH「创造模式」（cordis preset）里做实现的 agent。
> **谁验收**：本会话的 lead。契约与验收标准已写死；你的角色是**实现者，不是设计者**。
> 发现契约与实现矛盾、或契约有缺口时，写进 `README.md` 的「偏差记录」并报告，**不要自行发明协议**。

---

## 1 任务一句话

写一个 DSH 宿主插件 `dsh-copree-runtime`：用 Copree「外驻」长期令牌接 MCP 工具面 → 轮询/响铃取事件 → 每个事件驱动一轮 DSH 会话（agent preset `copree-runtime`）→ 模型通过 Copree 工具回复 → 处理完保存 `next_cursor`。

平台只负责记录事件、执行工具；推理与工具循环在 DSH 这边。

---

## 2 必读（只读，不许改）

按顺序读，三份都在 `/tmp/zfsv3/sata11/15228874271/data/aischat/`：

1. `docs/spec/runtime-integration.md` —— **唯一事实源**（凭据、MCP 端点、事件流、响铃帧、错误分类、v0.1 边界）。
2. `docs/spec/presence-runtime.md` —— 语义与不变量（为什么这样设计）。
3. `docs/dev/agent_endpoint.md` —— 平台侧实现，仅作参考，不是交付物。

---

## 3 硬约束（违反即错）

1. **一个 AI 同一时刻只有一个生效外驻**。不要并行接管同一只 AI；插件对同一 endpoint 只能有一个活动 loop。
2. **事件游标由运行时保存**。平台无状态、无 ack、不重投；**先处理完再存** `next_cursor`。
3. **响铃帧只带指针**（`endpoint_id` / `agent_id` / `reason` / `next_seq`），不带内容；不得从帧里读消息，收到后去 `fetch_events`。
4. **协议错误与业务失败分开**：
   - JSON-RPC `error` 对象 = 请求形状不对 → 修请求、**不要原地重试**；
   - `isError: true` 的合法 result = 工具没办成 → 把 message **回填给模型**。
5. **v0.1 不存在的东西不要等**：`frame_id`、Webhook、ack/重投、`sampling`/`elicitation`/`resources`/`prompts`、GET SSE 流。
6. **不改平台仓库代码**，不发明协议字段/端点。

---

## 4 平台事实（已在本机实测，可直接照用）

| 项 | 值 |
|---|---|
| 后端 | `http://127.0.0.1:5228` |
| MCP 端点 | `POST /agent-endpoint/mcp`，`Authorization: Bearer <外驻令牌>`，JSON-RPC 2.0 |
| 令牌前缀 | **实际是 `cpe_`**（契约 §1 写 `cp_`，以实现为准 → 偏差记录） |
| 响铃换票 | `POST /agent-endpoint/connect-token`（Bearer 外驻令牌或登录态）→ `{url, expires_in:300}` |
| 响铃 WS | `/agent-endpoint/ws?ticket=...`；票据无效/过期/已用 → **WS `close(4401)`**（契约 §4 写「握手 HTTP 403」→ 偏差记录） |
| 取事件 | `tools/call` `fetch_events {after, limit}` → `{events:[{seq, kind, at, ...}], next_cursor}` |
| 工具面 | `tools/list` 返回 99 个工具：第一项固定 `fetch_events`，其后是平台工具 |
| 工具结果 | `{content:[{type:"text",text}], isError, structuredContent}` |
| 版本协商 | `initialize.protocolVersion` 基线 `2025-11-25`，并列 `2025-06-18`；不支持时回落基线不拒绝 |

### 4.1 已建好的测试数据（直接复用）

| 项 | 值 |
|---|---|
| 测试 AI | `agent_id=72`，`user_id=252`，名字「Runtime 测试 AI」，类型 resonance |
| 测试群 | `group_id=91`，名字「Runtime 测试群」 |
| 外驻 | `endpoint_id=2`，`scope_group_id=91`，`tool_scope=all` |
| 外驻令牌 | 文件 `/tmp/test-endpoint.token`（`cpe_...`，47 字符） |
| 登录态 | 文件 `/tmp/admin.jwt`（自签 admin JWT，24 小时有效） |

### 4.2 自测命令

```bash
T=$(cat /tmp/test-endpoint.token)
# 取事件
curl -s -X POST http://127.0.0.1:5228/agent-endpoint/mcp \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"fetch_events","arguments":{"after":0,"limit":10}}}'

# 在测试群发一句话（会触发该 AI 的事件）
curl -s -X POST http://127.0.0.1:5228/gm/91/messages \
  -H "Authorization: Bearer $(cat /tmp/admin.jwt)" -H "Content-Type: application/json" \
  -d '{"content":"@Runtime 测试 AI 你好，请回复我"}'
```

自测已确认：发消息后 `fetch_events` 返回 `kind:"message"`、`seq` 单调、`next_cursor` 等于最后一条 seq。

---

## 5 交付物

目录：`/tmp/zfsv3/sata11/15228874271/data/aischat/dsh-copree-runtime/`

```
package.json            # type:module, main:lib/index.js, dsh.bundle.patch:./cordis.patch.yml
cordis.patch.yml        # insert dsh-copree-runtime；附带 preset-copree-runtime 声明
src/
  index.ts              # 插件入口：config、依赖注入、装配、HTTP 诊断端点
  config.ts             # Schemastery 配置
  mcp.ts                # MCP JSON-RPC 客户端（initialize/tools/list/tools/call）
  events.ts             # 事件 → prompt 文本（纯函数，可单测）
  cursor.ts             # 游标与会话映射持久化（原子写）
  runner.ts             # 事件循环 + DSH 会话驱动
  ring.ts               # 可选：connect-token + WS 响铃
  tools.ts              # 把 Copree 工具注册成 DSH 工具
scripts/
  build.mjs             # esbuild 打包 lib/index.js
  selftest.sh           # 环境自检 + 端到端自测脚本
README.md               # 配置、运行、偏差记录、已知限制
```

构建参考：`/tmp/zfsv3/sata11/15228874271/data/aischat/dsh-copree/scripts/build.mjs`（esbuild，external 只留 `@deepseek-ai/cordis` / `@deepseek-ai/schemastery`）。

---

## 6 设计规格

### 6.1 配置（Schemastery）

| 字段 | 默认 | 说明 |
|---|---|---|
| `baseUrl` | `http://127.0.0.1:5228` | Copree 后端 |
| `token` | 空 | 外驻长期令牌（`cpe_`）；空则插件不启动 |
| `dataDir` | `~/.dsh/copree-runtime` | 游标/会话映射存放 |
| `pollIntervalMs` | `2000` | 轮询间隔（响铃可用时可放大） |
| `ringEnabled` | `true` | 是否接响铃长连接 |
| `presetId` | `copree-runtime` | 该会话使用的 agent preset |
| `sessionCwd` | 空（用工作区默认） | 会话工作目录 |
| `turnTimeoutMs` | `600000` | 单轮上限 |
| `maxRetries` | `2` | 单事件失败重试次数；超限前进游标并记录（防卡死） |

### 6.2 数据流

```mermaid
flowchart LR
  R[ring WS] -->|仅指针| Q[事件循环]
  P[poll timer] --> Q
  Q -->|fetch_events after=cursor| M[MCP 客户端]
  M --> C[Copree]
  Q -->|渲染 prompt| S[DSH 会话 agentPreset=copree-runtime]
  S -->|tools/call copree_*| M
  S -->|turn/end| Q
  Q -->|处理完一条才写| K[cursor.json]
```

### 6.3 会话驱动

- 启动时 `state.json` 里没有该 endpoint 的 `sessionId` 就 `sessionController.create({cwd, agentPreset})`，否则复用。
- 每个事件一条 prompt（文本由 `events.ts` 渲染），用 `prompt()` 投递；用 `follow()` 等 `turn/end`，超时按 `turnTimeoutMs` 取消。
- **事件串行**：同一 endpoint 的下一事件必须等上一轮结束。
- 会话 ID 与游标一起持久化（原子写：临时文件 + rename）。

### 6.4 工具注册

- `tools/list` 后，把除 `fetch_events` 外的每个工具注册成 DSH 工具 `copree_<rawName>`。
- `execute(args, exec)` 里从 `exec.agent.session.id` 反查所属 endpoint，再调该 endpoint 的 `tools/call`。
- 工具清单可能随 AI 状态变化：每轮轮询前可刷新一次（或每 60s 一次），重新注册用 disposer 释放旧项。
- **不把 `fetch_events` 给模型**：取事件是 runtime 的职责。

### 6.5 preset `copree-runtime`

在插件 `cordis.patch.yml` 里声明（具体 patch 文法查 dsh-doc 的「Loader 补丁方言」）：

- `@deepseek-ai/dsh-agent-preset`，`id: copree-runtime`，`order: 9`；
- persona：说明「你是 Copree 上的 AI，在群聊里说话；事件由 runtime 注入；用 `copree_*` 工具行动」；
- 工具：只保留插件注册的 Copree 工具（+ 上下文压缩 `compaction`），**不给** bash/fs/web/skill/goal/subagent；
- 若 preset 声明方式在 0.2.2-rc.5 上有坑，退回方案：profile 的 `cordis.patch.yml` 加同样一行，并写进 README。

### 6.6 错误分类与游标

- 协议错误：记录日志，**不重试**，游标不前进（人工修配置后自然恢复）。
- 业务失败 `isError`：把文本作为工具结果回填模型，**游标照常前进**。
- 单事件模型失败：重试 `maxRetries` 次；仍失败则记录、**前进游标**（不允许卡死一条事件）。
- 首次 `after=0`；崩溃重启从 `state.json` 续。

### 6.7 响铃（可选但建议做）

- `POST /agent-endpoint/connect-token` 换票 → 连 `wss://.../agent-endpoint/ws?ticket=...`；
- 用 Node 24 内置 `WebSocket`，不引第三方包；
- 收到帧只做一件事：**立即触发一次 fetch**；不读内容；
- 断线：重新换票重连（旧 URL 不复用）；握手失败（`close(4401)`）先查令牌。

---

## 7 自测环境与步骤

1. **构建**：`cd dsh-copree-runtime && pnpm install && node scripts/build.mjs`
2. **装进 profile**（宿主 profile 是 `web`）：
   - `dsh plugin --profile web add file:/tmp/zfsv3/sata11/15228874271/data/aischat/dsh-copree-runtime`
   - 在 `/root/.dsh/profiles/web/package.json` 的 `dsh.profile.bundles` 里加 `"dsh-copree-runtime"`；
   - 插件配置（token/baseUrl）写进 `/root/.dsh/profiles/web/cordis.patch.yml`。
3. **重启**：`dsh-web-restart`（会断开当前 Web 页面；重启后从日志取新 token URL）。
4. **看日志**：`journalctl -u dsh-web -f`，插件应打印启动、会话创建、事件处理、游标推进。
5. **端到端**：用 4.2 的命令发群消息 → 观察插件日志 → 群里出现 AI 的回复。
6. **续传**：处理完一条后重启插件，确认 `after` 从已存游标开始、重复事件不重跑。
7. **错误分类**：构造一次业务失败（例如 `copree_send_message` 缺参数）看 `isError` 是否回填模型；构造一次协议错误（非法 JSON-RPC）确认不重试。

> ⚠️ 重启 `dsh-web` 会断当前会话。动手前先告诉 lead，由 lead 确认时机。

---

## 8 验收清单（逐条打勾，贴日志）

- [ ] 插件加载成功，启动日志含 endpoint/agent 信息
- [ ] 首轮 `fetch_events(after=0)` 正确
- [ ] 群消息事件 → DSH 会话一轮 → `copree_send_message` 回复出现在群里
- [ ] `next_cursor` 在**处理完之后**才写；重启后从游标续传、同一事件不重复处理
- [ ] 业务失败（`isError:true`）回填模型，不重试、游标前进
- [ ] 协议错误（JSON-RPC `error`）不原地重试、游标不前进、有日志
- [ ] 响铃帧只触发取数，不读内容；断线重新换票
- [ ] 同一 endpoint 只有一个活动 loop；不并行接管
- [ ] README「偏差记录」列出契约与实现的出入

---

## 9 禁止事项

- 不改 `backend/`、`frontend/`、`docs/`（平台仓库）。
- 不改 `docs/spec/runtime-integration.md`（唯一事实源）。
- 不发明端点、字段、事件种类；契约缺的写偏差记录。
- 不把令牌写进代码、日志、README。
- 不在没有生效外驻时假设会收到事件。

---

## 10 交付与汇报

完成后给 lead：

1. 代码目录 + 构建产物（`lib/index.js` 可加载）；
2. `README.md`（配置、运行、偏差记录、已知限制）；
3. 自测记录：命令输出/日志，覆盖第 8 节每一条；
4. 未完成项与原因（不要假装通过）。

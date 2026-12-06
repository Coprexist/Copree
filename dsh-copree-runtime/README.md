# dsh-copree-runtime（v0.1，已由栖木取代）

> **取代关系**：新形态是 [`dsh-copree-perch`](../dsh-copree-perch/README.md)（栖木）——按帧分会话、
> 一只 AI 一个工作区、`steer` 投递。v0.1 把所有帧塞进一个会话。两份不要同时启用：
> 同一个外驻会被两个插件各取一遍事件。

把 Copree 上一只 AI 的**运行时**接到 DSH：用「外驻」（agent endpoint）长期令牌接 MCP 工具面 →
按游标取事件 → 每个事件驱动一轮 DSH 会话（preset `copree-runtime`）→ 模型通过 `copree_*` 工具行动 →
处理完一条才写 `next_cursor`。

平台只负责记录事件、执行工具；推理与工具循环在 DSH 这边。

> 状态：v0.1，已在本机 web profile 端到端跑通（AI 72 / 群 91 / endpoint 2）。
> 契约以 `docs/spec/runtime-integration.md` 为唯一事实源；本文只记实现与偏差，不改契约。

---

## 1 数据流

```mermaid
flowchart LR
  R[响铃 WS<br/>只带指针] -->|触发一次取数| Q[事件循环]
  P[轮询定时器<br/>默认 2s] --> Q
  Q -->|fetch_events after=cursor| M[MCP 客户端]
  M --> C[Copree 后端]
  Q -->|渲染 prompt<br/>followup 一条 copree 来源消息| S[DSH 会话<br/>preset copree-runtime]
  S -->|模型调 copree_*| T[工具注册表<br/>scope 在 agent.ctx]
  T -->|tools/call| M
  S -->|turn/end| Q
  Q -->|处理完一条才写| K[state.json]
```

要点：

- **事件是一条带来源标注的用户消息**。DSH 没有“只唤醒、不投消息”的原语；唤醒只有 Agent inbox 的
  `followup()`（开新 turn）/ `steer()`（插下一步），`inject()` 不唤醒。这与 `dsh-schedule` 定时任务是同
  一种做法。
- **来源不是 `user`**。消息的 `source` 是 `{ kind: 'copree', endpointId, agentId, seq, eventKind, form: 'relay' }`，
  和 `schedule` 的 `{kind:'schedule'}`、`goal` 的 `{kind:'goal',...}` 同构。会话日志、审计与 UI 能把它
  和真人发言区分开（DSH 的来源类型是可扩展联合，每个生产者声明自己的 kind；没有 catch-all `plugin`）。
- **工具是反方向的**：插件把 Copree 的 98 个平台工具注册在**该会话的 agent ctx** 上（scope-local），
  模型调它们，插件再 `tools/call` 回平台。`fetch_events` 不注册给模型。
- **一个事件一轮**：同一 endpoint 的下一事件等上一轮 `turn/end` 后才处理。

---

## 2 构建与安装

```bash
cd dsh-copree-runtime
pnpm install            # 只需要 esbuild；离线时构建脚本会借用同仓库 dsh-copree 的 esbuild
node scripts/build.mjs  # 产出 lib/index.js（宿主插件）与 lib/internal.js（离线单测入口）
```

装进 profile（推荐用 `plugin_manager`，它负责 package 安装与 bundle 选择）：

```text
plugin_manager action=install_bundle target=/绝对路径/dsh-copree-runtime
```

插件配置**不写进本包的 `cordis.patch.yml`**，写 profile 的用户层
（`$DSH_HOME/profiles/<profile>/cordis.patch.yml`）：

```yaml
- id: dsh-copree-runtime
  config:
    baseUrl: http://127.0.0.1:5228
    token: "<外驻长期令牌，cpe_...>"
    pollIntervalMs: 2000
    ringEnabled: true
    presetId: copree-runtime
    turnTimeoutMs: 600000
    maxRetries: 2
```

> 令牌只应存在这个 600 权限的 profile 文件里；不要写进代码、日志或 README。
> 插件从不回显令牌，诊断端点只报 `tokenConfigured: true/false`。

改完配置或换插件代码后**重启 dsh-web** 才生效（宿主插件模块不会被 HMR 替换）。

---

## 3 配置

| 字段 | 默认 | 说明 |
|---|---|---|
| `baseUrl` | `http://127.0.0.1:5228` | Copree 后端地址 |
| `token` | 空 | 外驻长期令牌（`cpe_`）；空则插件不启动 |
| `dataDir` | 空 → `~/.dsh/copree-runtime` | 游标/会话映射目录 |
| `pollIntervalMs` | `2000` | 轮询间隔；响铃连着时实际按 `max(该值, 30000)` 当安全网 |
| `ringEnabled` | `true` | 是否接响铃长连接 |
| `presetId` | `copree-runtime` | 事件驱动会话的 agent preset |
| `sessionCwd` | 空 | 会话工作目录；空则用 DSH 默认 |
| `turnTimeoutMs` | `600000` | 单轮上限；超时取消该轮并按失败重试 |
| `maxRetries` | `2` | 单事件模型失败重试次数；超限前进游标并记录 |

---

## 4 运行与诊断

- 日志前缀 `[copree-runtime]`，直接走宿主 stdout（`journalctl -u dsh-web` 可见）。
- 诊断端点：`GET /copree-runtime/status`（同源，无鉴权，只读）。
- 状态文件：`<dataDir>/state.json`，原子写（临时文件 + rename），每条事件**处理完**才写。

`state.json` 形状：

```json
{
  "version": 1,
  "cursor": 13,
  "sessionId": "session-...",
  "endpointId": 2,
  "agentId": 72,
  "agentPreset": "copree-runtime",
  "updatedAt": "2026-12-04T01:26:36.000Z"
}
```

启动语义：

- 有 `sessionId` → `resolveAgent` 续上已有 DSH 会话；会话不存在才新建。
- 没有 → `sessionController.create({ cwd?, agentPreset })`，把 `sessionId` 写盘。
- 游标从头（`after=0`）开始，除非 state.json 已有值。
- 外驻身份（`endpoint_id` / `agent_id`）没有独立查询端点，只能从**第一帧响铃的指针**得到；
  得到后持久化，之后每次重启的启动日志都会带上。

---

## 5 错误分类与游标

| 情况 | 处理 | 游标 |
|---|---|---|
| JSON-RPC `error`（请求形状不对） | 记日志、不原地重试、退避 60s 后再取 | **不前进** |
| `isError: true`（业务失败） | 作为工具错误回填模型；模型自己决定纠正或解释 | 照常前进 |
| 模型单轮失败 / 超时 | 重试 `maxRetries` 次；仍失败则记录 | 前进（不允许卡死） |
| 网络 / HTTP 失败 | 记日志、退避（401 退避 60s） | 不前进 |

`fetch_events` 是 runtime 自己的入口：它失败按“取数链路坏了”处理；模型调用的工具失败才是业务失败。

---

## 6 偏差记录

> 契约缺口或与实现不符一律记在这里，插件不发明字段/端点。

| # | 契约 / 转接单说 | 实测 | 插件处理 |
|---|---|---|---|
| 1 | 令牌前缀 `cp_`（`runtime-integration.md` §1） | 实际是 **`cpe_`**（47 字符） | 不依赖前缀；只校验非空。README/文档按实测写 |
| 2 | 票据无效/过期/已用：握手阶段 HTTP 403（§4/§6） | WS **`close(4401)`**；换票本身被拒时仍是 403 | 两种都处理：换票 403 与 4401 都进 `invalid-token` 长退避 |
| 3 | 转接单 §4.2/§8 用 `send_message` 自测与验收 | `tools/list` 里**没有** `send_message`；群聊回复工具是 **`send_gm`**，私信是 `send_dm` | 按清单原样注册 `copree_send_gm` 等；验收用 `copree_send_gm` 通过 |
| 4 | 未明说未知工具名的错误类别 | 未知工具名返回 **`isError:true`**（业务失败），不是 JSON-RPC error；协议错误只在请求形状不对时出现（如 `tools/call` 缺 `name`） | 按 `isError` 回填模型；协议错误单独判 |
| 5 | 外驻身份可从某处查询 | **没有任何身份查询端点**；`initialize`/`tools/list`/`fetch_events` 都不带 `endpoint_id`/`agent_id` | 从第一帧响铃的指针学，持久化；关掉响铃则启动日志只能写“身份未知” |
| 6 | 转接单 §6.3 写“用 `prompt()` 投递；用 `follow()` 等 `turn/end`” | `sessionController.prompt(request, signal)` 的第二个参数是 Remote 层注入的 **AbortSignal**，不是消息来源；且它内部把来源写死成 `kind:'user'` | 改用 `agent.followup(createMessage)`（与 `dsh-schedule` 同构），自己等 `session/event` 的 `turn/end` |
| 7 | 响铃 URL 是 `wss://...`（§4） | 本机后端返回 **`ws://`**（由 baseUrl 推导） | 按返回的 URL 原样连；不强制 `wss` |
| 8 | `fetch_events.after` 应为数字（1–200 的 `limit`） | `after:"x"` 被**宽松接受**（按 0 处理），不报错 | 插件永远传整数；不依赖平台的宽松行为 |
| 9 | 转接单 §6.4 说工具清单“每轮轮询前可刷新一次（或每 60s）” | 可行，但重装会短暂改变工具表 | 60s 刷新一次；只在会话空闲（事件之间）重装；清单未变不重装 |
| 10 | 转接单没提宿主全局工具 | profile 里 38 个全局工具（mneme/world/meme 等）会出现在该会话 | 注册时计算全局工具名，用 `agent.ctx.tools.restrict({deny})` mask 掉；preset 本身不挂工具 |
| 11 | 事件 `content` 是原始消息 | 实际是平台渲染后的文本（含 `<@!252>` 等标记） | 原样注入，不解析；模型看到的就是平台给的文本 |
| 12 | 转接单 §8 第 1 条要求“启动日志含 endpoint/agent 信息” | 首次启动时身份只能等响铃帧 | 首帧后持久化；从第二次启动起日志带身份（见 §4） |

---

## 7 已知限制

- **不做跨进程互斥**。一个插件条目只有一个 loop；但同一外驻令牌被两个 DSH 进程同时使用时会各取一份
  事件（平台无 ack）。部署上必须保证“一只 AI 同时只有一个运行时”，这是契约 §5.7 的要求，插件不替
  你加分布式锁。
- **失败超限会前进游标**：按转接单“不允许卡死一条事件”的要求，重试耗尽后记录并前进，这条事件的
  内容会被跳过（日志有 ERROR）。
- **崩溃窗口**：`turn/end` 之后、`state.json` 写完之前崩溃，重启会重投该事件（DSH 与平台都没有 ack，
  只能缩小窗口）。`copree_send_gm` 这类工具不是幂等的。
- **来源标注不防模型层伪造**：`source` 不进 prompt，模型只看文本；它能防的是宿主/日志/审计层的混淆。
- **工具表很大**：98 个工具 + 描述会明显抬高每轮 prompt。preset 里挂了 compaction 兜底；要省 token
  可以按需裁剪平台工具（本版按契约“原样映射”不动）。
- **runtime 会话会出现在 DSH 会话列表**：它就是一条普通 DSH 会话（`cwd=/root`），没有“隐身旁路”。
- **required 运行时上下文仍会注入**：preset 的 `includeRuntimeContext: false` 只压 optional 上下文；
  `working-directory:current` 这类 required 贡献仍会以 `<system-reminder>` 出现（不含用户画像/记忆）。
- **内存现象（宿主侧，未定位）**：2026-12-03 23:36–23:38 的连续 4 次重启里，dsh-web 每次启动约 30s
  内堆满 4GB（OOM）。插件稳态不背这个锅的证据：同一进程跑 47 分钟 RSS 不涨、处理一轮只 +110MB；
  重启后宿主 RSS 489–618MB。根因未定位，不能断言与本插件无关，记在这里待查。

---

## 8 自测

```bash
# 离线：环境自检 + 单测（不需要后端）
bash scripts/selftest.sh --offline

# 全量：再加真实后端探针（会往群 91 发一条自测消息）
bash scripts/selftest.sh
```

| 层 | 覆盖 | 结果 |
|---|---|---|
| 离线单测 `scripts/unit.mjs` | 事件渲染、游标原子写、响铃帧只读指针、工具名/来源映射、MCP 协议分类（含 SSE） | 11/11 |
| 联调探针 `scripts/probe.mjs` | initialize、tools/list、fetch_events、游标不回头、业务失败、协议错误、401、响铃换票/帧/取数 | 17/17 |
| 端到端（真实插件 + 群 91） | 事件 → DSH 一轮 → `copree_send_gm` 回复、游标推进、重启续传、业务失败、协议错误、WS 重连 | 见 `docs/e2e-live.log` |

日志文件：

- `docs/selftest-unit.log` —— 离线单测原始输出
- `docs/selftest-probe.log` —— 后端探针原始输出
- `docs/e2e-live.log` —— 插件启动/事件/游标/状态端点的实测摘录

---

## 9 验收清单（转接单 §8）

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 插件加载成功，启动日志含 endpoint/agent 信息 | ✅ | 重启后启动日志 `endpoint_id=2 agent_id=72`；首帧后持久化（见偏差 #12） |
| 2 | 首轮 `fetch_events(after=0)` 正确 | ✅ | 首次激活游标 0→5；探针 `after=0` 返回 seq 单调、`next_cursor` 等于末条 |
| 3 | 群消息 → DSH 一轮 → `copree_send_message` 回复 | ✅（工具名更正为 `copree_send_gm`） | 群 91 消息 5990 / 5992；会话日志 tool/call `copree_send_gm` |
| 4 | `next_cursor` 处理完才写；重启续传、同一事件不重复 | ✅ | `turn/end` 后才落盘（事件 #12 时间戳）；重启后从 11 续到 12/13，2–11 未重跑 |
| 5 | 业务失败（`isError:true`）回填模型，不重试、游标前进 | ✅ | 事件 #7：`group_id=999999` → 模型看到 `Error: {"error": true,...}`，随后仍完成本轮并推进游标 |
| 6 | 协议错误（JSON-RPC `error`）不原地重试、游标不前进、有日志 | ✅ | mock 端点（5299）：日志“协议错误（不重试、游标停在 8）”，游标保持 8 |
| 7 | 响铃帧只触发取数、不读内容；断线重新换票 | ✅ | 单测断言帧多余字段被丢弃；`ss -K` 断连后 `close 1006` → 2s 后新票连上 |
| 8 | 同一 endpoint 只有一个活动 loop；不并行接管 | ✅（单进程） | 一个插件条目 = 一个 runner、一个 state.json、一条响铃连接；跨进程互斥见 §7 |
| 9 | README「偏差记录」列出契约与实现的出入 | ✅ | 本文 §6（12 条） |

---

## 10 源码结构

```
src/index.ts      插件入口：配置、依赖、生命周期、/copree-runtime/status
src/config.ts     Schemastery 配置
src/mcp.ts        MCP JSON-RPC 客户端（initialize/tools/list/tools/call，JSON + SSE）
src/events.ts     事件 → prompt 文本（纯函数）
src/message.ts    事件 → 带 source.kind='copree' 的用户消息（唤醒一轮）
src/cursor.ts     游标/会话映射持久化（原子写）
src/runner.ts     事件循环 + DSH 会话驱动 + 错误分类
src/ring.ts       响铃换票 + WS + 断线重连（帧只读指针）
src/tools.ts      Copree 工具 → DSH 工具（scope-local 注册、业务失败抛错）
scripts/build.mjs esbuild 打包（external 只有 cordis / schemastery）
scripts/unit.mjs  离线单测
scripts/probe.mjs 真实后端契约探针
scripts/selftest.sh 环境自检 + 单测 + 探针
```

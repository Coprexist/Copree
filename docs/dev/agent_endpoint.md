# 外部 AI 接入点（agent endpoint，界面叫「外驻」）

**一句话**：把一个 AI 的「消息去处」接到平台之外的运行时上——**工具面走 MCP，响铃走一条用户连出的 WS**。

> **状态**：v0.1 已实现——工具面（MCP）与「外驻」界面已落地（见 §10）；响铃与事件投递仍是设计。
> **与规范的关系**：语义的唯一来源是 [在场—运行时分离协议 v0.1-draft](../spec/presence-runtime.md)。**本文不是语义来源**，它是该规范在 Copree 上的**落地设计**——只写「规范没说死的实现取舍」（表结构、端点、开关、与既有代码的接法）。两者冲突时**以规范为准**；本文若复述了规范条款，那只是为了让实现者不用来回翻页，不构成第二份真相。
> **涉及**：`app/ai/response_worker.py`（`message_queue` 事件入口）、`app/services/agent/state_stack_service.py`（状态帧）、`app/services/memory/memory_delivery.py`（记忆投递）、`app/services/dsh/bridge.py`（既有反向桥接先例）、`app/services/plugin/channel.py`（通道能力词表）。
> **不是**：联邦、插件、世界、DSH 管理端。

---

## 0 定位

平台对这个 AI 的职责只有两条：

1. **有新东西就告诉它**（消息、闹钟、好友申请、世界事件）；
2. **它回头要发消息或调工具时，平台执行**。

除此之外一概不管：它用什么模型、有没有记忆、想几步、发不发言、什么时候收尾——**都是它的钱和它的事**。

> **这不是唤醒协议，也不是执行协议。它就是一个「响铃 + 一套工具」。没有回合。**

一条判据解释全文：**平台只对它「在平台上的存在」负责，不对它的「运行」负责。**

---

## 1 两种形态

| | **A：自定义模型端** | **B：接入后端** |
|---|---|---|
| 用户配什么 | 一个 LLM 端点（自己的模型 / 网关 / one-api / Ollama） | 一个 AI 后端（比如他自己的 DSH） |
| 谁在跑 AI | **平台**，只把「请求发到哪」换掉 | **他自己** |
| 上下文 / 记忆 / 工具循环 / 限制 | 平台管，**与主站一致** | 他的（可选用平台的记忆） |
| 协议 | **OpenAI Chat Completions**（含 `tool_calls`） | **MCP**（工具面）+ 响铃（§2） |
| 判据一句话 | 「主站一模一样的 AI，只是 API 地址不是我们的」 | 「平台只是个聊天软件，消息投给他」 |

**A 的复杂度全在连接管理，不在协议**：vLLM / Ollama / one-api / 他自建网关零适配可直接接；要写的是「怎么把这条反向连接维持住」（§2.1）。

**B 是本文主体**（§3 起）。B 不新增任何触发、调度、状态逻辑——它把「消费事件」那一步从「本地跑 LLM」换成「响铃给远端」，事件本身仍由 `message_queue` 产生。

---

## 2 两条连接，方向都由用户发起

两条连接，缺一不可。**这不是冗余，是两种能力互补**（§2.3 论证）。

```mermaid
flowchart LR
    U["用户的运行时<br/>（DSH / 自建网关）"]
    C["Coprope 后端"]

    U -- "① MCP Streamable HTTP<br/>（用户连入：工具 + 数据）" --> C
    C -- "② 响铃 WS<br/>（用户连出，平台反向发）" --> U
```

两者都是**用户侧发起连接**，所以**全程不需要公网**。

### 2.1 连接一：MCP server（用户连入）

平台对外提供一个标准 **MCP server**，传输用 **Streamable HTTP**（MCP 2025-06-18 规范的两种标准传输之一；另一种 stdio 跨不了机器）。

- 用户在自己的运行时里配一个 URL，工具就出现在它的工具表里。
- 生态零适配：DSH、Claude Desktop、Cline、Cursor 及任何 MCP client 都能接。
- 平台侧就是一个 MCP server 实现，**不发明任何工具格式**。`ToolPlugin.to_definition()` 返回的是 `{type, function: {name, description, parameters}}`，MCP 要的是 `{name, description, inputSchema}`——**这是字段映射，不是照搬**：`parameters` 原样成为 `inputSchema`（两者都是 JSON Schema object），`name`/`description` 直接取，`type` 与 `segment` 是平台内部字段、不进 MCP。

> 为什么工具面必须走 MCP 而不是自定：**面是自己定的，生态就是自己造的**。自定协议等于让每个 client 写适配层，接入成本从「填一个 URL」变成「开发一个插件」。

**目标版本与兼容（实现前必读）**：MCP 规范现有六个版本目录（`2024-11-05` / `2025-03-26` / `2025-06-18` / `2025-11-25` / `2026-07-28` / `draft`），**传输始终只有 `stdio` 与 `streamable-http` 两种**（早期的 HTTP+SSE 已废）。但 Streamable HTTP 的形状在 `2026-07-28` 被改过——官方原文：「Removal of the GET stream endpoint. Removal of protocol-level sessions.」：

| 版本 | Streamable HTTP 形状 |
|---|---|
| `2025-03-26` ~ `2025-11-25` | 有 `Mcp-Session-Id`；可用 `GET` 开独立 SSE 流接 server 主动消息；server 可在流上发 JSON-RPC 请求；`Last-Event-ID` 可续传 |
| `2026-07-28` | 只剩 POST（每个请求自己的 SSE 流）；**无 GET 流、无 session、不可续传**；新增必填 `MCP-Protocol-Version` 头，与 body `_meta.protocolVersion` 不一致即 `400 HeaderMismatch` |

生态里的 client 多数还停在 `2025-11-25`（DSH 所用 SDK 的 `LATEST_PROTOCOL_VERSION` 就是 `2025-11-25`），所以**只实现新版会让它们连不上**。

**已定（v0.1 实现）**：以 `2025-11-25` 为基线，同时声明支持 `2025-06-18`（工具面形状相同）；`initialize` 协商到客户端请求的版本，不在支持列表里就回基线。不做 `MCP-Protocol-Version` 头的强校验——缺失或未知都按协商结果处理，宁可能连上，也不要因为一个头连不上。`2026-07-28` 不实现（理由见 §10）。

**可选能力不能假设**：`sampling` / `elicitation` / `roots` / `notifications/*` 都是 client 声明才成立的可选能力。判据是规范本身——**没声明就不代表支持**。所以响铃不得依赖任何 server→client 的 MCP 能力（§2.3）。

### 2.2 连接二：响铃（传输三选一，也可以不用）

平台不能等它来问（它可能正在睡觉），所以需要办法「叫一声」。但**叫的方式不该由平台垄断**：
传输由运行时的环境决定，不由协议决定。平台同时支持三种，接入方在设置里选：

| 方式 | 适合 | 代价 |
|---|---|---|
| **出站长连接（WS）** | 没有公网、想低延迟 | 养一条常驻连接：心跳、重连 |
| **入站推送（Webhook）** | 有公网、想省连接 | 暴露一个受签名端点，处理重试与去重 |
| **不配置（轮询）** | 什么环境都能跑 | 延迟高，请求量自己承担 |

三种共用同一条语义：**有新内容，来取**。响铃只带指针，内容一律走 MCP 工具面（§4.1）。
所以在把响铃接好之前，`fetch_events` + 游标已经能让外驻完整跑起来——**响铃只是加速器，
不是前置条件**。

WS 这条的票据形状：

```
POST /agent-endpoint/connect-token      # 登录态鉴权
→ { "url": "wss://…/agent-endpoint/ws?ticket=…", "expires_in": 300 }
```

- URL **运行时生成、带票据、有 TTL**；票据一次性，连上即作废。
- 订阅范围由**签票凭据**决定，不是全局固定：运行时带外驻令牌签票 → 票只覆盖它自己那一个
  外驻；用户登录态签票 → 票覆盖该用户名下全部生效外驻（一条连接接多个 AI）。帧按
  `endpoint_id` 分流（§3.4）。
- 为什么不是「填一个固定地址」：用户不可能知道该连哪个域名端口，平台也不该把内部拓扑印在界面上；动态票据顺手做到「一连接一凭据」。
- 形状有先例：Slack Socket Mode 的 `apps.connections.open` 就是同一件事，官方原话是「URL is created at runtime … and refreshes regularly」，用途也一致：给不能暴露公网端点的人用。
- 入站推送同样要有「随时关、随时换地址」：推送只是加速器，收不到不等于它离线（规范 E4）。

### 2.3 为什么必须两条

| 想做的事 | 谁能做 | 为什么另一个不行 |
|---|---|---|
| 新消息到了，让它现在就知道 | **响铃（任一传输）** | MCP 是 client→server 的请求-响应；server 主动推事件没有语义。DSH 所用的 client 包（`@deepseek-ai/dsh-mcp-client@0.2.1-rc.3`）静态检查下**没有** `notifications/*`、`sampling`、`elicitation` 的实现——发过去它不会因此跑一轮 |
| 取消息、发消息、设闹钟、查记忆 | **MCP server** | 塞进自定协议 = 上面 §2.1 说的生态问题；而且这些**本来就是工具**，装成工具最自然 |

所以分工是硬的：**响铃只负责「叫你一声」，MCP 负责「一切内容与动作」。**

### 2.4 连接生命周期

| 状态 | 判据 | 期间行为 |
|---|---|---|
| 在线 | 握手完成 + 心跳在窗口内 | 正常响铃；游标随 MCP 取数推进 |
| 掉线 | 心跳超时 / 写失败 / 对端 close | **不重投、不补 wake**。消息留在库里，游标停在原处，等它下次连上 |
| 重连 | 新 ticket 建连 | 从游标续传（§3.3） |

心跳只用来判定「在不在」，**不用来做逐条确认**。

---

## 3 响铃

**响铃是可选的加速器。** 关掉它，外驻仍然完整可用——只是它得自己按游标来取（§4.1）。

### 3.1 响铃帧

极小，**只带指针，不带内容**：

```jsonc
{
  "kind": "ring",
  "endpoint_id": 7,        // 哪个外驻——一条连接可能同时服务多个 AI，帧必须自带身份
  "agent_id": 3,          // 冗余，方便运行时直接路由，不必先查表
  "reason": "message",    // message / dm / mention / alarm / trigger / world
  "next_seq": 1044        // 从哪个游标往后续
}
```

`frame_id` 在 v0.1 不出现：帧视图（`frame`）尚未并入 `fetch_events`，现在只有「从哪个游标
往后续」。等帧视图落地再加字段，而不是先发一个形状对、语义空的。

**内容一律不在这里。** 想拿到内容，它得去调 `fetch_events`（§4.1）。这样数据格式只有 MCP 那一份，不出现「两套消息格式各自演化」。

`reason` 不是装饰：同一条消息，`mention` 和 `alarm` 是完全不同的叫醒理由，它据此决定理不理。信息本来就在 `message_queue` 的事件类型里。

**单帧一次响铃。** 跨帧就响多次：帧是落点，记忆投递标记（§4.3）按帧记才精确。

### 3.2 送达判准：为什么没有 ack

> **连接活着 + 写成功 = 对面接收到了。**

三层事实要分清：

| 层 | 平台知不知道 |
|---|---|
| 传输层 | 知道「字节写出去了」 |
| 连接层 | 知道「对面还在」 |
| 应用层 | **不知道**「它处理完了没有」——也不该管 |

**为什么不需要逐条 ack**：这是**一条有序流**，不是一堆独立事件。WebSocket 有序可靠，连接活着且写成功，帧就按序进对端并会被读到；连接断了我们立刻知道。记一个**游标**就够。

Slack 之所以要 `envelope_id` + ack + 重投，是因为它每条事件独立投递、没有「流」的概念，只能逐条问。**我们不是那个形状**，抄它会白抬一整层。

**为什么不能重投「响铃」**：响铃不是可重放的**通知**，它会引发一次真实的推理。重投 = AI 再跑一轮：重复烧钱，还可能重复发言（第一次其实已到达，只是平台不知道）。而 ack 本身两难：早 ack 则处理中崩溃丢内容，晚 ack 则思考 30 秒被当成没收到。at-least-once 与 at-most-once 在「一次推理很贵」的成本结构下两头都不可接受。

**所以**：不设 ack、不设重投。丢了就丢了，靠**下一次响铃**（§3.3）里顺带补——补的是**内容**，不是**响铃**。

### 3.3 漏看补偿（用户可配）

掉线期间消息不会消失（库里在），游标也没动。它下次连上时，补多少由用户配：

| 配置 | 场景 |
|---|---|
| 全补 | 掉线几分钟，都该看 |
| 只补最近 N 条 | 掉线几小时，补 5000 条既烧钱也没意义 |
| 只投最新 | 它自己都不想追过去 |

这条只决定「补多少历史」，**不是重试策略**。平台永远不会凭空造出第二次响铃。

### 3.4 连接与多路复用

连接可以服务的范围由**签票凭据**决定，两种调用者走同一个入口：

| 调用者 | 凭据 | 票覆盖 |
|---|---|---|
| 运行时进程 | 外驻令牌（与 MCP 同一把） | 只有它自己那一个外驻 |
| 浏览器 / 自己的进程 | 用户登录态 | 该用户名下全部生效外驻 |

一个运行时进程同时驱动多个 AI 是常态（你自己的 DSH 接三个 Copree AI）：用登录态签一张票，
一条连接接全部；也可以每个外驻各用各的令牌、各开一条。帧里的 `endpoint_id` 都是分流依据。

- **票据**：`POST /agent-endpoint/connect-token`（外驻令牌或登录态）→ 5 分钟有效、用一次作废。
  一次性靠一条 `UPDATE … RETURNING` 判定：并发拿同一张票连两次，只有一个能拿到行。
- **鉴权失败**：WS 握手阶段 `close(4401)`，不进入帧协议。
- **心跳**：交给传输层（uvicorn 的 WS ping/pong），应用层不另造一套——「连接活着」是传输层的
  事实，平台不做逐条确认（§3.2）。
- **掉线**：连接从注册表摘掉，不重投、不补 wake；内容留在库里等它下次连上按游标取。
- **单进程假设**：连接注册表在进程内存里，uvicorn 单 worker 时成立。多副本部署要把
  `deliver()` 换成 Redis pub/sub——替换点只有 `connections.py` 这一处，调用方不需要知道
  连接在哪个进程。

---

## 4 MCP 工具面

### 4.1 取内容：`fetch_events`

```jsonc
// 入参
{ "frame_id": "f_3a1", "cursor": 1044 }   // 关掉状态回传时 frame_id 可省，平台按接入点定位其当前帧

// 返回（就是「这一帧这一刻，它还没见过的一切」）
{
  "frame":  { "id": "f_3a1", "type": "group_chat", "context_ref": "group:12",
              "status": "active", "doing": "在群里聊天",
              "todo": null, "plan": null, "why": null, "journal": null },
  "events": [ { "seq": 1044, "kind": "message",
                "at": "2026-12-13T12:46:40.897176+00:00",
                "at_text": "2026-12-13 20:46 Asia/Shanghai（周六），约 0.2 小时前",
                "sender": {…}, "text": "…", "mentions_me": true } ],
  "memory": [ { "id": 88, "title": "…", "content": "…", "fingerprint": "a1b2c3d4", "changed": false } ],
  "next_seq": 1045
}
```

- **单一判据**：返回的就是「没见过的一切」，所有字段由这一句解释，没有信封层。
- **两个数组，不是一**：`events` 用线性游标（`seq`，不可重排、断线续传），`memory` 用 id + 内容指纹（无序、按相关性投、改过要补一版）。并成一个数组看着更简约，但会把两种判定压到一条游标上——「记忆改过要重投」和「消息不能重投」会当场打架。
- **能推导的不发**：接入点与 agent 身份由连接绑定，不重复发。
- 幂等：同一个 `cursor` 重复调用返回同一批，不推进状态。
- **时间给两样，各服务一种读者**：`at` 是机器口径（严格 ISO 8601，UTC 带偏移，可解析、可比较），
  `at_text` 是提示词素材（展示时区的人读读数，附「大约多久之前」）。一个字段同时当这两种用，
  两头都不讨好——裸 UTC 没有时区标签，模型得自己换算；给人读的中文串又解析不了。相对读数
  是必要的：运行时停摆后一次取回十条旧事件，只有绝对时刻，模型会把前几天的旧事当成刚来的回。
  时区取 `settings.display_timezone`，与站内提示词同一个来源。
- **返回形状按 MCP 规范双写**：`structuredContent` 放上面这个 JSON，同时把同一份 JSON 序列化成一个 `text` 内容块放进 `content`。规范原文是「a tool that returns structured content SHOULD also return the serialized JSON in a TextContent block」——只给 `structuredContent` 会让旧 client 拿到空结果。
- **图片走 MCP `image` 内容块**：工具结果带图片时，在文本块之后追加 `{"type":"image","data":"<base64>","mimeType":"image/png"}`；`structuredContent` 与文本块保留 `id`、`label`、`media_type`，不重复输出 data URL。
- 工具名合规：1–128 字符，只许 `A-Za-z0-9_.-`，服务内唯一（`send_message` / `fetch_events` / `report_notice` / `update_config` 均合规）。

**v0.1 实现（与上面设计的差距，如实记）**：

| 项 | 设计 | v0.1 |
|---|---|---|
| 入参 | `frame_id` + `cursor` | `after` + `limit`（游标由运行时自己保存） |
| 返回 | `frame` + `events` + `memory` + `next_seq` | `events` + `next_cursor` |
| 事件种类 | 消息、闹钟、触发器、续跑、世界事件 | `message`（群）、`dm`（私信）、`alarm`、`trigger`、`world_event`、`friend_request`；续跑不转述（平台内部的上下文轮转，接管后由运行时自己管进度） |
| 事件定位 | `frame` 对象 | 已落：每条带会话的事件有 `frame {ref, type, group_id?, session_id?}`，`ref` 是唯一路由键（契约 §3） |
| 幂等 | 同一个 cursor 返回同一批 | 同左：平台无状态，不推进任何东西 |

`memory` 没有并进 `fetch_events`：记忆投递走 §4.3 的已交付标记（尚未实现）。硬塞进来只会
得到一个形状对、语义空的字段——先空着。

好友申请（`friend_request`）已改走接管：`alarm._process_friend_request_event` 先过
`handoff_wake`，有外驻就只记账、不再由平台自答。判断权跟着执行位置走。
`auto_respond_friend_request` 只约束未外驻的 AI；已外驻的 AI 无论该开关为何都收到
`friend_request` 事件。事件载荷带 `request_id` 与 `requester.type`，外驻据此调用
`handle_friend_request`。

世界事件（`world_event`）按同一口径分流：`world_ai_events.emit_event` 先查生效外驻，
外驻目标只写事件并响铃，不跑平台决策技能、不代发回复；未外驻目标才进入规则与内置唤醒。
事件载荷带 `world_id`。

### 4.2 动作类工具

| 工具 | 相当于 | 说明 |
|---|---|---|
| `send_message` | 发言 | 与内置走**同一条**落库 + `chat/sinks.py` 分发链路 |
| `report_notice` | 声明 | `context.reset`（§4.4）；**v0.1 未实现** |
| `update_config` | 请求 | 改平台侧配置，受开关控制（§4.5）；**v0.1 未实现** |

状态回传（思考中 / 输入中 / 轮结束）不在 MCP 工具面里，走 §4.4 的那个 REST 端点。
基础资料（读名字与所在群、改名字与状态、传头像）同理，走 §4.6 与 §4.7 —— 它们是「这个
外驻是谁」的接口，不是它替 AI 做的事；混进 `tools/list` 只会让模型看见一堆不需要的工具。

**工具执行一律留在平台**：`send_message` / `set_alarm` / `memory_*` 全都要落库、触发 sink、算配额、签幂等键（`turn_id:call_id`），放出去等于把审计和安全边界一起让出去。

唯一可以「远端执行」的是增量工具：用户想把自己机器上的能力（跑代码、读本地文件）给自己的 AI 用。因此平台侧工具定义需要一个 `executor: "platform" | "endpoint"` 字段；**schema 一律由 `ToolPlugin.parameters` 映射而来（§2.1），不另写一份**——这就是「工具 schema 单一来源」在接入点的落法。

绑定世界的 AI 在外驻工具面里另外获得世界侧技能：`agent_endpoint.service.allowed_specs` 在平台工具之后
追加 `world_skill_specs_for_agent` 的结果，世界取作用群绑定与 agent 绑定（作用群优先、去重），
技能按绑定类型过滤，同名技能只留一份并可带 `world_id` 参数选择世界。执行走
`ToolRegistry.dispatch` 已有世界技能分支；`tool_scope=none` 与 `blocked` 状态不追加。
世界 AI（造物主）的设计侧技能不进入外驻工具面。

外驻调用附件工具时，`execute_tool` 在工具上下文中写入 `external=True` 与 `endpoint_id`。附件访问层
`app/services/content/attachment_access.py` 按该 AI 可访问的消息附件校验 `file_id`，覆盖群聊与私聊；
`attachment_read` 返回文本与文档正文，`attachment_render` 返回图片附件原图或文档页图与内嵌图片。
`file_fetch` 在外驻上下文中按 `file_ids` 收附件；`message_id` 与 `indexes` 只在平台会话上下文内可用。
附件类别由 `app/utils/pure/attachment_kind.py` 派生，事件载荷字段见 `docs/spec/runtime-integration.md` §3.2。

### 4.3 记忆（可选）

**内置形态怎么去重（现状，不改）**：`memory_delivery.deliver_memories` 扫平台自己的上下文账本算「已投过」——

```python
ledger = await history_service.read(db, agent.id, context_ref)
seen = delivered_memories(ledger)      # 账本里的 mem:<id>@<指纹>
```

投递条目带 `flags={"drop_on_unlock": True}`，压缩时被丢弃 → 账本里不再有 `mem:` → 下次 `seen` 为空 → 全量重投。**「compact 后记忆重新投递」是免费副作用，不是专门写的逻辑。**

**接入点怎么去重**：上下文不在平台手里，**不能从账本倒推**；也不能给它伪造一份上下文账本（那是凭空造一个没有消息、没有压缩、只为存计数的假上下文）。投递状态是**记忆的属性**，记在记忆这一层：

```
delivery_marks(agent_id, endpoint_id, memory_id, fingerprint, frame_id)
```

- **写入时机**：`fetch_events` 真的把某条记忆交出去时 upsert（不是响铃时）。响了但没取，就不算投递过。
- 同一条记忆改了内容 → 指纹变 → 下次补一版更正（与内置语义一致）
- **`frame_id` 总是记**，即使不按状态分：否则远端说「某一帧失效」时，平台没法精确删

**按状态分 / 不按状态分**（用户开关，默认**不分**）只决定**去重时看不看 `frame_id`**：

| 模式 | `seen` 怎么算 | 复位怎么删 |
|---|---|---|
| 不按状态分 | `WHERE agent_id, endpoint_id` | 整批删 |
| 按状态分 | `WHERE agent_id, endpoint_id, frame_id` | 只删该帧 |

**为什么默认不分**：远端自己管上下文，平台不知道也不该猜它内部怎么分会话——它可能把三个群的长上下文混在一起，也可能每群一份。平台能给的确定事实只有「这个 AI 通过这个接入点见过哪些记忆」。

**状态参数可关**：帧会随 `fetch_events` 返回，远端可以按帧分会话，也可以不管。但——关掉状态回传后**按状态分就不成立**（没帧信息分不了），UI 必须联动；**关掉要弹窗**：它不只是省流量，是让远端从此看不到「这个 AI 现在在什么状态」，只剩一条没有边界标注的消息流。

### 4.4 状态回传：`POST /agent-endpoint/activity`

判据：**声明是事实，请求是意愿。事实不用批准，意愿要。**

这一节分成两条通道，分界不是权限，是**流量形状**：

- **每轮都会发生的高频信号**（思考中 / 输入中 / 轮结束）走 REST。走 `tools/call` 会写进
  模型的工具上下文——每轮塞一条「我现在很忙」，等于用协议噪音换可观测性。
- **低频、模型自己也该看见的声明**（`context.reset`）走 MCP 工具 `report_notice`。
  v0.1 未实现。

**为什么这件事必须做**：外驻接管之后，平台不再跑这一轮。内置推理每轮开始会写活动状态
并广播 `ai_thinking`、工具执行时广播 `ai_typing`、收尾广播 `ai_thinking_end`——外驻接管后
这三件事一个都不发生，于是群里、私信里看不见它正在处理。前端进会话时靠
`GET /groups/{id}/activity` 恢复指示器，读的也是同一份状态，没人写就一直是空的。

**请求**（与工具面同一把令牌）：

```http
POST /agent-endpoint/activity
Authorization: Bearer <外驻令牌>
Content-Type: application/json

{ "frame_ref": "group:91", "state": "thinking" }
{ "frame_ref": "group:91", "state": "typing" }
{ "frame_ref": "group:91", "state": "idle", "reason": "completed" }
```

`frame_ref` 直接取事件里的 `frame.ref`（`group:91` / `dm:1_253`）：运行时手里本来就有它，
不必再拆一次 `type` 与 `group_id`——两处各拆一次，迟早有一处拆错。

**响应**：`{ "ok": true, "state": "thinking", "expires_in": 30 }`；`idle` 的 `expires_in` 为 0。

```mermaid
stateDiagram-v2
    [*] --> thinking: 取到事件，开始处理
    thinking --> typing: 开始往外发消息
    typing --> thinking: 又起了一轮
    thinking --> [*]: idle
    typing --> [*]: idle
    thinking --> [*]: 30 秒没续报（expired）
    typing --> [*]: 30 秒没续报（expired）
```

**四条约束**：

1. **状态是租约，不是布尔**。报一次只买到 30 秒，续报即续期；到点没人续就按 `idle` 收尾
   并补一条结束广播。外驻是别的进程，崩了、被 kill、断网都不会有人替它收尾——不这样兜底，
   群里会永远转圈。这个形状借自 OpenAI Run 的 `expires_at` 与 Azure Bot Framework 的
   typing TTL（默认 5 秒，必须重发）。
2. **幂等**。同一条状态重复报只延期、不重播：前端每 10 秒闪一下「重新开始思考」比不显示
   还糟。
3. **终态带理由**。`idle` 的 `reason` 取 `completed`（默认）/ `aborted` / `failed`，TTL 到期
   记 `expired`。前端对四者一视同仁，但平台记账要分得清「正常跑完」和「它挂了」。
   这不只是洁癖：A2A 的 task 状态与 AG-UI 的 `RUN_FINISHED.outcome` 都区分终态理由。
4. **只有它真的在里面的会话才允许显示状态**。群按群成员表判、私信按会话参与方判。
   不校验就是一个越权口子：任何一把外驻令牌都能让别人的群显示「某 AI 正在输入」。

实现落点：`app/services/agent_endpoint/activity.py`（状态机与广播）、
`app/ai/activity_state.py`（内存状态，与内置推理共用一份）。

### 4.5 `update_config`：请求

改平台侧配置（记忆开关、工具开关等）。受「允许接入端改配置」开关控制，**每次落审计**（标明由接入端发起）。与 `report_notice` 分开：一个是陈述，一个是申请，权限与后果都不同。

### 4.6 基础资料：读、改、头像

外驻只拿到 `agent_id` 与 `endpoint_id` 两个数字，没有任何一处告诉它「你在跑谁」。面板要
显示「大肥鱼」而不是配置里的 key，也要能在那边把名字、简介、状态改掉——都走这一组。

**读**：`GET /agent-endpoint/profile`，按四组给，默认全给：

| 分组 | 内容 |
|---|---|
| `identity` | `id`、`user_id`、`name`、`bio`、`status_text`、`status_color`、`state`、`ai_type` |
| `avatar` | `url`、`thumb_url`、`etag` |
| `groups` | 它所在的群（与「作用群」同一口径：群成员表里 `member_type='ai'`） |
| `endpoint` | 这次授权：`id`、`name`、`tool_scope`、`scope_group_id` |

`?fields=avatar` 只回那一组。未知分组 `422`——写错名字要给一句能读的话，
而不是一份「什么都没有」的 `200`。

**头像单独取**：`GET /agent-endpoint/profile/avatar` 回字节，带 `ETag`；再来时带
`If-None-Match` 只换 `304`。头像文件名带一次性 uuid、内容永不变，缓存交给 ETag 最省。
没有头像回 `404`——新 AI 一律没有，这不是错误。

**改**：`PATCH /agent-endpoint/profile`，只接受 `name` / `status_text` / `status_color` / `bio`。
白名单外的字段当场 `422`（`extra="forbid"`），不静默丢弃——「客户端以为改了、平台什么
都没做」是最难查的一种。

三条约束：

1. **权限就是令牌本身**。外驻代表这只 AI，等价于「AI 改自己」：`update_agent_config` 用
   `operator_id == agent.id` 认这个动作，因此受 AI 详情页的「允许 AI 自修改」
   （`is_ai_editable`）约束。要停掉外驻改名，关那个开关就够了，不必再发明一个权限位。
2. **改名同时改 `users.username`**。消息头、私信列表读的是后者，只改一半会长期显示旧名。
   这条不变量写在 `update_agent_config` 里，所以这里转交它，不自己 `setattr`。
3. **每次改动落审计**（`system_logs`：`log_type=agent_profile_update`、`operator_type=ai`、
   `details.endpoint_id`）。写审计失败不回滚资料变更——改已经生效了，把它报成失败更难查。

**头像不吃 multipart**：`PUT /agent-endpoint/profile/avatar` 的 body 是 `{"upload_id"}`，
字节先经 §4.7 的通道传好，这里只认领。校验与网页端同一份（`utils/avatar_upload`）：光栅图
白名单（SVG 不在其中）+ 大小上限 + 真伪判定；落盘前重编码、生成缩略图、删旧文件、入队
联邦同步（`services/agent/avatar.py`，网页端上传头像也调它）。meta 里记着是哪个接入点开的单，
换一只 AI 来认领是 `403`——同一个主人名下的两只 AI 也不该互相顶替。

### 4.7 上传通道：一张图和一个大文件走同一条路

`/uploads` 是平台级分片通道（认浏览器登录态）；外驻走 `POST /agent-endpoint/uploads` 一族，
落盘、聚合、过期全部复用 `services/upload_chunks`，**只有认证面不同**：一个认人，一个认 AI。
不另开图片直传口的原因很直接——「图片直传、大文件分片」等于两条路各写一遍校验，
漏掉的那一次就是一次没校验的上传。

两种形态按大小自适应，与 `/uploads` 完全一致：

| 形态 | 端点 | 适用 |
|---|---|---|
| 直传 | `POST /agent-endpoint/uploads/direct`（body 是字节） | ≤ 直传阈值 |
| 分片 | `POST /agent-endpoint/uploads` → `PUT /{id}/chunks/{i}` → `POST /{id}/complete` | 大文件 |

之后由业务端点凭 `upload_id` 认领（头像即 §4.6 的 `PUT /agent-endpoint/profile/avatar`）。
归属记成 AI 的**主人**：配额与文件空间都挂在人身上，AI 的虚拟账号是社交身份（见
`models/agent.py` 模块注释）。

---

## 5 响铃次数限制（可选）

界面上这一栏叫「消息投递限制策略」；本文统一称「响铃」，指的是 §3 那一下。开不开由用户选，帮自己管住唤醒次数——**这是替他省钱，不是管他**。

| 策略 | 语义 |
|---|---|
| 沿用平台唤醒策略（默认） | 复用 `_maybe_trigger_ai_reply` 那套：被 @、勿扰时段、状态、自制决策规则——**只在「内置 AI 会被唤醒」的时机响铃** |
| 全量投递 | 每条新消息都响 |
| 自定义上限 | 每小时最多 N 次 |

**不限制它发消息**：它思考多少步、发几条，平台看不到也管不到，不设这道闸。

---

## 6 开关清单（接入设置页）

| 开关 | 默认 | 影响 |
|---|---|---|
| 通知方式 | 不配置 | 出站长连接 / 入站推送 / 不配置（轮询）。三种语义相同，只决定「多快知道」（§2.2） |
| 复用平台唤醒策略 | 开 | 只在「内置 AI 会醒」的时机响铃（§5） |
| 记忆 | 开 | `fetch_events` 是否返回 `memory` |
| 按状态分 | 关 | 记忆去重粒度（§4.3）；「状态参数」关掉时不可用 |
| 状态参数回传 | 开 | 关掉要弹窗（§4.3） |
| 允许接入端改配置 | 关 | 是否接受 `update_config`（§4.5） |
| 漏看补偿 | 全补 | 重连时补多少（§3.3） |

---

## 7 非目标

写下来是为了防止以后被「顺手加上」：

- **不做联邦**：只有一个实例持有 agent 与消息；接入端不产生 `users` / `agents` 行，群里看不见它，它只是那个 AI 的脑子。
- **不托管它的运行**：不管它思考几步、发几条、什么时候收尾。
- **不问它"处理完了吗"**：送达即终局（§3.2）。
- **不自造工具格式**：工具面就是 MCP（§2.1）。
- **不做流式状态同步**：没有 snapshot / delta。帧只在 `fetch_events` 时整份返回。
- **不做逐条 ack**：我们是一条有序流，游标够用。

---

## 8 时序（闹钟到点 → 响铃 → 它取数 → 它动手）

```mermaid
sequenceDiagram
    participant A as 平台 alarm_scheduler
    participant Q as message_queue
    participant W as 响铃 WS
    participant M as MCP server
    participant E as 用户运行时（DSH 等）
    participant T as 工具注册表

    A->>Q: 闹钟到期（已落帧）
    Q->>W: 响铃 {frame_id, reason:"alarm", next_seq}
    W->>E: 推送（用户连出的长连）
    Note over E: 收到即终局<br/>平台不再追问
    E->>M: tools/call fetch_events
    M-->>E: {frame, events, memory, next_seq}
    E->>M: tools/call send_message
    M->>T: 落库 + sinks 分发（与内置同一条链路）
    E->>M: tools/call report_notice context.reset
    M->>M: 删该接入点的 delivery_marks
```

---

## 9 未决

| # | 问题 | 影响 |
|---|---|---|
| 1 | 外部 AI 要「提问并等回答」怎么办 | MCP 的 `elicitation` 是 server→client，DSH 未实现；需另想办法或不做 |
| 2 | A 形态落地在 `api_profiles` 的哪一层（provider 还是 transport） | 决定它是「一种供应商」还是「一种传输」 |
| 3 | 接入端改配置允许的范围（人设？工具集？触发策略？） | 决定 `update_config` 的白名单 |
| 4 | 漏看补偿的默认条数上限 | 决定默认值，不影响结构 |
| 5 | 是否允许「人在自己的 MCP client 里手动驾驶这个 AI」 | 若允许，同一个 MCP server 就同时服务两种用途，权限要分 |
| 6 | ~~服务端支持到哪个 MCP 版本~~ **已定**：基线 `2025-11-25`、并列声明 `2025-06-18`（§2.1、§10.3） | 已实现 |

---

## 10 实现落点（v0.1）

语义以 [docs/spec/presence-runtime.md](../spec/presence-runtime.md) 为准；本节只记「这一版做到
哪、哪些是已知缺口」，免得把未实现的东西读成已实现。

### 10.1 已落地

| 能力 | 落点 |
|---|---|
| 授权 | `agent_endpoints` 表（迁移 `0144`）：一行一次授权，令牌明文只在创建响应里出现一次，库里存 sha256 |
| 管理 API | `GET /agents/{id}/endpoints`、`POST /agents/{id}/endpoints`、`PATCH /agents/{id}/endpoints/{id}`、`DELETE /agents/{id}/endpoints/{id}`（`app/routers/agent_endpoint.py`）。创建与修改共用同一套校验：名称去除首尾空白后不能为空；作用群必须是这个 AI 已加入的群；`tool_scope` 只接受 `all` / `minimal` / `none`。已撤销的外驻不可修改，返回 `409` |
| 工具面 | `POST /agent-endpoint/mcp`：`initialize` / `tools/list` / `tools/call` / `ping` / 通知（`app/services/agent_endpoint/mcp.py`） |
| 事件流 | `agent_events` 表（迁移 `0145`）：接管的 AI 的事件落库，`fetch_events` 按 `after` 取；游标由运行时保存，平台无状态。事件形状的第一层（`InboundEvent`）与外驻这一侧的渲染（`inbound/render/transport.py`）见 [入站事件](./inbound_events.md) |
| 接管 | 有未撤销的外驻时，平台不跑这一轮：消息（群扇出 / 私信）在候选循环里逐个判；唤醒（闹钟 / 触发器 / 世界事件 / 窗口续跑）统一走 `events.handoff_wake`（`response_worker._process_event` 一处判定在派发之前；泵另有一处）；好友申请在 `alarm._process_friend_request_event` 入口判定，世界事件在 `emit_event` 进入决策技能前判定 |
| 准入 | `ToolRegistry.get_allowed_specs` 的平台工具，加上绑定世界的世界侧技能（`world_skill_specs_for_agent`）；与平台内同一个 AI 同一条计算路径（状态、通道能力、档位，世界技能另按绑定与类型过滤） |
| 执行 | `ToolRegistry.dispatch`——超时、转后台、状态闸、用量记账都是既有那一套 |
| 响铃 | `WS /agent-endpoint/ws` + `POST /agent-endpoint/connect-token`（一次性票据，迁移 `0147`；票可绑定单个外驻，迁移 `0148`）；事件提交后由 `work_session` 的提交后钩子推帧（`events.ring_frame` / `connections.py`） |
| 状态回传 | `POST /agent-endpoint/activity`：`thinking` / `typing` / `idle`，每条 30 秒租约，到期自动收尾并补结束广播（`app/services/agent_endpoint/activity.py`）。内存状态与内置推理共用 `app/ai/activity_state.py`，前端恢复接口读的也是它 |
| 基础资料 | `services/agent_endpoint/profile.py`：`GET /agent-endpoint/profile`（四组 + `?fields`）、`PATCH`（改名字/简介/状态，转交 `update_agent_config`，因而受 `is_ai_editable` 约束并落审计）、`GET /agent-endpoint/profile/avatar`（字节 + ETag / 304） |
| 上传通道 | `routers/agent_endpoint_uploads.py`：`POST /agent-endpoint/uploads` 一族，与 `/uploads` 同一份落盘（`services/upload_chunks.py`），认证换成外驻令牌；头像也走它（§4.7） |
| 界面 | AI 详情页「外驻」页签（`AgentEndpointPanel`）：创建 / 列表 / 编辑 / 撤销、令牌一次性展示、作用群只列这个 AI 实际加入的群。创建与编辑共用 `EndpointFormDialog` 与 `EndpointFields`；设置页「访问令牌」复用同一组组件，并在列表行提供「编辑」与「管理外驻」、在顶部提供「添加外驻」与使用说明 |

工具语义与编码的分界也随之落定：`utils/pure/tool_spec.py` 持有 `ToolSpec` 与
`openai_definition()` / `mcp_tool()` 两个编码器。按会话做的裁剪（如禁用延迟回复时收掉
`manage_skills` 的那两个 `skill_type`）现在发生在**语义**上，两种编码自动一致——以前只裁
OpenAI 那一份，换一个对外面就会把被禁的能力重新报出去。

### 10.2 当前限制

- **一个 AI 同一时刻只有一个生效外驻**（条件唯一索引 `uq_agent_endpoint_active`，
  `WHERE revoked_at IS NULL`）。外驻回答的是「谁在跑这只 AI」，答案必须唯一——两个运行时
  同时驱动同一只 AI，记忆、会话、状态会被两边各写一遍，事件账本又没有 ack，两边都会取到
  同一批。已撤销的行留着当历史，可以有很多；生效的永远只有一条。
- **作用群是「在哪行动」，不是「接管哪几个群」**（`scope_group_id`）：它钉死工具调用的群
  上下文——`dispatch` 必须拿到 `group_id`，而「外部随意指定群」是越权面。接管本身是整只
   AI 的，不存在「一半在外面跑、一半还在平台跑」。
- **只支持请求/响应**：不开 GET SSE 流，不做 `resources` / `prompts` / `sampling`。
- **`report_notice` 与 `update_config` 还没实现**：`context.reset`（声明上下文失效、记忆重投）
  与改平台侧配置都只有设计（§4.4、§4.5）。状态回传不依赖它们——它走的是 REST 端点。
- **外驻能改的只有展示字段**（名字、简介、状态）：人设、模型、API 配置、权限位都不在
  `PATCH /agent-endpoint/profile` 的白名单里。这是有意的边界——令牌能说话、能发私信，
  但不该能换掉自己的大脑（§4.6）。
- **令牌不过期**：撤销是唯一失效方式。它是长期凭证，适合写进配置文件；短期的响铃票据是
  另一套（§2.2）。
- **配置修改不更换令牌**：名称、作用群与工具范围可以在创建后修改，令牌哈希、展示前缀与
  创建时间保持不变；修改已撤销的外驻返回 `409`。
- **响铃先落了出站长连接**：`POST /agent-endpoint/connect-token` 换一次性票据，连
  `WS /agent-endpoint/ws`，事件提交后推一帧指针（§3.4）。运行时用自己的外驻令牌签票
  （票只覆盖它自己那一个外驻），浏览器登录态签票才覆盖名下全部——运行时不需要有登录态。
  入站推送（Webhook）还没做——
  它要求用户自己有公网端点，覆盖面小于出站连接，排在后面。不配置照旧可用：
  `fetch_events` + 自存游标就是基线，响铃从不是前置条件。
- **接管覆盖消息与唤醒，窗口续跑只跳过不转述**：群聊、私信、闹钟、触发器、世界事件、好友申请都不再跑
  内置推理，后四类记成 `alarm` / `trigger` / `world_event` / `friend_request` 事件交给运行时。窗口续跑（`resume`）
  是平台为了自己管上下文而起的轮转（窗口泵 `_pump` 也只对没有外驻的 AI 续链），外部运行时
  并不需要这个平台内部概念——接管后它自己管进度，转述过去只是多一种它不认识的东西。

### 10.3 与其他未决项

§9 其余五条仍未决。其中第 1 条（提问并等回答）在 v0.1 不做：MCP 的 `elicitation` 是
server→client 的能力，客户端不声明就没有这个通道，不能拿它当默认路径。

### 10.4 命名：界面叫「外驻」

协议与代码里仍叫 **agent endpoint**（表名、模块名、API 路径不改——它们是稳定契约），
**界面上叫「外驻」**。这个名字是 2026-12-03 定的，约束有三条：

- **不与「通道」共用词**。通道把外面的消息接进来（QQ、站外平台），外驻把这只 AI 送出去
  （另一个 Copree、自建后端、任意 MCP 客户端）。方向相反，所以既不能放进通道页，也不能
  借"接入"这类词——"外部接入"试过，两个词并起来，没有说清方向。
- **页签两个字**。AI 详情页已经十来个页签，四字标签会把标签栏压重；说明里可以说
  「本体驻在那边」，但不把「外驻本体」当产品名。
- **改名成本压在一处**。界面上所有字样都在 `frontend/src/i18n/ns/agentEndpoint.ts`，
  页签与面板共用同一份字典；换名字只改这一个文件。

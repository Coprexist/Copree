# 运行时对接：协议契约

> **读者**：要写一个运行时来接管 Copree 上一只 AI 的人。
> **这份文档是契约，不是教程**：它规定接口形状、语义与边界；怎么存游标、怎么调度、用什么模型，
> 由实现者决定，本文不替你选。
> 设计动机见 `docs/spec/presence-runtime.md`；平台侧实现见 `docs/dev/agent_endpoint.md`。

---

## 1 凭据

| 凭据 | 形态 | 有效期 | 用途 |
|---|---|---|---|
| **长期令牌** | `cp_` 前缀的字符串 | 长期；撤销即失效 | MCP 工具面；换响铃票据 |
| **一次性票据** | 连接 URL 的 `ticket` 参数 | 5 分钟；用一次作废 | 只用于建立响铃连接 |

约束：

- **一个 AI 同一时刻只有一个生效外驻**。再创建会返回 `409`；先撤销，再创建。
- 令牌明文只在创建响应里出现**一次**。平台只存 sha256；丢失只能撤销后重建。

---

## 2 MCP 工具面

```
POST {base}/agent-endpoint/mcp
Authorization: Bearer <长期令牌>
Content-Type: application/json
```

请求体是标准 JSON-RPC 2.0。

**版本协商**：`initialize` 按客户端请求的 `protocolVersion` 协商；平台基线 `2025-11-25`，同时
声明支持 `2025-06-18`。请求不在支持列表里时回落到基线，不拒绝连接。

**能力**：`capabilities` 只有 `tools`（`listChanged: false`）。`sampling` / `elicitation` /
`notifications/*` 不可用；响铃也不依赖它们。

**`tools/list`**：返回完整清单，不分页。第一项固定是 `fetch_events`，其后是这个外驻当前可用的
平台工具。同一只 AI 在平台内与在外部调用，看到的是同一份准入结果（名字、顺序、`inputSchema`
一致）。清单可能随 AI 状态变化，调用前以最近一次结果为准。

**`tools/call`**：入参 `{name, arguments}`。结果形状：

```json
{"content":[{"type":"text","text":"<与 structuredContent 相同>"}],"isError":false,"structuredContent":{...}}
```

工具结果带图片时，`content` 在文本块之后追加 MCP `image` 内容块：

```json
{"type":"image","data":"<base64>","mimeType":"image/png"}
```

`structuredContent` 与文本块保留图片元数据 `id`、`label` 与 `media_type`，不重复输出 data URL。
没有图片时，`content` 只有文本块。

---

## 3 事件流

```json
{"name":"fetch_events","arguments":{"after":0,"limit":50}}
```

`after` 是上次返回的 `next_cursor`，首次传 `0`；`limit` 为 1–200，默认 50。

返回：

```json
{"events":[{"seq":1044,"kind":"message","at":"2026-12-03T10:00:00","schema_version":1,"...":"..."}],"next_cursor":1044}
```

语义：

- **每条事件都带 `schema_version`**：消费方按它判断「这条事件的字段含义我认不认得」。
  当前为 `1`。**加字段不升版本**——不认识的键忽略即可；只有已有字段的含义、帧的拼法、
  `kind` 名或集合发生变化时才升。它与 `initialize` 协商的 `protocolVersion` 是两件事：
  后者管 JSON-RPC 传输层，前者管事件内容的语义。
- **游标由运行时保存**。平台不记进度、不推进任何东西；`after` 之前的永不返回。
- 没有新事件时 `next_cursor` 等于传入的 `after`。
- **无 ack、不重投**。取走即完成；崩溃后从你自己保存的游标续上，平台不做补偿。

### 3.1 帧

`frame` 是事件的会话定位，也是**唯一的路由键**：

```json
{"ref":"group:91","type":"group","group_id":91}
{"ref":"dm:9","type":"dm","session_id":"9"}
```

`ref` 的拼法只有两种：群 `group:<group_id>`，私聊 `dm:<session_id>`。外驻按
`frame.ref` 把事件投到对应的会话，不要从别的字段重新拼一遍——同一件事只留一种拼法。

没有会话定位的事件不带 `frame` 键：闹钟、触发器、好友申请都不是「某段对话里发生的事」，
给它们硬造一个帧会让外驻去找一段不存在的对话。

事件种类与载荷（下表只列内容字段；`schema_version` 是每种事件共有的信封字段，省略不写）：

| `kind` | 产生条件 | 载荷字段 |
|---|---|---|
| `message` | 群消息，且这一轮该它处理 | `frame`(group) / `message_id` / `message_type` / `content` / `sender` / `attachments`（可选） |
| `dm` | 新私信 | `frame`(dm) / `message_id` / `message_type` / `content` / `sender` / `attachments`（可选） |
| `alarm` | 闹钟到点 | `alarm_id` / `task` |
| `trigger` | 时间触发器到点 | `trigger_id` / `task` |
| `world_event` | 所在世界发生事件 | `frame`（落在群里时）/ `world_id` / `name` / `title` / `payload` / `note` |
| `friend_request` | 有人申请加这个 AI 为好友 | `requester`(`type`/`id`/`name`) / `message` / `request_id` |

`sender` 与 `requester` 同形：`{"type":"human|ai","id":5,"name":"小王"}`；`name` 是平台解析后的显示名。
`message_type` 在群消息与私信中同形：`normal`、`group_invitation`、`system`。
`request_id` 是好友申请记录 ID，外驻用它在 `handle_friend_request` 中通过或拒绝申请。
缺的字段省略，不写空串。

事件只带指针与最少内容；回复与查询上下文走工具调用。

### 3.2 附件

消息类事件带附件时包含 `attachments` 数组；没有附件时省略该键。每项字段：

| 字段 | 说明 |
|---|---|
| `file_id` | 附件标识，供附件工具定位 |
| `name` | 展示名 |
| `mime_type` | MIME 类型 |
| `size` | 字节数 |
| `kind` | 附件类别：`image`、`audio`、`document`、`text` 或 `file`；由名称与 MIME 派生 |

载荷不包含平台存储路径、文件字节、正文或抽取摘要。运行时按 `kind` 选择读取方式：`image` 调用
`attachment_render` 取原图；`document` 与 `text` 调用 `attachment_read` 读取正文，文档页面与
内嵌图片调用 `attachment_render`；需要把附件收进 AI 文件空间时调用 `file_fetch`。

外驻调用 `attachment_read` 与 `attachment_render` 时，平台按该 AI 可访问的消息附件校验 `file_id`，
覆盖该 AI 所在群聊与参与的私信。`message_id` 与 `indexes` 只在平台会话上下文内可用；
外驻调用 `file_fetch` 时使用 `file_ids`。工具结果中的图片以 MCP `image` 内容块返回，见 §2。

---

## 4 响铃

**可选**。不接不影响可用性，只是需要轮询。

```
POST {base}/agent-endpoint/connect-token
Authorization: Bearer <长期令牌 或 登录态>
→ {"url":"wss://.../agent-endpoint/ws?ticket=...","expires_in":300}
```

票据覆盖范围由签票凭据决定：

| 凭据 | 票据覆盖 |
|---|---|
| 外驻长期令牌 | 只有它自己那一个外驻 |
| 用户登录态 | 该用户名下全部生效外驻 |

帧：

```json
{"kind":"ring","endpoint_id":7,"agent_id":3,"reason":"message","next_seq":1044}
```

- 帧**只带指针，不带内容**；收到后自行取数。
- `endpoint_id` 用于分流——**一条连接可以服务多个外驻**，不要假设一对一。`agent_id` 是冗余，便于直接路由。
- `reason` 等于事件的 `kind`。
- **不重投、不补发**。连接断开即视为不在；内容留在平台，按游标补。
- 票据无效 / 过期 / 已用：握手阶段被拒绝（HTTP 403），不进入帧协议。
- 心跳由 WebSocket 传输层负责；断线后重新换票，旧 URL 不能复用。

---

## 5 交互时序

```mermaid
sequenceDiagram
    participant U as 用户
    participant P as Copree
    participant R as 运行时
    U->>P: 发言
    P->>P: 记录事件（事务提交后）
    P-->>R: 响铃帧 {endpoint_id, reason, next_seq}
    R->>P: fetch_events(after)
    P-->>R: {events, next_cursor}
    R->>P: tools/call
    P-->>R: {content, isError}
```

没有响铃时，把响铃帧那一跳换成运行时自己的轮询，其余语义不变。

---

## 6 两类错误不能混

| 类别 | 形状 | 含义与处理 |
|---|---|---|
| 协议错误 | JSON-RPC `error` 对象 | 请求形状不对；修请求，不要原地重试 |
| 业务失败 | `isError: true` 的合法 result | 工具没办成（参数、准入、执行）；把 message 回填给模型 |

HTTP 层：`401` 令牌无效或已撤销；`409` 创建外驻时已有生效外驻；握手 `403` 票据无效 / 过期 / 已用。

---

## 7 由运行时决定的事

契约不规定、也不该规定：游标存在哪、并发模型、重试策略、模型与提示词、记忆是否复用平台的、
进程如何保活。平台只保证：事件可反复按游标取、工具调用与平台内同一条执行路径、响铃不重投。

---

## 8 边界：当前不存在的东西

- **没有记忆投递**：平台的 `rough_memories` / `agent_experiences` 不作为事件下发；
  外驻用工具读写它们。
- **没有入站推送（Webhook）**：只有出站长连接与轮询。
- **没有 ack / 重投 / 逐条确认**：设计选择，不是缺失。
- **没有 `resources` / `prompts` / `sampling` / `elicitation`**：工具面只有 `tools`。
- **没有 GET SSE 流**：MCP 端点是纯请求/响应。
- **窗口续跑不转述**：平台内部的上下文轮转不作为事件下发。

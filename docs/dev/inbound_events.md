# 入站事件：一层归一，两层渲染

**单一来源**：什么算一次「触发」、这次触发长什么样、以及它怎么变成平台提示词或外驻载荷。
`docs/dev/agent_endpoint.md` 讲**谁在跑**（平台还是外驻），本文讲**跑什么**怎么进到对方手里。两者不重叠。

---

## 1 为什么分两层

同一个事件要被两种消费者读：平台侧把它拼进这一轮的提示词，外驻侧把它打包发给外部运行时。
如果两边各自从原始 dict 里取字段，同一条消息就会被**描述两遍**——一边加字段另一边不知道，
时间一长两套形状必然漂移（真实例子：外驻载荷里有 `message_id` 而提示词从不使用，提示词要的
说话人显示名而外驻载荷里只有一个数字 id）。

所以分成两层，边界只有一句话：

> **第一层把一次外部变更统一成一条事件；第二层产出下游需要的形状。**

```mermaid
flowchart LR
    T1[群消息] --> E
    T2[私信] --> E
    T3[AI 之间接话] --> E
    T4[闹钟] --> E
    T5[触发器] --> E
    T6[世界事件] --> E
    T7[窗口续跑] --> E
    T8[好友申请] --> E
    E[第一层 InboundEvent<br/>纯数据 · 扁平字段 · 带 kind] --> P[第二层 platform.py<br/>渲染成提示词]
    E --> X[第二层 transport.py<br/>渲染成协议载荷]
    P --> R1[平台内置推理]
    X --> R2[外驻运行时]
```

第二层的两个渲染器**互不引用**，唯一的共同输入是 `InboundEvent`。

---

## 2 第一层：`InboundEvent`

`backend/app/services/inbound/event.py`。一个 frozen dataclass，**扁平字段表**，没有按来源分叉的嵌套。

这一层处理**外部情景的一次变更**：把该变更携带的信息统一成同一形式。一次变更产出一个 `InboundEvent`，
由 `kind` 标明变更类型。多条变更不合并，缺失字段不补全，是否回复由下游决定。

字段归一在构造期完成，写在一张 `_COERCERS` 表里：id 转 int、附件收成 `Attachment`、
载荷收成 dict。工厂与 `from_raw()` 都只负责填字段，转换只有一份；两条入口对同一份
输入必须得到相等的对象，`tests/test_inbound_transport.py` 的参数化测试钉住这一点。

为什么不做嵌套：`conversation` / `actor` / `alarm` / `world` 各一块看起来很整齐，但下游拿到它第一件事
仍然是「先看是哪一种、再决定读哪一块」——等于没统一。扁平表让六种触发在下游看起来是**同一件事的不同取值**。

### 2.1 字段

| 分组 | 字段 | 说明 |
| --- | --- | --- |
| 是什么 | `kind` `content` `message_type` `attachments` | `kind` 见下表；`attachments` 的字段见 §2.2 |
| 在哪、谁 | `agent_id` `ai_user_id` `conversation_type` `group_id` `session_id` `message_id` | 消息类才有会话定位 |
| 谁说的 | `sender_type` `sender_id` `sender_name` `actor_name` | `sender_name` 是投递点解析后的显示名；`actor_name` 是**平台起名之前**的原始名字 |
| 链路 | `chain_depth` `force_own_key` `source_public_id` `only_ai_ids` | `only_ai_ids` 表示「只叫这几个」 |
| 为什么叫醒 | `alarm_id` `trigger_id` `task` `world_id` `name` `title` `payload` `note` | 唤醒类专属 |
| 好友申请 | `requester_id` `requester_type` `actor_name` `content` `request_id` | 申请人类型为 `human` 或 `ai`；`request_id` 是申请记录 ID，供 `handle_friend_request` 使用 |

`kind` 与分类：

| kind | 分类 | 有会话可去 | 进外驻事件账本 |
| --- | --- | --- | --- |
| `message` | 有人说话 | 是（群） | 是 |
| `dm` | 有人说话 | 是（私信） | 是 |
| `alarm` `trigger` `world_event` | 平台主动叫醒 | 否 | 是 |
| `resume` | 平台主动叫醒（窗口轮转） | 是 | **否**（见 §4.2） |
| `friend_request` | 平台主动叫醒（有人加你） | 否 | 是 |

这张表有可执行版本：`tests/test_inbound_contract.py` 的 `CONTRACT`——键必须等于 `ALL_KINDS`，
各行的字段并集必须等于 `InboundEvent` 的字段全集。加 kind、加字段、改分发表，任何一处没登记都会红。

### 2.2 加字段的规矩

> 两个出口（进上下文 / 发出去）**至少有一个**用得上。只服务单边的派生值不进这里。

反例：只有界面展示用、两个出口都不读的派生值。说话人的显示名不是这类：内置提示词与外驻载荷都要显示它，
而渲染器不查库，所以由投递点解析后写入 `sender_name`；`actor_name` 仍只放「平台还没起名时的原始名字」
（续跑帧上记的那个人）。

附件 `Attachment` 保留 `file_id`、`name`、`mime_type`、`size` 与 `kind`。`kind` 在构造期由
`app/utils/pure/attachment_kind.py` 根据名称与 MIME 派生，取值为 `image`、`audio`、`document`、
`text` 或 `file`。事件载荷不包含平台存储路径、文件字节、正文或抽取摘要；运行时按 `kind`
选择读取工具。附件类别只有这一个来源；正文抽取由 `document_text` 与 `attachment_content`
实现，渲染由 `document_render` 实现，平台内置上下文与外驻工具都调用这些共享服务。

### 2.3 工厂与兼容层

每个投递点调对应工厂，**不再手写 dict**：

```python
InboundEvent.message(group_id=..., message_id=..., content=..., sender_id=..., sender_name=...)
InboundEvent.dm(session_id=..., content=..., sender_id=..., sender_name=..., message_type=...)
InboundEvent.alarm(agent_id=..., alarm_id=..., task=...)
InboundEvent.trigger(agent_id=..., trigger_id=..., task=...)
InboundEvent.world_event(agent_id=..., world_id=..., name=..., title=..., payload=..., note=...)
InboundEvent.resume(agent_id=..., conversation_type=..., content=..., actor_name=...)
InboundEvent.friend_request(agent_id=..., requester_id=..., requester_name=..., message=..., request_id=..., requester_type=...)
```

`InboundEvent.from_raw(dict)` 是**唯一入口的兜底**：`message_queue` 出来的每一条都先过它，
所以即使某个投递点还没改成工厂，下游看到的也已经是同一个对象。它现在只承担两件事——
承接旧形状（例如群消息一直不带 `type`），以及拒绝认不出的输入。

### 2.4 两条硬规矩

1. **除 `inbound/event.py` 之外没有第二个地方生成事件。** 投递点不写 dict。
2. **下游只认 `InboundEvent`，不认 dict。** 分发口之后任何 `event.get(...)` 都是退化。

---

## 3 第二层：两个渲染器

| 渲染器 | 产出 | 消费者 |
| --- | --- | --- |
| `inbound/render/platform.py` | 这一段提示词（会话段 `## 当前会话` + user 消息） | `app/ai/alarm.py`、`app/ai/response_worker.py` |
| `inbound/render/transport.py` | 一条外驻事件的 `(kind, payload)` | `app/services/agent_endpoint/events.py` |

两个文件都只吃 `InboundEvent`：不互引、不查库，是否回复由下游判断。

一条 `InboundEvent` 也是投递与记账的单位：一次变更对应账本的一行、一次投递。起始位置由投递侧的
游标决定，第一层不参与。

新增一种去向只需加一个渲染器，第一层不动。渲染器只决定形状，发送不属于本层——
`transport.py` 只产出载荷，MCP 发送在 `agent_endpoint`。

### 3.1 平台侧

- `world_event_wake(event) -> (session_block, user_content)`：世界事件的两段话
- `wake_message(...)`：闹钟那条 user 消息（必须带「现在」，理由见函数注释）；「这条计划写于何时」用 `utils/pure/timeutil.written_at_text()`——纯函数，与 `local_time_text` 放一起
- `ALARM_SESSION_BLOCK`：闹钟的固定会话段

调用方只负责取数据、判权限、开轮，不再拼字。

### 3.2 外驻侧

`event_payload(event) -> (kind, payload)` 是唯一出口：新增触发类型只在这里加一个分支，
`events.record()` 与 `fetch()` 不必知道种类。

信封（`seq` / `kind` / `at` / `at_text`）不归它管，由 `events._envelope()` 决定：所有 kind 一致，
且压过 payload 的同名键——否则同一条事件换个 kind 就能拼出不同的信封，而宿主读信封的代码只有一份。

外驻载荷的形状规则（契约 §3）：

- **帧是唯一的会话定位**：带会话的事件有 `frame {ref, type, group_id?/session_id?}`，
  `ref` 只有 `group:<id>` / `dm:<id>` 两种拼法；没有会话定位的事件（闹钟、触发器、好友申请）
  不带 `frame`。
- **不出现平台内部字段**（决策、额度）；帧不是内部字段，它是路由键。
- **附件只带引用与类别**：消息类事件的 `attachments` 每项为 `{file_id, name, mime_type, size, kind}`，
  没有附件时省略该键；事件载荷不输出 `path`、图片字节、正文或抽取摘要。
- 按设计不转述的抛 `EventNotRelayed`（`resume`），认不出的抛 `ValueError`——两者是不同的事。
- **信封字段由唯一出口统一写**：每种载荷都带 `schema_version`（当前 `1`），描述「这条事件按哪一版
  语义读」，与事件内容无关。它不写进各个 `*_payload`——否则加一种事件就多一处可漏。

---

## 4 分发与接管

### 4.1 分发表

`response_worker._process_event` 只有两行：判接管、查表派发。表在 `response_worker` 文件末尾的
`_HANDLERS`，**存函数名而不是函数对象**——存对象会在模块加载那一刻把引用绑死，之后测试打桩、
插件替换都不生效。

新增一种触发只改三处：`inbound/event.py` 的 `KIND_*` 与工厂、`_HANDLERS` 一行、以及对应的 `render/`。

### 4.2 接管判定在派发之前

```mermaid
sequenceDiagram
    participant Q as message_queue
    participant W as _process_event
    participant E as agent_endpoint.events
    Q->>W: InboundEvent（已归一）
    alt event.is_wake 且该 AI 有生效外驻
        W->>E: handoff_wake：记账、驳回内置推理
        Note over W: 平台不跑这一轮
    else 平台自己跑
        W->>W: 查 _HANDLERS 派发
    end
```

消息类（`message`/`dm`）不走这里：它要先扇出到具体 AI，接管判定在候选循环里逐个做
（同一条判据 `agent_endpoints.revoked_at IS NULL`）。

`resume` 会被接管**但不转述**：它是平台自己的上下文轮转，接管后由运行时自己管进度，
转述过去只是多一种它不认识的事件。

---

## 5 落点表

| 事 | 落点 |
| --- | --- |
| 类型与字段 | `app/services/inbound/event.py` |
| 投递点（14 处） | `group_delivery` / `dm_delivery` / `send_message` / `send_file` / `alarm` / `trigger_sweep` / `world_ai_events` / `federation_ws` / `federation_manager` / `gm` / `dm` 路由 / `response_worker`（重排与泵） |
| 分发 | `response_worker._process_event` + `_HANDLERS` |
| 平台渲染 | `app/services/inbound/render/platform.py` |
| 外驻渲染 | `app/services/inbound/render/transport.py` |
| 外驻记账与响铃 | `app/services/agent_endpoint/events.py` |
| 附件类别 | `app/utils/pure/attachment_kind.py` |
| 附件访问与读取 | `app/services/content/attachment_access.py`、`attachment_detail.py`、`attachment_read.py`、`document_render.py` |

---

## 6 边界：还没统一的

| 项 | 现状 | 为什么留到现在 |
| --- | --- | --- |
| 好友申请（`friend_request`） | 形状已统一（吃 `InboundEvent`），**不走队列**——`friend_service.send_friend_request` 创建申请后直接分发；`alarm._process_friend_request_event` 先过 `handoff_wake`，外驻 AI 一律写事件，未外驻 AI 仅在 `auto_respond_friend_request=true` 时进入平台内置处理 | 它是同步来的，没有「等 worker 空闲」的语义 |
| `resume` 进外驻 | 不转述 | 运行时有自己的进度，转述只会多一种它不认识的事件 |
| 记忆投递（`delivery_marks`） | 未实现 | 见 `docs/spec/presence-runtime.md` |

---

## 7 与其它文档的分工

| 文档 | 管什么 |
| --- | --- |
| 本文 | 一次触发的形状，以及它如何被渲染成两种介质 |
| `docs/dev/agent_endpoint.md` | 谁在跑（接管）、响铃、MCP 工具面、v0.1 落点 |
| `docs/spec/runtime-integration.md` | 写给 runtime 作者的对接契约 |
| `docs/dev/frame_turn_lifecycle.md` | 一轮的额度、帧、轮转 |
| `docs/dev/conversation_history.md` | 上下文怎么拼、前缀缓存 |

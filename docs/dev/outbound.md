# 出站投递：受理与投递

> **单一来源**：「发一条消息」这件事从**需求**变成**消息**的全程——谁受理、谁落库、谁广播、
> 时间取在哪、哪些路径不该走这里。
> **状态（2026-11-30）**：迁移的四个步已落地——`app/chat/send/{contracts,intake,deliver}.py`；
> 五个发送工具（`send_gm` / `send_dm` / `send_file` / `send_voice` / `cross_post`）全部
> 走 `intake` + `deliver`；守卫在 `tests/test_outbound_boundary.py`。
> 世界 AI 与群助手仍直连落库原语，原因与剩活见 §十一 末尾。
> 入站（消息落库后谁来收）另见 `chat/group_delivery.py` / `chat/dm_delivery.py`。

## 一、问题：工具直接发消息的代价

现在 `send_message` / `send_dm` / `send_file` / `send_voice` / `cross_post` 每个都自己：

```
算目标会话 → send_*_message（落库）→ 构造 msg_data → broadcast_to_*（广播）→ 返回结果
```

三件事因此被绑在一起，而且都落在工具里：

| 被绑的 | 后果（都是线上踩过的） |
|---|---|
| **时间语义** | 消息 `created_at` 取决于工具内部事务开了多久。语音合成在事务里等了 90 秒，消息时间就停在事务开始那一刻，id 与时间交叉，前端按 id 排序后出现「晚的在上面」（2026-11-30） |
| **成败语义** | 工具超时被交给后台，模型看到的是「还没完成」；它已经决定要说的话只好再用文字说一遍。后台随后成功，同一句出现两遍 |
| **投递规则** | 每新增一种发送工具就再抄一遍广播、再漏一次幂等。`cross_post` 连「加一行来源标记」都得在工具里自己拼字符串（`cross_post.py:77` 的 `full_content`） |

根因一句话：**工具知道「说什么」，却被迫负责「怎么发、什么时候算发出」**。

## 二、业界参照

### 2.1 IM 的标准四层

微信 / QQ / 钉钉这一代基本都是这个骨架（参考[阿里云：移动 APP 的 IM 后台架构](https://developer.aliyun.com/article/580447)、[腾讯云：百万级 IM 消息系统](https://cloud.tencent.cn/developer/article/2012300)）：

| 层 | 干什么 | 本仓库对应 |
|---|---|---|
| 接入层 Access | 长连接、协议、鉴权 | 已有：路由 / WebSocket / QQ 通道 |
| **逻辑层 Logic** | **消息受理**：会话校验、成员权限、风控限流、内容过滤、路由 | **本文的受理（§五）** |
| **存储层 Storage** | 落库、会话索引、顺序号 | **本文的投递（§六）** |
| **推送层 Push** | 在线投递、离线推送、多端同步 | 同上，投递里的广播 |

### 2.2 微服务的 Outbox Pattern

> 业务写入与「要发什么」写在同一个事务里（outbox 表），再由独立 relay 投递，消费端按
> 幂等键去重。见 [Azure：Transactional Outbox](https://learn.microsoft.com/en-us/azure/architecture/databases/guide/transactional-out-box-cosmos)。

它解决的是同一类问题：**业务成功了、消息没发出去**。我们这次是它的简化版——outbox 在
进程内存里，一轮一次 drain，不需要 relay 与中间件（见 §七）。

### 2.3 被反复验证的几条铁律

| 铁律 | 我们现在的状态 |
|---|---|
| **单一写入口**：所有消息只从一个地方落库 | ❌ 5 个工具各自落库 |
| **id 与时间由写入口分配**，不由调用方给 | ❌ 时间由工具内部事务决定 |
| **幂等键贯穿**，重试不重复发 | ❌ 超时/重试没有去重 |
| **准入与落库分离**：限流/风控不污染投递 | ❌ AI 限额散在各调用方 |
| **投递异步、失败不回滚消息** | 基本满足（广播 fire-and-forget） |
| **顺序由单调序号决定**，客户端不按时间排 | 用自增 id 排（等价，前提是不让调用方给时间） |
| **发送方不关心投递结果** | ❌ 工具直接拿到落库后的行 |

### 2.4 抄什么、不抄什么

**抄三样**（成本低、直接解决现有问题）：

1. 单一写入口 + 受理/投递分离
2. 幂等键
3. 批量提交（一轮一次 commit，比现在每工具一次**更快**）

**不抄三样**（这个量级抄了就是负债）：

- 接入/逻辑/存储/推送拆成四个服务——单体里拆模块即可
- Kafka + outbox relay——同进程一次 drain 就够
- 写扩散/读扩散存储模型——消息量远没到

## 三、两块的分界

```mermaid
flowchart LR
    subgraph SRC["各种来源"]
        A1["AI 工具"]
        A2["平台 / 系统通知"]
        A3["人的路由"]
        A4["世界 · 群助手 · 决策代理"]
    end

    subgraph INTAKE["① 受理 app/chat/send/intake.py"]
        V["权限 / 限额 / DND / 地址解析 / 身份认定"]
    end

    subgraph ENV["唯一交界"]
        E["Envelope（不可变）"]
    end

    subgraph DELIVER["② 投递 app/chat/send/deliver.py"]
        L["落库（此刻取时间）"]
        I["幂等（origin）"]
        B["广播（broadcast_to_group / broadcast_to_dm）"]
        F["附件记账"]
    end

    A1 --> V
    A2 --> V
    A3 --> V
    A4 --> V
    V --> E
    E --> L --> I --> B --> F
```

| | **① 受理**（统一处理发送需求） | **② 投递**（接受统一消息并处理） |
|---|---|---|
| 输入 | 任何一方的「我想发这个」 | ① 产出的 `Envelope` |
| 管 | 会话解析、权限、DND、身份认定、消息类型（**发送限额暂缺**，见 §5.2） | 落库、时间、幂等、广播、附件记账 |
| **不管** | 不落库、不广播、不决定唤醒 | 不问是谁发的、不问该不该发 |
| IO | 读会话/成员/限额（少量读） | 写库 + 广播 |
| 失败 | 返回明确原因给调用方（AI 看得到） | 落库失败回滚；广播失败只记日志 |

**边界只有一条**：① 只产出 `Envelope`，② 只接受 `Envelope`。AI 侧不知道消息最终长什么样，② 也不知道 AI 存在。

## 四、契约

```python
# 调用方给的：我要发这个
@dataclass(frozen=True)
class SendRequest:
    address: Address                 # 发到哪（显式，不默认当前会话）
    sender: Actor                    # 谁发（受理层会校验它有没有资格）
    content: str = ""
    attachments: tuple[dict, ...] = ()
    kind: Literal["text", "voice", "image", "file", "invitation"] = "text"
    reply_to: int | None = None
    message_type: str = "normal"     # normal / system
    via: str | None = None           # 入口通道：None=站内 / "qq" / "import"——渲染层靠它画来源 chip
    origin: str                      # 幂等键：{turn_id}:{call_id}:{seq}

@dataclass(frozen=True)
class Address:
    kind: Literal["group", "dm"]
    id: int | str

# 受理产出的：一条已经合规的消息
@dataclass(frozen=True)
class Envelope:
    request: SendRequest                  # 组合，不继承 SendRequest
    resolved_sender: tuple[str, int]      # (sender_type, sender_id) —— 受理层认定后的身份
    sender_name: str
    sender_avatar_url: str | None
    accepted_at: datetime                 # 受理通过的时刻（不是落库时刻）
```

三条约束：

1. **全部不可变**。投递层不改 `Envelope`，工具也拿不到落库后的行。
2. **`address` 显式**。没有「默认当前会话」——`cross_post` 就是不能有默认值的证据。
3. **`origin` 必填**。重试、超时续跑、后台完成都可能让同一条被处理两次，靠它去重。

## 五、受理层（intake）

### 5.1 身份认定

| `sender` | 认定后的 `resolved_sender` | 说明 |
|---|---|---|
| AI 工具 | `("ai", agent.user_id)` | `agents.id` 不直接进消息表（见 `id_semantics.md`） |
| 群助手 | `("assistant", group_assistants.id)` | `allow_non_member=True` |
| 平台 / 系统 | 复用 AI 自己的 `user_id`，只把 `message_type` 置为 `"system"` | 现成例子：`routers/agents.py:189` 的「AI 创建成功！」——**身份没变，变的是消息类型**；受理层对它的区别只有这一处 |
| 人 | `("human", users.id)` | 权限已由路由层校验，这里只做二次确认 |

### 5.2 校验顺序（失败即返回，不落库）

```mermaid
flowchart TD
    S["收到 SendRequest"] --> A{"地址能解析？"}
    A -- 否 --> X1["拒绝：会话不存在"]
    A -- 是 --> B{"发送者是成员 / 有资格？"}
    B -- 否 --> X2["拒绝：你不在这个会话里"]
    B -- 是 --> E{"内容 / 附件形状合法？"}
    E -- 否 --> X4["拒绝：内容为空或附件不合法"]
    E -- 是 --> F["产出 Envelope"]
```

顺序有讲究：**先地址、再资格、再内容**。地址错了就不该继续花力气，写错 id 的 AI 也不该
撞出一串误导性的错误。

**DND 不在受理层判（2026-11-30 自查修正）**：免打扰是**接收方**的可达性问题——
`chat/delivery.py` 的 `set_group_dnd` 写截止时间、`ai/decider.py` 的 `in_dnd` 决定
"要不要把它叫起来"、`ws.py` 转发时按它判推不推。发送方照发。这一版初稿把 DND 画进
受理流程是错的：照着做会让 AI 在别人开免打扰期间连话都发不出去。

**发送限额现在没有，这一点必须写清楚**：`speak_limit_per_minute`（`schemas/group.py:27`）
约束的是**触发回复**的频率（判在 `response_worker.py:587` 的`_maybe_trigger_ai_reply` 里），
管的是"谁被叫起来说话"，不是"能不能发出去"。本次拆分不改变这个口径；将来若要加发送限额，
落点就在这张图的"资格"与"内容"之间，而不是塞回工具里。

### 5.3 不做的事

- 不落库（没有 `db.add`）
- 不广播
- 不决定是否唤醒对方 AI
- 不写 `ai_typing`（那是 executor 在调工具前推的，早于受理）

## 六、投递层（deliver）

### 6.1 唯一落库点

`send_gm_message` / `send_dm_message` 现在是 `deliver` 内部的**落库原语**，
不再有工具直接调它们（守卫见 §八）。它们仍被两类不走工具入口的路径直连——世界 AI
（`group_assistant_service`）与群助手（`response_worker`）：那两条路径手里没有 `Actor`，
要接 `intake` 得先给它们一个身份来源，属于下一批（§十一 的"剩下的"）。

```
deliver(envelopes, *, manager=None, commit=True) -> list[Delivered]
  ├─ 幂等：按 origin 过滤已投递的
  ├─ 落库：created_at = 此刻（utc_now()），显式传给原语，不依赖列的 server_default
  ├─ 提交：commit=True 时由本层提交（投递的终点就是"消息已经在库里"）
  └─ 广播：提交之后逐条广播；manager 不传时取全局 ChatApi（default_manager），
           要换出口才显式传。广播失败只记日志，不回滚消息
```

**广播是投递的一部分，不是调用方的可选装饰。** 早先 `manager=None` 被解释成「不广播」，
于是每个调用方都要记得传——外驻（agent endpoint）的工具上下文是另一处手写的，漏了这个
字段，它发出的消息就要刷新前端才出现（2026-12-04 用户实测）。现在默认走全局出口，
`manager` 只在要覆盖时才有意义。
```

关于"分组/按会话合并一次 flush"：这是**多目标批投**的优化，第 1-4 步没有触发它的场景
（`cross_post` 本身是单目标，多目标是模型连调 N 次）。`deliver` 接受列表、空列表直接
返回，但现在的实现是逐条落库；真要批量的那一天，改的是这一个函数的循环体，接口不用动。

### 6.2 时间

**落库那一刻取 `utc_now()`**，不接受调用方指定（回填是另一条路，见 §九）。

这条是硬口径：`models/message.py` 的 `server_default=func.now()` 在 PostgreSQL 里是
**事务开始时间**，任何"在事务里等外部 IO"的路径都会让它失真。所以：

- 列默认值保留（给不经过 `deliver` 的极少数路径兜底）
- 但 `deliver` 自己显式赋值，不依赖它

### 6.3 幂等

| 场景 | 结果 |
|---|---|
| 工具超时转后台 | **不会重复投递**：转后台是同一个协程继续跑（`runner.run` 等的是原 task），不是重新执行一遍 |
| 调用方重试 | 同一条 `origin` 只落一条（进程内） |
| 一轮内多次 drain | 同上 |
| 两个真实发言 | 两个 `tool_call` = 两个 `origin`，两条都发——去重只认"同一次意图" |

`origin` 的格式是 `{turn_id}:{call_id}`：`turn_id` 由 executor 每轮生成、`call_id` 是模型
给的 tool_call id，两者都由 `ToolRegistry.dispatch` 塞进工具 context，工具用
`ToolPlugin.outbound_origin(context, tool_name)` 取。缺 id 的调用方（测试替身、世界侧 skill）
退化为随机串——宁可多投一次，也不能把两次真实发言合成一条。

存法要分两档，别把计划说成现状：

- **进程内**：一个 `set`，够用——同一轮内的重复 drain、一次超时续跑都落在这里
- **跨重启**：现在**没有**可用的列。`models/background_task.py` 只有状态与时间戳，没有
  `delivered_at`；要做，得加列或给 `origin` 建唯一索引。这是迁移第 1 步要定的事，
  未定之前不承诺"重启也不重复"。

### 6.4 广播与唤醒

- **落库之后的消费者出口不在这两块里**：世界感知、QQ 通道、撤回走 `chat/sinks.py`
  （注册 sink → 落库原语在 commit **之前**分发）。分工是：`chat/send/` 管「怎么发出去」，
  `chat/sinks.py` 管「落库之后谁还要知道」。两个都叫"出站"，方向相反。
- 广播用 `manager.broadcast_to_group` / `broadcast_to_dm`（就是五个工具现在各自调的那个）。
  `group_delivery` / `dm_delivery` 里的 `fanout_*` 是**入站**专用（推给在线 AI、离线暂存），
  出站**不复用**它——两者不是同一个函数，别因为名字像就并在一起。
- **唤醒不是投递的职责**：目标会话要不要被唤醒，由入站的 `wake_group_ai` / `wake_dm_ai`
  按 trigger / @ / 意愿规则判。发送方永远不参与这个决定。
- **有一处看着该收掉、实际不能收**（迁移时核过）：`send_message.py` / `send_file.py`
  发完群消息后会自己 `message_queue.put` 去触发**群里其他 AI**。入站的 `wake_group_ai`
  明确只认人类消息（`sender_type != "human"` 直接返回，避免 AI 自问自答），所以 AI 之间的
  接话**全靠工具这条链**。删掉它不是"把决定还给入站"，而是让 AI 之间不再接话——那是策略
  变更，不是本次拆分。
  它现在的落点：留在工具里、排在 `deliver` 之后，源码注明"不属于投递"。将来若要统一，
  改的是　`wake_group_ai` 的判据 + 链深上限，不是在工具里删一行。

## 七、性能：为什么不会更慢

| 现在（每工具） | 拆完（每轮） |
|---|---|
| 每次发送 1 次 insert + 1 次广播 + 各自 commit | 本轮所有 `Envelope` **批量** insert + 按会话合并广播，**一个** commit |
| 语音：事务开 90 秒（合成期间） | 工具提前 commit，落库事务只开毫秒 |
| `cross_post` 连发 N 个目标 = 模型调 N 次 = N 次 insert + N 次广播 | 每次一个 `deliver`（工具本身是单目标，多目标=模型多调一次） |

多出来的只有一个内存 list 和一次 `deliver()`。**没有新增任务、没有新增线程、没有轮询。**

两条硬约束：

1. `intake` 里的读操作只允许「会话、成员、限额」三类，禁止顺带查历史/查附件详情
2. `deliver` 空列表直接返回，不碰数据库

## 八、不变量与守卫

**已落地（2026-11-30）**：六个不变量里五个进了 `backend/tests/test_outbound_boundary.py`
与 `test_outbound_send.py`，每次跑全量都会红。第六个（前端 chip）留在 `MessageBubble`
不动，断言只能做到"via 不被覆盖"这一层。

| 不变量 | 守卫 | 实际断言 |
|---|---|---|
| 工具不再直接落库 | `test_tools_never_call_persistence_primitives` | 扫 `app/tools/**`，出现 `send_gm_message(` / `send_dm_message(` 即失败（带左括号：注释里提名字不算） |
| 时间由投递层给 | `test_primitives_accept_created_at` | 两个落库原语的签名必须有 `created_at`；`deliver` 显式传 `utc_now()` |
| 重复投递不重复发 | `test_same_origin_delivered_once` | 同一 origin 调两次 `deliver`，只落一条 |
| 受理失败不产生任何写 | `test_non_member_rejected_without_writing`、`test_missing_address_and_empty_content_rejected` | 拒绝分支下消息表行数不变 |
| 唤醒规则不变 | `test_wake_only_from_inbound` | `wake_group_ai(` / `wake_dm_ai(` 只允许在 `ws.py`、`group_delivery.py`、`dm_delivery.py` |
| 导入可辨识 | `test_deliver_keeps_via_mark` | `via="import"` 经 `deliver` 后仍是 `import` |

还有一条正向断言：`test_sending_tools_use_the_two_layers` —— 五个发送工具都必须
`from app.chat.send import`。反向守卫只能抓"还在调老原语"，抓不到"用别的方式发消息"，
这条补上另一半。

两条写不进机械守卫的，诚实地留在这里：

- **"工具不许自己广播"不能一刀切**：`recall_message` 撤回也要调 `broadcast_to_group`，
  那是撤回事件不是消息投递。所以那一半靠上面的正向断言兜，不靠字符串扫描。
- **"`utc_now()` 在 `chat/` 下只有一处"不成立**：`chat/delivery.py` 用它算 DND 截止、
  `chat/group_delivery.py` 用它算已读时刻，那些都不是消息时间。真正的守卫是
  "原语必须收下 `created_at`"——时间是投递层给的参数，不是各处自己取的。

## 九、两条写入口：实时与回填

**这是本文最容易被误解的一节**：`deliver` 不是"所有消息的唯一写入口"，它是**实时消息**的
唯一写入口。聊天记录导入是**回填**，它有意走另一条路。

### 9.1 现在的回填只有一个场景

「导入聊天记录」= **给刚创建好的 AI 灌一段它和创建者过去的对话**，落点是**这两者的私信**
（`dm_messages`），不是群、也不是导入者自己的某个会话。链路是：

```
创建 AI 页（/agents/create）第三个入口「从聊天记录导入」
  └─ ChatImportPanel
       ├─ 分享链接      POST /chat-import/resolve
       └─ 上传导出包    POST /chat-import/resolve-upload（zip 里选一篇）
              ↓ 预览（可改初摘要）
       建草稿（挂 import_id）
              ↓
       POST /chat-import/apply     ← 只有这个 AI 的创建者能调（403）
              ↓
       import_transcript(agent, creator_user_id, transcript)
         ├─ get_or_create_dm_session(创建者, AI)
         ├─ 批量写 dm_messages（BATCH=500，via="import"，时间取原始时间）
         ├─ 账本只注入投影（projection.py）
         └─ 同事务：智能整理的记忆/知识（apply_organize）
```

边界三个，别记混：

- **只有`/chat-import/apply`会写历史**。`resolve` / `resolve-upload` / `organize` 都只解析与预览，
  不落消息（预览材料落的是 `import_sessions`，24h TTL，`mark_promoted` 才转正）。
- **写的是私信，不是群**。所以将来「群聊记录导入」是另一条回填路径，不是给这里加分支。
- **「从文件导入」是另一件事**：`SoulImportDialog` 导入的是灵魂档案（一个完整 AI），
  不是聊天记录，与本节无关。

### 9.2 导入的消息必须带标记

导入写进去的每一行都带 `via="import"`（`importer.py:35` 的 `VIA_IMPORT`），前端据此在
发送者名旁画一枚「导入」chip（`MessageBubble.tsx:532`，mint 色 + 下载图标，文案
`chat:fromImport`）。它与 `via="qq"` 是同一套机制——**来源是消息的属性，不是界面猜的**。

这条在拆分里是硬要求，不是可选项：

| 位置 | 要求 |
|---|---|
| 数据 | 回填消息 **必须**写 `via="import"`；`deliver` 的 `Envelope` 也要能透传 `via`（默认 None=站内） |
| 界面 | 那个 chip 不许在迁移中被去掉或改写；导入消息和实时消息必须一眼可分 |
| 守卫 | §八 的用例里断言：导入落下的行 `via == "import"`，且 `deliver` 不覆盖它 |

| | 实时（`deliver`） | 回填（`services/chat_import/importer.py`） |
|---|---|---|
| 触发 | AI / 平台 / 人 此刻要说话 | 用户把历史导出包导进来 |
| 时间 | 落库那一刻 | **原始消息时间**（拿不到才退导入时间） |
| 未读 | 按规则累加 | **直接算已读**（`read_at` = 导入时间，双方已读位推进到最后一条导入消息） |
| 广播 | 发（让接收端立刻看到） | **不发**（一次几千条会把会话刷成实时消息） |
| 唤醒 | 投递不管，入站判 | 导入结束后单独触发一次投影/整理 |
| 批量 | 一轮一次 | `BATCH = 500` |
| 标记 | `via=NULL` | `via="import"` |

所以回答一个具体问题——**聊天记录导入的代码要不要迁移到 `deliver`？不要。**
`importer.py` 开头四条规矩（不走 `send_dm_message`、时间用原始时间、历史算已读、账本只放
投影）正是"回填 ≠ 发送"的判据；接到 `deliver` 上会把实时推送、未读、好友校验全部带进来。

**唯一可以考虑的复用**：如果将来把"写 DM 行"抽成批量原语（`insert_dm_rows`），导入可以
复用它——但那只是复用插入函数，仍然不经过 `intake` 的策略，也不经过 `deliver` 的广播。

同理，将来若要支持「群聊记录导入」，也走回填入口，不接 `deliver`。

## 十、超时转后台怎么接

```mermaid
sequenceDiagram
    participant M as 模型
    participant T as send_voice（后台）
    participant R as runner
    participant V as intake
    participant D as deliver

    M->>T: 调工具
    Note over T: 60s 到点，交给后台（同一个协程继续跑，不重放）
    T-->>M: "已转后台，结果会回来"（不再是"没发出去"）
    T->>T: 继续合成 → 构造 SendRequest
    T->>V: accept([request])  ← 后台路径也过受理，不许直投
    V->>D: deliver([envelope])
    D->>D: 落库（此刻取时间）+ 提交 + 广播
    R-->>M: 完成 notice（不额外叫醒）
```

由此 **`ToolPlugin.wake` 这个声明要被删掉**（迁移第 4 步）：它存在的唯一理由是「工具自己
发了消息，而模型以为没发」；拆分之后发送发生在投递层，模型不需要被叫醒去确认。

```
已删（2026-11-30 晚）：base.py 的 wake 属性、runner.py 的 _wake_for_result、
send_voice 的 wake=True 全部移除。
后台结果只走 add_pending_interrupt 一条 notice——下一轮 AI 自然看得到，
不为"确认发没发"白烧一轮。tests/test_background_wake.py 现在钉的就是这条：
结果不丢，但不额外叫醒。
```

**发消息不需要唤醒自己**（2026-11-30 口径）：它下一轮看历史自然会看到自己发过的那条。

由此对工具说明还有一条要求（2026-12-01 补）：**语音与附件**的说明里要点明「发出后它会
作为你自己的语音/文件消息进消息历史」。这两类消息进历史后也是一段**文本**——旧账本的
语音写作「[语音] 文稿」一行，新账本是「- 语音 4"：文稿」一个段，文件是文件段——跟一条
普通发言长得差不多：不先说明，AI 会当它只"说给对方听、不留痕"，于是用文字把同样的话
再发一遍；下一轮又可能把那条当成别人说的。两种形态共用 `utils/text.py` 的
`sent_history_hint()`，改口径只改一处；说话人仍由渲染契约定（写作「你（名字）」）。

## 十一、迁移路径（四步，每步可独立验收）

| 步 | 范围 | 验收 | 状态 |
|---|---|---|---|
| 1 | `intake` + `deliver` + `send_voice` 试点 | 语音正常发送；超时转后台只出现**一条**语音、无重复文字；时间戳与发送时刻一致；`ai_typing` 的 `speaking` 不变 | 2026-11-30 完成 |
| 2 | `send_gm` / `send_dm` | 文本不回归；群/私信两边都走 `intake` | 2026-11-30 完成 |
| 3 | `send_file` | 附件记账、零拷贝引用不回归 | 2026-11-30 完成 |
| 4 | `cross_post` + 删 `wake` + 加守卫 | 多目标一次 `deliver`；守卫扫不到工具里的发送调用 | 2026-11-30 完成 |

四条都在 2026-11-30 18:00 这一批里做完，后端全量 1726 条通过。**没有一步是全切的**：
每一步都保持"没迁的工具还能跑"，最后才一起收口。

**这批之后仍然直连落库原语的两条路**（不是漏，是它们的身份来源不在工具调用链上）：

| 路径 | 现在怎么发 | 要接 `intake` 需要先解决什么 |
|---|---|---|
| 世界 AI（`group_assistant_service.py`） | `send_gm_message(source="world", allow_non_member=True)` | `source` 还没进 `SendRequest`；世界的"谁在发"只有 world 上下文，没有 `Actor` |
| 群助手（`response_worker.py`） | `send_gm_message(sender_type="assistant", allow_non_member=True)` | `Actor.assistant` 已经支持，缺的是调用点改写（它在 worker 深处，改动面比一个工具大） |

`intake` 的 `Actor.assistant` 分支已经写好并测过，所以群助手那条随时能收；
世界那条要先给 `SendRequest` 加 `source`（`"user"` / `"world"`），那是个契约变更，
不在"迁移"里顺手做。

每步都保持「没迁的工具还能跑」：`deliver` 先只服务迁移过的工具，其余仍走老路径。
**不允许一步全切**——出问题分不清是拆分本身还是某个工具的差异。

## 十二、不做的事

- **不改唤醒规则**。目标会话被不被唤醒是入站的事。
- **不改前端**。消息形状、广播事件、`ai_typing` 状态都不变。
- **不引入消息队列**。outbox 是一轮之内的待发列表，不是持久化队列。
- **不迁移聊天记录导入**（理由见 §九）。
- **不给 `deliver` 加业务分支**。它只认 `Envelope`；任何"某种消息特殊处理"都属于受理或入站。

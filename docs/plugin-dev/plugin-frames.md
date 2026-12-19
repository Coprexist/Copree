# 插件帧（plugin frames）

> 版本：v1
> 契约来源：`app/services/plugin/frames.py`，经 `app/services/plugin/api.py` 导出
> 帧本身（存储 / 运行链 / 执行窗口）：[帧、锁与重建点](../dev/frame_lifecycle.md)、[状态链](../dev/state_chain.md)

## 目录

1. [定义](#1-定义)
2. [三条边界](#2-三条边界)
3. [manifest 声明](#3-manifest-声明)
4. [接口](#4-接口)
    - [4.1 运行期身份](#4-1-运行期身份)
5. [语义](#5-语义)
    - [5.1 帧预算（调用次数与额度）](#5-1-帧预算-调用次数与额度)
    - [5.2 进帧钩子（on_frame_enter）](#5-2-进帧钩子-on_frame_enter)
6. [不能做](#6-不能做)
7. [示例](#7-示例)
8. [帧的管理职责](#8-帧的管理职责)
9. [与环境上报的区别](#9-与环境上报的区别)

## 1. 定义

帧是标识「AI 当前所处状态」的身份容器：账本按帧的 `context_ref` 读取，提示词前缀、工具白名单与
环境快照都挂在帧上。**帧归 AI 所有**，不作为插件的私有容器。

AI 可自行管理这些帧：`list_states` 查看全量，`enter_state` / `pop_state` 进出，`close_state` 关闭，
`finish_frame` 注销。插件额外提供的路径是**代建**：AI 执行插件任务时（例如观看一条视频），
插件代为创建状态帧并写入内容，免去 AI 自行拼接参数。创建出的帧照常进入 AI 的状态链，
AI 可随时接管；`leave_frame` 只是插件代为收尾的一种方式，不是唯一出口。

帧的机制不由插件管理：链、容量、锁与账本仍只由 `state_stack_service` 写入。

此前只有平台工具与内部服务能创建帧（`push_state` / `ensure_active_frame` / 世界帧），
插件为 AI 创建帧只能修改平台内部实现。本契约提供该入口。

## 2. 三条边界

1. **命名空间**：`context_ref` 必须以 `<plugin_id>:` 开头。`group:` / `dm:` / `world:` 是平台与 AI
   自身的帧（一段会话一帧），插件不代建也不修改；插件只代建「自己这件事」的帧。
2. **先声明**：帧类型写入 `plugin.json` 的 `frames` 段。未声明的类型无法创建（`FrameError`）。
3. **平台落地**：创建、修改与结束均转交 `state_stack_service`，`_save` 仍是帧的唯一写入点。

## 3. manifest 声明

```json
{
  "id": "notes",
  "frames": {
    "notes_reading": {
      "title": "读笔记",
      "title_en": "Reading notes",
      "title_ja": "ノートを読む",
      "tools": ["notes_open", "notes_search", "pop_state"]
    }
  }
}
```

| 字段 | 说明 |
|---|---|
| 键（`notes_reading`） | 帧类型名，`^[a-z][a-z0-9_]{0,39}$`；同时作为日志与前端状态列表中的标识 |
| `title` / `title_en` / `title_ja` | 显示名，缺省回落到类型名 |
| `tools` | 建帧时写进 `frame["tools"]`；`frame_tool_gate` 按它隔离工具（世界帧使用同一机制） |
| `skills` | 可选，写进 `frame["skills"]`，同样参与隔离 |

类型名不合法或声明不是对象的条目会被忽略，并记录一条 warning；manifest 由人工编写，静默丢弃比报错更难排查。

**白名单内容**：只放该帧「这件事本身」所需的工具。

- 不放入跨场景出口：`send_gm` / `send_dm` 属于群聊 / 私信；帧是「当前只做这件事」的隔离，
  混入此类工具会使 AI 分心，且额度会记到另一段对话上；
- 需要提供**「这一轮到此为止」的出口**（`end_turn`）：缺少它时，模型想要停止只能继续空转，
  或被迫用 `finish_frame` 关闭帧。2026-11-06 线上曾发生：B 站帧中没有 `end_turn`，
  模型尝试 `send_gm` / `pop_state` / `end_turn` 均被拒绝，七轮调用全部落空；
- `pop_state` / `finish_frame` 这类「离开帧」的出口同样需要保留；进入后无法退出比不提供工具更糟。

## 4. 接口

| 接口 | 作用 |
|---|---|
| `api.enter_frame(db, agent, *, context_ref, type="", label="", why="", doing="", todo="", plan="", switch=True)` | 进帧，返回帧记录（含 `id`） |
| `api.update_frame(db, agent, frame_id, **fields)` | 改文本字段：`label` / `why` / `doing` / `todo` / `plan` / `journal` |
| `api.leave_frame(db, agent, frame_id="")` | 结束帧（`status=ended`，记录保留）；`frame_id` 为空时关闭当前帧，且必须为自己创建的帧 |
| `api.list_frames(db, agent, type="")` | 列出本插件创建过的帧（含已结束），可按类型筛选 |
| `api.declared_frames(plugin_id)` | 读 manifest 声明（调试 / 自检用） |

事务约定与 `api.report_notice` 一致：**函数只写不提交**，调用方自行 `await db.commit()`。

`agent` 是模型对象（`app.models.agent.Agent`），不是 `agent_id`；与其他插件公共接口一致。

### 4.1 运行期身份

插件身份（`api.get_current_plugin()`）在三种时机有值：模块加载期、**工具执行时**与**服务生命周期**
（`start` / `stop` / `get_status` / `environment`）调用时。后两种由平台在调用点用
`api.plugin_context(...)` 包裹（模块级全局变量在并发下会互相干扰，因此实现使用 `ContextVar`）。

因此，插件的工具与服务中**直接**调用 `api.enter_frame` 即可，无需自行传入插件 id；
在这些上下文之外调用会得到 `FrameError`。

## 5. 语义

- **身份是 `context_ref`**：同一段插件会话始终只有一帧，帧 `id` 稳定。插件可将其存入自身的表
  作为长期指针（与闹钟记录帧 id 同理）。
- **再次进入即复活**：即使该帧已 `ended`，再次以同一 `context_ref` 调用 `enter_frame` 会复活该帧并就地
  更新本次传入的内容，不会创建第二条。
- **`switch=False`**：只创建一条休眠帧（进入历史区），当前帧不变，用于预建或预热。
- **白名单每次重写**：`enter_frame` 每次都按声明重新写入 `tools` / `skills`，声明修改后立即生效，
  不会保留旧清单。
- **`leave_frame` 不等于删除**：结束仅表示退出状态链。删除帧只能由 AI 自身的 `finish_frame` 触发
  （平台不替 AI 判断「该帧已无用」）。

### 5.1 帧预算（调用次数与额度）

帧以「持续」为用途，预算与普通对话分开计算。**「一次」= 一次 LLM API 调用**；普通对话一轮的
调用次数由 AI 设置（`agents.max_tool_rounds`，默认 6）决定，插件帧使用以下配置键：

| 配置键 | 含义 | 默认 |
|---|---|---|
| `frame_round_limit` | 一轮（一次唤醒）最多调用次数 | 50 |
| `frame_hour_limit` | 每小时最多调用次数（0 = 不限） | 0 |
| `frame_day_limit` | 每天最多调用次数（0 = 不限，按展示时区换天） | 0 |
| `frame_session_minutes` | **建议**单次持续时间（0 = 不提）。仅写入预算行，平台不据此中断 | 视插件 |

- 次数按固定桶累计：小时整点换桶，天按展示时区换天。不使用定时任务，重启或停机不丢失计数
  （`app/utils/pure/frame_usage.py`）。
- **每轮都复述**：状态摘要中增加一行 `预算: 本轮上限 50 次 · 这一小时 3/20 次 · 今天 8/100 次 · token 已用 42%`
  （`format_state_stack_summary` 的 `budget_line`，由 `frame_budget.describe` 计算）。值为 0 即不限的档位不显示，
  普通对话帧没有该行。
- 用量达到 80% 时向帧自身的账本投递一条通知（`report_notice`），告知 AI 剩余额度；额度用满后不再开始
  新一轮（中途也会停止，见 `executor` 的 `frame_budget_check`）。
- **token 额度**复用通道机制（`services/channel/token_quota.py`）：插件在 `config_schema` 中
  声明 `quota_meter_mode` / `quota_limit_tokens` / `quota_reset_*`，进入帧时将设置传给平台
  （`QuotaGate` 同款 `policy_from_config`）；帧的每一轮消耗记在 `context_ref` 上，卡片中的
  「对话额度」可查看用量并单独重置。
- 判定「这是插件帧」需要同时满足两个条件：`context_ref` 前缀是插件 id，**且**帧类型在该插件的
  `frames` 段中声明过（`frame_budget.plugin_of`）。只看前缀会把 `group:` / `dm:` / `world:`
  也当作插件帧，而这些恰好占绝大多数轮次；误判等于同时修改普通对话的轮次上限与通道记账。
- 预算由平台按 `context_ref` 实时读取实例配置（`agent-<id>`）：插件无需把预算复制到平台表。

### 5.2 进帧钩子（`on_frame_enter`）

帧被切入之后，平台调用一次所属插件的 `on_frame_enter(db, agent, frame)`（可选）：

- 唯一用途：把**插件侧**的新消息读入帧的账本（B 站插件的「收件箱」即采用此方式）。
- 属于**注入**，不是唤醒：平台不因它开启新轮；是否查看、是否回复由 AI 根据上下文决定。
- 设有超时（8 秒）与异常兜底：钩子失败或超时仅记录日志，进帧照常成功；游标仅在成功时推进。
- 钩子无法获知帧由谁切入；其收到的是落定后的帧，不得在其中修改身份字段。

## 6. 不能做

- 创建 `group:` / `dm:` / `world:` 帧或修改其他插件的帧 → `api.FrameError`；
- 修改身份字段（`type` / `context_ref` / `status`）：`update_frame` 只接受文本字段；更换类型需先
  `leave_frame` 再 `enter_frame`；
- 在插件加载上下文之外调用：`api.set_current_plugin` 未设置时直接返回 `FrameError`。

## 7. 示例

```python
from app.database import async_session
from app.services.plugin import api

async with async_session() as db:
    frame = await api.enter_frame(
        db, agent,
        context_ref=f"notes:reading:{note_id}", type="notes_reading",
        label=f"读《{title}》", doing="读到第 3 章",
    )
    await db.commit()

# 之后（同一帧，id 不变）
async with async_session() as db:
    await api.update_frame(db, agent, frame["id"], doing="读到第 5 章")
    await db.commit()
```

## 8. 帧的管理职责

| 角色 | 权限与行为 |
|---|---|
| AI（自己的工具） | `list_states` 查看（含插件创建的帧）、`enter_state` 进入（将插件帧拉到链尾、原帧挂起）、`pop_state` 退出 / 换帧、`close_state` 按 id 关闭、`finish_frame` 注销 |
| 插件 | `enter_frame` 代建 / 复活、`update_frame` 代写文本、`leave_frame` 代收；无法查看或操作其他插件的帧 |
| 平台 | 链、容量、锁、账本、环境快照；插件帧无特殊处理 |

因此「AI 在看视频」这类帧存在时，AI 可以自行调用 `close_state` 结束它；插件负责正确创建帧并写入进度，不独占该帧。

## 9. 与环境上报的区别

[环境上报](./environment-api.md) 上报「该会话当前的环境」，写入帧的 `env_locked` /
`env_notified`，由**平台判定变化并投递通知**，插件不持有。插件帧是插件**自行创建的身份**，
内容归插件所有。两者都落在帧上：前者是平台字段，后者是插件的容器。

# 世界工具插件开发（World Tool Plugin）

> 读者：为群视界添加工具的开发者与社区贡献者。
> 核心约定：**一个工具一个文件，新增工具无需修改任何清单**；注册表在导入时校验契约，缺少必需成员即注册失败。

---

## 目录

1. [快速上手](#1-快速上手)
2. [契约（缺少必需成员无法注册）](#2-契约-缺少必需成员无法注册)
3. [注册流程与失败行为](#3-注册流程与失败行为)
4. [性能](#4-性能)
5. [外部工具目录](#5-外部工具目录)
6. [工具变更与通知](#6-工具变更与通知)
    - [6.1 修改工具后 AI 的感知时机（版本式）](#6-1-修改工具后-ai-的感知时机-版本式)
    - [6.2 通知内容配置（世界配置 tool_notice）](#6-2-通知内容配置-世界配置-tool_notice)
7. [自测](#7-自测)

## 1. 快速上手

```
backend/app/tools/world/
├── base.py            # 插件基类 + 注册中心（框架件，不是工具）
├── shared.py          # 多个工具共用的东西（参数解析、群 id 解析、两段式下载）
├── _template.py       # 复制这个文件开新工具（下划线开头不会被加载）
├── file_read.py       # 一个工具一个文件
├── file_write.py
└── ...
```

将 `_template.py` 复制为 `my_tool.py`，修改类名与 `name`，重写 `execute` / `summary`。
无需注册，无需修改 `__init__.py`，无需修改任何 schema 清单。
`app/tools/__init__.py` 扫描整个 `app/tools/` 目录并导入每个模块，
`WorldToolPlugin` 的子类在**定义时自注册**。

## 2. 契约（缺少必需成员无法注册）

| 成员 | 必填 | 说明 |
|---|---|---|
| `name` | 是 | 工具名，也是 LLM 的 function name；文件名与它保持一致 |
| `label` | 是 | 卡片标题的中文名，如「读文件」 |
| `segment` | 是 | 分组：`file` / `group` / `memory` / `net` / `world` / `self` / `approval`（审批与协作） |
| `description` | 是 | 面向 LLM 的说明：工具用途与适用场景 |
| `parameters` | 是 | JSON Schema 的 properties；无参数写 `{}` |
| `required` | 是 | 必填参数名列表；无必填参数时写 `[]` |
| `exposed` | 否 | `False` 表示仅由斜杠命令调用，不发送给 LLM |
| `execute(ctx)` | 是 | 返回 dict，成功带 `success=True`；失败带 `error` |
| `summary(result)` | 是 | **卡片折叠时显示的单行文本**：执行内容与结果 |
| `detail(args, result)` | 否 | 展开卡片后的详细说明；默认渲染「参数 + 结果」。随消息落库（`tool_detail` 列），刷新后仍可展开 |

**强制 `summary` 的原因**：缺少 `summary` 时，卡片只显示无信息量的兜底文案，
用户无法得知执行内容。注册表在类定义时检查，缺少时直接抛出 `TypeError`，
工具作者在导入阶段即可发现。

`execute` 接收的 `ctx`（`WorldToolContext`）：

| 字段 | 说明 |
|---|---|
| `ctx.args` | 已解析的参数 dict（**入口只解析一次**，不要再次调用 `json.loads`） |
| `ctx.arguments` | 原始 JSON 字符串（仅少数需要原样字符串的场景） |
| `ctx.world` | 当前世界（World 模型，`ctx.world.id` 为世界号） |
| `ctx.world_repo` | 世界仓储；数据库读写通过它完成，不要自行创建 session |
| `ctx.turn_state` | 本轮对话的可变状态（去重表、建议问题等），可为 `None` |
| `ctx.progress(note)` | 耗时工具的分阶段进度，前端原地更新同一张卡片 |

## 3. 注册流程与失败行为

```
app.tools 导入
  └─ _discover_tools()     扫描 app/tools/**/*.py → importlib 导入
       └─ app.tools.world.<你的工具> 导入
            └─ class MyTool(WorldToolPlugin) 定义 → WorldToolRegistry.register()
                 ├─ 校验 label / segment / description / summary  → 不合格抛 TypeError
                 └─ 通过：进表，定义列表缓存失效
```

- 导入失败的模块**只记录一条 warning**，不影响启动（社区插件容错）；内置工具漏注册会被 CI 拦截：
  `tests/test_world_tool_summaries.py` 断言「发给 LLM 的工具集合 == 已实现插件集合」。
- 缺少 `summary` 或 `label` 的类会在注册时报错：

  ```
  世界工具 my_tool 必须实现 summary()（卡片那一行显示什么）
  ```

## 4. 性能

插件化没有牺牲执行速度：

- 执行分发采用**字典查表**（`WorldToolRegistry.get(name)`），比原有的几十个分支 if 链更快；
- 工具定义列表（`WORLD_TOOLS`）**在首次访问时构建一次并缓存**，请求路径上不再重建；
- 参数在入口 `run_world_tool` 解析一次，工具内直接使用 `ctx.args`；
- 模块发现（import 各工具模块）只在 `app.tools` 首次导入时执行一次。

## 5. 外部工具目录

将插件目录（一个 `.py` 文件对应一个工具）放到任意路径，并配置环境变量：

```bash
WORLD_TOOLS_DIR=/opt/copree-tools docker compose up -d backend
```

启动时扫描该目录并注册；文件导入失败只记录日志。
该目录中的代码与主仓库同权限运行，**只放可信代码**。

## 6. 工具变更与通知

### 6.1 修改工具后 AI 的感知时机（版本式）

工具定义属于**世界源**（`world-{id}`）：定义变更时写入新版本并生成自动 changelog，随后在 AI 下一轮
**写入一条变更通知条目**（紧跟在历史之后）；前缀中的旧定义在 compact 或清空上下文后整体更新。

因此修改定义**不会立即替换 AI 当前持有的工具描述**，但通知在当轮送达，AI 会获知「发生变更，以新描述为准」。
删除工具后，锁定态请求中仍包含旧定义（模型可能凭记忆调用），调用返回 `UNKNOWN_TOOL`。该行为是刻意设计的：
返回明确错误，避免在对话中途修改工具数组导致整段前缀缓存失效。

判断与通知的三种方法（三选一）见[能力懒加载](../dev/capability_lazy_loading.md)；通道类插件见
[写一个通道插件](./channel-plugins.md) §4.5。

### 6.2 通知内容配置（世界配置 `tool_notice`）

默认行为是**自动生成变更说明**：说明哪个能力发生变化、说明文字修改、参数增删改与必填项变化（新能力给出完整说明，
下线能力给出一句「不要再调用它」）。该行为作为保底。也可在世界配置中声明 `tool_notice`，共四种取值：

| 声明 | 效果 |
|------|------|
| 不写 / `"auto"` | 自动生成变更说明（缺省） |
| `"structural"` / `{"mode": "structural"}` | **仅报告结构变化**：新增 / 移除能力、参数增删改、必填项变化照常发送；**纯措辞调整不推送**，若一版仅含措辞调整，不写入告知条目 |
| `"顺手补了查天气的说明"` 或 `{"mode": "custom", "text": "…"}` | **使用自定义文本**（仍带 `[世界N vX]` 头） |
| `"silent"` / `false` / `{"mode": "silent"}` | **不发送通知**：版本仍写入，AI 下次 compact 时更新为新定义，但不写入告知条目 |

`tool_notice` 随世界配置一起写入（创建 / 更新世界时的 `config`）。无法识别的值按 `auto` 处理，
并在后端日志记录一条告警，避免因字段拼写错误导致 AI 未收到变更通知。

**`auto` 与 `structural` 的选择**：`auto` 向 AI 报告本版本的每处改动，包括说明文字重写。
`structural` 只报告调用方式变化的部分（能力新增 / 移除、参数增删改、必填项变化），不报告说明文字措辞变化。
若改动仅为措辞调整，声明 `structural`；若改动涉及调用方式，保留 `auto`。

`silent` 仅用于**确实不影响行为**的改动（重排、内部重命名）：AI 收到的内容仍会更新，只是没有提前告知。
若改动会改变 AI 调用工具的方式，应发送通知。

## 7. 自测

```bash
# 在 backend 容器里确认注册与展示文案
docker exec -i ai_group_backend python -c "
from app.tools.world import WorldToolRegistry, WORLD_TOOLS, tool_result_summary
print(len(WorldToolRegistry.all()), len(WORLD_TOOLS))
print(tool_result_summary('my_tool', {'success': True}))
"

# 契约守卫 + 全量测试
PROD=$(docker exec ai_group_backend printenv DATABASE_URL); TEST=${PROD/\/ai_group_chat/\/ai_group_chat_test}
docker exec -w /app -e TEST_DATABASE_URL="$TEST" -e TEST_DATABASE_URL_SYNC="${TEST/+asyncpg/}" \
  ai_group_backend python tests/run_without_pytest.py test_world_tool_summaries
```

---

## English

### World tool plugins — one file per tool, zero registration

Drop a file under `backend/app/tools/world/`, subclass `WorldToolPlugin`, and you are done:
`app/tools/__init__.py` imports every module under `app/tools/` on startup, and the registry
picks up subclasses as they are defined. There is no manifest to edit and no schema list to sync.

**Required contract** (enforced at class definition time — a plugin missing any of these fails
to register and raises `TypeError` immediately):

| Member | Required | Meaning |
|---|---|---|
| `name` | Yes | Tool name / LLM function name; keep the file name identical |
| `label` | Yes | Human-readable Chinese title shown on the card |
| `segment` | Yes | Grouping: `file` / `group` / `memory` / `net` / `world` / `self` / `approval` |
| `description` | Yes | What the tool does and when to use it (written for the LLM) |
| `parameters` / `required` | Yes | JSON Schema properties and required names; use `{}` / `[]` when empty |
| `execute(ctx)` | Yes | Returns a dict; `success=True` on success, `error` on failure |
| `summary(result)` | Yes | **The one line shown when the card is collapsed** |
| `detail(args, result)` | No | Text shown when the card is expanded; defaults to args + result. It is persisted with the message (`tool_detail`), so it survives a reload |
| `exposed = False` | No | Internal tool: dispatchable by slash commands, not sent to the LLM |

`summary` is mandatory on purpose: without it the chat card degrades to a meaningless
"tool executed successfully" line. The registry rejects such a class at import time.

Inside `execute` you get `ctx.args` (already parsed — do not re-parse), `ctx.world`,
`ctx.world_repo`, `ctx.turn_state` and `await ctx.progress("…")` for long-running tools.

### Performance

Dispatch is a dictionary lookup (faster than the previous if-chain), the LLM-facing definition
list is built once and cached, arguments are parsed once per call, and module discovery happens
once when `app.tools` is first imported.

### Out-of-tree plugins

Point `WORLD_TOOLS_DIR` at a directory of `.py` files and they are discovered at startup,
so community tools do not need to fork this repository:

```bash
WORLD_TOOLS_DIR=/opt/copree-tools docker compose up -d backend
```

Plugins run with the same privileges as the backend — only load code you trust.

### Tool changes — when does the AI learn?

Your tool definitions belong to a **world source** (`world-{id}`): any change writes a new version with an
auto-generated changelog, and the AI gets one change-notice entry in its ledger on the next turn. The tool
definitions inside its frozen prefix are swapped only when that conversation compacts or clears.

So a definition change is announced immediately but applied lazily. A removed tool stays in the frozen request
on purpose — calling it returns a clear `UNKNOWN_TOOL`, which is cheaper than invalidating the whole prefix
mid-conversation.

The three ways to decide and deliver a notice are in [capability lazy-loading](../dev/capability_lazy_loading.md);
for channel plugins see [writing a channel plugin](./channel-plugins.md) §4.5.
### Guard test

`backend/tests/test_world_tool_summaries.py` asserts that the set of tools exposed to the LLM
equals the set of registered plugins, and that every plugin produces a meaningful summary on
both the success and the failure path.

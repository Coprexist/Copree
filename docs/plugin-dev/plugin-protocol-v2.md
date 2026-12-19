# Copree 全面插件化 — 阶段二设计方案 v4：语言中立行为插件

> 状态：设计稿 v4
> v3 → v4：执行器语言中立（插件可写 JS，由 Node 子进程执行；Python 进程内为默认快路径），
> 声明与行为合一（单文件单装饰器，消除双写）
> 原则：backend-refactor-review + 现状导向（以当前最优为选型依据，不迁就历史包袱）

## 目录

1. [设计目标（以目标为起点，不受历史路径约束）](#1-设计目标-以目标为起点-不受历史路径约束)
2. [语言中立的依据](#2-语言中立的依据)
3. [插件契约（单文件合一）](#3-插件契约-单文件合一)
    - [3.1 JS 版入口（与 DSH 生态同语言）](#3-1-js-版入口-与-dsh-生态同语言)
    - [3.2 Python 版入口（默认快路径）](#3-2-python-版入口-默认快路径)
4. [执行器架构](#4-执行器架构)
    - [4.1 JS 执行器（app/services/plugin/js_runner.py，新增）](#4-1-js-执行器-app-services-plugin-js_runner-py-新增)
    - [4.2 runner.js（随包携带）](#4-2-runner-js-随包携带)
5. [skill_engine 改动（与 v3 相同，最小）](#5-skill_engine-改动-与-v3-相同-最小)
6. [skill_bridge 改动（加载/卸载，单一来源）](#6-skill_bridge-改动-加载-卸载-单一来源)
7. [改动面](#7-改动面)
8. [验证闭环（四层）](#8-验证闭环-四层)
9. [边界](#9-边界)
10. [设计要点](#10-设计要点)
11. [信任模型：拦截能力与约定边界](#11-信任模型-拦截能力与约定边界)

## 1. 设计目标（以目标为起点，不受历史路径约束）

1. 插件可携带**可执行行为**，安装即可用，开关可控
2. 插件**语言中立**：插件作者可写 JS（与 DSH 生态一致）或 Python（与后端同语言）
3. 概念最少：**一个插件 = plugin.json（展示）+ 一个入口文件（声明+行为合一）**
4. 核心改动最小，现有声明插件完全兼容

## 2. 语言中立的依据

- 行为插件的执行点在 LLM 回复链路：LLM 响应为秒级，插件执行为毫秒级，语言间的性能差异不可感知
- **语言选择影响插件作者的理解成本与生态**：DSH 插件使用 JS，Copree 插件同样允许使用 JS
- 执行器可插拔，系统不替插件作者决定语言：默认使用 Python（零桥接）快路径，JS 使用 Node 子进程

## 3. 插件契约（单文件合一）

```
plugins/
  my-plugin/
    plugin.json          # 展示元数据（id/name/description/category/icon/version）
    plugin.js            # 【新】行为入口（JS 版，Node 子进程执行）
    plugin.py            # 【新】行为入口（Python 版，进程内执行，可选）
```

**入口文件二者必有其一**；两者都不存在时视为纯声明插件，使用旧 skill.json 兼容路径。

### 3.1 JS 版入口（与 DSH 生态同语言）

```js
// plugins/keyword-autoreply/plugin.js
module.exports = {
  skills: [
    {
      type: 'keyword_autoreply',
      category: 'action',           // action | inject
      name: '关键词自动回复',
      description: '命中关键词时注入回复指令',
      config_schema: {
        keywords: { type: 'array', items: { type: 'string' } }
      },
      handler: async (ctx) => {     // ctx = 统一上下文（纯 JSON）
        const keywords = ctx.config?.keywords || []
        if (keywords.some((k) => ctx.content.includes(k))) {
          ctx.result.injectPrompts.push('请优先回复与关键词相关的内容')
        }
      }
    }
  ]
}
```

- 一个文件包含声明（type/category/name/schema）与行为（handler），**无双写**
- handler 接收**纯 JSON 上下文**并返回纯 JSON 结果，契约与语言无关
- 插件作者无需掌握 Python；与 DSH 插件使用同一语言，学习成本最低

### 3.2 Python 版入口（默认快路径）

```python
# plugins/keyword-autoreply/plugin.py
from app.services.plugin.api import skill

@skill(type="keyword_autoreply", category="action",
       name="关键词自动回复", description="命中关键词时注入回复指令",
       config_schema={"keywords": {"type": "array", "items": {"type": "string"}}})
def handle(ctx):
    keywords = ctx.config.get("keywords", [])
    if any(k in ctx.content for k in keywords):
        ctx.result.inject_prompts.append("请优先回复与关键词相关的内容")
```

## 4. 执行器架构

```
                         ┌─────────────────────────────┐
                         │   skill_engine 分发器（现有） │
                         │   evaluate_action_skills     │
                         └──────────────┬──────────────┘
                                        │ 按 type 查处理器
                    ┌───────────────────┴───────────────────┐
                    │          handler 注册表（现有）          │
                    │  _ACTION_HANDLERS / _INJECT_HANDLERS   │
                    └───────────────────┬───────────────────┘
                     (owner, handler)   │ 两种实现
        ┌───────────────────────────────┼───────────────────────────────┐
        │ Python 进程内（默认）           │ JS Node 子进程（可选）           │
        │ handler = Python 函数          │ handler = {language:'js',      │
        │ 直接调用（微秒级）              │          module, type}          │
        │                               │ 惰性 spawn Node + stdio RPC    │
        │                               │ （毫秒级，进程池复用）            │
        └───────────────────────────────┴───────────────────────────────┘
```

### 4.1 JS 执行器（`app/services/plugin/js_runner.py`，新增）

- 惰性启动单例 Node 子进程（`node runner.js`），stdio JSON-RPC
- `handler(ctx) → {ok, result}`：序列化上下文 → 子进程执行 → 反序列化结果
- 子进程崩溃 → 单次调用失败，核心捕获异常并继续运行（隔离）
- 进程池复用（默认 1，可配），避免每次调用重新 spawn 的开销

### 4.2 runner.js（随包携带）

```js
// backend/app/services/plugin/runner.js — 由 Node 加载插件并执行 handler
process.stdin.on('data', async (buf) => {
  const { pluginDir, type, ctx } = JSON.parse(buf)
  try {
    const mod = require(path.join(pluginDir, 'plugin.js'))
    const skill = mod.skills.find((s) => s.type === type)
    const result = await skill.handler(ctx)
    process.stdout.write(JSON.stringify({ ok: true, result }))
  } catch (e) {
    process.stdout.write(JSON.stringify({ ok: false, error: String(e) }))
  }
})
```

## 5. skill_engine 改动（与 v3 相同，最小）

- 注册表条目 `dict[str, tuple[str | None, Callable | JsHandler]]`，owner 并入条目（单一来源）
- `register_action_handler(type, owner=None)` / `register_inject_handler(type, owner=None)` 签名扩展
- 2 处分发查找：`entry = table.get(type); handler = entry[1] if entry else None`
- 内置 handler owner=None，永不回收；插件 handler owner=plugin_id，停用精确回收
- 工具（`ToolRegistry`）采用相同机制，但归属**按类的模块来源判定**，不读取加载上下文：
  定义在 `app.tools.*` 下的工具 `owner=""`（平台内置，卸载任何插件都不会移除），
  其余归属当时加载该工具的插件（插件加载器用 `_aisc_plugin_<id>` 导入）。
  不能读取上下文的原因：插件执行 `import app.tools` 会触发内置工具模块的**首次导入**，此时
  上下文正是该插件，整包内置工具会被标为该插件的 owner；后续重扫或卸载该插件时这些工具会被一并
  回收（2026-11-06 线上事故：重扫 bilibili 回收了 94 个工具，`send_gm` / `end_turn` /
  `pop_state` / `set_alarm` 全部丢失，进程内只剩该插件自身的 18 个工具）。

## 6. skill_bridge 改动（加载/卸载，单一来源）

```python
def _load_plugin(plugin_id: str, plugin_dir: Path) -> None:
    """加载行为插件：plugin.py 进程内注册 / plugin.js 登记给 JS runner。"""
    py = plugin_dir / "plugin.py"
    if py.exists():
        # importlib 导入，触发 @skill 装饰器注册（owner=plugin_id）
    js = plugin_dir / "plugin.js"
    if js.exists():
        # 扫描 skills 声明，注册 {language:'js', module, type} 处理器（owner=plugin_id）

def _unload_plugin(plugin_id: str) -> None:
    """从两个注册表回收 owner == plugin_id 的条目。"""
```

生命周期与 skill 元数据一致（启动 + 开关切换 + rescan 三处，均已有调用点）。

## 7. 改动面

| 文件 | 改动 | 性质 |
|---|---|---|
| `skill_engine.py` | 注册表条目 `(owner, handler)`，2 处分发查找，签名扩展 | 核心改动，约 15 行 |
| `skill_bridge.py` | +`_load_plugin` / `_unload_plugin`，apply 内调用 | 纯新增 |
| `plugin/js_runner.py` + `runner.js` | Node 子进程执行器 | 纯新增（无此需求时不需安装 Node） |
| `plugin/api.py` | `@skill` 装饰器（Python 版声明+行为合一） | 纯新增 |
| 示例插件 | keyword-autoreply（JS + Python 双版本） | 新增，用于验证 |
| 单测 / CHANGELOG / README | 语言中立插件说明 | 文档 |

## 8. 验证闭环（四层）

1. 加载层：plugin.py 与 plugin.js 均正确加载并注册，owner 正确
2. 分发层：evaluate_* 命中两种执行器（Python 进程内 / JS 子进程）
3. 开关层：停用 → owner 条目精确回收；启用 → 重载；同名类型 A 卸载不误删 B；JS 子进程崩溃隔离
4. 集成层：安装 keyword-autoreply（JS 版）→ 发送消息 → 触发注入

## 9. 边界

- 不做：事件总线、消息钩子、命令系统（YAGNI，现有 skill 机制已覆盖注入需求）
- 不做：world 类别实现（与本次正交，保持契约占位）
- 不做：C/Rust 原生扩展（在 LLM 秒级链路中无收益，仅计算密集型插件需要，Copree 没有此类插件）
- 安全：行为插件即代码执行，仅管理员可安装；JS 子进程提供进程隔离；README 中明确说明
- Node 为**可选依赖**：没有 plugin.js 插件时不需要 Node 运行环境

## 10. 设计要点

- **语言中立**：契约纯 JSON，执行器可插拔，系统不替插件作者决定语言
- **单文件合一**：声明与行为在单个文件中完成，一个装饰器或一个 export，消除 v3 的双写
- **单一来源**：owner 在注册表条目内；加载/卸载收敛在 skill_bridge
- **最小改动**：skill_engine 约 15 行，其余纯新增；旧声明插件完全兼容
- **隔离**：JS 插件进程隔离，崩溃不影响核心进程；Python 插件进程内零桥接
- **现状导向**：不迁就历史包袱，按当前最优选型，可替换旧方案

## 11. 信任模型：拦截能力与约定边界

| 执行器 | 运行方式 | 平台是否可拦截 |
|---|---|---|
| Python `plugin.py` | 后端进程内（默认快路径） | **不可拦截**：与平台同进程，插件可 import 平台任意模块并直接写库 |
| JS `plugin.js` | Node 子进程（可选） | 可拦截：进程边界有效，插件只能通过平台提供的接口交互 |

因此 Python 侧对插件行为的约束属于**契约**，不构成**边界**；平台不提供沙箱，也不声称提供沙箱。
由此得到两条规则：

1. **不要自行构造平台内部状态**：账本条目的 `flags`（`drop_on_unlock` / `seen` / `compressible`）是
   平台语义位。需要保留通知时使用公共接口，两层任选其一：
   - `api.notify_agent(agent_id, text, ref=…, context=ctx)` —— **一步完成**：由接口自行开会话、查询 agent、
     从工具 `execute()` 拿到的 `context`（`group_id` / `session_id`）中拼出会话键并提交。
     返回 True 表示已写入；将「推进游标 / 记已读」绑定到该返回值上，即可保证「标为已读的内容仍可翻到」。
   - `api.report_notice(db, agent, context_ref, text, ref=…, transient=…)` —— 已有 `db`、
     且需要将这条通知与自身写入放在同一事务时使用（只写不提交，事务边界留给调用方）。
   插件只说明「哪段会话、说了什么、是否只投递一次」，条目结构与 `seen` 写入时机由平台决定。
   该接口也是 JS 插件唯一可用的写入路径，实现**跨执行器同一接口**。
2. **不要将业务数据写入平台字段**：幂等锚点写入条目的 `ref`（如 `channel_mode:full`），`flags` 不承载
   业务含义。`append` 写入时会剥离调用方传入的 `seen`；该处理不是安全边界（同一进程内可绕过），
   仅用于避免直接复制示例时写反语义。
3. **写库事务要短，尤其不要把外部 I/O 等待包在事务内**：插件自行开会话写库是允许的
   （`notify_agent` 即采用此方式），但事务必须在拿到外部结果之后才开启，写入完成后立即提交；
   **不要在事务开启期间等待网络**（抓取 B 站、等待模型均不允许）。平台侧同样处理：
   回合在派发工具前、调用模型前先提交（见 `docs/dev/conversation_history.md` §13「第六批」）。
   两侧均遵守时，可避免 2026-11-07 的「回合等待工具、工具等待回合」互等：当时工具为写账本
   自行开了第二个会话，与回合未提交的唯一索引冲突，导致全站 AI 队列停止 12 小时。

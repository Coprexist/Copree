# 生态转接协议 v1（bridge）

> 状态：**设计定稿，兼容层实现中**（2026-10-31）
> 前置：`plugin-protocol-v3.md`（目录即插件 + 服务类）、`skill_catalog_and_modes.md`（技能目录）
> 概述：**外来插件无需修改代码，通过「目录嗅探 + 原语映射」进入 Copree 的能力体系。**

## 目录

1. [采用转接协议的原因](#1-采用转接协议的原因)
2. [目录嗅探（无 plugin.json 也可识别）](#2-目录嗅探-无-plugin-json-也可识别)
3. [原语映射表（协议本体）](#3-原语映射表-协议本体)
    - [3.1 agent-skills 来源（DSH 插件 / AstrBot 的 skills/ / 任何 SKILL.md 包）](#3-1-agent-skills-来源-dsh-插件-astrbot-的-skills-任何-skill-md-包)
    - [3.2 astrbot 来源（功能型插件）](#3-2-astrbot-来源-功能型插件)
4. [兼容运行时（app/bridges/astrbot/）](#4-兼容运行时-app-bridges-astrbot)
5. [安全与信任](#5-安全与信任)
6. [分阶段](#6-分阶段)

## 1. 采用转接协议的原因

三个生态使用各自的运行环境：

| 生态 | 插件形态 | 运行环境 | 能力载体 |
|---|---|---|---|
| Copree | `plugin.json` + 可选 `plugin.py` | Python（本进程） | `ToolPlugin` / `@skill` / `@service` |
| AstrBot | `metadata.yaml` + `main.py`（`Star` 子类） | Python | `@filter.command` / `@filter.llm_tool` / `context.send_message` |
| DSH | cordis JS 插件包 + 内嵌 `SKILL.md` | Node | `ctx.skills.register` / 工具 / MCP |

将 AstrBot 插件「移植」到 Copree 需要逐个改写，生态无法跟上。
因此本协议定义的是**转接**：目录原样放入，Copree 识别插件类型，并将其**能力原语**翻译为 Copree 原语。

关键事实（决定成本）：**AstrBot 与 DSH 的 skill 均遵循同一套 Agent Skills 规范**——
`SKILL.md` + YAML frontmatter（`name` / `description`）+ 正文 + 可选 `references/`。
AstrBot 官方文档明确支持插件目录下的 `skills/<name>/SKILL.md`，DSH 的 `@deepseek-ai/dsh-skill` 读取的也是该规范。
**这一层转接成本为零**：两者格式天然可读，无需额外适配。

## 2. 目录嗅探（无 plugin.json 也可识别）

`app/services/plugin/catalog.py` 扫描 `backend/plugins/` 与 `<数据根>/plugins/`。
目录中没有 manifest 时，按下列顺序判定来源，命中即合成一份 Copree manifest：

| 优先级 | 判据 | 来源 | 合成结果 |
|---|---|---|---|
| 1 | `plugin.json` 存在 | copree | 原样（现状不变） |
| 2 | `metadata.yaml`（或 `.yml`）且 `main.py` 存在 | astrbot | `category: "bridge"`, `bridge.source: "astrbot"` |
| 3 | `SKILL.md` 存在，或 `skills/*/SKILL.md` 存在 | agent-skills | `category: "bridge"`, `bridge.source: "skills"` |
| 4 | 都不满足 | — | 不登记（记录一条 warning） |

合成的 manifest 只补**展示与调度必需**的字段（`id` 取目录名、`name` 取 `metadata.yaml.name` 或首个
SKILL 的 `name`、`description` 取同源字段），并把来源写进 `bridge`：

```json
{
  "id": "astrbot_plugin_bilibili_comment_query",
  "name": "B站评论查询",
  "category": "bridge",
  "bridge": { "source": "astrbot", "config": "_conf_schema.json", "entry": "main.py" }
}
```

**存在 plugin.json 时以插件作者提供的内容为准**：合成仅在作者未提供 manifest 时发生，不覆盖已有文件。
这也提供了升级路径：插件作者需要标记为 Copree 原生时，自行提供一份 manifest。

## 3. 原语映射表（协议本体）

### 3.1 agent-skills 来源（DSH 插件 / AstrBot 的 `skills/` / 任何 SKILL.md 包）

| 外来 | Copree | 说明 |
|---|---|---|
| `SKILL.md` frontmatter `name` | 技能 `type` | 统一小写连字符；冲突加 `-<插件id>` 后缀 |
| `description` | 技能 `description` | 同时写入技能目录，AI 据此决定是否使用 |
| 正文 | 注入正文 | `category: "inject"`，与现有 `skill.json` 等价 |
| `references/**` | 可读附件 | 正文按相对路径引用，AI 通过 `file_read` 打开 |
| 无 | `config_schema` | 空；纯提示词技能不需要配置 |

### 3.2 astrbot 来源（功能型插件）

| 外来原语 | Copree 原语 | 覆盖程度 |
|---|---|---|
| `metadata.yaml` | `plugin.json` 的 name/description/version/author | 完整 |
| `_conf_schema.json` | 插件配置 schema（`plugin_configs` 表） | 完整（`secret` 使用同一套加密） |
| `@filter.command(name, alias)` | 命令触发器 | 完整 |
| `@filter.regex(pattern)` | 正则触发器 | 完整 |
| `@filter.event_message_type(...)` | 消息事件钩子 | 部分（仅映射「收到消息」层，平台细分事件无对应） |
| `@filter.llm_tool` / `FunctionTool` / `context.add_llm_tools` | `ToolPlugin`（function calling） | 完整 |
| `event.plain_result` / `chain_result` | 出站消息 | 完整（`Plain` / `Image` 支持；其余组件降级为文本占位） |
| `context.send_message(umo, chain)` | 主动发消息（按 umo 找群/私信） | 完整 |
| `self.put_kv_data/get_kv_data` | 插件 KV 存储 | 完整（按 `plugin_id` 隔离） |
| `context.register_web_api(...)` | 挂到 Copree 的 FastAPI 路由 | 部分（前缀隔离，仅管理员可见可选） |
| `terminate()` | 插件卸载时的回收 | 完整 |
| 平台适配器事件（OneBot 原生事件、按钮回调） | — | **不支持**，明确报错，不静默忽略 |
| 插件自带 WebUI 页面（`pages/`） | — | **不支持**（v1 内不做前端沙箱） |
| `requirements.txt` | — | **不自动安装**：镜像中不存在的依赖会导致插件加载失败，需管理员自行安装 |

## 4. 兼容运行时（`app/bridges/astrbot/`）

实现方式是在 `sys.modules` 中提供一个名为 `astrbot` 的实现，不翻译插件源码：

```
app/bridges/astrbot/
  vendor/astrbot/          # 兼容包：import astrbot 时命中它（仅当真实 AstrBot 未安装）
    __init__.py            # logger / AstrBotConfig / FunctionTool
    api/__init__.py        # 同上导出
    api/all.py             # * 导出（多数插件写 from astrbot.api.all import *）
    api/event.py           # filter, AstrMessageEvent, MessageChain, MessageEventResult
    api/event/filter.py    # command / regex / event_message_type / llm_tool / ...
    api/star.py            # Context, Star
    api/message_components.py  # Plain / Image / At / Node / File / Record / Video
    api/web.py             # 直接转发 starlette：Copree 本身就是 FastAPI
    core/star/filter/command.py  # GreedyStr
    core/agent/tool.py     # FunctionTool
  host.py                  # Copree 消息 ⇄ AstrMessageEvent；结果 ⇄ 出站消息
  loader.py                # 导入 main.py、实例化 Star 子类、注册触发器
```

三条约束：

1. **仅在不存在真实 AstrBot 时注入**：`import astrbot` 成功且 `__version__` 存在时不覆盖。
2. **不支持的原语显式报错**：调用未实现的 `context.*` 或组件时抛出 `BridgeUnsupported`；
   调用被插件内的 try 捕获时不影响宿主，日志中会记录该插件请求了平台未实现的能力。
3. **外来代码与核心同权限**（与 `WORLD_TOOLS_DIR` 同口径）：仅允许放置可信来源，安装前后台会提示。

## 5. 安全与信任

- 外来插件是**本进程执行的代码**，可读取 `data/` 并发送网络请求。其定位与现有 `WORLD_TOOLS_DIR` 一致：
  仅安装可信代码，不提供沙箱隔离。
- 配置项中的秘密使用 `plugin_configs.is_secret` + Fernet，与 QQ 通道使用同一链路，API 只返回 `has_value`。
- `register_web_api` 暴露的接口默认挂在 `/plugins/<id>/api/` 下，继承 Copree 的鉴权中间件；
  v1 不做"插件自带前端页面"。

## 6. 分阶段

| 阶段 | 内容 | 状态 |
|---|---|---|
| P1 | 目录嗅探 + manifest 合成 + SKILL.md 导入（零代码改动） | 本文档同批实现 |
| P2 | AstrBot 兼容运行时：command / regex / plain_result / config / KV | 本文档同批实现 |
| P3 | `llm_tool` / `FunctionTool` → Copree 工具；`send_message(umo)` 主动推送 | 排期中 |
| P4 | `register_web_api` 路由挂载；真实插件（B站订阅）端到端验证 | 排期中 |
| 不支持 | cordis JS 插件本体、AstrBot 插件前端页面、平台原生事件 | 明确不做 |

判定标准：**使用真实插件运行，不修改其代码。** 验证使用 `astrbot_plugin_bilibili` 与
`astrbot_plugin_bilibili_comment_query` 两个真实仓库，不包括自建测试插件。

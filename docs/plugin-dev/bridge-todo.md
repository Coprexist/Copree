# 生态转接 — 待办清单

> 配套：`bridge-protocol.md`（协议本体，已提交 83c11bf4）
> 口径：**实现方式不合理的部分不做**。每条均标注实现评估；评估不通过的条目直接放弃，不进入待办。

## 零、已确认的事实

| 事实 | 来源 | 影响 |
|---|---|---|
| AstrBot 与 DSH 的 skill 是同一套 Agent Skills 规范（`SKILL.md` + frontmatter） | AstrBot 官方文档「随插件提供 Skills」；`@deepseek-ai/dsh-skill` README | 技能层零成本，可先实现 |
| 小型 AstrBot 插件只用 6 个符号（`filter.command` / `Star` / `Context` / `AstrBotConfig` / `logger` / `AstrMessageEvent`） | 实测 `astrbot_plugin_bilibili_comment_query/main.py` | 兼容层规模小，可控 |
| 大型插件另需 `context.send_message / add_llm_tools / register_web_api`、`MessageChain`、`Image/Plain/Node`、`FunctionTool` | 实测 `Soulter/astrbot_plugin_bilibili` | 推送链路可行，WebUI 页面不可行 |
| Copree 后端就是 FastAPI/Starlette | 现状 | `astrbot.api.web` 可原样转发，无需仿造 |
| **后端未安装 PyYAML** | `backend/requirements.txt` | `metadata.yaml` 解析需先解决依赖问题 |

## 一、P1 目录嗅探 + SKILL.md 导入（优先实现，收益最大）

- [ ] `backend/app/bridges/detect.py`：按优先级嗅探 `plugin.json` → `metadata.yaml+main.py` → `SKILL.md`，
      合成 manifest（`category: "bridge"` + `bridge.source`）
- [ ] `backend/app/services/plugin/catalog.py::_scan_dir`：没有 manifest 时调用嗅探，不再直接 `continue`
- [ ] `backend/app/bridges/skills.py`：解析 frontmatter（`name` / `description`）+ 正文，
      生成与 `skill.json` 同构的技能定义；每个 SKILL.md 一个技能类型（可单独开关）
- [ ] 注入处理器：`register_inject_handler(type)` 读文件正文注入（`evaluate_inject_skills` 同一条链路）
- [ ] `skill_bridge.BRIDGED_CATEGORIES` 加 `"bridge"`，加载/回收复用现有 `_register_plugin_skills` / `_unload_plugin`
- [ ] 前端 `PluginManager.tsx`：`bridge` 类别的图标/标签/来源徽标（AstrBot / SKILL）
- **验收**：将 `Soulter/astrbot_plugin_bilibili` 的 `skills/` 目录原样放入 `data/plugins/`，
      重启后 AI 的技能清单中出现该技能，启用后系统提示词中出现正文，插件代码未修改。
- **工作量**：~250 行 + 2 个测试。**方案评估**：可完全复用现有技能链路，无新概念。

## 二、P2 AstrBot 兼容运行时（命令类插件）

- [ ] 依赖决策：新增 `PyYAML`（标准依赖、仅一处）或自行实现扁平 YAML 解析（**实现不合理，遇到列表或嵌套结构会出错**）→ 建议新增 PyYAML
- [ ] `backend/app/bridges/astrbot/vendor/astrbot/`：`__init__` / `api.all` / `api.event` / `api.event.filter` /
      `api.star` / `api.message_components` / `api.web`(转发 starlette) / `core.star.filter.command.GreedyStr` / `core.agent.tool.FunctionTool`
- [ ] `install()`：仅当 `import astrbot` 失败时才注入 `sys.path`，绝不覆盖真实 AstrBot
- [ ] `AstrBotConfig`：由 `_conf_schema.json` 生成默认值，按 `plugin_configs` 覆盖（与 QQ 通道同一套加密）
- [ ] `@filter.command(alias/greedy)`、`@filter.regex` → Copree 消息触发器
- [ ] `event.plain_result / chain_result / stop_event` → 出站消息
- [ ] `Star.put_kv_data / get_kv_data` → 按 `plugin_id` 隔离的 KV
- **验收**：`astrbot_plugin_bilibili_comment_query` 原样放入，群内发送 `/uid 2 1 5` 可收到回复（HTTP 打桩）。
- **工作量**：~600 行 + 3 个测试。**方案评估**：可在自身进程内提供合法实现，不翻译插件源码。

## 三、P3 LLM 工具 + 主动推送

- [ ] `@filter.llm_tool` / `FunctionTool` / `context.add_llm_tools` → 动态 `ToolPlugin`（`ToolRegistry.register`）
- [ ] `context.send_message(umo, chain)` → 按 umo 解析成 Copree 群/私信并发出（QQ 通道已有 umo 映射）
- [ ] `MessageChain` + `Plain/Image/At` → Copree 消息组件；`Node/Record/Video/Button` 降级为文本占位并记日志
- **验收**：B 站订阅插件的「新动态 → 推送到订阅群」链路可正常运行（不打桩，使用真实订阅）。
- **工作量**：~400 行。**方案评估**：可行，依赖 P2 稳定。

## 四、明确不做（实现方式不合理或成本远超收益）

| 项 | 不做原因 |
|---|---|
| `context.register_web_api` 挂载插件 WebUI | 需要插件前端沙箱、路由命名空间隔离与权限矩阵；v1 仅做 API、不做页面，强行接入会使管理台成为插件后台 |
| AstrBot 平台原生事件（OneBot 原始事件、按钮回调） | 语义在 Copree 中没有对应落点，映射结果不准确 |
| `requirements.txt` 自动 pip 安装 | 污染镜像、不可复现，安装失败还会导致后端异常 |
| cordis JS 插件运行时 | 需要完整的 Node 运行环境与 DSH 服务契约，相当于重写一个 DSH；仅取用其 SKILL.md 与 MCP 连接即可 |
| 调用未实现的 API 时静默返回 | 插件作者会误认为该能力在 Copree 可用；错误应当场抛出 `BridgeUnsupported` |

## 五、顺序与代价

```
P1（技能直通）  → 立刻可用，覆盖 DSH 插件与 AstrBot 插件里的 SKILL.md
P2（命令兼容）  → 覆盖绝大多数小型 AstrBot 功能插件
P3（工具+推送） → 覆盖 B 站订阅这类"定时 + 主动发消息"的重型插件
```

风险提示：外来插件是**本进程执行的代码**，与 `WORLD_TOOLS_DIR` 同权限。P2 落地后，安装插件等同于执行第三方代码，
安装页必须明确说明该风险（协议文档 §5 已有说明）。

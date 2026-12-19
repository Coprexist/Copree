# Copree 全面插件化 — 阶段三：服务类插件（category: service）

> 状态：**已实现**（2026-09-25）
> 前置：`docs/plugin-protocol-v2.md`（语言中立行为插件）、`docs/plugin_system/design/plugin_system_design.md`（目录即插件）
> 原则：现状导向 —— 不新增第三套插件体系，将已有的两套体系收敛为一套
> 动机：将「QQ 通道」这类**常驻服务**实现为插件，不写入核心代码

## 目录

1. [背景：改造前的两套插件体系](#1-背景-改造前的两套插件体系)
2. [目标](#2-目标)
3. [契约](#3-契约)
    - [3.1 目录结构](#3-1-目录结构)
    - [3.2 plugin.py 示例（QQ 通道）](#3-2-plugin-py-示例-qq-通道)
    - [3.3 plugin.json](#3-3-plugin-json)
4. [生命周期（时机与动作）](#4-生命周期-时机与动作)
5. [配置与凭据](#5-配置与凭据)
    - [5.1 存储](#5-1-存储)
    - [5.2 唯一入口 app/services/plugin/config.py](#5-2-唯一入口-app-services-plugin-config-py)
    - [5.3 crypto 收敛](#5-3-crypto-收敛)
6. [API](#6-api)
7. [前端](#7-前端)
8. [实际改动面](#8-实际改动面)
9. [验证闭环（四层，实测）](#9-验证闭环-四层-实测)
10. [边界（不做）](#10-边界-不做)
11. [修复的既有缺陷](#11-修复的既有缺陷)
12. [分阶段](#12-分阶段)
13. [阶段二：QQ 通道插件（已实现）](#13-阶段二-qq-通道插件-已实现)
    - [13.1 为 QQ 通道新增的两个共用层](#13-1-为-qq-通道新增的两个共用层)
    - [13.2 已知限制（v1）](#13-2-已知限制-v1)
    - [13.3 验证](#13-3-验证)
    - [13.4 多实例：一个插件，多份配置（协议调整）](#13-4-多实例-一个插件-多份配置-协议调整)
    - [13.5 私聊：AI 单独会话通道（协议调整）](#13-5-私聊-ai-单独会话通道-协议调整)
14. [设计要点](#14-设计要点)
15. [运行态快照（2026-12-18）](#15-运行态快照2026-12-18)

## 1. 背景：改造前的两套插件体系

| | 目录即插件 | 服务插件 |
|---|---|---|
| 位置 | `services/plugin/`（catalog / skill_bridge / api）+ `routers/plugins.py` + `models/plugin.py` | `services/infrastructure/plugin_registry.py` |
| 发现方式 | 扫描磁盘（`backend/plugins/` + `DATA_DIR/plugins/`） | 代码 import 时自注册（`PluginRegistry.register()`） |
| 类别 | skin / skill / world / other | service（只有一个 `browser`） |
| 生命周期 | **无**（v2 第 9 节明确「不做事件总线、消息钩子」） | `get_status() / start() / stop()` |
| 开关 | 两级（管理员全局 + 用户个人） | 仅支持即时启停，**重启后依赖 `bootstrap.py` 硬编码恢复 browser** |
| 前端 | `PluginManager.tsx` 下半屏（`/plugins`） | 同文件上半屏（`/admin/plugins`，5 秒轮询） |

后果：新增常驻服务（QQ 通道）只能写入 `services/`，与目录插件体系完全脱节：无法安装、不可见、无法控制开关、没有凭据存储位置。

## 2. 目标

1. **一套协议**：`plugins/<id>/` + `plugin.json`，`category` 增加 `service`
2. **生命周期复用**：service 插件的 `start/stop/get_status` 直接复用现有 `ServicePlugin`/`PluginRegistry`
3. **安装即可用**：目录出现 → 登记 → 按期望状态启动；关闭或删除目录 → 先 `stop()` 再回收，不留下后台残留
4. **凭据有存储位置**：插件级配置有唯一存储与唯一读取入口，机密加密存储、永不回显
5. **概念最少**：插件作者只写一个入口文件，声明 + 行为 + 配置 schema 合一（延续 v2 原则）；代码超出
   单文件容量时，可按普通 Python 包拆成同目录多文件（见 3.1.1），平台对两种组织方式均支持

## 3. 契约

### 3.1 目录结构

```
plugins/
  qq-channel/
    plugin.json      # 展示元数据（category: "service"；可选 "entry"）
    plugin.py        # 入口：@service 装饰器，声明 + 装配
    gateway.py       # 可选：同目录兄弟模块，入口用相对导入取用
```

行为入口按 v2 规则推断：`plugin.py` 存在即为行为插件；`catalog.ENTRY_FILE` 仍只登记 JSON 载荷的 skin/skill，
service 不进入 `ENTRY_FILE`（该表按 `json.loads` 解析）。入口文件名可通过 `plugin.json` 的 `"entry"` 修改，
缺省为 `plugin.py`。

#### 3.1.1 多文件插件（可选）

平台将插件目录按普通 Python 包导入（包名 `copree_plugins.<插件 id>`），入口之外的文件可直接使用
相对导入：

```python
# plugins/qq-channel/plugin.py
from .gateway import QqClient          # 同目录的 gateway.py
```

规则与边界：

- 子模块放在插件目录内即可，支持嵌套目录（`from .protocol.frames import …`）；
- 重扫会重新导入包及其子模块：修改过的同目录文件立即生效，无需重启后端；
- 单文件插件无需改动：没有相对导入时不会查找子模块；
- 入口文件之外的文件同样随插件包分发与安装，不区分两套机制。

### 3.2 plugin.py 示例（QQ 通道）

```python
from app.services.plugin.api import service, ServicePlugin

@service(
    name="QQ 通道",
    description="把 Copree 的 AI 接入 QQ 群：被 @ 时唤醒，走官方机器人 API",
    config_schema={
        "app_id": {"type": "string", "title": "AppID", "required": True},
        "client_secret": {"type": "string", "title": "ClientSecret", "secret": True, "required": True},
        # 表单按 type 渲染控件（string / integer / number / boolean / array / object）；
        # 这里仍用 string 是为了配置好读：多群号逗号分隔，插件自己 split
        "group_allowlist": {"type": "string", "title": "允许接入的群号", "description": "多个群号用逗号分隔"},
    },
)
class QqChannelPlugin(ServicePlugin):
    """一个插件 = 一个类：声明在上面，行为在下面。"""

    async def get_status(self) -> dict:
        # 只报事实：连没连上、当前挂了哪些群
        return {"installed": True, "running": self._task is not None, "groups": sorted(self._groups)}

    async def start(self) -> bool:
        cfg = await self.config()          # 唯一读取入口，机密已解密
        if not cfg.get("app_id") or not cfg.get("client_secret"):
            return False                   # 缺凭据就老实返回 False，缺失项前端会显示"待配置"
        self._task = asyncio.create_task(self._gateway_loop(cfg))
        return True

    async def stop(self) -> bool:
        if self._task:
            self._task.cancel()
            self._task = None
        return True
```

要点：
- `@service` 与 `@skill` 同构（一个装饰器 = 声明 + 注册），owner 由加载器注入，回收时精确回收
- **插件 id 取自目录名**，插件作者不写 id；`ServicePlugin` 由 `plugin/api.py` 转发导出，插件作者不必 import `infrastructure`
- `self.config()` 是插件读取配置的唯一方式，插件不访问 DB，也不处理加解密

### 3.3 plugin.json

```json
{
  "id": "qq-channel",
  "name": "QQ 通道",
  "description": "把 Copree 的 AI 接入 QQ 群：被 @ 时唤醒，走官方机器人 API",
  "category": "service",
  "version": "1.0.0",
  "author": "Copree",
  "icon": "MessageSquare",
  "default_enabled": true
}
```

## 4. 生命周期（时机与动作）

| 时机 | 动作 |
|---|---|
| 进程启动 | `bootstrap._startup_plugins()` → `apply_skill_plugins(db)`：只**登记**全局启用的 service 插件实例，不启动 |
| 启动收尾 | `_start_service_plugins()`：遍历注册表，按 `plugins.service_desired_running`（缺省 true）逐个 `start()`；`browser` 成为其中一个，**硬编码取消** |
| 管理员关闭插件 / 目录消失 | 先 `await plugin.stop()`，再 `PluginRegistry.unregister(id)` |
| 管理员点击「启动 / 停止」 | 调用 `/admin/plugins/{id}/start\|stop`，并写回 `service_desired_running`（重启后状态保留） |
| 重扫（`/plugins/rescan`） | `apply_skill_plugins(db, force=True)`：重新导入代码，并将原本运行中的服务恢复运行态（重扫不改变运行状态） |
| GET `/plugins` | 只登记/回收，**不启动服务**：列表请求不触发后台服务启动 |
| 进程退出 | `_stop_service_plugins()` 停止全部已注册的服务 |

**skill 插件管理「AI 能做什么」，service 插件管理「进程内运行什么」，两者共用同一套目录、开关与加载时机。**

## 5. 配置与凭据

### 5.1 存储

新表 `plugin_configs`：`plugin_id`(FK 级联) / `key` / `value` / `is_secret` / 时间戳，唯一约束 `(plugin_id, key)`。
密文使用 `utils/crypto.py` 的 Fernet（与用户 API Key 使用同一密钥、同一实现）。

### 5.2 唯一入口 `app/services/plugin/config.py`

- `get_config(plugin_id)`：全量，机密解密；解密失败记日志并置空，不抛 500（与 `user_credentials.user_api_key` 处理方式相同）
- `set_config(plugin_id, values, actor=...)`：部分更新，未传入的键保持不变；**空串 = 清除**；schema 之外的键直接拒绝；
  审计日志只记录修改的键，**不记录值**
- `mask_config(plugin_id)`：API 视图，机密只回 `has_value`，永不回显
- `get_schema(plugin_id)`：从已加载的 ServicePlugin 上取（未加载 = 空；所以配置流程是「启用 → 配置 → 启动」）

### 5.3 crypto 收敛

`encrypt_secret / decrypt_secret` 是唯一实现，`encrypt_api_key / decrypt_api_key` 为同义别名，现有调用点无需改动。

## 6. API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/plugins` | 列表；service 类额外返回 `service: {running, config_schema, missing_required}` |
| GET | `/plugins/{id}/config` | 管理员；schema + 非机密值 + 机密键 `has_value` |
| PUT | `/plugins/{id}/config` | 管理员；部分更新 |
| POST | `/admin/plugins/{id}/start\|stop` | 启停；写回期望状态。**代码仅增加两行**，直接读取 `PluginRegistry` |

## 7. 前端

`PluginManager.tsx`：

- `CATEGORY_ICON/LABEL` 增加 `service`（`Server` / 「服务」）
- **service 卡片位于「统一插件」区**：运行状态徽标、待配置提示、启动/停止、「配置」展开（schema 驱动表单）
- 控件按 `config_schema[key].type` 选择（唯一映射点 `PluginServiceInstances.tsx` 的 `controlOf`）：
  `integer` / `number` → 数字框，`boolean` → 勾选框，`array` / `object` → JSON 多行，
  `string` 在 `format: "textarea"` 或内容较长（>120 字 / 含换行）时用多行；
  `secret` 仍只渲染密码框，且只回「已保存 / 未保存」
- 旧版将所有字段渲染为单行 `<input>`，长文本（如 ComfyUI 的 workflow JSON）无法完整查看或修改
  （2026-11-23 外部反馈）
- 下半屏仅列**内置服务**（`owner == null`，如 browser）；目录插件归入统一插件区，**同一个插件只出现一次**
- service 类不显示用户个人开关：服务是全局资源，不存在「用户个人启用某个后台服务」的语义
- 文案使用 i18n（`tool:pluginService.*`，zh/en/ja 三份），无 emoji

## 8. 实际改动面

| 文件 | 改动 | 性质 |
|---|---|---|
| `utils/crypto.py` | `encrypt_secret/decrypt_secret` + 旧名别名 | 重写（35 行） |
| `services/infrastructure/plugin_registry.py` | `config_schema`/`owner` 字段、`config()`、`unregister()`、状态包含 owner/schema | 小改动 |
| `services/plugin/api.py` | `@service` 装饰器 + 转发导出 `ServicePlugin` | 纯新增 |
| `services/plugin/config.py` | 配置读写唯一入口 | 新增 |
| `services/plugin/skill_bridge.py` | service 分支、`_loaded` 统一追踪、幂等加载、force 重载 | 中等改动 |
| `models/plugin.py` | `PluginConfig` 表 + `service_desired_running` 列 | 小改动 |
| `alembic/versions/b7d1e2f3a4c5_plugin_service_and_config.py` | 迁移（已 apply） | 新增 |
| `routers/plugins.py` | `GET/PUT /plugins/{id}/config`、插件视图返回 service 状态、rescan force | 小改动 |
| `routers/admin.py` | 启停写回期望状态（`_remember_service_desired`） | 小改动 |
| `bootstrap.py` | `_start_browser_service` → `_start_service_plugins`（含 shutdown） | 小改动 |
| `frontend/src/utils/skin.ts` | `PluginConfigField` / `PluginServiceState` / `PluginView.service` | 纯新增 |
| `frontend/src/components/PluginManager.tsx` | service 卡片 + `PluginConfigForm` + 内置服务过滤 | 中等改动 |
| `frontend/src/i18n/tool.ts` | `tool:pluginService.*` 三语 14 键 | 纯新增 |
| `tests/test_plugin_protocol_v3.py` | 四层用例 | 新增 |

## 9. 验证闭环（四层，实测）

1. **加载层**：临时 service 插件 → 注册进 `PluginRegistry`，owner 正确，schema 带出，重复 apply 不替换实例。
2. **配置层**：机密落库为密文、插件读到明文、接口视图不含明文、schema 外的键被拒、空串 = 清除。
3. **开关层**：关闭 → 从注册表移除，且**先 stop 后移除**（通过插件自身写入的痕迹文件验证）；内置 `browser`（owner=None）不被误删。
4. **集成层**：`alembic upgrade head` 成功；重启后端日志出现 `[OK] 服务插件已启动: browser`；
   `/plugins/{id}/config` 路由已注册（无凭据实测 401，不是 404）；`tsc -b` 与 `i18n:check` 均通过；
   `python tests/run_without_pytest.py test_plugin_protocol_v3` → PASS

## 10. 边界（不做）

- 不做 `plugin.js` 版 service（Node 子进程）——待有真实需求
- 不做插件市场 / 一键安装 / 版本升级
- 不做每用户级的 service 开关（服务是全局资源）
- 不做热重载：改 `plugin.py` 需 rescan（会重载）或重启
- 配置表单只支持 `string`（含 `secret`）；array/object 等在有真实需求时再补，不提前做无效支持
- 不动 v2 已有的 skill/skin 语义（完全兼容）

## 11. 修复的既有缺陷

此前目录删除时只检查声明式技能（`_from_plugins`），**行为式插件的处理器会残留在注册表**。
现在统一由 `_loaded`（plugin_id → category）追踪，目录删除时同时回收行为处理器。

## 12. 分阶段

- **阶段一（本文档 1–11 节）**：协议本身（已完成）。
- **阶段二（§13）**：`backend/plugins/qq-channel/`，第一个 service 插件，QQ 通道（已完成）。
- **阶段三（未定）**：plugin.js 版 service

## 13. 阶段二：QQ 通道插件（已实现）

`backend/plugins/qq-channel/` —— 一个目录加 `plugin.py` 入口（含 `plugin.json`；规模较大时可按职责拆为同目录模块，
当前包含 `common` / `inbound` / `outbound` / `identity` / `format` / `gateway` / `spec` 及一个装配入口），
使用官方 QQ 机器人 API v2：

| 方向 | 做法 |
|---|---|
| 接收 | WebSocket 长连网关（op10 hello → op2 identify → op1 心跳 → op0 dispatch），只订阅 `GROUP_AND_C2C_EVENT(1<<25)`；`GROUP_AT_MESSAGE_CREATE` 是入口 |
| 进 Copree | `send_gm_message` + `chat.group_delivery`（**与网页端同一条投递链路**：在线直推、离线暂存、唤醒 AI） |
| 出 Copree | 注册到 `chat.sinks` 的出口；只转发绑定群里 **AI** 发的消息 |
| 发 QQ | 群 `POST /v2/groups/{openid}/messages`、私聊 `POST /v2/users/{openid}/messages`；优先被动回复（带 `msg_id`：群 60 分钟 / 5 次，机器人在该群是群主或管理员时 50 次；私聊 60 分钟 / 4 次——见 `plugins/qq-channel/caps.py`），超时/超次转主动消息，并按 20/关系/分钟、60/Bot/分钟 限频 |

配置项（每个实例一份，加密项使用插件配置表）：`app_id`、`client_secret`(secret)、`target_agent_id`（身份识别）、`target_agent`（显示名）、
`copree_group_id`（可留空 = 只做私聊）、`qq_group_allowlist`、`dm_policy`、`dm_allowlist`。
**多实例**：一个实例 = 一个 QQ 机器人 + 其对应的 AI；「每个 AI 绑定自己的机器人」通过增加实例实现
（见 §13.4）。私聊见 §13.5。

### 13.1 为 QQ 通道新增的两个共用层

1. `app/chat/group_delivery.py` —— 「消息落库后由谁接收、如何接收」原本位于 WebSocket 路由中，
   与 WebSocket 本身无关。抽取后 **ws 路由与外部通道共用**：
   `message_view` / `fanout_group_message` / `wake_group_ai` / `forward_group_message_federated` /
   `maybe_vectorize_group_message`。`ws.py` 因此减少约 125 行，投递口径仍只有一处。
2. `app/chat/sinks.py` —— 群消息出口分发（可注册多个出口）。`send_gm_message` 原本硬编码「喂给绑定世界」，
   现在世界是第一个 sink，QQ 通道是第二个；新增通道无需修改核心。
   单个 sink 抛出异常时只记录日志：**外部通道故障不得影响「发消息」本身**。

### 13.2 已知限制（v1）

以下限制记录在插件文件头中，避免误判为缺陷。

- 多个 QQ 群共用一个 Copree 群时，**群**回复返回到最近一次发送消息的 QQ 群（私聊不受影响）
- 图片双向支持（入站保存为站内附件、出站发送 `msg_type=7` 图片消息，见 channel-plugins.md §4.8）；
  语音/视频/任意文件均可发送（富媒体 `file_type=3/2/4`，5MB 以内二进制直传，更大文件使用官方分片，硬上限 200MB）；入站语音仍使用官方提供的 `asr_refer_text`
- 私聊不校验「是否为 AI 的创建者」：QQ 侧没有身份锚，身份识别依赖绑定流程（下一步）
- 修改配置需要重启该实例（凭据在 `start()` 时读取并生效）

### 13.3 验证

- 用例 `tests/test_qq_channel_plugin.py`（7 条）：群往返、私聊往返、重复 `msg_id` 去重、群白名单、
  私聊策略 off/allowlist、**多实例一份配置对应一个实例（含各自凭据互不串用、删除配置即回收实例）**、
  非 AI 或非绑定群不外流、异常 sink 不影响发消息、媒体占位
- 实测：启用前不加载、启用后注册（owner=qq-channel、schema 5 项）、无凭据启动返回 False 并给出
  「未配置：AppID、ClientSecret、Copree 群 ID」、关闭后回收；后端全量测试 **185 passed / 0 failed**

### 13.4 多实例：一个插件，多份配置（协议调整）

实现 QQ 通道时遇到的实际问题：**同一个插件需要接入 3 个机器人**（每个 AI 使用各自的 AppID）。
原协议为「一个插件一份配置」，只能退化为「安装 3 遍插件」：同一个插件在页面上出现三次、
代码加载三次、卸载时逐一移除。问题来源是**配置多**，插件数量并未增加。

因此调整协议：**插件声明与实例分离**。

| 概念 | 含义 | 存储位置 |
|---|---|---|
| 声明（ServiceDef） | 该插件可作为服务运行：类 + 展示信息 + 配置 schema + 是否多实例 | 内存（`plugin/api.py`，导入时产生） |
| 实例（instance） | 该插件的一份配置 + 一个可独立启停的运行对象 | 配置表 `plugin_configs.instance` |
| 注册表 key | `plugin_id`（单实例）或 `plugin_id:instance`（多实例） | `PluginRegistry` |

配套改动（均以单一来源为目标）：

- `@service(multi_instance=True)` **只声明不实例化**；实例化由加载器按 DB 中的实例列表逐个创建，
  单实例插件是「实例固定为空串」的特例，**单实例与多实例共用同一条加载代码**，不维护两套逻辑
- `plugin_configs` 加 `instance` 列，唯一键变 `(plugin_id, instance, key)`
- 期望运行状态按实例存储（新表 `plugin_service_states`），取代 v3 最初加在 `plugins` 上的单列：
  一个插件的多个实例需要独立启停，单列无法表达
- 配置接口从「部分更新」改为**列表即真相**：`PUT /plugins/{id}/config {instances:[...]}`，
  未提交的实例被删除（先 stop 再回收）
- 注册表 key 带实例后缀，启停接口 `/admin/plugins/{key}/start|stop` 无需改动即支持实例
- schema 从**声明**读取（不再要求插件已加载），未启用的插件也可先查看配置项

### 13.5 私聊：AI 单独会话通道（协议调整）

群内 @ 为「公开说话」，私聊为「单独说话」。两者在 Copree 中属于两条不同的链路（群消息 / 私信会话），
因此私聊需要补齐对称的两部分，不能通过给群通道增加分支实现：

- 入站：`C2C_MESSAGE_CREATE` → `get_or_create_dm_session(QQ用户, 该AI的 user_id)` → `send_dm_message`
- 出站：`send_dm_message` 新增**私信出口分发**；`app/chat/dm_delivery.py` 与 `group_delivery.py` 对称，
  ws 路由与外部通道共用（`ws.py` 的私信分支也因此减少一部分）

Copree 的私信规则原本即为「**涉及 AI 免好友校验**」（用于防止人类之间的陌生人骚扰），
因此 QQ 用户私聊 AI 不需要先加好友，桥接无需为此设置例外。
`dm_policy`（everyone / allowlist / off）是该实例的收紧开关，默认 everyone。

## 14. 设计要点

- **统一体系**：将「目录即插件」与「服务插件」合并为一套，后续微信/飞书通道均只需作为 `plugins/` 下的一个目录加入
- **单一来源**：生命周期只有 `ServicePlugin` 一份实现；配置只有 `config.py` 一个入口；加解密只有 `crypto.py` 一份
- **零重复 UI**：运行态与启停沿用现有接口与卡片，仅补充「配置」部分
- **安装即可用**：与 skill 插件流程一致——放入目录、重扫、配置、启动
- **凭据保护**：机密加密存储，接口永不回显，审计只记录键、不记录值

## 15. 运行态快照（2026-12-18）

服务插件的运行态不再由列表与页面读取接口实时调用 `get_status()`。平台在 `plugin_status_snapshots` 表保存按 `(plugin_id, instance)` 索引的快照，读取方只读快照。

### 15.1 采集

- 后台任务 `app.services.plugin.status.worker_loop` 按 `PLUGIN_STATUS_INTERVAL_SECONDS`（默认 15 秒）采集全部已注册实例。启动流程在插件加载后启动任务，在服务插件启动完成后唤醒一次。
- 单实例调用超时为 `PLUGIN_STATUS_TIMEOUT_SECONDS`（默认 3 秒）；超时与异常写入 `error`，保留上一次成功的 `payload`，没有历史值时写入 `{"running": false}`。
- PostgreSQL 使用事务级咨询锁 `pg_try_advisory_xact_lock`，同一时刻只有一个后端实例执行采集；SQLite 使用进程内互斥锁。`/admin/plugins` 的列表只返回注册表元数据与快照。
- 单条快照超过 `PLUGIN_STATUS_MAX_BYTES`（默认 128 KB）时丢弃详情，仅保留 `running`，并写入错误信息。
- 实例启动、停止后立即更新快照中的 `running`；下一次采集写入完整详情。

### 15.2 读取与显式刷新

| 接口 | 行为 |
| --- | --- |
| `GET /plugins` | 只读目录、全局开关、用户偏好与外观载荷；不返回 `service` 运行态；不写库、不调用插件代码；支持 `category` 过滤 |
| `GET /plugins/service-status`（管理员） | 读取服务插件的实例配置与快照，不调用 `get_status()` |
| `POST /plugins/service-status/refresh`（管理员） | 唤醒本实例采集任务并立即返回；结果写入快照 |
| `GET /plugins/{id}/config`（管理员） | 读取配置与快照，不调用 `get_status()` |
| `GET /me/agents/{id}/channels` | 读取通道配置、配对名单与快照，不调用 `get_status()` 或 `hosted_status()`；通道卡片点「刷新名单」时重新调用 |
| `POST /me/agents/{id}/channels/{plugin_id}/refresh-status` | 显式采集当前通道一次并返回最新视图；通道卡片打开、切换与扫码等待期间调用 |
| `GET /admin/plugins` | 读取注册表元数据与快照 |

用户保存通道配置、启动通道、刷新登录二维码与重新登录后，平台在后台采集一次该通道，请求不等待外部网络。

### 15.3 插件作者要求

- `get_status()` 与 `hosted_status()` 需要在上限内返回，默认 3 秒；需要外部网络时使用带超时的请求，失败时返回可解释状态或抛出异常。
- 不要依赖 `get_status()` 在每次页面轮询时执行副作用；扫码推进由用户打开卡片时的显式刷新触发。
- 状态载荷必须可 JSON 序列化；超过大小上限时平台会丢弃详情。
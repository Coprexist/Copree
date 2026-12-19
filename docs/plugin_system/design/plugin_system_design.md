# 统一插件系统设计文档

> **服务定位**：Copree 的 DSH 式插件化：目录即插件，安装即生效；管理员在管理面板全局开放或关闭，用户在设置页启用或停用
> **版本**：v1.0
> **日期**：2026-08-17
> **文档规范**：统一结构、语言与命名规范

---

## 目录

1. [设计目标](#一-设计目标)
2. [插件协议](#二-插件协议)
3. [目录约定与扫描](#三-目录约定与扫描)
4. [两级开关模型](#四-两级开关模型)
5. [外观插件](#五-外观插件)
6. [技能插件桥接](#六-技能插件桥接)
7. [API 端点](#七-api-端点)
8. [数据库](#八-数据库)
9. [前端](#九-前端)
10. [关键文件索引](#十-关键文件索引)
11. [示例插件](#十一-示例插件)
12. [未来扩展](#十二-未来扩展)

---

## 一、设计目标

对齐 DSH（DeepSeek Harness）的插件体验，但保持 Copree 自研架构的简洁：

| 目标 | 说明 |
|------|------|
| **安装即生效** | 插件 = 一个目录 + `plugin.json`，放入插件目录即自动发现，无需修改代码，无需重启 |
| **两级开关** | 管理员在管理面板全局开放 / 关闭；用户在个人设置页启用 / 停用 |
| **统一协议** | 主题、技能、世界包等统一使用同一套 manifest 与启停机制 |
| **零门槛安装** | 复制目录即安装；后续提供 zip 一键安装 / CLI 命令 |

本期边界：不做运行时热加载 Python 代码（FastAPI 进程内动态 import 风险高）。
插件当前是**声明式资产**（变量包 / 技能声明），由宿主进程按开关状态消费。

---

## 二、插件协议

### 2.1 目录结构

```
plugins/
  <plugin_id>/
    plugin.json      # manifest（必填）
    style.json       # 主题载荷（category=skin 时）
    theme.css        # 可选的场景与组件样式（manifest 声明 css 时）
    palette.json     # 配色载荷（category=palette 时）
    effect.json      # 特效载荷（category=effect 时）
    skill.json       # 技能声明（category=skill 时）
    emoji.json       # 表情载荷（category=emojipack 时）
    plugin.py        # 服务插件（category=service 时）
```

目录名即插件 id（如 `skill-writing-studio`），全局唯一。

### 2.2 plugin.json 字段

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `id` | string | 否 | 插件 id；缺省取目录名，建议始终填写 |
| `name` | string | 是 | 显示名称 |
| `description` | string | 否 | 描述 |
| `category` | string | 否 | `skin` / `palette` / `effect` / `tool` / `skill` / `emojipack` / `world` / `service` / `other`，缺省 `other` |
| `version` | string | 否 | 语义化版本，如 `1.0.0` |
| `author` | string | 否 | 作者 |
| `icon` | string | 否 | 图标名称，前端映射表渲染为矢量图标（见 `frontend/src/components/PluginIcon.tsx`），最长 40 字符；未登记的名称回退默认图标 |
| `entry` | string | 否 | 载荷文件名；按 category 自动推断（skin→style.json、palette→palette.json、effect→effect.json、skill→skill.json、emojipack→emoji.json） |
| `default_enabled` | bool | 否 | 首次发现时的全局默认开关，缺省 `true`（安装即生效） |
| `tool_key` | string | `tool` 必填 | 工具入口标识：`palette-studio` 或 `appearance-studio` |

### 2.3 类别约定

| category | entry 载荷 | 消费方 |
|----------|-----------|--------|
| `skin` | `style.json`：结构色、角色色、材质、表面、形状、排版、滚动条、列表、页面级覆盖、推荐配色与可选 `art` 美术图片声明；可选 `theme.css`：场景层、组件与页面样式、有限动画 | 前端主题变量、场景背景、美术资源、作用域 CSS、列表与滚动条外观 |
| `palette` | `palette.json`：浅色与深色颜色组 | 前端配色变量 |
| `effect` | `effect.json`：事件动画、运行配置字段 | 前端事件动画与滤镜 |
| `tool` | 无载荷文件，manifest 声明 `tool_key` | 设置页工具入口（调色台、主题工坊） |
| `skill` | `skill.json`：`{skills:[{type,name,category,description,config_schema}]}` | 后端注册进 SkillRegistry |
| `emojipack` | `emoji.json`：`{usage, faces:[{id,name,emoji,file}]}` | 表情资源 |
| `service` | `plugin.py`：`@service` 定义 | 服务运行态与配置 |
| `world` | 预留 | 世界包（后续接入 market 世界商城） |
| `other` | — | 其他扩展 |

外观插件的载荷结构、颜色引用、对比度阈值、事件表与校验规则见 [外观插件开发指南](../../plugin-dev/appearance-plugins.md)。

---

## 三、目录约定与扫描

### 3.1 双目录

| 目录 | 位置 | 语义 |
|------|------|------|
| 内置 | `backend/plugins/` | 随代码走，git 跟踪，随部署分发 |
| 用户 | `$DATA_DIR/plugins/` | 持久化目录，覆盖内置同名 id（升级覆盖场景） |

### 3.2 扫描时机

- **启动**：lifespan 中 `sync_plugins_to_db` + `apply_skill_plugins`（技能类型在启动时可用）
- **懒同步**：每次调用 `GET /plugins` 前同步（安装即生效，无需重启）
- **手动重扫**：管理面板「重扫目录」→ `POST /plugins/rescan`

### 3.3 同步语义

磁盘是唯一事实源：新增插件插入数据库记录；manifest 变化更新字段；**目录消失时删除数据库记录（卸载）**，并级联删除用户偏好。

---

## 四、两级开关模型

```
生效(effective) = plugins.enabled(管理员全局) AND user_plugin_prefs.enabled(用户个人)
```

- **管理员全局**：`plugins.enabled`，管理面板「插件管理 → 统一插件」区切换（`POST /plugins/{id}/toggle`）
- **用户个人**：`user_plugin_prefs.enabled`，用户设置页切换（`POST /plugins/{id}/pref`）
- **默认**：无用户偏好记录时，`skin`、`palette`、`effect` 的 `user_enabled` 为 `false`，其他类别为 `true`。管理员关闭时用户无法启用（返回 403 提示）。
- **互斥**：同一时刻只生效一个 `skin` 插件与一个 `palette` 插件。启用一个插件时，后端把同类别其他插件的用户偏好设为 `false`，包括没有偏好记录的其他插件。`effect` 插件不互斥，每个事件由绑定表决定唯一来源。

---

## 五、外观插件

外观插件分为 `skin`（主题）、`palette`（配色）、`effect`（特效）与 `tool`（工具入口）四类。协议细节、校验规则与示例见 [外观插件开发指南](../../plugin-dev/appearance-plugins.md)。

### 5.1 职责边界

| 类别 | 载荷 | 生效方式 |
| --- | --- | --- |
| `skin` | `style.json`：`tokens`、`roles`、`material`、`colors`、`surfaces`、`shapes`、`typography`、`scrollbar`、`lists`、`pages`、`art`；可选 `theme.css`：场景层、组件与页面样式、有限动画 | 同类互斥；生效主题写入结构色、角色色、材质、表面与美术资源变量、形状、滚动条与列表变量，把推荐配色作为颜色来源的底层，并把页面级变量写入 `[data-page]` 节点；有效 `theme.css` 按需加载并在 `.theme-scene` 场景层绘制背景与装饰 |
| `palette` | `palette.json`：`light`、`dark` 颜色组 | 同类互斥；仅在 `color_mode = plugin` 时覆盖较底层的颜色组 |
| `effect` | `effect.json`：`events`、`runtime`、`config_schema` | 不互斥；事件绑定表决定每个事件的唯一来源；`css-filters` 插件按 id 升序取首个应用 |
| `tool` | 无载荷文件，manifest 声明 `tool_key` | 设置页展示对应工具入口（调色台、主题工坊） |

核心默认主题不是插件：无主题插件生效时使用核心默认结构色、角色色与材质。颜色来源分默认、自定义与配色插件三种；主题推荐配色在三种模式下都作为底层，自定义色与配色插件在其上覆盖。

### 5.2 前端应用链

前端由 `AppearanceProvider` 统一管理外观状态与根变量写入，其他组件不直接设置外观变量：

1. 登录后同步 `ui_prefs.appearance`、`theme_colors`、`theme_presets` 与 `effect_params`，并拉取 `/plugins`。
2. `applyAppearanceState` 清空上一次写入的外观变量（含按前缀清理的 `--theme-art-*`），按当前主题写入生效主题的结构色、角色色、材质、滚动条、列表与当前明暗模式的美术资源地址，再按颜色来源写入颜色组；`Layout` 把 `pages` 中当前页面的结构色与表面色写入 `[data-page]` 节点。
3. 根属性 `data-ui-density`、`data-color-mode`、`data-effect-appear` 同步当前外观状态。
4. `configureEffects` 编译事件绑定对应的动画样式，并让生效的 `css-filters` 插件参数生效。
5. 写入结果保存为 `copree-appearance-vars` 快照；首屏渲染前由 `bootstrapAppearance` 写回，避免首屏闪烁。

旧版 `utils/skin.ts`、`utils/userTheme.ts` 与 `AuthContext.applyThemeChain` 已移除。旧外观插件的 `skin.json` 不再被读取。

### 5.3 事件特效

根模块 `frontend/src/utils/events.ts` 定义统一事件表。表现事件共 7 个：`message:appear`、`message:reply`、`message:mention`、`message:revoke`、`message:send`、`unread:locate`、`typing`。历史消息加载不派发表现事件；特效运行时按绑定解析来源，在目标元素上播放编译后的动画，并遵守去重、优先级、并发与减少动效约束。事件名、目标与约束见 [外观插件开发指南](../../plugin-dev/appearance-plugins.md) 第六节。

### 5.4 回退与刷新

- 管理员关闭插件、用户停用插件或主题载荷校验失败时，前端回退核心默认主题；事件绑定保留原值，解析结果回退默认表现。
- 插件列表在登录后拉取，并在 60 秒轮询、页面切回前台、收到 `plugins:changed` 事件与打开设置页时刷新。
- 管理员在控制台修改插件开关、重扫目录、安装或卸载插件后，在线用户通过 `plugins:changed` 广播、页面切回或 60 秒轮询获得新状态。

## 六、技能插件桥接

### 6.1 skill.json 协议

```json
{
  "skills": [
    {
      "type": "writing_studio",
      "name": "写作工坊",
      "category": "inject",
      "description": "……",
      "config_schema": { "style": {"type": "string", "default": "default"} }
    }
  ]
}
```

### 6.2 注册规则（`services/plugin/skill_bridge.py`）

- 插件**全局启用**时，其声明的技能类型注册进 `SkillRegistry`（`app/utils/pure/skill_registry.py`）
- 管理员关闭插件或目录消失时，通过 `unregister` 注销对应类型
- 插件注册的类型记录在 `_from_plugins`，注销时只处理这些类型，**不删除内置类型**

效果：插件技能类型出现在 `GET /skills`（可用类型）中，AI 可按现有技能流程添加并使用。

---

## 七、API 端点

路由自动发现（`routers/` 目录即注册），前缀 `/plugins`：

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/plugins` | 登录 | 插件列表（含全局开关、用户偏好、生效状态、主题、配色与特效载荷）；只读，不调用插件 |
| POST | `/plugins/{id}/toggle` | 管理员 | 全局开放/关闭 |
| POST | `/plugins/{id}/pref` | 登录 | 用户个人启用/停用；`skin` 与 `palette` 互斥 |
| POST | `/plugins/rescan` | 管理员 | 手动重扫磁盘目录 |

其余接口（插件配置、外观校验与导出、插件商店与社区索引）见 [插件市场](../../plugin-dev/plugin-market.md) 与 [外观插件开发指南](../../plugin-dev/appearance-plugins.md)。

---

## 八、数据库

### plugins

| 列 | 类型 | 说明 |
|----|------|------|
| id | string(80) PK | 插件 id |
| name / description / category / version / author / icon | — | manifest 快照 |
| enabled | bool | 管理员全局开关 |
| builtin | bool | 是否内置（backend/plugins） |
| created_at / updated_at | datetime | 时间戳 |

### user_plugin_prefs

| 列 | 类型 | 说明 |
|----|------|------|
| id | int PK | — |
| user_id | FK users.id CASCADE | 用户 |
| plugin_id | FK plugins.id CASCADE | 插件 |
| enabled | bool | 用户个人开关 |
| UNIQUE(user_id, plugin_id) | — | 一用户一插件一行 |

迁移：Alembic `a9b8c7d6e5f4`（down_revision `e6f7a8b9c0d2`）。

其他插件相关表：`plugin_configs`（插件配置，多实例）、`plugin_service_states`（服务实例期望运行状态）、`plugin_migrations`（插件迁移记录）。表结构与迁移见 [插件协议 v3](../../plugin-dev/plugin-protocol-v3.md) 与 [插件存储](../../plugin-dev/plugin-storage.md)。

---

## 九、前端

| 文件 | 说明 |
|------|------|
| `src/utils/appearance/types.ts`、`apply.ts`、`pages.ts`、`storage.ts` | 外观协议类型、颜色组解析、根变量与页面级变量计算、页面标识与首屏引导 |
| `src/utils/effects/css.ts`、`runtime.ts` | 事件动画编译与运行时调度 |
| `src/utils/events.ts` | 统一事件表（业务事件与 7 个表现事件） |
| `src/context/AppearanceContext.tsx` | 外观偏好、自定义色、特效参数与插件列表的唯一状态来源 |
| `src/components/appearance/` | 外观设置、调色台、事件绑定、主题工坊与导入导出 |
| `src/pages/console/capabilities/PluginManager.tsx` | 管理面板「插件管理 → 统一插件」区：全局开关 + 重扫目录 |

---

## 十、关键文件索引

| 文件 | 职责 |
|------|------|
| `backend/app/services/plugin/catalog.py` | 扫描 / manifest 解析 / 载荷读取 / DB 同步 |
| `backend/app/utils/pure/appearance.py` | 外观载荷解析、CSS 白名单校验与问题列表 |
| `backend/app/services/plugin/store.py` | 安装包校验（含外观载荷）、安装与导出 |
| `backend/app/services/plugin/skill_bridge.py` | 技能插件注册 / 注销 |
| `backend/app/routers/plugins.py` | 插件 API（列表、偏好、校验、商店、导出） |
| `backend/app/models/plugin.py` | Plugin / UserPluginPref 模型 |
| `backend/app/utils/pure/skill_registry.py` | SkillRegistry（新增 `unregister`） |
| `backend/app/main.py` | 启动时插件同步 |

---

## 十一、示例插件

| id | 类别 | 说明 |
|----|------|------|
| `skill-writing-studio` | skill | 写作工坊（技能类型 `writing_studio`） |
| `keyword-autoreply` | skill | 行为插件示例：命中关键词时注入回复指令（`plugin.py`） |
| `skin-minimal` | skin | 主题插件示例：`style.json` 主题、推荐配色、滚动条、列表、页面配色与 `theme.css` 场景层 |
| `qq-channel` | service | 服务插件示例：QQ 官方机器人通道（多实例） |

复制示例目录，修改目录名与字段即可创建新插件。

---

## 十二、未来扩展

- [x] 插件市场：zip 打包、安装、更新与卸载
- [x] 外观插件：主题、配色、特效与工具入口
- [ ] 世界包（world 类别）接入市场一键导入，统一启停
- [ ] CLI 安装命令（与 DSH `plugin add` 一致的体验）
- [ ] 主题布局与图标包扩展（超出变量包与作用域 CSS）
- [ ] 插件审核与签名（公网分发安全）

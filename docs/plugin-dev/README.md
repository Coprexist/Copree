# Copree 插件开发文档

面向准备编写或分发 Copree 插件的开发者。本目录说明插件类型、协议、开发接口、校验、安装与发布流程；平台内部的加载、管理与回收机制见 [统一插件系统设计文档](../plugin_system/design/plugin_system_design.md)。

## 插件类型

| 类型 | 说明 | 入口文档 |
| --- | --- | --- |
| 外观插件 | `skin`（主题）、`palette`（配色）、`effect`（特效）、`tool`（工具入口）：设置界面主题、场景与事件动画、配色与工具入口 | [外观插件开发指南](./appearance-plugins.md) |
| 行为插件 | 通过 `@skill` 声明 AI 行为 | [插件协议 v2](./plugin-protocol-v2.md) |
| 服务插件 | 通过 `@service` 运行常驻服务，例如外部平台通道 | [插件协议 v3](./plugin-protocol-v3.md)、[写一个通道插件](./channel-plugins.md) |
| 世界工具 | 不使用 `plugin.json` 清单，由 `app/tools/` 注册表加载；为群视界添加工具 | [世界工具插件开发](./world_tools_plugin.md) |

使用 `plugin.json` 的插件类别定义（`skin` / `palette` / `effect` / `tool` / `skill` / `emojipack` / `world` / `service` / `other`）见 [统一插件系统设计文档](../plugin_system/design/plugin_system_design.md) 第 2.3 节。

## 快速开始

1. 确定插件类型，准备 `plugin.json` 与入口文件。
2. 在 `backend/plugins/<id>/` 或 `$DATA_DIR/plugins/<id>/` 创建目录并写入文件；目录名即插件 id。
3. 外观插件（`skin` / `palette` / `effect`）使用主题工坊校验并导出 zip，或调用 `POST /plugins/appearance/validate` 校验载荷；主题包可在 `assets/` 携带多张图片并在 `style.json` 的 `art` 中按浅色与深色声明，主题工坊提供图片列表并随包导出；其他插件按对应协议打包。
4. 由管理员在控制台「管理 → 能力与扩展 → 商城」上传 zip 安装；外观插件也可在「设置 → 个性化 → 工具 → 导入插件」安装。直接放入插件目录的插件由懒同步或「重扫目录」发现。
5. 安装校验、安全边界、两级开关与社区发布规则见 [插件市场](./plugin-market.md) 与 [外观插件开发指南](./appearance-plugins.md)。

## 按目标选择阅读路径

| 目标 | 阅读顺序 |
| --- | --- |
| 外观插件 | [外观插件开发指南](./appearance-plugins.md) → [插件市场](./plugin-market.md) |
| 行为插件 | [插件协议 v2](./plugin-protocol-v2.md) → [工具报错规范](./tool-errors.md) → [插件存储](./plugin-storage.md) |
| 服务插件（通道接入） | [插件协议 v3](./plugin-protocol-v3.md) → [写一个通道插件](./channel-plugins.md) → [环境上报接口](./environment-api.md) → [插件帧](./plugin-frames.md) → [插件存储](./plugin-storage.md) → [工具报错规范](./tool-errors.md) |
| 服务插件（其他常驻服务） | [插件协议 v3](./plugin-protocol-v3.md) → [插件存储](./plugin-storage.md) → [工具报错规范](./tool-errors.md) |
| 世界工具 | [世界工具插件开发](./world_tools_plugin.md) → [环境上报接口](./environment-api.md)（需要向 AI 提供环境时） |
| 接入 AstrBot / DSH 插件 | [生态转接协议 v1](./bridge-protocol.md) |
| 发布到社区 | [插件市场](./plugin-market.md) → [社区插件索引](../../community-market/README.md) |

## 文档索引

### 协议与规范

| 文档 | 内容 |
|------|------|
| [插件协议 v2](./plugin-protocol-v2.md) | 行为插件协议（语言中立，设计稿 v4）：`plugin.py` / `plugin.js` 入口、执行器与信任模型 |
| [插件协议 v3](./plugin-protocol-v3.md) | 服务类插件（`category: service`）、插件级加密配置、生命周期收敛 |
| [外观插件开发指南](./appearance-plugins.md) | 主题、配色、特效与工具插件的协议、事件表、校验、导入与导出 |
| [工具报错规范](./tool-errors.md) | 工具错误的声明与传播、`ToolError` 字段、禁止同步阻塞与超时规则 |

### 开发指南

| 文档 | 内容 |
|------|------|
| [写一个通道插件](./channel-plugins.md) | 外部平台接入：`channel` 块、出站出口、@ 提及翻译、通道自测、全量事件、信任边界 |
| [世界工具插件开发](./world_tools_plugin.md) | 为群视界添加工具：契约、注册、展示文案、外部目录、性能（中英双语） |
| [环境上报接口](./environment-api.md) | 插件向平台上报会话环境的公共契约：一个方法、扁平返回、一条判定规则、`text` 覆盖渲染 |
| [插件帧](./plugin-frames.md) | 插件代 AI 创建状态帧：manifest 的 `frames` 声明、命名空间边界、四个接口；帧归 AI 管理，其状态工具照常生效 |
| [插件存储](./plugin-storage.md) | 插件专用表：`migrations/NNNN_*.py`、表名前缀与 63 字节预算、只前滚与 checksum、卸载默认保留数据 |

### 安装与发布

| 文档 | 内容 |
|------|------|
| [插件市场](./plugin-market.md) | 三层信任、安装包安全边界、商店接口与社区索引直连安装 |
| [社区插件索引](../../community-market/README.md) | 社区层收录：`index.json` 字段、sha256 固定、更新与下架规则、verified 审阅清单 |

### 设计参考

| 文档 | 内容 |
|------|------|
| [统一插件系统设计文档](../plugin_system/design/plugin_system_design.md) | 平台内部：目录约定与扫描、两级开关、外观插件、技能桥接、API、数据库与前端 |
| [生态转接协议 v1](./bridge-protocol.md) | AstrBot / DSH 插件转接：目录嗅探、原语映射、兼容运行时与信任边界（设计定稿，兼容层实现中） |
| [生态转接待办清单](./bridge-todo.md) | P1–P4 实施项、验收标准与明确不做项（内部排期参考） |

## 通用约定

- **插件 id 与目录名一致**：目录名即插件 id；`plugin.json` 中的 `id` 可省略，缺省取目录名。
- **公共契约只有一份**：接口签名与常量从 `app/services/plugin/api.py` 导出；本目录文档只描述该契约，不另立定义。
- **运行权限**：包含 `plugin.py` 的插件与后端同进程运行，可访问宿主资源；平台不提供沙箱，仅安装可信来源的插件。安装包校验与信任层级见 [插件市场](./plugin-market.md)。
- **数据存储**：业务数据使用插件专用表，配置使用 `config_schema`，缓存与导出物写入 `data/plugin_data/<插件id>/`。详见 [插件存储](./plugin-storage.md)。

## 文档维护

- 新增插件开发文档放入本目录，不放入 `docs/dev/` 或 `docs/group_world/`。
- 修改被引用文档的路径或章节号前，检查引用点。

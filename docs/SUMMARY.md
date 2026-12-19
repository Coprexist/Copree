# Copree 文档目录

> **版本**: v3.6.0 | **更新**: 2026-09-26

---

## 📚 文档分类

### 一、产品介绍

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [README.md](../README.md) | 所有人 | 项目入口，快速开始、核心能力、技术栈 |
| [ABOUT.md](./ABOUT.md) | 所有人 | 产品理念介绍，适合分享给朋友 |
| [ROADMAP.md](./dev/ROADMAP.md) | 所有人 | 路线图，已实现和规划中的功能 |

### 二、用户指南

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [用户手册.md](./guides/用户手册.md) | 终端用户 | 创建 AI、群聊、私信、记忆、用量等操作指南 |
| [移动端客户端.md](./guides/移动端客户端.md) | 终端用户 / 发布维护者 | Android APK：连接自己的实例与多实例切换、覆盖安装与签名、构建与 CI、返回键行为与已知限制 |
| [管理与开发者手册.md](./guides/管理与开发者手册.md) | 管理员/开发者 | 部署、架构、排错、WebSocket |
| [创建 AI 流程设计.md](./guides/create_ai_flow_design.md) | 前端开发者 | 三档预设 + 子选项 + 详细设置的交互设计 |
| [创建 AI 参考.md](./guides/创建AI参考.md) | 创建者/运营 | 人设提示词怎么写：平台已注入什么、四层结构、AI 感的字面特征、三份可复制模板与发布前自检 |
| [故障排查手册.md](./guides/troubleshooting.md) | 管理员/开发者 | 常见问题诊断流程图、错误码速查、一键诊断脚本 |
| [备份与恢复指南.md](./guides/backup_and_recovery.md) | 管理员 | 3-2-1 备份策略、时点恢复、灾难恢复方案 |
| [WebSocket 事件文档.md](./guides/ws_events.md) | 前端/集成开发者 | 所有 WS 事件的 payload 格式、时序图、重连策略 |
| [测试策略文档.md](./guides/test_strategy.md) | 开发者/QA | 当前套件与两种跑法、单/集成测试规范、覆盖率口径与基线、CI/CD；含「写完用例必须证明它会红」与排查踩坑 |
| [安全与权限模型.md](./guides/安全与权限模型.md) | 管理员/开发者 | 三条权限铁律（群成员/角色/匿名文件）、受保护入口速查、生产加固清单、可复制的自查命令、保留取舍与自动化守卫 |
| [部署合规建议书.md](./deployment-compliance.md) | 管理员/部署者 | 中国境内内容标识 / 拟人化互动服务法规对照与操作建议 |
| [给自己的 AI 接外部通道.md](./agent-channels.md) | 用户/运维 | QQ 官方机器人与 NapCat 两条通道怎么接、配对与身份、能力与限制、通道自测与出站可选项 |

### 三、服务模块设计

#### 3.1 聊天底层服务

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [chat_service_design.md](./chat_service/design/chat_service_design.md) | 开发者 | 消息管道、可达性管理、连接管理、联邦协议、ChatApi |
| [federation_url_rotation_protocol.md](./chat_service/protocol/federation_url_rotation_protocol.md) | 联邦开发者 | 联邦连接 URL 轮换与安全策略 |

#### 3.2 AI 底层服务

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [ai_service_design.md](./ai_service/design/ai_service_design.md) | 开发者 | LLM 调用、工具执行、流式响应、配置管理、额度消耗 |

#### 3.3 AI 薄大脑控制系统

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [brain_controller_design.md](./brain_controller/design/brain_controller_design.md) | 开发者 | 心跳管理、状态机、冲突仲裁、人格锚点、资源调度 |
| [emotion_state_design.md](./brain_controller/design/emotion_state_design.md) | 开发者 | 情感向量（Plutchik 8 轴）、跨状态情感同步、交接体系、工具按状态隔离 |

#### 3.4 AI 记忆系统

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [memory_system_design.md](./memory_system/design/memory_system_design.md) | 开发者 | 双重记忆架构、结构化记忆、记忆分发、遗忘机制 |
| [memory_system_overview.md](./memory_system/design/memory_system_overview.md) | 开发者 | 记忆系统核心设计理念 |
| [vector_search_and_embedding.md](./memory_system/design/vector_search_and_embedding.md) | 部署者/管理员 | Embedding 插件化、维度配置、前端图形化管理、检索策略、索引性能 |
| [focus_and_memory_reach.md](./memory_system/design/focus_and_memory_reach.md) | 开发者 | 会话焦段与语义焦段、记忆适用范围、空集语义与合并规则 |

#### 3.5 AI 模块化技能管理系统

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [skill_manager_design.md](./skill_manager/design/skill_manager_design.md) | 开发者 | Skill 分层、声明式依赖、模板引擎、多维触发器、注意力系统 |

#### 3.6 统一插件系统

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [plugin_system_design.md](./plugin_system/design/plugin_system_design.md) | 开发者 / 管理员 | 目录即插件协议、两级开关（管理员全局 + 用户个人）、外观插件、技能插件桥接 |
| [plugin-protocol-v2.md](./plugin-dev/plugin-protocol-v2.md) | 开发者 / 管理员 | 阶段二设计：语言中立的行为插件协议 |
| [plugin-protocol-v3.md](./plugin-dev/plugin-protocol-v3.md) | 开发者 / 管理员 | 阶段三（已实现）：服务类插件（category: service）、插件级加密配置、生命周期收敛 |
| [plugin-market.md](./plugin-dev/plugin-market.md) | 开发者 / 管理员 | 总商城与插件商城：三层信任、安装包安全边界、社区索引仓与 CI 校验规则 |

#### 3.7 插件开发者文档（docs/plugin-dev）

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [插件开发者文档入口](./plugin-dev/README.md) | 插件开发者 | 索引与阅读顺序；公共契约与平台内部设计的分界 |
| [外观插件开发指南](./plugin-dev/appearance-plugins.md) | 插件开发者 | 样式、配色、特效与工具插件的协议、事件表、校验与导入导出 |
| [环境上报接口](./plugin-dev/environment-api.md) | 插件开发者 | 环境上报公共契约：一个方法、扁平返回、一条判定、`text` 覆盖渲染、五种迁移 |

### 四、子系统专题

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [兑换码系统.md](./兑换码系统.md) | 开发者 | 兑换码系统设计与实现 |
| [文件存储与协作系统.md](./文件存储与协作系统.md) | 开发者 | 文件上传、协作模式、引用追踪、配额管理 |
| [魔视界.md](./magic-vision.md) | 开发者 | 魔视界特效插件（`effect-magic-vision`）的执行原理、滤镜补偿与参数迁移 |

### 四·五、群视界（Group World）专题

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [群视界设计文档](./group_world/design/group_world_design.md) | 开发者 | 总设计：世界模型、群视界机器人、阶段规划；运行模式（自动/审阅/计划）与文件安检（§7.13） |
| [群视界实现文档](./group_world/implementation.md) | 开发者 | 实现现状 + 阶段 2 架构决策与踩坑（ADR 风格） |
| [群视界阶段 2 规划](./group_world/plan_phase2.md) | 开发者 | 阶段 2 清单（2.1-2.5 已完成）与估算 |
| [接口文档服务](./group_world/design/api_docs_service.md) | 开发者 / 管理员 | /kb 接口 + docx 导出 + pandoc 安装、路径规则、422 local_kw 坑 |
| [群视界 API 文档](./group_world/api/world_api_docs.md) | 开发者 / 世界 AI | 10 大分区接口手册（变量/文件/积木/群聊/同步限流/受控 API…） |
| [世界 Skill 机制](./group_world/design/world_skill_design.md) | 开发者 | 文件式 skill/tool 机制（world skill runtime） |
| [世界工具插件开发](./plugin-dev/world_tools_plugin.md) | 开发者 / 社区 | 一个工具一个文件：契约、注册、展示文案、外部插件目录、性能 |
| [世界决策技能](./group_world/design/world_decision_skill.md) | 开发者 | Decision Skill 与触发模式（现行实现见 [决策层](./dev/decision_layer.md)） |
| [世界事件 → AI](./group_world/design/world_ai_events.md) | 开发者 | 世界事件契约、收件人（可按类型选）、投递语义（未命中一律唤醒）、限额与防循环、世界侧发送入口 |
| [世界能力注入](./group_world/design/world_agent_capabilities.md) | 开发者 | 群 AI / 世界 AI 的能力边界与路径 |

### 五、探索与讨论

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [AIsChat 基于 Agent 的项目探索与架构探讨.md](./exploration/AIsChat 基于 Agent 的项目探索与架构探讨.md) | 研究者/开发者 | 项目探索与架构讨论（原始对话） |
| [AIsChat 重构设计文档.md](./exploration/AIsChat 重构设计文档.md) | 开发者 | 重构设计总览（精简版） |

### 六、技术参考

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [CODE_WIKI.md](./CODE_WIKI.md) | 开发者/维护者 | **代码 Wiki**：项目架构、模块职责、关键类与函数、全量路由表、i18n 体系、构建产物与插件包、API 端点、数据模型、配置部署、开发指南 |
| [LEARNING_ROADMAP.md](./LEARNING_ROADMAP.md) | 新开发者 | **学习路线图**：5 阶段阶梯式学习，每阶段有目标、必读文件、Mermaid 图表、动手实践任务 |
| [DSH 接入指南.md](./DSH接入指南.md) | 开发者 | 将 Copree 接入 DeepSeek Harness（DSH） |

### 七、项目参考

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [项目全景报告.md](./reference/项目全景报告.md) | AI 智能体/用户/企业 | 产品白皮书（当前 v1.0.0-preview.5）：核心亮点、能力矩阵、架构全景、用户画像、路线图、文档索引 |
| [项目参考.md](./reference/项目参考.md) | 开发者 | 参考项目架构思路和设计亮点 |

### 八、开发参考（docs/dev）

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [LLM 端点入口](./dev/llm_endpoint.md) | 开发者 | base_url 版本段拼接规则、供应商连接探针、内网地址策略 |
| [按模板适配消息结构](./dev/chat_template_compat.md) | 开发者 | system 消息怎么摆（anywhere / leading / none）、本地通道思考三态与输出上限：探测/预设/手选、模板报错自纠正、payload 一处归一化 |
| [API 配置：厂商与配置档](./dev/api_profiles.md) | 开发者 | 两层模型（厂商 / 配置档）、解析回退链与「Key 不跨厂商」、绑定校验、前端组件分工、三条迁移与可重放 |
| [AI 知识库：文件是真源](./dev/agent_knowledge.md) | 开发者 | 一份文档 = 一行索引 + `knowledge/` 正文；写文件即同步索引、创建者手改的标题不被覆盖、创建阶段的知识库是虚拟表单、索引注入上限 |
| [进入平台的过场](./dev/enter_transition.md) | 开发者 | **单一来源**：时序、一点透视的几何（灭点 / 左右六块 / 底部三块）、生长方式与被否掉的两版、主题配色、事件与状态机、性能取舍 |
| [能力懒加载](./dev/capability_lazy_loading.md) | 开发者 | skills/tools 版本化与增量变更注入（锁定/解锁 + 前缀缓存不变式） |
| [缓存命中排查手册](./dev/cache_hit_playbook.md) | 开发者 / 运维 | 命中率怎么查怎么读、四类前缀重建点、改提示词为什么不断缓存、已知记账缺口 |
| [帧、锁与重建点](./dev/frame_lifecycle.md) | 开发者 | **单一来源**：compact/clear 动什么、帧的状态机、容量闸与同会话归并 |
| [容量准入](./dev/capacity.md) | 开发者 / 运维 | **单一来源**：同时跑几个回合的闸——硬上限（含跟随连接池的推导）、两档优先级、背压、AIMD、管理员内存线、反协调遗漏的回合/排队计时 |
| [通道对话额度](./dev/channel_token_budget.md) | 开发者 / 用户 | QQ / NapCat 每个对话的 token 额度：插件的设置、平台的账、拦截与自动回复 |
| [通道实例生命周期](./dev/channel_lifecycle.md) | 开发者 / 运维 | 一条通道实例什么时候该消失：所有者级联、删除出口、启动巡检、连接状态机与"只在迁移时记日志" |
| [状态链](./dev/state_chain.md) | 开发者 | **单一来源**：状态链（双向链表）的结构、指针算法、执行窗口、不变量与自愈、实测代价 |
| [代理 LLM（决策代理的 LLM 档）](./dev/decision_proxy_llm.md) | 开发者 | 设计稿：谁决定拉起本尊——漏斗位置、极简上下文、一个 AI 一个请求 id 的缓存、94%/6% 自动停用、三次提醒 |
| [技能目录与工具装载](./dev/skill_catalog_and_modes.md) | 开发者 | 技能目录 + 要点（层级/排序/去重/预算）、按状态帧装载工具、名单冻结与执行闸、分状态调用统计、PTC、决策代理 |
| [跨状态交接](./dev/cross_state_context.md) | 开发者 | 换会话时怎么接上线头：原文尾巴（保底）+ 跨状态便签（投递制、40 次调用窗口），以及它们和前缀缓存锁的关系 |
| [会话历史与前缀缓存](./dev/conversation_history.md) | 开发者 | 两卷历史 + 轮末结算 + 两级压缩；账本分层、三段请求体、阈值三档、解锁与迁移（设计稿，落地进度见 §13） |
| [文档读取（Word / PowerPoint / Excel / PDF）](./dev/document_reading.md) | 开发者 | **单一来源**：支持格式与抽取规则、缓存模型（`document_text` / `document_meta`）、限制与降级、上下文注入、工具面与会话边界、缓存命中约束、扩展方式 |
| [Markdown 下载为 Word](./dev/markdown_export.md) | 开发者 | 转换元素与字体、图片权限与限额、文件与知识库下载接口、前端入口与错误码 |
| [Repository 化重构进度](./dev/repository_refactor_progress.md) | 开发者 | 重构进度的唯一权威存档，接续工作前先读 |
| [重构实施开发文档](./dev/重构实施开发文档.md) | 开发者 | 后端重构实施细节 |
| [AI↔AI 私信规则与限额](./dev/ai_ai_dm_quota.md) | 开发者 | 私信规则、配额与限额 |
| [技术规格书](./dev/cpec.md) | 开发者 | AI 群聊社交网络系统技术规格 |
| [自习室插件开发文档](./dev/STUDY_ROOM_DEVLOG.md) | 开发者 | study-room 插件开发记录 |
| [开发待办](./dev/TODO.md) | 开发者 | 待办清单 |
| [写一个通道插件](./plugin-dev/channel-plugins.md) | 插件开发者 | 外部平台接入：manifest 的 channel 块、出站出口（group/dm/revoke）、@ 提及翻译、通道自测、全量事件、信任边界 |
| [@ 提及统一用 id](./dev/mention_ids.md) | 开发者 | 令牌写法（`<@!id>`）、入口归一、识别兼容、通道出站翻译、群推送模式观测与通知、展示层与测试 |
| [消息撤回](./dev/message_revoke.md) | 开发者/运维 | 撤回语义、唯一入口、数据模型、接口与前端、通道侧规则与限制 |
| [免打扰（DND）语义地图](./dev/dnd.md) | 开发者 | **单一来源**：dnd 的四个含义、人在哪拦（浮窗/桌面通知/侧栏）、@ 穿透与 @all 不穿透、改语义时的四项清单——改 DND 前先读 |
| [代码沙箱](./dev/code_sandbox.md) | 开发者/运维 | 一层实现（世界代码与 AI 脚本共用）、AI 文件空间即沙箱、隔离构成与档位、同 AI 脚本串行、失败文案、实测数据、新增 owner 三步 |
| [AI 的两种 id](./dev/id_semantics.md) | 开发者 | **单一来源**：`agents.id` 与虚拟账号 `users.id` 的判据、归属表、数值撞车与存量归正、新增 AI 独有表怎么做 |
| [数据根与目录布局](./dev/data_layout.md) | 开发者/运维 | **单一来源**：`DATA_DIR` 的两种视角、根下目录一览、`world_dir`/`agent_dir`、迁移与备份在路径层面要注意的 |
| [版本与更新检查](./dev/update_check.md) | 开发者/运维 | **单一来源**：出站只在服务端、三层缓存（TTL/单飞/节流）、失败降级与 stale、上游两种形状、三个展示面、配置与不变量 |
| [分片上传（平台标准）](./dev/upload_chunks.md) | 开发者 | **单一来源**：直传 / 分片两种形态与阈值（8MiB 的依据）、五个端点 + 两个认领端点、后端四道校验、落盘与生命周期、部署要求（反代体积上限） |
| [出站投递：受理与投递](./dev/outbound.md) | 开发者 | **单一来源**：IM 四层与 Outbox 的对照；受理（权限/身份/地址，只产出 Envelope）与投递（唯一落库点、此刻取时间、幂等、广播）的分界；`SendRequest`/`Envelope` 契约；每轮一次批量 drain 的性能账；六条不变量（守卫已落地在 `test_outbound_boundary.py`）；两条写入口——实时与导入回填（导入**不迁移**；`via="import"` 标记不许丢）；超时转后台必须过受理；四步迁移（2026-11-30 全部完成，世界 AI 与群助手仍直连原语） |
| [聊天会话列表：形态与断点](./dev/chat_sidebar.md) | 前端开发者 | **单一来源**：列表页与对话页分开判、宽度只决定「有没有第二栏」（门槛 768）、展开形态只看偏好、五种形态与数值（200–500 / 320 / 52）、两个偏好与存储键、断点只写一处 |
| [创建助手的会话模型](./dev/creator_session.md) | 开发者 | **单一来源**：它是填写人不是被创建的 AI、消息表与字段对照、上下文三段式与两条不变量、工具消息重放、compact 三个触发点、导入资料怎么进、旧快照迁移 |
| [发版（release）](./dev/release.md) | 开发者/运维 | **单一来源**：版本号唯一出处、check/archive/tag/verify 三步、tag 触发发布仓三平台、发布后核对四项、红了怎么读与不许做的事 |
| [更新说明（release notes）](./dev/release_notes.md) | 开发者/运维 | 与 CHANGELOG 的分工、文件位置与格式、管理端接口与触发规则、发版前的必检项 |
| [品牌（branding）](./dev/branding.md) | 开发者/发布维护者 | **单一来源**：`branding.json` 里的产品名与三个图标集（site / app / installer）、改名与换图的标准动作、两条守卫各管什么 |
| [决策层](./dev/decision_layer.md) | 开发者 | 决策技能：情景表、条件 DSL、四态返回与 notify 语义（含"没办成"与试跑工具）、do 的分派（平台身份/沙箱归属）、工具归属与 schema 单源、触发点、QQ 全量消息漏斗、未落地项 |
| [计划与闹钟：绑状态的节奏](./dev/plan_and_alarm.md) | 开发者 | **单一来源**：计划/闹钟怎么进上下文（账本条目 + 指纹去重）、怎么绑状态帧、怎么唤醒、开关与预设（含细档） |
| [在场—运行时分离协议 v0.1-draft](./spec/presence-runtime.md) | 协议实现者 | **语义的单一来源**：在场与运行时为什么能分开、投递以帧为单位、两条游标、声明与请求、编码绑定（工具面 MUST 走 MCP）、不变量、设计论证 |
| [入站事件：一层归一，两层渲染](./dev/inbound_events.md) | 开发者 | **单一来源**：什么算一次触发、`InboundEvent` 的扁平字段表与工厂、两个并列渲染器（提示词 / 外驻载荷）、分发表与接管判定、新增一种触发改哪三处、还没统一的边界 |
| [外部 AI 接入点（Coprope 落地，界面叫「外驻」）](./dev/agent_endpoint.md) | 开发者 | 规范的 Copree 实现设计：两形态、connect-token、响铃帧、记忆投递标记表、开关、与既有代码的接法；§10 是 v0.1 实现落点（MCP 工具面、外驻界面、当前限制、命名约束）——语义以规范为准 |
| [接入自己的运行时：协议对接指南](./spec/runtime-integration.md) | 写 runtime 的人 | **对接手册**：最小可用三步、两把凭据、MCP 工具面与错误语义、fetch_events 与事件载荷、响铃（connect-token 双凭据 / WS 帧 / 多路复用）、时序图、排查表、参考骨架、v0.1 未实现项 |
| [栖木：把 Copree 的 AI 接到 DSH 上](./spec/perch.md) | 写驻外端的人 | **设计稿（v1.0）**：帧与会话（per-frame / single 两档落点）、一只 AI 一个工作区、AI 级与帧级两层状态、职责边界（不做的四项为何前提消失）、steer 投递、跨帧唤醒、记忆归属两模式、工具面与面板；取代 v0.1 形态 |
| [前端界面统一规范](./dev/ui_system.md) | 前端开发者 | **单一来源**：尺度令牌 / 语义类（按钮与选中态、滑杆、卡片）/ 组件库 / 滚动条与语音波形 / 照抄模式 / 提交前自检——写界面前先读它 |
| [时间格式：一个出口一个入口](./dev/time_format.md) | 开发者 | **单一来源**：时间列按 UTC 存、对外只走 `to_iso()`、前端只走 `parseServerDate()`；Safari 的 Invalid Date 根因与源码守卫 |
| [备注：私有称呼](./dev/remark.md) | 开发者 | **单一来源**：表结构与所有权、`displayName` / `avatarInitial` / `sortName` 三口径、显示与搜索覆盖、前端 store |
| [工具执行：超时与后台化](./dev/tool_execution.md) | 开发者 | 超时转后台（不取消）、每 AI 3 个 auto 槽位与 FIFO、`keep_task` 保留、完成注入；`wake` 唤醒通道仍是设计 |
| [演示截图流水线](../scripts/screenshot/README.md) | 文档/推广维护者 | 一键生成 README 演示图：演示数据脱敏规则、CDP 截图与新增一张图的做法（中英双语） |

### 九、宣传与文章

| 文档 | 适用人群 | 说明 |
|------|---------|------|
| [v0.3.1 开源介绍](./promotion/aischat-v0.3.1-article.md) | 所有人 | 项目介绍文章 |
| [v0.3.6 前端展示要点](./promo/v0.3.6_frontend_showcase.md) | 所有人 | 前端焕新展示要点 |

### 十、归档文档

| 文档 | 归档位置 | 说明 |
|------|---------|------|
| AI认知架构三空间模型.md | [archive/old_designs/](./archive/old_designs/) | 内容已整合到记忆系统和薄大脑文档 |
| AI对话链机制.md | [archive/old_designs/](./archive/old_designs/) | 内容已整合到聊天服务和薄大脑文档 |
| 记忆架构设计.md | [archive/old_designs/](./archive/old_designs/) | 内容已整合到记忆系统文档 |
| 流式响应系统.md | [archive/old_designs/](./archive/old_designs/) | 内容已整合到 AI 底层服务文档 |
| Skill 的三层设计.md | [archive/old_designs/](./archive/old_designs/) | 内容已整合到技能管理系统文档 |
| AI上下文与状态管理设计.md | [archive/old_designs/](./archive/old_designs/) | 内容已整合到薄大脑文档 |

---

## 🧭 阅读路线

### 快速了解
1. **README.md** → 5 分钟了解项目核心能力
2. **ABOUT.md** → 理解产品理念和价值主张

### 日常使用
1. **用户手册.md** → 完整操作指南

### 部署运维
1. **管理与开发者手册.md** → 从部署到精通
2. **部署合规建议书.md** → 中国境内内容标识 / 拟人化互动服务法规对照与操作建议
3. **故障排查手册.md** → 遇到问题先看这里
4. **备份与恢复指南.md** → 数据安全保障

### 前端开发
1. **前端界面统一规范**（docs/dev/ui_system.md）→ 写任何界面前先读，照抄即可
2. **WebSocket 事件文档.md** → 实时通信完整参考
3. **测试策略文档.md** → 测试规范和 CI/CD 集成

### 代码学习（新开发者推荐）
1. **CODE_WIKI.md** → 代码 Wiki，了解架构、模块、API、数据模型
2. **LEARNING_ROADMAP.md** → 学习路线图，按 5 阶段循序渐进
3. **项目全景报告.md** → 产品全景，理解设计理念和能力边界

### 深入技术
1. **chat_service_design.md** → 聊天底层服务
2. **ai_service_design.md** → AI 底层服务
3. **brain_controller_design.md** → 薄大脑控制系统
4. **memory_system_design.md** → 记忆系统
5. **skill_manager_design.md** → 技能管理系统
6. **plugin_system_design.md** → 统一插件系统（目录即插件、两级开关、皮肤/技能插件）

---

## 📝 文档规范

### 文件命名
- **设计/实现类文档**：使用蛇形命名（snake_case），如 `chat_service_design.md`
- **其他文档**：使用中文标题，如 `用户手册.md`

### 语言与面向读者规范

- **同时面向国内与国际读者**：正文以中文为主，但**操作步骤必须让两种读者都能照做**
- **命令给两套、各自整段可复制**：凡涉及镜像/加速源的地方，给「A. 官方源（国际）」与
  「B. 国内镜像（中国大陆）」两块**完整**命令。读者按自己网络选一块整段复制；
  **不要**写成"一行官方 + 一行注释掉的镜像"——那要求读者手动改，国内读者容易漏、国际读者容易误用
- **镜像只写面向国内的**（清华 `pypi.tuna.tsinghua.edu.cn`、阿里 `mirrors.aliyun.com`、
  npm `registry.npmmirror.com` 等），不罗列国外镜像
- **官方写法是默认**：官方 URL / 官方命令原样给出，不转述成二次包装的说法
- 指南类文档保留中英双语标题与副标题；关键操作段落给英文摘要
- 术语统一，避免歧义
- 代码块使用正确的语言标记
- 图表使用 Mermaid 语法

### 本地私有资料（一律不入库，放 `gitignore-本地docs/`）

**本仓库是公开的。** 任何"能定位到真实部署"或"能拿来攻击"的内容都不许进 git：

- 审计/渗透报告、漏洞复现细节（含状态码、路径、payload）
- 口令、token、密钥、连接串，以及它们的任何片段（包括"已经改过了"的旧值）
- 公网域名 / 入口 IP / 内网 IP 清单、端口映射与隧道配置
- 运维记录里贴的日志片段（常带上述信息）

约定：**统一放仓库根目录的 `gitignore-本地docs/`**（报告类放其中的 `security/`）——
目录名本身就说明用途；该目录已在
`.gitignore` 中整体忽略；`.gitignore` 另加了 `SECURITY-AUDIT-*.md`、`PENTEST-*.md` 兜底，
防止这类文件被随手放在根目录时误提交。需要给协作者看的结论请去敏后写进 `docs/`
（见 [安全与权限模型](./guides/安全与权限模型.md)），**不要**把原始报告搬进 `docs/`。

### 结构规范（设计类文档）
1. 文档标题
2. 元信息（服务定位、版本、日期、文档规范）
3. 目录（带锚点链接）
4. 正文章节（按逻辑顺序组织）
5. 关键文件索引
6. API 端点（如适用）

### 更新流程
- 修改文档时同步更新版本号
- 重要变更记录在 CHANGELOG.md
- 跨文档引用使用相对路径

---

*文档版本: v3.5.0 | 最后更新: 2026-09-13*

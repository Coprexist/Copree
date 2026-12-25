# CHANGELOG

本 CHANGELOG 遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/) 的结构：未发布段在最上、版本按发布时间倒序、日期用 ISO 8601、一条改动一个条目；版本号遵守[语义化版本](https://semver.org/lang/zh-CN/)。

分类在 Keep a Changelog 的六类之上做了细分（读者按「加了什么 → 修了什么 → 内部调整」的顺序看）。
分节名有两种写法：`类别`，或 `类别 — 主题`（前者决定归类与排序，后者只是给人看的标题后缀）：

| 本文件的分类 | 对应 Keep a Changelog | 收录什么 |
| --- | --- | --- |
| ✨ 新增 | Added | 新功能、新能力 |
| 🐛 修复 | Fixed | 修掉的问题，写清根因 |
| 🔧 变更 | Changed | 行为或结构变化（混合类，归不进下面几类时用它） |
| ⚡ 性能 | Changed | 更快、更省 |
| ♻️ 重构 | Changed | 结构变化，行为不变 |
| 🗑 移除 | Removed | 删掉的功能与入口 |
| 🎨 界面与交互 | Changed | 外观、布局、操作 |
| 🔒 安全 | Security | 安全相关 |
| 🧹 清理 | Removed | 死代码与冗余 |
| 🧪 测试 | Changed | 测试基建 |
| 📝 文档与工程 | Changed | 文档、构建、流程 |
| 🔧 开发工具与测试 | Changed | 本地工具链 |
| 📦 依赖更新 | Changed | 依赖升级 |

写入走 `scripts/changelog.py`（唯一入口）：`add` 按上表顺序插到该分节末尾，`check` 校验结构
（重复分节、版本倒序、空分节、空行），`merge` 合并重复分节并排序，`rename` 把旧写法换成规范名，
`dedupe` 合并重复版本块。

> **当前阶段**：v0.4.16（0.4.x 线的收口版本）— 世界积木「色牌 · 抢灯」（大厅 + 四张桌子 + AI 对局）+ 灵魂档案 2.0（知识库原样进出、记忆不丢刻度）+ 私信被丢弃与世界事件账本两处根因修复 + Windows 安装器编码修复。
>

## [未发布]
### ✨ 新增

- 聊天页新增当前会话的消息搜索。聊天头部放大镜按钮或 `Ctrl+F` / `⌘+F` 打开搜索栏，输入后按防抖 280 毫秒请求服务端；`GET /gm/{group_id}/messages/search` 与 `GET /dm/{session_id}/messages/search` 搜索当前会话全部历史，匹配正文与附件文件名、按字面处理 `%` 与 `_`、排除撤回消息，按消息 id 倒序返回 `total`、`has_more`、`before_id` 游标、命中片段与 `matched_in`。结果面板显示发送者、时间与高亮片段，上一条/下一条按钮或 `Shift+Enter` 切换命中，结果分页每页 20 条；点击结果跳转到目标消息并高亮。目标不在已加载窗口时，`GET .../messages/around` 返回目标前后连续一页替换列表；窗口下方仍有未加载消息时，实时消息先暂存并在加载到最新后合并，回到底部按钮直接加载最新一页，发送消息前先回到最新，未读线显示与已读跟随在该期间暂停。

- 文件预览弹窗支持视频文件：图片、PDF、DOCX、文本、HTML 与音频之外新增 `video/*` 类型，使用浏览器原生播放器，带进度条、音量与浏览器全屏，进度拖动按 Range 请求取分片；视频加载失败或浏览器不支持该格式时显示说明与下载按钮。聊天气泡、文件页与 Agent 详情页共用该弹窗。

- 栖木统一 Copree 地址：设置页「栖木」分区维护所有 AI 共用的地址，可填后端根地址或直接粘贴外驻页面的 MCP 地址，保存时去掉 `/agent-endpoint` 及之后的路径；修改后同步全部实例并重启事件循环。添加 AI 时从宿主模式清单选择模式（「默认」沿用 DSH 默认模式）并可填工作区名称。

- 栖木工作区与会话命名：工作区默认标题取平台 AI 名（添加时可填自定义名称）；新建会话写入用户标题「AI 名 · 群聊 <id>」「AI 名 · 私聊 <session_id>」「AI 名 · AI 级」或「AI 名 · 单会话」。启动时补齐专用工作区的空标题及其中的空标题会话，同名追加序号；已有标题与复用工作区里的用户会话不变。

- 外驻事件附件新增 `kind` 字段：`image`、`audio`、`document`、`text`、`file` 由文件名与 MIME 派生；事件载荷不包含平台存储路径、文件字节、正文或抽取摘要。`tests/test_inbound_transport.py` 覆盖类别派生与载荷形状。

- 栖木将事件附件内联呈现：图片附件在投递前通过 `attachment_render` 取原图并存入 DSH 附件存储，作为 `image` 内容块加入事件消息；文档与文本附件在投递前通过 `attachment_read` 取前 30 行、最多 1200 字预览。预取失败只写说明，不阻断投递。

- MCP 工具结果支持图片：`tool_call_result` 把结果中的图片 data URL 转为 MCP `image` 内容块，`structuredContent` 与文本块保留图片元数据；`attachment_render` 支持图片附件并返回原图；栖木解析 `image` 内容块并在 `copree_*` 工具输出中显示图片。

- AI 调用 `send_voice` 时可传可选参数 `speed`，取当前语音平台的原生刻度，不填或传 null 时使用平台默认且请求体不写该字段。允许范围按「厂商预设覆盖 → 协议分支默认」解析：Breeze 0.5–2.0、ElevenLabs 0.7–1.2、MiniMax 0.5–2.0、OpenAI 与 Azure OpenAI 0.25–4.0、Google Cloud 0.25–4.0、百度 0–15 整数、讯飞 0–100 整数、腾讯云 0.6–2.5；不支持或未核实的平台不暴露该参数。`send_voice` 的 `speed` 参数 schema 按当前 AI 的语音平台生成，群聊、私信、闹钟与外驻 MCP 使用同一份；执行时校验类型、整数与范围，报错写明当前平台、允许范围与「不填使用平台默认」。省略 `speed` 时 MiniMax、Google Cloud、百度不再发送硬编码的默认语速字段。

### 🐛 修复

- 会话未读状态只由前端本地推算，服务端已读位、实时消息与会话列表快照不一致时，角标可能残留或重复累计。私信与群聊的 `POST /read` 在事务内返回 `unread_count`、`first_unread_message_id`、`last_read_message_id` 与 `last_message_id`；前端 `useReadCursor` 用快照覆盖会话列表未读，本地最后消息 id 大于快照 `last_message_id` 时丢弃过期快照，响应缺少快照或请求失败时重拉列表。打开会话的自动标读请求不携带 `last_read_message_id`，由服务端推进到请求时的最大消息 id；实时消息按 id 与会话最后消息比较，同一条消息不重复累计未读。

- 免打扰下的非 @ 群消息会先唤醒状态帧并占住执行窗口，随后决策返回不回复，帧停在 active + running，其他会话的私信只记未读、AI 不再回复。群聊改为先按 `decide_action` 做唤醒判定，不唤醒时只调用 `record_stimulus` 记录有人找过，不占窗口；唤醒后未实际开跑由 `release_wake` 回收；续跑使用 `wake_parked_frame` 并保留步数额度，判定不唤醒时调用 `dismiss_stimulus` 清掉未读，私信续跑只在确实正忙时跳过。

- 私信里的系统通知会话在列表显示为「未知:0」：桌面版新库由 `create_all` 建表，迁移链不写入系统账号；系统通知以 `sender_id=0` 发言后，对方资料与发送者查询都找不到该行。`chat/dm.py` 对系统身份直接返回 `name="系统"`、`type="system"` 的对方资料与 `sender_type="system"` 的消息身份，`display_names` 对 0 返回「系统」，`send_dm_message` 对系统发送者跳过 `users` 查询与好友检查；`executor.py` 的 WebSocket 推送沿用同一身份。

- 桌面版新库与缺少系统账号的旧库在启动时不补 `users.id=0`。`db_migrate.ensure_system_user` 在 `prepare_database` 末尾幂等补建该行（`username="系统"`、`type="system"`、`is_active=false`，密码哈希原像不保存），已有 `id=0` 的行不覆盖。

- 入场后到达的实时消息在消息区被判定为已看后只从本地未看列表移除，服务端已读位不推进；离开会话或刷新后未读重新出现。`ChatView` 的 `handleLiveSeen` 按已看消息的最大 id 上报已读，不再要求贴底。

- 搜索切换结果时视角移动方向错误：定位先按累计高度估算并瞬移 `scrollTop`，再平滑校正到真实位置，而估算漏掉头部让位与包装偏移，校正方向固定向下，切换任何结果都看到视角从上往下滑一段。箭头与结果的对应关系不变（上一条较新、下一条较旧）。`MessageList.scrollToMessage` 改为先用目标实测矩形与 `resolveLocatePosition` 计算消息可见区位置（扣除顶部让位与底部输入区；短消息居中，超过可见区 72% 的长消息顶部对齐并留 8px），再从当前滚动位置直接 `scrollTo({ behavior: 'smooth' })`；窗口替换后在 `useLayoutEffect` 中即时落位，虚拟化窗口外的目标即时移窗后只做一次精确对齐；`locateRunRef` 与 `searchLocateSeqRef` 让连续切换只跟随最后一次定位与请求；自动滚动期间虚拟窗口跟随视口。

- 修复代理 LLM 的配置解析：按 `ApiCallConfig` 取本尊的 LLM 配置与可用性，不再按旧元组解包；12-16 起判定全部退回启发式的故障恢复。

- 修复站内消息触发的 AI 回复在 QQ 群被动回复窗口过期后发不出去：群聊改走主动消息（不带 `msg_id`），按能力快照的 `allow_proactive_msg`、发送节流与每群 24 小时 1000 条额度发送，并回写通道归属与消息 id。

- 修复 QQ 通道能力快照不随群消息刷新：收到群消息时后台探测一次，出站需要时按需探测；`GROUP_BOT_PROACTIVE_MSG_CHANGE` 事件更新主动消息开关，探测失败时保留事件写入的值；管理员每条消息 50 次被动回复上限随之生效。

- 修复没有入站路由时站内触发的 AI 回复无法确定 QQ 目标群：`group_map` 唯一指向该 Copree 群时按主动消息发送；多个 QQ 群共用一个落点群时仍不猜目标群并通知主人。

- 同一路径存在历史版本行时，`send_file` 按路径发送文件失败：`ai_file()` 用 `scalar_one_or_none()` 按路径取行，同路径新旧两行触发 `Multiple rows were found`。`file_metadata` 新增 `is_current` 当前版本指针与部分唯一索引 `uq_file_metadata_current_path`（迁移 `0165`）；`file_service.current_file_at_path` 成为按路径读取当前版本的唯一入口，`ai_file`、`ai_read_file`、`ai_write_file`、`ai_move_file`、`ai_delete_file`、`ai_share_file`、`_adopt_into`、`unkeep_from_my_files`、`upload_file`、表情登记与 Markdown 导出统一经该入口。写入经目录与路径两级事务咨询锁、保存点、同目录临时文件与 `os.replace` 完成，覆盖时旧当前行降级为历史行并保留，失败时恢复磁盘字节与数据库状态；同一路径跨 owner 共享时只有内容相同才共享字节与物理键。`ai_file` 与 `is_file_owner` 同时匹配 `agents.id` 与虚拟账号 `users.id`；`send_file` 区分磁盘存在但未登记与不在文件空间，不自动登记；删除与回收仅在最后一个持键行删除时移除磁盘文件；`add_file_collaborator` 将 `human` 归一为 `user`。新增 `scripts/verify_file_versions.py` 自检与 `tests/test_file_path_versions.py` 回归测试；`scripts/backfill_physical_key.py` 改为对照磁盘刷新当前版本行物理键并清空历史行键（部署后运行，补齐表情行与跨 owner 共享行的物理键，并刷新数据卷设备号变化导致的旧键）。`file_write` 与 `send_file` 的工具说明补充登记要求。

- PDF 附件在预览弹窗中显示为白色空白：下载接口对所有文件返回 `Content-Disposition: attachment`，Chrome 与 Edge 在 iframe 中不渲染附件响应，内置 PDF 查看器不启动。`GET /fs/download/{file_id}` 新增 `inline` 参数，只对 PDF 返回 `Content-Disposition: inline`，并按 `.pdf` 扩展名把存量 `application/octet-stream` / `text/plain` 行的响应类型纠正为 `application/pdf`；其他类型即使带 `inline=1` 仍返回 `attachment`。`fileDownloadUrl` 增加 `inline` 选项，预览 iframe 使用 inline 地址，下载按钮保持 attachment 地址。

- 文件预览弹窗的全屏按钮只将弹窗放大到视口，仍保留遮罩、圆角与弹窗外边距。全屏改为调用浏览器 Fullscreen API（复用 `utils/fullscreen.ts`）对弹窗元素请求全屏；请求被拒绝或环境不支持时退到无遮罩、无圆角、无边距的铺满视口样式。全屏下的 Esc 只退出全屏，不关闭弹窗；打开转发与 SVG 导出弹窗、关闭或卸载弹窗时退出全屏。

- 视频附件在预览弹窗中打开后停在首帧，需要手动点击播放。`<video>` 增加 `autoPlay` 与 `preload="auto"`，并在元数据就绪（`canplay`）后再尝试调用 `play()`；浏览器拦截带声音的自动播放时保持暂停，不改用静音。

- 外驻公网入口：前端 nginx 增加 `/agent-endpoint/` 反向代理（含 WebSocket 升级），外驻页面给出的 MCP 地址与响铃长连接可直接使用；此前 `/agent-endpoint/mcp` 落到静态资源并返回 405。

- 外驻调用 `attachment_read` 与 `attachment_render` 时，工具按平台会话查找附件，私信与作用群之外的可见附件返回找不到；`execute_tool` 在上下文中标记 `external=True`，共享附件访问服务按该 AI 可访问的消息附件校验 `file_id`。`file_fetch` 在外驻上下文中要求 `file_ids`，`message_id` 与 `indexes` 只在平台会话上下文内可用。

- Copree DSH 页发送图片只把工作区路径写进 DSH 会话，模型需要再调用看图工具才能看到图片。DSH 桥接在图片落盘后把 PNG / JPEG / WebP / GIF 作为 `image` 内容块随消息投递，工作区路径继续保留；SVG 等不支持内联的格式只落盘并保留路径。`bridge-smoke.mjs` 覆盖图片内容块、数量上限与格式回退。

- 非经典主题在弹窗顶部露出直角：主题 CSS 把 `.top-bar` 的圆角改为 0 时覆盖了弹窗头部的继承圆角。`.top-bar:first-child:not(.top-bar-nav)` 改用 `!important` 固定上两角；`check-appearance.mjs` 增加回归断言。

- AI 详情 API 页的「请求链路 →」只对管理员显示，普通用户即使有日志权限也看不到入口。`GET /agents/{id}/api-chain` 增加 `logs_available`；普通用户有权限时跳转 `/agents/{id}?tab=logs`，管理员跳转 `/admin?tab=convlog&agent={id}`；无权限时不显示入口。

- DSH 桥接宿主没有 `commands` 服务时，注册阶段直接读取受保护属性抛错，命令路由与桥接无法启动。`createCommandsPort` 改由容错探测获取服务；缺失时命令接口返回 501，桥接其余路由正常注册。

- `send_file` 与 `send_voice` 只传 `target_user_id` 时不再误报「不能同时指定 group_id 和 target_user_id」。显式传 `group_id` 与 `target_user_id` 均非空才判定冲突；`group_id` 传空字符串、0 或 null 视为未填，只传用户 ID 时发私信，不被当前会话的群聊 ID 顶掉。目标解析抽到 `tools/chat_social/targets.py`，两个工具共用。

- `bili_subtitle` 的稿件清单改用 WBI 签名的 `/x/player/wbi/v2`。旧接口 `/x/player/v2` 会间歇返回全部 `subtitle_url` 为空的清单，或把其他视频的稿子挂在当前视频下，导致连续出现「稿件对不上」；WBI 接口失败时回退到旧接口，仍由 `_ai_url_of()` 校验稿件归属。所有稿件地址为空时单独提示「稿件地址都是空的」，不再误报为串台。

### 🔧 变更

- 代理 LLM 的判定提示词按文案规范改写；判定先检查「你：」此前的发言有没有得到回应，再决定是否唤醒本体。

- 代理 LLM 的消息行新增时间（`MM-DD HH:MM`）；判定传固定的 `user_id`（一个 AI 一个请求 id），跨群命中前缀缓存。

- 同步 QQ 通道规则与文案：官方群聊主动消息可用（单群 20 条/分钟、每群 24 小时最多 1000 条，Bot 维度认证 60/qpm、未认证 30/qpm；群主或管理员可在 QQ 客户端关闭「接收主动消息」）；私聊窗口过期后的能力改为互动召回口径；平台 `channel_rules` 不再写死「只能被动回复」，各通道规则由 `prompt_rules` 声明。同步更新插件三语限额、README、通道文档与注释。

- 文件 MIME 的统一解析补充视频扩展名（`m4v`、`mov`、`ogv`），缺失或为 `application/octet-stream` 的 MIME 按扩展名兜底；Agent 详情页删除独立的扩展名映射并复用 `resolveMimeType`。

### ♻️ 重构

- 会话已读状态的纯逻辑集中到 `frontend/src/utils/chatReadState.ts`：消息 id 边界、已读快照解析与覆盖判据、实时消息关系与已读目标合并；`ChatView` 用 `messageIdBounds` 维护分页游标与首屏未读上界，`useChatLists` 用 `findConversation`、`patchConversation` 统一群聊与私信列表项更新。`app/chat/unread.py` 的 `dm_read_state` 与 `group_read_state` 共用快照字段组装。

- 文件预览弹窗的全屏状态、浏览器 Fullscreen API 失败回退、ESC 与卸载清理统一收进 `useElementFullscreen` hook；`utils/fullscreen.ts` 拆出 `enterFullscreen` 与 `exitFullscreen`，`toggleFullscreen` 复用两者。对外行为不变。

- 附件类别判定统一到 `app/utils/pure/attachment_kind.py`，文档格式表与文本附件规则由该模块提供，`document_text` 与 `multimodal` 复用同一实现。新增 `app/services/content/attachment_access.py` 作为按查看者解析附件的共享入口，`attachment_read` 与 `attachment_render` 只保留参数与结果转换。

### 🎨 界面与交互

- 「AI 本体设置」弹窗的「更多设置 / 取消 / 保存」操作栏从卡片外的粘附底栏移到卡片内部底部，并使用公共 `DialogFooter`。`Modal` 的 `footer` 槽改为渲染 `DialogFooter`，底部操作条的内边距、安全区、底部圆角与背景只在 `DialogFooter` 定义；`ProviderEditor` 与 `ProfileEditor` 的 footer 去掉重复包裹。

- 接入厂商弹窗的「默认 Key」说明、厂商卡片空配置档状态、保存成功后的提示与「默认配置」页补充说明：接入只创建厂商；填入默认 Key 不会自动创建配置档或默认配置，该 Key 只供名下配置档共享。

- 未读线打勾从逐条停留判定改为已读前沿：滚动停止 80 毫秒后，取消息区可见范围内达到可见比例的最新一条消息作为前沿，前沿及之前的未读候选与实时消息即视为看过，不设停留时长，也不再要求离开可见范围或回到会话底部。已读上报合并窗口从 800 毫秒缩短为 400 毫秒。

- 聊天头部操作区增加搜索按钮，搜索栏覆盖头部并保留底部输入区；搜索结果面板支持加载中、无结果、失败重试与加载更多，点击面板外部收起并保留当前命中。`[data-message-id].chat-search-hit::before` 为搜索定位到的消息绘制整条圆角高亮框：左右各扩展 8px（桌面 12px）、上下各扩展 4px，底色 10% 透明度、1px 描边 24% 透明度，出现时淡入 0.32 秒；「回到底部」按钮在消息窗口下方还有未加载历史时改为直接加载最新一页。`chat` 命名空间新增 14 个搜索文案键并同步中英日三语。

- 搜索切换命中时高亮随定位到达才切换：滚动途中保留上一条命中的高亮，到达目标、滚动停住或 1500 毫秒超时后，新高亮加上且旧高亮在同一状态更新中移除；连续切换只在最后一次定位到达时切换；清空输入、关闭搜索与会话切换立即清除高亮，定位失败保留当前高亮并提示。`MessageList.scrollToMessage` 增加 `onArrived` 回调，`isLocateSettled` 统一到达判定。

- 管理台「反馈问题」弹窗的提交 Issue 图标由 GitHub 的猫形轮廓改为 Bug 图标，避免被误认成腾讯元宝图标。

### 🧪 测试

- 新增 `frontend/scripts/check-read-state.mjs` 断言表与 `backend/tests/test_message_pagination.py`；`test_unread_positions.py` 与 `test_dm_mark_read.py` 覆盖已读接口快照、相同 `created_at` 下的 `before_id`/`after_id` 分页及好友申请通过流程。

- 新增 `backend/tests/test_wake_gate.py`，覆盖免打扰非 @ 群消息不占窗口、免打扰 @ 仍通过统一决策、记录不唤醒、未开跑唤醒回收与轮转保留步数；`test_dm_ai_trigger.py` 增加限额拒绝只记录不占窗口的断言。

- 新增 `backend/tests/test_system_identity.py`，覆盖系统会话在没有 `users.id=0` 的库中显示为「系统」、系统通知发送返回 `system` 身份、`ensure_system_user` 幂等且不覆盖已有行。

- 新增 `backend/tests/test_chat_search.py`，覆盖字面匹配与通配符转义、撤回消息排除、附件名命中与 JSON 键不误命中、分页与 `before_id`、群成员与私信参与者鉴权、定位窗口边界与跨会话拒绝；新增 `frontend/scripts/check-chat-search.mjs` 断言高亮区间与片段切分、分页合并去重、命中步进与搜索响应归一化。

- 新增 `frontend/scripts/check-scroll-locate.mjs` 断言表，钉住消息可见区扣除头部与输入区、短消息居中、长消息 72% 阈值顶部对齐、top 模式、滚动位置上下夹紧与定位到达判定（`isLocateSettled`）。

- 新增代理 LLM 配置解析、消息时间、被搭理判定与缓存请求 id 的回归测试。

- 新增 QQ 通道主动消息回退、群开关关闭、平台错误码（40034105 / 40034100）、每群 24 小时 1000 条额度、管理员 50 次被动回复、能力探测与开关事件，以及无入站路由时按 `group_map` 发送的回归测试。

### 📝 文档与工程

- 新增 `docs/dev/read_state.md` 说明未读口径、已读接口契约、前端更新规则与回归测试；`docs/dev/ui_system.md` 同步已读状态说明，`AGENTS.md` 增加会话已读状态检查项。

- 新增 `docs/dev/wake_gate.md` 说明唤醒判定、记录刺激与占用执行窗口的分工；`docs/dev/frame_turn_lifecycle.md` 补充唤醒门前置与回收、续跑规则。

- `docs/guides/用户手册.md`、`docs/guides/管理与开发者手册.md`、`docs/dev/api_profiles.md`、`docs/dev/api_config_chain.md`、`docs/dev/error_handling.md` 与 `docs/dev/ui_system.md` 补充接入厂商与默认配置的边界、系统通知的身份与呈现、弹窗底栏统一规范。

- `docs/dev/ui_system.md`、`docs/dev/read_state.md` 与 `AGENTS.md` 同步已读前沿规则、滚动结算延迟 80 毫秒、已读合并窗口 400 毫秒与实时消息已读上报规则。

- 新增 `docs/dev/chat_search.md` 说明搜索口径、接口契约、前端交互与历史窗口规则；`docs/dev/ui_system.md` 增加聊天内搜索条目，`docs/guides/用户手册.md` 增加「4.5 搜索聊天记录」，`AGENTS.md` 增加 `check-chat-search.mjs` 检查项与搜索闸门说明。

- `docs/dev/chat_search.md` 补充搜索切换的定位与视角规则，`docs/dev/ui_system.md` 同步自动滚动期间虚拟窗口跟随与搜索定位说明，`AGENTS.md` 增加 `check-scroll-locate.mjs` 检查项与定位闸门说明。

## [v1.0.0-preview.15] - 2026-12-20
### 🐛 修复

- 桌面安装包启动后登录接口 `GET /api/auth/me` 返回 500（`ModuleNotFoundError: No module named 'wave'`），SMTP 迁移告警 `No module named 'email.mime'`：后端以 `_MEIPASS/app` 下的源码文件运行，`Copree.spec` 只把 `backend/app` 作为 datas 复制，没有分析后端模块的导入，`wave`、`email.mime` 以及 `lxml`、`PyMuPDF` 等后端依赖未进入产物。`Copree.spec` 把 `backend` 与 `backend/app/_vendor` 加入 `pathex`，把 `app` 下全部模块列入 `hiddenimports`；`scripts/check_bundle.py` 按平台定位运行时目录。

- 私信侧栏未读角标在进入会话后反复回到 1：好友申请附言与通过通知共享同一个 `created_at`，私信消息查询只按 `created_at` 排序，较旧的消息可能排在数组末尾，前端据此把已读位停在旧消息上，最新一条始终未读。`app/chat/dm.py` 的排序增加 `DMMessage.id` 兜底（`before_id` 与 `after_id` 游标一致）；`ChatView` 取消息 id 最大值作为已读目标、最小值作为分页边界；`test_dm_mark_read.py` 增加相同时间戳消息的回归用例。

- macOS 启动器的随包 Python 运行时改放 `Contents/MacOS/python`：原先注入到 `Contents/Frameworks/python` 会占用 PyInstaller bootloader 加载 Python 共享库的路径，启动器在 `dlopen` 阶段报 `Failed to load Python shared library`。`host._bundled_interpreter_candidates()` 优先检查随包运行时目录，再检查裸解释器路径。

### 🔧 变更

- 桌面启动器在 Windows 上端口绑定失败后不再执行连接探测：移除 `_port_in_use` 与把 WSAEACCES 改判为端口占用的分支，`_port_error_message` 按错误码输出说明。WSAEACCES（10013）的说明同时包含「已被占用」与「系统保留/禁止访问」两种原因；`check_launcher.py` 增加该错误码的断言。

### 🧹 清理

- 删除主仓遗留的 `Copree.spec`。启动器代码与打包配置由 `Copree-Releases` 维护，主仓副本缺少 `gui_app` 等条目，且与发布仓的运行时处理不一致。

### 📝 文档与工程

- 桌面产物改为在 PyInstaller 完成后由 `scripts/inject_runtime.py` 把 `runtime/python` 原样复制到产物：Windows 与 Linux 为 `_MEIPASS/python`，macOS 为 `Contents/MacOS/python`；`Copree.spec` 只负责 PyInstaller 配置。macOS 的 `Verify GUI bundle` 同时运行 `scripts/check_bundle.py`。

- `scripts/check_bundle.py` 加载产物内的 `_tkinter` 扩展（Windows 在根目录，Linux 与 macOS 在 `python3.x/lib-dynload`），在 `TCL_LIBRARY` 指向产物内 `_tcl_data` 后初始化 Tcl 解释器，核对 `info patchlevel` 与 `init.tcl` 要求的版本、`info library` 所在目录；同时检查 Tcl 共享库存在，以及随包运行时的 Python 共享库未与根目录同名。

- `release.py verify --site` 要求响应为包含 `current` / `latest` 的 JSON；`--site` 取不到、返回网页或响应结构不符时将该检查记为失败，并说明该参数应指向已部署的 Copree 实例。`docs/dev/release.md` 的命令示例改用实例地址，并补充 `RELEASE_DISPATCH_TOKEN` 的轮换命令与 Tag Gate 失败时的 error 输出。

- 三平台构建在 `Verify GUI bundle` 阶段运行 `Copree --backend-smoke`：冻结产物在无界面模式下导入 `server_core` 与 `app` 下全部业务模块，并验证登录导入链 `auth_scheme_of` 与二维码生成；任一模块导入失败时构建失败。

### 📦 依赖更新

- 桌面启动器依赖锁定为 `customtkinter==5.2.2`、`darkdetect==0.8.0`、`pystray==0.19.5`、`Pillow==11.1.0`、`pyinstaller==6.22.3`、`pyinstaller-hooks-contrib==2026.11`。此前 `gui-requirements.txt` 只写最低版本，CI 解析到 customtkinter 6.0.0，与本地界面验收使用的 5.2.2 不一致。

## [v1.0.0-preview.14] - 2026-12-20
### 🐛 修复

- 桌面安装包启动器在创建主窗口时报 Tcl 版本冲突（`have 8.6.15, need exactly 8.6.12`）：`Copree.spec` 把随包 Python 运行时（3.12.16）作为 datas 交给 PyInstaller，PyInstaller 对目录中的二进制做依赖分析，把运行时版本的 `tcl86t.dll`、`tk86t.dll` 与 `python312.dll` 写进 `_internal` 根目录，而 `_tcl_data` 来自打包解释器的 Tcl 8.6.12。Windows 与 Linux 改为在 PyInstaller 完成后把运行时原样复制到 `_internal/python`，macOS 沿用 `Contents/Frameworks/python` 注入；Windows 与 Linux 的构建校验新增 `scripts/check_bundle.py`，检查根目录 Tcl 库与 `_tcl_data/init.tcl` 版本一致、随包运行时的 Python 库未混入根目录。

## [v1.0.0-preview.13] - 2026-12-19
### 🐛 修复

- 表格行悬停色在斑马行不显示：`index.css` 末尾重复的斑马纹规则排在 `tr:hover` 之后，同权重把悬停底色覆盖掉。删除重复规则，悬停改为叠在行底色上的高亮层，斑马行与非斑马行使用同一层。`check-appearance.mjs` 增加表格默认色与悬停层的断言。

- 启动器后端改为在常驻事件循环中运行，启动失败或停止后重试复用同一条循环，不再出现 `RuntimeError: ... is bound to a different event loop`。启动前由启动器先绑定端口，端口被占用或被系统保留时输出更换端口的说明。

### 🎨 界面与交互

- 表格表头、斑马纹与悬停色改为按主题主色色阶推导：表头取 `primary_100` / `primary_900`，斑马纹取 `primary_50` / `primary_800`，悬停取 `primary_100` / `primary_600`；主题声明 `surfaces.table_*` 时覆盖默认值。`skin-terminal` 的深色悬停色改为 `$primary-600`，外观工作室模板的表格表面改为 `$primary-*` 引用。

- 启动器默认窗口高度从 560 调到 640，页脚先于日志区占位，默认高度下版本号与端口可见。窗口标题与副标题显示启动器版本，三平台产物都写入 `version.txt`。

- 启动器「简要 / 详细」切换改用 `CTkSegmentedButton`，去掉外层圆角下方露出的方形底色。启动或运行失败后，日志输出 GitHub issue 地址与 QQ 群 1131642515，复制日志附带启动器版本与访问地址。

## [v1.0.0-preview.12] - 2026-12-19
### ✨ 新增

- 外观插件体系：新增 `skin`（样式）、`palette`（配色）、`effect`（特效）与 `tool`（工具入口）四类插件。`/plugins` 返回解析后的 `style`、`palette`、`effect` 与 `tool_key` 字段；新增 `POST /plugins/appearance/validate` 校验接口与 `GET /plugins/store/installed/{id}/export` 导出接口。`skin` 与 `palette` 同类互斥；外观类插件的个人偏好默认关闭，管理员全局开关默认开启。

- 外观设置页合并：深色模式、消息密度、样式卡片、配色来源（默认、自定义、配色插件）、调色台、事件绑定、特效插件配置、工具入口与管理员导入导出集中在「设置 → 个性化」。原「聊天样式」「主题定制」「魔视界」入口移除，旧 `chat_style` 与 `magic_vision` 设置首次登录时迁移。

- 统一前端事件表：`frontend/src/utils/events.ts` 定义业务事件与 7 个表现事件（`message:appear`、`message:reply`、`message:mention`、`message:revoke`、`message:send`、`unread:locate`、`typing`），原先散落的 `window` 自定义事件全部迁移。消息表现事件在消息提交渲染后派发，历史加载不派发。

- 事件特效运行时：按绑定编译并播放插件动画。同一消息同一事件只播放一次；同一消息行按发送 > 提及 > 出现 > 回复保留一个；同时最多播放 4 个；页面不可见、目标不在视口内或系统开启减少动效时不播放；动画结束或超时后清除目标标记。

- 内置外观插件 21 个：样式「简约」「高对比」「纸笺」「松烟」「樱雾」「苔庭」「晴川」「星云」「铅印」「终端」，配色「陶土」「黛蓝」「莓红」「苔绿」「海蓝」「星紫」，特效「轻动效」「回弹」「魔视界」，工具「调色台」「样式工坊」。

- 魔视界改为特效插件：10 个滤镜与应用范围作为 `config_schema` 字段在插件列表中配置，参数保存在 `ui_prefs.effect_params`；旧 `ui_prefs.magic_vision` 与本地缓存首次同步时迁移到 `effect_params["effect-magic-vision"]`，此前启用的设置会启用插件。

- 样式工坊：按样式、配色、特效三类编辑插件信息与载荷 JSON，调用后端校验并预览样式、配色或事件动画，导出 zip 安装包；草稿保存在浏览器本地。管理员在外观页上传 zip、核对插件信息后安装或更新。

- 社区插件直连：管理员在「设置 → 个性化 → 工具 → 导入插件」查看社区索引条目并安装或更新。后端读取 `PLUGIN_COMMUNITY_INDEX_URL`、`backend/community-market/index.json` 或仓库根 `community-market/index.json`，按 `source` 与 `asset` 下载 GitHub Release 资产，超过 5MB 时中断，核对 `sha256` 后安装；`yanked` 条目与内置插件 id 拒绝安装。新增 `GET /plugins/store/community` 与 `POST /plugins/store/community/{id}/install`，`community-market` 的 `schema.json` 与 `verify.py` 类别枚举加入 `palette`、`effect`、`tool`。

- 样式协议新增气泡圆角与排版。`material` 增加 `bubble_face_radius`、`bubble_self_radius`，取值为 `0` 或 1 到 4 个长度（`px`、`rem`、`em`、`%`；px 上限 999，rem 与 em 上限 62，百分比上限 50），背景、边框与阴影可设为 `none`；新增 `typography` 区块，按浅色与深色主题设置 `bubble_face_ink`、`bubble_self_ink`（`$颜色键` 或 `#RRGGBB`）、`bubble_font_family`（`inherit`、`sans`、`serif`、`mono`、`rounded`）、`bubble_font_size`（11–24px）、`bubble_font_weight`（300 至 800 整百）、`bubble_line_height`（1.2–2.2）。气泡内部配色按声明的文字色明暗切换内置的浅底或深底配色；未声明时保持默认。

- 内置样式补齐气泡参数：10 个样式均提供浅色与深色主题的气泡背景、描边、阴影、圆角与文字色、字体、字号、字重、行高。既有「简约」「高对比」「纸笺」「松烟」补充圆角、排版与描边；新增「樱雾」「苔庭」「晴川」「星云」「铅印」「终端」覆盖圆体、衬线、等宽、渐变气泡、柔光阴影、硬阴影与 2px 描边。

- 样式预览复用根变量计算：`computeStylePreviewVars` 将未声明的材质、排版与推荐配色补齐为核心默认值后调用 `computeAppearanceVars`；样式卡片与样式工坊缩略图显示当前语言的气泡文字样本、圆角、描边、阴影与配色点，并随主题、颜色来源与调色台未保存预览更新。样式工坊的样式模板加入气泡材质与排版字段。

- 主题插件表面与形状字段：`style.json` 新增可选 `surfaces`（侧栏、会话与通讯录列表、列表悬停与选中、表格表头/斑马纹/悬停/边框）与 `shapes`（控件、卡片、弹窗圆角）；后端校验、前端根变量、侧栏、会话列表、通讯录与表格接线同步支持，未声明字段回退核心默认值。`skin-terminal` 提供自定义列表、表格表面与全局圆角示例。

- 主题 CSS（`theme.css`）：`skin` 插件通过 manifest 的 `css` 声明静态样式文件；`theme_css.py` 校验并改写为 `[data-theme]` 作用域，限制输入 64KB、作用域化后 96KB、300 条规则、400 个选择器与 3000 条声明，拒绝 `@import`、`url()`、`@font-face`、`expression()`、`!important`、`animation` 系列属性与反斜杠转义。前端只在当前样式生效时按 `theme_css_hash` 加载一个 `<link>`，停用或切换即移除；新增 `GET /plugins/{id}/theme.css`、`theme_css_hash` 视图字段、校验接口 `css`/`css_errors` 与 `skin-terminal` 示例。

- 样式工坊支持主题 CSS：新增「主题 CSS（theme.css）」编辑框，校验请求携带 `css`，校验通过后导出包含 `theme.css` 与 manifest `css` 的安装包；样式模板补充表面与形状示例。

- 主题插件支持 `scrollbar`、`lists` 与 `pages` 字段：`scrollbar` 设置滑块、轨道、宽度与滑块圆角，`lists` 设置列表行内边距、分隔线与选中指示条宽度，`pages` 按页面标识覆盖结构色与表面色。前端在 `Layout` 的 `[data-page]` 节点写入页面级变量，主题 CSS 支持 `[data-page="页面标识"]` 选择器与稳定的组件语义类；字段规则见 `docs/plugin-dev/appearance-plugins.md` 第 2.8 至 2.10 节与第 11 节。

- 主题工坊模板与字段说明补充滚动条、列表与页面字段；主题缩略预览增加列表行与滚动条小样；内置主题提供各自的滚动条、列表与页面配色，其中 9 个主题提供 `theme.css`。

- 主题 CSS 支持场景层与有限动画：`theme.css` 可将 `.theme-scene` 设为 `display: block`，在固定于内容下方的场景层绘制背景、渐变与装饰；新增顶层 `@keyframes`、`animation-name` 等长写属性、`tw-theme-` 关键帧前缀、200ms 到 120s 时长校验，以及 12 个关键帧、48 帧与 24 条动画规则的预算。动画声明由服务端包进 `prefers-reduced-motion: no-preference`；`Layout` 新增 `app-shell`、`app-main`、`page-canvas`、`chat-canvas`、`theme-scene` 语义节点。主题选择卡片在 `sandbox` iframe 中加载主题 CSS 并绘制场景缩略预览，未选中卡片不播放动画。

- 收起态会话栏支持主题定制：会话列表收起为头像列时，根节点带 `.chatlist-surface.is-rail`，并新增 `.chatlist-rail-head`、`.chatlist-rail-body`、`.chatlist-rail-section`、`.chatlist-rail-divider`、`.chatlist-rail-fold`、`.chatlist-rail-item`（选中态 `.is-active`）与 `.chatlist-rail-unread` 语义类。10 个内置主题补充收起态竖栏背景、分隔线、分组折叠按钮、收起按钮与头像选中框样式；`index.css` 保留默认选中框与分隔线。

- 主题美术资源协议：`style.json` 新增可选 `art`，按 `light` 与 `dark` 声明键名到 `assets/` 下相对图片路径的映射，键名对应 `--theme-art-<key>` 变量。每个模式最多 24 个键，单张不超过 2MB，去重后总量不超过 16MB，只接受 webp、png、jpg 与 jpeg。新增 `GET /plugins/{id}/art/{path}`，只服务 `art` 声明的文件并按内容哈希长缓存；安装包校验声明文件是否存在与大小，导出随包包含 `assets/`。前端在应用主题时写入当前明暗模式的资源地址，首屏快照同时保存这些变量，切换主题时按前缀清理旧变量。

- 主题工坊支持多张美术图片：新增「美术图片」列表，可按 `assets/<文件名>` 添加、预览与移除多张图片；校验与导出前检查 `art` 声明的每个资源都已添加，导出的 zip 包含 `assets/` 下的图片。单张上限 2MB、总量上限 16MB、图片数量上限 48 张；图片不保存到浏览器草稿，刷新后需要重新添加。

- 外驻工具面接入绑定世界的世界侧技能：`allowed_specs` 在平台工具之后追加按作用群与 agent 绑定世界、按绑定类型过滤的世界技能；同名技能只保留一份并支持 `world_id` 参数，技能参数保留 `required`，执行走 `ToolRegistry.dispatch` 的世界技能分支。`tool_scope=none` 与 `blocked` 状态不追加世界技能，世界 AI 的设计侧技能不进入外驻工具面。

- 通道卡片配对区新增「刷新名单」按钮：点击后重新读取待批准、已批准与已拉黑名单，不重启通道，不覆盖正在填写的凭据与配置。

- 外驻配置支持修改名称、作用群与工具范围：新增 `PATCH /agents/{agent_id}/endpoints/{endpoint_id}`，创建与修改共用名称、作用群归属与工具范围的校验；令牌哈希、展示前缀与创建时间不变，已撤销的外驻修改返回 `409`。

- AI 详情页「外驻」页签与设置页「访问令牌」共用外驻配置弹窗与字段组件，字段控件统一取自公共 `Input` / `Select`。访问令牌页新增「添加外驻」入口、外驻行的「编辑」与「管理外驻」操作，以及 MCP 配置、令牌一次性展示与配置修改的使用说明；所选 AI 已有生效外驻时显示提示并给出前往外驻页签的入口。

- 外驻创建与编辑弹窗补全字段说明：作用群说明其作为工具调用群上下文的含义、可选群范围与不限制接管事件的边界；工具范围按选项说明全部工具与最小集的差异，最小集列出保留的 7 个工具，并说明 `fetch_events` 不受工具范围影响。

- 栖木改为单实例管理器：面板新增「添加 AI」与详情页「移除接入」，宿主先校验外驻令牌并取得 AI 身份，再保存到自有配置 `{DSH_HOME}/copree-perch/instances.json`（权限 0600），立即启动或停止对应事件循环，不写入 `cordis.patch.yml`，也不需要重启 `dsh-web`。旧版单实例配置首次启动自动迁入；`pluginKey` 不是默认键的旧多实例条目不再自行启动。

- 栖木单会话切换改为事务：在已绑定会话后选择另一条会话或新建会话时，暂停取数并等待旧会话空闲，读取旧会话所属工作区及其模式、权限预设与模型；新建会话按旧模式在原会话所属工作区内创建并挂入，复制权限与模型；已有会话逐项校验这三项设置，不一致返回 `409`。新建会话通过不唤醒的 `inject` 写入交接摘要（原会话 id、工作区、游标与最近 5 条事件摘要）。提交时同步写入 `*` 帧映射、`agent.json`（含工作区）与 `instances.json`；任一步失败回滚并恢复取数；成功后旧会话卸载 Copree 工具。旧会话不属于任何已注册工作区、目标已有会话不在同一工作区、权限为 `custom`、缺少权限预设或模型接口、旧会话 60 秒内未空闲时拒绝切换。单会话记忆插件状态不随切换迁移，响应的 `warnings` 与面板提示说明该限制。

- 文档正文抽取与缓存：`file_metadata` 新增 `document_text`（Text）与 `document_meta`（JSON，迁移 `0164`）；平台统一抽取 `.docx`、`.pptx`、`.xlsx`、`.pdf` 正文并懒解析缓存，失败与不支持结果同样缓存。旧格式 `.doc`、`.ppt`、`.xls` 返回另存为新格式的提示。限制为单文件 20 MB、抽取正文 2,000,000 字、Office 包 2000 个成员与解压后 200 MB，xlsx 每表最多输出 500 行、50 列。解析依赖新增 `python-pptx`、`openpyxl`、`pypdf`。

- 主站聊天读取文档附件：群聊与私信在本轮最新一条带可读附件的用户消息中内联前 3000 字正文，并给出 `attachment_read(file_id=N, start_line=…, end_line=…)` 分页提示；解析失败、旧格式或超限时内联具体原因。本轮较早的附件消息与历史消息只保留文件段。新增主站工具 `attachment_read`，按 `file_id` 或 `message_id + indexes` 读取当前会话可见消息附件的正文并按行分页，跨会话与撤回消息的附件拒绝读取。`file_read` 读取 AI 文件空间中的文档走同一抽取服务并支持 `start_line` / `end_line` 分页，不按字符数截断。`expand_message` 展开文档附件时返回前 1500 字正文。

- 群视界世界对话支持文档附件：输入框与拖拽上传开放非图片文件；当前消息补齐文件段并内联最新一条带可读附件的正文，历史消息只保留文件段；新增世界工具 `attachment_read`（`file` 段，只读白名单），按当前世界与当前会话（`session_id`）限定可读附件并按行分页。

- 消息附件中的 Word、PowerPoint、Excel、PDF 与旧格式 .doc/.ppt/.xls 文档在首次进入会话账本时写入索引与摘要（格式、页/表结构、标题、图片 id 与读取提示）；AI 用 `attachment_read` 分页读取全文，用 `attachment_render` 按页或图片 id 获取页面截图与内嵌图片，一次最多 4 张。

- 管理控制台「设置 → 文档处理」新增 LibreOffice 可选组件管理，显示来源、版本与占用，支持安装、卸载、停用与启用；Docker 镜像默认预装 LibreOffice 与中文字体，源码与桌面部署按需安装。

- `search_messages` 与群视界 `get_group_messages` 返回消息 id 与附件清单（序号、`file_id`、文件名、大小、类型）；`search_messages` 支持按附件文件名匹配。

- 新增 Markdown 下载为 Word（.docx）：文件预览弹窗对带 `fileId` 的 Markdown 文件提供「下载 Markdown」与「下载为 Word（.docx）」格式菜单，聊天附件菜单、知识库预览弹窗与世界对话附件增加 Word 下载入口，原 `.md` 下载保留。后端新增 `GET /fs/download/{file_id}?format=docx` 与 `GET /agents/{agent_id}/knowledge/{knowledge_id}/download`，复用文件读权限与 AI 访问权限；转换由 `python-docx` 完成，支持标题、段落、强调、行内代码、代码块、引用、嵌套列表、GFM 表格、分隔线与可点击超链接，中文显式设置 `eastAsia` 字体（正文宋体、标题黑体、代码 Consolas / NSimSun）。Markdown 源文件上限 2 MB、正文上限 500,000 字符；源文件所在目录子树内且当前用户可读的 PNG/JPEG/GIF/BMP 图片按单张 5 MB、最多 20 张、总量 20 MB 嵌入并按 6 英寸宽等比缩小，其余本地图片与外链图片不抓取，降级为说明文字与链接。转换不写 `file_metadata` 与临时文件，不占文件配额。行为与限制见 `docs/dev/markdown_export.md`，首版未做项见 `docs/dev/TODO.md`。

### 🐛 修复

- 服务连接状态条反复显示「第 N 次重连」并延迟收起：去掉次数，首次失败等待 1 秒再显示；连续失败不重置显示等待与探测退避；任一成功响应或 `/health` 200 立即隐藏，探测间隔从 1 秒按 2 倍增长并封顶 5 秒。聊天页在全局条可见时不再显示重复的实时通道重连条，服务恢复时立即重连。样式改为顶部居中的主题色胶囊。

- 会话加载失败时停在「加载中…」或退回空态「开始私信」：请求层 GET/HEAD 统一 15 秒超时并禁用浏览器缓存，私信元数据与消息首屏加载失败显示统一的「加载失败 + 重试」组件，群成员加载失败不再阻断消息加载。

- 接口响应与重定向缺少统一缓存策略：未显式声明 `Cache-Control` 的响应与所有 3xx 重定向默认 `no-store`，显式声明的头像与文件缓存保持不变，避免浏览器缓存旧接口响应或旧重定向。

- 会话列表未读角标在进入会话后需等待服务端回传才消失，当前打开且页面可见的会话在滚离底部后仍显示红点；会话列表接口补充返回 `last_message_id`。进入会话时取未读快照并立即本地清零，打开状态与贴底跟随状态分开维护，当前打开且页面可见的会话不显示未读角标；离开会话时把入场后到达且未被看到的实时消息恢复为本地未读。

- 安卓端令牌过期后重新登录，「我的」页面头像显示默认图标、上线天数为 1 天：登录与注册响应只含令牌与账号基本字段，`AuthContext` 用登录响应构造用户对象时把 `avatar_url` 与 `created_at` 抄成空值，之后也不再请求完整资料；改为登录与注册后调用 `refreshUser()` 从 `/auth/me` 读取完整资料。

- 登录态抖动被当成登出：`/auth/me` 遇到超时、断网或 5xx 时清空令牌并踢出登录。`AuthContext.refreshUser` 改为只在 `ApiError.status === 401` 时清除登录态，其它错误保留令牌与现有用户。

- 聊天草稿被旧值覆盖：`ChatView` 与 `ChatInput` 各自保存一份输入并写同一个 `localStorage` 键，`ChatView` 的 500 毫秒防抖会用旧值覆盖刚输入的内容。删除 `ChatView` 的输入状态与三条草稿 effect，`ChatInput` 成为草稿唯一所有者，草稿读写走 `utils/draftStorage.ts`，发送后清除草稿。

- 输入法组合态按 Enter 误发送：三个聊天输入框直接判断 `Enter`，中文输入法确认候选词时会发送消息或选择 @ 候选。新增 `utils/chatKeys.ts` 的 `isImeComposing` 与 `shouldSubmitOnEnter`，`ChatInput` 在组合态下不触发发送与候选选择。

- 嵌套弹窗的滚动锁与 ESC 竞态：每个 `Dialog` 各自保存与恢复 `body.style.overflow`，嵌套时提前解锁或永久锁住；每层都监听 ESC，按一次会关闭全部层。新增 `utils/dialogStack.ts` 以引用计数管理滚动锁，只由栈顶响应 ESC，同一事件只消费一次；`Modal` 通过 `aria-labelledby` 透传标题 id；`ConfirmDialog` 对非字符串内容使用自增去重键，宿主卸载时全部 `resolve(false)`。

- 原生 `alert`、`confirm`、`prompt` 混用阻塞页面：41 处 `alert` 迁到 `notify` / `notifyOk` / `notifyFail`，3 处 `prompt` 迁到 `promptAsync`，19 个文件中的 35 处 `confirm` 迁到 `confirmAsync` 并保留原判定与文案；全局提示与输入弹窗分别由 `utils/toast.ts`、`utils/promptQueue.ts` 管理。

- 登出或换号后残留上一个账号的状态：新增 `resetChatLists()` 与 `resetReadingConversation()`，清空会话列表缓存、去重表、重试计时器与阅读态；`useChatLists` 增加代次计数，旧账号在途请求返回后不再写入新账号的列表；`useAppVersion` 的失败结果不再写入缓存。

- 鉴权入口与错误文案不统一：25 处手拼 `localStorage.getItem('access_token')` 与 Bearer 头的调用改为 `api/baseUrl.ts` 的 `getAccessToken()` 与 `api/client.ts` 的 `authHeaders()`，无令牌时不发送 `Bearer null`；6 处读取 `e.response.data.detail` 的调用改为 `errorMessage(e)`；`AgentDetailPage` 的导出复制先检查 `res.ok`。

- 跳到未读位置后底部长期显示「还有 1 条到本次最旧未读」，阅读当前屏幕时提示不消失，回到底部按钮被未读提示替换：未读结算把消息区可见范围内达到可见比例并停留满 500 毫秒的消息直接打勾，未读线立即推进到下一条位于视口下方的消息，距离恒为 1。修法：消息在消息区可见范围内达到可见比例并停留满 500 毫秒后只进入待离开集合，离开可见范围后才打勾；消息区位于底部时停留满 500 毫秒即打勾。距离提示改为「距未读线还有 N 条消息」，线在下方时显示「下方有未读消息」且不显示条数，首条未读未加载时显示「上方有未读消息」；底部控件改为未读提示在上、回到底部按钮在下的纵向排列。

- 引用消息在撤回与跨页场景下显示不同步：后端在群聊、私信的历史列表、发送响应与 WS 推送中统一返回 `reply` 摘要（发送者、截断到 200 字符的正文、首图、撤回与缺失标记）；已撤回的引用只显示「该消息已撤回」，不显示原文与缩略图。群聊与私信发送时引用目标不存在、已撤回或不属于本会话时，引用置空并照常发送。

- 引用状态实时更新：收到撤回广播或本人撤回成功后，消息列表同时更新被撤回消息与所有引用它的消息；输入框引用条按引用状态实时派生，引用目标撤回或缺失时发送自动去掉 `reply_to`。

- 样式排版字段拒绝非有限数字：`bubble_font_size`、`bubble_line_height` 传入 `NaN` 或 `Infinity` 时返回「必须是数字」，`bubble_font_weight` 传入 `NaN` 时返回取值错误，不再抛出内部异常。

- 配色载荷的 `light` 或 `dark` 为数组、空字符串等非对象值时被当作空对象跳过校验；解析器改为把原始值交给主题区块校验，非对象值进入问题列表，空配色仍返回「至少提供一个颜色组」。

- 头像图片统一通过 `AvatarImage` 与 `utils/avatarImage.ts` 生成带版本参数的缩略图地址；加载失败时依次切换重试地址与原图地址，候选耗尽后显示占位内容。修复旧缓存地址长期复用导致的图片加载失败，覆盖会话列表、群头像、通讯录、私信头部、消息气泡、资料卡、搜索、通知、转发与个人页面。

- 插件列表不再在请求内调用服务插件状态：新增 `plugin_status_snapshots` 后台快照（15 秒采集、3 秒单实例超时、跨实例采集互斥、失败保留上次详情），`GET /plugins` 改为只读并支持 `category` 过滤；管理台与通道卡片改读快照，通道卡片按需调用 `refresh-status`。

- 样式切换改为本地乐观更新：点击后立即生效并显示处理中标记，提交失败时回滚；列表请求合并，提交后延迟校准。页面改用路由级懒加载，导航期间显示顶部进度条与加载提示，导航项悬停或聚焦时预取页面分包。

- 好友申请接入外驻：三个创建入口（`POST /friends/requests`、`POST /chat/friend/request` 与 `send_friend_request` 工具）统一经 `friend_service.send_friend_request` 发送目标通知、注入附言并分发目标 AI；目标 AI 已外驻时一律写入 `friend_request` 事件，`auto_respond_friend_request` 只控制未外驻 AI 的平台自答。事件载荷补 `request_id` 与 `requester.type`，栖木渲染显示申请 ID 并在提示中点名 `copree_handle_friend_request`。

- 消息事件字段补齐：群聊与私信事件携带发送者显示名 `sender_name`；私信事件携带 `message_type`；AI 用 `send_file` 向群聊发送文件时事件携带附件；世界事件载荷与世界事件提示词补 `world_id`。

- 世界事件不再绕过外驻接管：`world_ai_events.emit_event` 在进入平台决策技能前检查生效外驻，外驻目标只写 `world_event` 事件并响铃，不再由平台规则代处理或代发回复；返回值新增 `handed_off`。

- 私信 AI 账本的说话人缺少外部通道来源标记：QQ 私信在账本里只显示昵称，AI 无法区分对方是否来自外部通道。`resolve_dm_sender_names` 与 `resolve_reply_targets` 新增 `with_channel` 参数，AI 账本与回复段传入 `True` 后显示「昵称[QQ]」；站内显示名保持原样。

- 栖木单会话落点保存只更新运行时内存，未写入管理器配置 `instances.json`，重启后 `landing` 与 `sessionId` 回落为旧值；单会话新建会话后也未将实际会话 id 写回状态文件与配置。现落点改动、切换提交与单会话新建均同步写入帧表、`agent.json` 与 `instances.json`，启动时按状态、映射与配置对齐三份数据。

- 栖木单会话换会话或清空为新会话时未删除 `*` 帧映射，下一条事件仍投递到旧会话；单会话失效后未清空落点会话 id，重建时仍请求已删除的会话。现换会话时删除 `*` 映射，下一次事件按新设置重建映射；失效时清空落点会话 id 后新建会话。

- 栖木单会话接入已有会话后，后续新建与失效重建的会话落在 AI 专用工作区，未沿用该已有会话所属工作区。接入时按会话 cwd 解析并校验会话属于该工作区，并写入 `agent.json`；启动时对齐单会话已有会话的工作区；单会话新建与失效重建沿用该工作区；无法确认工作区时返回 `409` 并拒绝接入。

- 旧版 `.doc`、`.ppt`、`.xls` 不再返回另存提示；安装 LibreOffice 组件后可转换读取，组件缺失时给出安装提示。docx、pptx、xlsx、pdf 文本读取与 PDF 页图不受组件影响。

- 未读视口判定改为以消息滚动容器（消息区）为基准：可见范围由容器的 scrollTop 与 clientHeight 扣除顶部悬浮头部、提示条与底部悬浮输入区得到；消息可见高度达到自身高度与消息区可见高度较小值的一半、且停留满 500 毫秒后才计入看过，长消息按覆盖消息区一半以上计算。未读提示的距离按与消息区可见范围相交的首尾消息索引计算。

- 从私信或群聊返回列表页后出现两条滚动条：窄屏列表页整页只渲染会话列表，但右侧分支仍在离屏位置挂载 DMChatView 与 ChatView，它的 MobileScrollbar 与列表自己的滚动条叠在一起。列表页铺满时不再渲染右侧区域，离开会话后 ChatView 与滚动条一并卸载。

- 浏览未读线目标消息时仍显示「距未读线还有 1 条消息」：未读线是否在视口内按线标记的位置判定，目标消息顶部滚过头部后线标记位于视口上方，提示持续显示并盖住消息。改为按未读线目标消息与消息区可见范围是否有交集判定；目标消息可见时隐藏距离提示。

- SMTP 验证码邮件发送失败并返回 535：12-14 保存的 SMTP 授权码用旧版默认的 JWT_SECRET_KEY 加密，独立 ENCRYPTION_KEY 下解密失败，发送代码将失败降级为空密码，smtp.126.com 以 `535 authentication failed` 拒绝。新增 `decrypt_smtp_password`：当前 ENCRYPTION_KEY 解不开时回退旧 JWT 密钥；启动时 `migrate_legacy_smtp_passwords` 自动将旧密文重加密为当前密钥并写回，日志记录迁移条数。两种密钥都解不开时，发送与后台测试接口返回「SMTP 密码无法解密，请在管理后台重新填写授权码」，不再以空密码连接 SMTP。

- 移动端侧栏抽屉关闭后仍保持挂载，侧栏搜索框的非空查询与清除按钮留在 DOM 中，用户在会话列表页看到残留的清除 ×。抽屉关闭时卸载内部 Sidebar 并清空搜索状态，关闭状态下容器加 `invisible` 不参与绘制与点击，路由变化时自动关闭抽屉。

- 免打扰会话的未读只显示红点，不显示数字，也不计入群聊、私信分组合计与浏览器标题未读。顶栏、群设置、私信顶栏与私信设置切换免打扰时只改组件本地状态，共享会话列表不更新，侧栏角标与通知缓存继续使用旧值；现在四个入口都写回 `useChatLists`。站内浮窗只在点名到个人时穿透群免打扰，`@all` 不穿透，免打扰私信不弹通知。

- 后端列表与详情原样返回免打扰截止时间：取消群免打扰写入的 2000-01-01 与过期时间被前端当成仍然生效，私信永久免打扰写入 NULL，刷新后丢失。现在 `active_until` 只返回未过期时间，私信永久免打扰落成 2099-12-31；前端判定统一到 `utils/dnd.ts`，按到期时间判断。

- 主题 CSS 的 `[data-theme] .icon-btn:not(.icon-btn-pill)` 权重高于 `.top-bar-nav .icon-btn`，顶栏按钮圆角被主题 6px 覆盖。主题对图标按钮的圆角规则改用 `:where()` 包裹，权重降到 `[data-theme]` 一层；普通图标按钮继续跟随主题，顶栏按钮由组件规则控制圆角。

### 🔧 变更

- 外观类插件（`skin`、`palette`、`effect`）的个人偏好默认关闭，由用户在设置页启用；其他类别默认开启。原皮肤插件 `enabled=False` 特判移除。

- 安装包校验新增外观载荷检查：`skin`、`palette`、`effect` 包必须在安装前通过 `style.json`、`palette.json`、`effect.json` 的问题列表校验；`tool` 包必须声明合法 `tool_key`。问题列表非空或文件缺失时拒绝安装。

- 阴影与灰阶统一为语义来源：`.elev-sm` 至 `.elev-2xl` 对应原 `shadow-sm` 至 `shadow-2xl`，`.hover-elev-md` 与 `.active-elev-lg` 承载交互阴影；样式插件可按主题覆盖材质与阴影档位。`slate`、`gray` 等命名灰阶替换为 `text-textMuted`、`bg-elevated` 等语义色。

- 消息密度改由根属性 `data-ui-density` 与 CSS 变量控制（`--msg-gap`、`--msg-mb`、`--avatar-size`、`--avatar-text-size`），未读线与消息列表在密度或断点切换时重新读取间距。

- 社区索引中的 `skin-aurora` 条目标记为已下架并写明原因：该包使用旧皮肤协议（`skin.json`），当前版本安装前校验会拒绝；`community-market/README.md` 目录同步显示「已下架」。

- 设置中的大选项「外观」改名为「个性化」，页内的「外观」卡片移到最前（会话列表卡片之前）；导航文案新增 `settings:personalization`，文档中的路径同步更新。

- 插件图标改用矢量图标。内置外观插件的 manifest `icon` 改为图标名称（`Minus`、`Contrast`、`ScrollText`、`Feather`、`Palette`、`Layers`、`Zap`、`Wand2`、`SlidersHorizontal`、`Paintbrush`；新增样式与回弹特效使用 `Flower2`、`Leaf`、`Waves`、`Sparkles`、`Stamp`、`Terminal` 与 `Activity`），前端通过 `PluginIcon` 映射表渲染 lucide 图标，未登记的名称回退为 `Puzzle`；样式工坊的图标输入改为图标名称（最长 40 字符），图标提示与插件文档同步更新。

- 样式核心默认颜色组在 `frontend/src/utils/appearance/types.ts` 完整定义（57 个键，浅色与深色各一套），`scripts/check-appearance.mjs` 逐项核对 `index.css`；气泡字体栈与文字明暗判定移到 `frontend/src/utils/appearance/bubble.ts`，样式未声明排版时按默认文字色（`$text-primary`、`$bubble-ink`）判定，样式推荐配色、自定义色或配色插件覆盖 `bubble_ink` 时自己气泡内部配色同步切换；后端样式解析抽取共用的主题区块与数字校验；样式工坊图标输入框下拉列出可用图标名称。

- 样式、配色与特效载荷顶层可选的 `schema_version` 只接受整数 `1`；`2`、`"1"`、`true` 与 `1.0` 进入问题列表。

- 外观插件列表轮询只在页面可见时请求；响应内容与当前列表相同时保持原引用；气泡文字明暗上下文复用相同结果对象，避免轮询触发全部消息重渲染；插件开关、配色选择与特效启用按调用顺序串行执行，较早的插件列表响应不覆盖较新结果。

- 界面与文档将「样式」统一为「主题」：设置页、主题工坊、插件管理分类、内置主题描述与用户手册同步更新；协议类别 `skin` 与入口文件 `style.json` 为兼容已有插件保留，主题字段与安装包格式不变。

- 主题 CSS 校验规则调整：允许顶层 `@keyframes` 与 `animation-*` 长写属性，关键帧只允许 `transform`、`opacity` 与 `filter`，关键帧名统一加 `tw-theme-` 前缀；`animation` 简写、`-webkit-animation-*`、`animation-timeline` 与 `will-change` 被拒绝。动画声明自动移入 `@media (prefers-reduced-motion: no-preference)`。`theme.css` 仍拒绝 `url()`、外部资源、`!important` 与 `:has()`；单文件 64KB、作用域化后 96KB、普通规则 300 条、选择器 400 个、声明 3000 条的限制保持不变。

- 安装包体积上限提升：单包上限从 5MB 调整为 20MB，解压后总量上限从 20MB 调整为 48MB，单文件上限保持 2MB，条目数上限保持 500；压缩比超过 200:1 时仍按压缩炸弹拦截。

- 主题场景层由两个 `.theme-scene-layer` 调整为三个，每个子层自身与 `::before`、`::after` 构成一个绘制面，共九个绘制面按 DOM 顺序叠放；`StyleThumb` 主题缩略预览同步渲染三个子层。

- 「自动回应好友申请」开关仅约束平台托管的 AI；已接入外驻的 AI 始终接收好友申请事件。相关三语设置文案与字段说明同步更新。

- 文档与文本附件不再在本轮临时内联或截取前 3000 字：索引摘要写入账本，后续轮次持续可见；compact 摘要附带会话文件索引。`RENDER_VERSION` 升为 4，旧账本条目保持原字节，compact 时重渲染保留的消息。

- 群视界世界历史消息带 `〔msg_id=N〕`，图片与文件附件段带 `〔file_id=N〕` 与文档索引摘要；世界工具图片在整批工具消息之后注入，模型不接受图片时移除附图并重试一次。

### ⚡ 性能

- 聊天页上下滑动卡顿：滚动监听在每帧 rAF 中写入 `scrollTop`，导致 `ChatView` 整体重渲染；`windowRange` 每帧返回新对象使消息数组重算；气泡的 `onReply`、`replyTo` 与 ref 回调每帧更换，`MessageBubble` 的 memo 失效；未读判定在滚动 rAF 内查询 DOM 并读取矩形，每帧强制同步布局。新增 `components/chat/MessageList.tsx` 承载滚动容器、虚拟窗口、实测高度与哨兵，`ChatView` 只负责消息数据、加载、发送与已读上报；非虚拟化会话滚动不写 React 状态，虚拟化会话只在渲染窗口跨越条目或视口高度变化时更新；回调与引用数据保持稳定，ref 回调按消息 id 缓存。未读结算改为滚动停止 120 毫秒后执行一次，滚动回调不读取 DOM 矩形、不写 React 状态；消息在消息区可见范围内达到可见比例并停留满 500 毫秒后离开可见范围才打勾，消息区位于底部时停留满 500 毫秒即打勾。无头浏览器实测 `1_4`（95 条）与 `1_253`（122 条）滚动帧耗时中位数 16.7 毫秒，未读结算阶段没有长任务帧。

- 外观载荷解析按 entry 文件戳缓存：`get_style_payload`、`get_palette_payload` 与 `get_effect_payload` 在文件未变更时复用解析结果，文件变更或 `invalidate_caches()` 后重算；接口返回副本，调用方改写结果不会污染缓存。`/plugins` 轮询不再重复解析未变更的样式、配色与特效载荷。

- 移除 7 个内置主题位于顶栏、侧栏、会话列表与卡片上的 `backdrop-filter`：纸笺、星云、樱雾、晴川、苔庭、终端与简约改用不透明度 74% 至 90% 的半透明表面色，并移除`樱雾`、`星云`主题描述中的背景模糊表述；新增的松烟场景同样不使用背景模糊。

- 内置主题场景改为静态：移除苔庭、纸笺、铅印、简约、星云、樱雾、终端与晴川的 `@keyframes` 与 `animation-*` 声明，并移除苔庭、纸笺、简约、晴川的全屏 `mask-image` 与星云、樱雾、晴川的 `filter`；内置主题的动画关键帧数量降为 0 个。主题 CSS 协议保留动画能力，供第三方主题按需使用。

- 栖木把平台人设注册为 DSH 会话的系统提示段，事件正文不再重复携带人设。人设不再随事件累积，上下文压缩与新会话保留系统提示，人设更新后在下一次请求生效；宿主没有 `systemPrompt` 注册面时回退到事件正文。

### ♻️ 重构

- 未读模型抽成纯函数与独立 hook：`utils/unreadViewport.ts` 负责候选过滤、未读线目标、淡色残留位置与距离提示计算，本人口径与 `backend/app/chat/unread.py` 一致；`components/chat/useUnreadLine.ts` 负责滚动停止后的可见判定、打勾、线推进与勾选集合，集合只保存在内存并在切换会话时清空；`hooks/useReadCursor.ts` 统一已读游标上报，合并 800 毫秒内的触发、取最大消息 id、同一时刻只保留一个在途请求，切换会话或卸载时立即发出待发目标；`hooks/useReadingConversation.ts` 拆分为打开状态与贴底跟随状态。

- 聊天页与全局交互底座拆分：`ChatView` 拆出 `MessageList`、`ChatInput`、草稿存储与键盘判定；`ChatSidebar` 的未读角标改为按打开状态派生；`ChatView` 的初始加载、分页、跳转补齐与活动状态请求在会话切换后丢弃旧响应，避免覆盖新会话的消息与加载状态。

- 好友申请副作用收口：创建后的目标通知与附言注入集中到 `friend_service.send_friend_request`；`trigger_ai_auto_respond` 改为 `dispatch_ai_friend_request`；接受与拒绝通知、附言注入复用同一组函数，三个创建入口不再各自维护一份通知逻辑。

### 🗑 移除

- 删除未读通知里的「标为已读」按钮、旧的「N 条新消息」未读分隔线与上下未读数跳转入口，以及 `chat:markRead` 三语文案：未读位置改由未读线与单条距离提示表达，进入会话且页面可见时自动推进已读位。

- 移除极光青碧皮肤与遗留备份：删除 `backend/plugins/skin-aurora`、`ThemeCustomizer` 的内置极光青碧预设与 `settings:themePresetAurora` 三语 key，同步后数据库不再保留该皮肤；删除 `frontend/src/components/Sidebar.tsx.bak` 与 `frontend/src/context/AuthContext.tsx.bak-20260805`；上传限制缓存解析失败时重新拉取。

- 旧皮肤协议与入口移除：`skin.json` 与 `/plugins` 视图的 `skin_vars` 停用；`utils/skin.ts`、`utils/userTheme.ts`、`ThemeCustomizer`、`SkinPicker`、`MagicVisionFilter` 删除；「聊天样式」设置页签与 `chat-refresh`、`plugins-changed` 等全局事件常量删除。

### 🎨 界面与交互

- 未读线改为悬浮分界样式：主线位于消息间隙中央，由两端渐隐的 1 像素细线与固定文案「以下为新消息」组成，不带圆点与数量，不占布局高度；线指向未读区间内最旧的未打勾消息，只向下推进，全部看完后约 300 毫秒淡出并在原位置保留淡色残留线。未读线在视口上方时显示「距未读线还有 N 条消息」；线在下方时显示「下方有未读消息」，不显示条数；首条未读尚未加载时显示「上方有未读消息」。阅读当前屏幕时未读线保持原位，离开视口后才推进。底部控件纵向排列：未读提示在上，回到底部按钮在下；存在实时未看消息时由「N 条新消息」按钮承担回到底部操作，回到底部按钮不再被替换或遮挡。动画只改变透明度，系统开启减少动态效果时取消动画。

- 外观设置改为分区布局：样式以真实材质缩略图卡片展示；配色来源三选一；事件绑定逐事件选择默认、关闭或已启用的特效插件；启用特效插件时弹出「整套替换 / 选择性启用」选择；参数面板按 `config_schema` 生成开关、滑杆与下拉。

- 焦点环、按钮与消息气泡改读角色色与材质变量：高对比样式只影响按钮角色、焦点环与材质，不改变配色来源；自定义色与配色插件覆盖在样式推荐配色之上。

- 手机文件预览顶栏改为两行：第一行显示返回、文件图标、文件名与大小、收进/转发/下载，第二行只在图片预览时显示缩放控件；窄屏下富文本切换与操作按钮只留图标，桌面端保持单行。

- 内置主题视觉重做：纸笺增加宣纸纹理、信笺横线、朱印与 38 秒光斑；松烟绘制远山、冷月与 46 秒山岚；樱雾绘制三层飘落花瓣与 16 秒日光明暗变化；铅印增加网点纸纹、套色圆盘与 120 秒旋转；星云增加星云漂移、7 秒与 11 秒星点及 17 秒流星；苔庭增加叶影、光斑与浮尘；晴川增加天光、远山、水面波光与 56 秒云层；终端增加 44 像素网格、扫描线、下移扫光与 1.6 秒光标；简约增加细线网格、圆环与 32 秒柔光；高对比改为粗描边、硬阴影与静态几何条纹，不含动画。10 个主题均提供 `theme.css`，卡片、顶栏、侧栏与列表表面同步调整，主题描述与界面文案更新。

- 主题画面调整：纸笺去除交叉细纹，改为柔和暖色底纹与低浓度信笺横线；高对比去除斜纹块与底部粗条，改为纯色画布与低透明度细框；松烟改用三层水墨山峦、流动山岚、冷月与飞鸟，三层山峦按 64 秒、50 秒与 38 秒往复移动，雾层按 36 秒流动，飞鸟每 48 秒穿行一次。

- 松烟主题改用单张静态淡墨场景位图：浅色与深色各 1 张，覆盖远山、中山、近山、云雾、水下倒影与深色冷月，素材由 `backend/scripts/generate_ink_theme_art.py` 生成；场景尺寸为 1600×900。山体为纯灰淡墨色块，不绘制轮廓线、皴线与苔点，山脊最高点位于画面 40% 高度以下，相对纸底最大明度差不超过 20%；场景不含动画与飞鸟，`theme.css` 直接绘制这一张图；朱印位于右下角。主题缩略预览与当前主题使用同一张素材。

- 铅印主题的套色圆盘改为红蓝两版错位并降低不透明度，背景网点与圆盘色带减淡；终端主题移除水平 CRT 扫描线与横向网格，保留 44 像素竖向网格、柔光和光标。

- 外观设置改为页签布局：「设置 → 个性化」按「显示」「主题」「配色」「特效」与「工具」分为页签，「工具」页签仅在存在可用的工具插件或账号为管理员时显示；「显示」页签包含深色模式、消息密度与会话列表。主题网格在窄屏显示为两列。主题卡片使用紧凑预览，只显示场景、两行消息气泡、配色点与名称；点击卡片切换主题，卡片右侧的详情按钮打开主题详情弹窗，弹窗展示包含列表行与滚动条的完整预览、完整描述、版本、作者与插件 id，并提供「使用此主题」按钮。当前主题的按钮显示「当前主题」并禁用。

- 简约主题移除场景中的细线网格、两处柔光、圆环、主色圆点与顶部横线，场景只填充画布；界面保留无阴影平面、细描边与小圆角。主题卡片与详情预览同步显示纯色画布。

- 文件预览弹窗头部动作在手机端只显示图标：移除胶囊边框、底色与横向内距，宽高为 28×32px，与关闭按钮一致；桌面端保留胶囊与文字。渲染/原文切换、收藏、分享与下载按钮同步调整；SVG 下载按钮在手机端隐藏下拉箭头。

- DSH 对话页输入区：停止按钮改为图标按钮；忙时将「排队 / 插队」两档与发送按钮合并为一个分段胶囊，左段显示当前发送时机，点击后展开菜单选择，右段为发送图标，两段之间以淡分割线分隔。Enter 与 Ctrl/⌘+Enter 的反选规则保持不变。

- 图片预览支持触屏手势：单指拖动平移，双指捏合缩放与旋转。缩放条新增旋转 90° 按钮，重置按钮同时复位缩放、旋转与滚动位置。鼠标拖动、滚轮缩放与滑块缩放的行为保持不变。

- 会话列表的群聊分组标题由「聊天」改为「群聊」：新增 `chatlist:groups` 三语文案，展开态与收起态的群聊分段都使用它；顶栏总标题继续使用 `chatlist:chat`（聊天 = 群聊 + 私信），`chatlist:chat` 不再用于群聊分组。

- 未读提示胶囊新增清空按钮：点击右侧 × 后，本次入场未读区间全部标为已看，未读提示与主线收起，淡色残留线保留，消息区不滚动；切换会话后重置。

- 导航顶栏的图标按钮统一使用 `.top-bar-nav` 标准：按钮占满顶栏高度；一般图标按钮最小宽度 48 像素，480 像素以下 32 像素；首个子元素的图标按钮（返回/菜单）在 480 像素以下保持 44 像素；栏高保持 56 像素；图标动作组按独立规则排布（见下方条目）。聊天头部的动作图标为 18 像素，与返回箭头同尺寸。首尾图标按钮贴齐左右边缘；右侧动作组使用 `.top-bar-actions`，最右为图标按钮时加 `.top-bar-actions--edge` 贴齐右边缘，胶囊按钮与文字按钮组保留栏内边距。该标准覆盖聊天头部、PageHeader、会话列表、列表页（含移动端搜索页）、设置、控制台、DSH 对话页与世界设计页顶栏，控制台移动端的反馈图标按钮同步获得整高命中区；原先只用于聊天头部的 `.chat-header-hit` 类移除。

- 图片预览的旋转按钮改用自绘图标：圆角方框与左上角弯箭头连成一个轮廓，与 iOS 照片的旋转图标同形；重置视图按钮保持四角取景框 `Scan`。原 Lucide `RotateCwSquare` 的方框断口与直线箭头分离，外观接近刷新图标。

- 松烟主题浅色模式下，己方深蓝气泡里的 Mermaid 展开按钮与纯附件消息的文件胶囊对比度不足：气泡内描边按钮改用 `currentColor` 取气泡文字色，描边与悬停底色按当前文字色取透明度；无气泡的纯附件消息不再套用深色气泡的白色半透明文件胶囊，改用页面级浅底文件胶囊；浅色文字气泡在 `.bubble-content` 上添加 `bubble-ink-light`，代码高亮的深色底配色由过时的 `.text-white` 判定切到该标记。

- 「我的」页面管理入口的悬停与按下背景是直角：外层圆角描边卡片没有裁切，内部 Link 的 `hover:bg-elevated` 铺在圆角外。改为 Link 自身承载 `bg-surface rounded-dialog border border-border`，与设置入口一致，悬停与选中态随卡片圆角。

- 松烟等主题的聊天输入框圆角与发送按钮不一致：输入容器固定 22px，纸笺、松烟、简约、终端、凸版、高对比主题把 `.btn` 改为 8、6、4、2、0px。新增 `--r-composer` 变量（默认 22px），`.glass-float--input` 读取该变量，上述主题将其设为与 `.btn` 相同的圆角；DSH 对话输入区同步使用 `glass-float--input`。

- 导航顶栏的图标动作组改为「图标间隙 = 组边间隙」：`.top-bar-actions--icon-group` 内图标间隙为 22px（480px 以下 14px），两端按钮外侧留同值留白、内侧留一半，中间按钮两侧各留一半，使组左外沿到首图标、图标之间、末图标到组右外沿三者相等；两端按钮随图标加宽（18px 图标时桌面 51px、小屏 39px），图标不再居中，命中区延伸到组外沿。聊天头部与会话列表头部使用该规则；会话列表的新建菜单锚点改挂在动作组上，新建按钮直接作为组内子元素。

- 顶栏图标按钮的开启态与警示态改为整高矩形底色：保留左右硬边，中段 44% 至 56% 恒色，向上、向下平滑淡出到透明；常态峰值透明度 14%，悬停 22%，整高命中区不留圆角。

### 🧪 测试

- 新增与重写前端断言闸：`check-unread-viewport.mjs` 覆盖候选过滤、未读线推进、残留位置与距离提示；新增 `check-chat-input.mjs`、`check-dialog.mjs`（77 条）与 `check-notify.mjs`（62 条），并接入 i18n 四项与原有的前端检查清单。

- 新增外观与引用断言：`frontend/scripts/check-appearance.mjs` 校验核心默认值与 `index.css` 一致性、颜色叠加、绑定合并与参数归一化；`check-effects.mjs` 校验动画编译与作用域；`check-reply-preview.mjs` 校验引用摘要、撤回同步与草稿引用；后端新增 `tests/test_plugin_appearance.py` 与 `tests/test_reply_summary.py`。

- 新增 `tests/test_plugin_community.py`：社区索引条目过滤与下载地址构造、下载 `sha256` 与体积校验、安装路由的安装状态与下架、内置、缺失条目处理、未配置索引的返回值；`tests/test_plugin_appearance.py` 补充高对比推荐配色与渐变材质校验。

- `tests/test_plugin_appearance.py` 补充圆角与排版字段的合法与非法用例；`scripts/check-appearance.mjs` 补充圆角变量、排版变量与气泡文字明暗判定的断言。

- `tests/test_plugin_appearance.py` 新增非有限数字、圆角单位上限与字号、行高边界用例；`scripts/check-appearance.mjs` 新增核心颜色组对齐、默认文字色明暗判定与颜色来源覆盖断言。

- `tests/test_plugin_appearance.py` 新增三类载荷的 `schema_version` 用例；`scripts/check-appearance.mjs` 新增跨端协议清单一致性（材质、排版、字体与颜色组键与后端对齐）与插件列表去重断言。

- 主题美术资源用例：`tests/test_plugin_appearance.py` 覆盖 `art` 键名与路径校验、文件缺失与大小上限、哈希缓存、白名单路由与内置主题素材完整性；`tests/test_plugin_store.py` 覆盖美术图片的安装校验、导出与超限拒绝；`scripts/check-appearance.mjs` 覆盖美术变量写入、深色切换、首屏快照恢复、预览绝对地址与跨端限制一致性。

- 新增 `frontend/scripts/check-dnd.mjs` 与 `backend/tests/test_dnd_state.py`：覆盖免打扰到期与哨兵值判定、红点与未读合计口径、私信永久免打扰与取消后的空状态。

### 📝 文档与工程

- 更新 `AGENTS.md`、`docs/dev/ui_system.md` 与 `docs/dev/online_fixes.md`：记录未读线模型、滚动与结算性能约束、聊天输入与弹窗/提示底座，以及本轮修复的验证结果。

- 新增 `docs/plugin-dev/appearance-plugins.md`（外观插件协议、事件表与校验）；更新插件系统设计文档第五节、插件市场文档、用户手册 §11.3、`docs/dev/ui_system.md` 第 13 节与 `AGENTS.md` 检查清单；`community-market` 的 `schema.json` 与 `verify.py` 类别枚举加入 `palette`、`effect`、`tool`。

- 外观插件协议文档补充样式圆角、气泡排版、对比度要求与视图字段；用户手册、管理手册、界面说明与插件系统设计文档同步设置路径、变量分层与图标字段说明。

- 外观插件协议与界面说明同步气泡内部配色判定、图标候选与核心默认颜色组。

- 外观插件协议补充 `schema_version` 与插件轮询、并发执行说明；`AGENTS.md` 与界面说明同步检查范围。

- 插件开发文档统一按 `official-copy` 规范重写：覆盖 `docs/plugin-dev/` 全部文档、`docs/plugin_system/design/plugin_system_design.md`、`community-market/README.md` 与 `community-market/verified/README.md`；同步规范 `docs/magic-vision.md`、`docs/SUMMARY.md` 与《管理与开发者手册》的插件章节，移除文档内的表情符号，技术字段、命令、路径与代码示例保持不变。

- `docs/magic-vision.md` 按当前实现更新：参数存储为 `ui_prefs.effect_params["effect-magic-vision"]`，补充旧值迁移流程，删除独立「应用」按钮的旧说明。

- `docs/plugin-dev/README.md` 重构为完整文档地图：补充 `tool-errors.md`、`bridge-protocol.md`、`bridge-todo.md` 与社区索引入口，增加插件类型、按类型阅读路径、快速开始与通用约定；同步修正外观插件指南中 `plugin.json` 的 `id` 缺省规则。

- 其余插件文档结构统一：`appearance-plugins`、`channel-plugins`、`plugin-protocol-v2/v3`、`environment-api`、`plugin-frames`、`plugin-storage`、`plugin-market`、`tool-errors`、`world_tools_plugin`、`bridge-protocol` 与 `magic-vision` 增加目录，修正标题层级与章节编号（协议 v3 §13 子节、世界工具 §6 通知章节、通道 §4 子节层级）。

- 统一插件系统设计文档补全：修复目录锚点，补充插件配置、服务实例状态与插件迁移表说明，补充内置示例插件与已完成事项；同步更新 `capability_lazy_loading` 的章节引用与《管理与开发者手册》的插件文档入口及目录锚点。

- 外观文档同步内置样式清单、气泡材质与排版预览、高对比气泡文字阈值与载荷解析缓存：`docs/plugin-dev/appearance-plugins.md`、`docs/dev/ui_system.md`、`docs/guides/用户手册.md` 与 `AGENTS.md`。

- 主题插件协议文档补充 `surfaces`、`shapes` 与第十一节主题 CSS（文件作用域、校验规则、加载缓存与示例）；界面规范、用户手册与 `AGENTS.md` 同步表面、形状、`theme.css` 与新增测试。

- 外观插件开发指南新增 2.11 节 `art` 主题美术图片，补充美术资源变量、缓存、安装校验、工坊打包与性能约束；同步更新 `docs/dev/ui_system.md`、用户手册、管理与开发者手册、插件系统设计文档、插件开发文档索引与 `AGENTS.md`，并将文档与说明中的场景层数量、松烟内部主题描述、内置主题关键帧数量与安装包上限更新为当前实现。

- 用户手册与界面说明同步外观设置页签布局、会话列表归属、主题详情弹窗与紧凑预览；`check-appearance.mjs` 的主题选择器断言改为校验卡片预览的插件与选中状态传参，并新增主题卡片紧凑预览断言。

- 同步外驻接入契约与说明（`docs/spec/runtime-integration.md`、`docs/dev/inbound_events.md`、`docs/dev/agent_endpoint.md`、`docs/spec/perch.md`、世界事件与世界能力文档、栖木 README 与用户手册）；新增 `test_friend_request_dispatch.py`、`test_agent_endpoint_world_skills.py`，并补充入站契约、传输、外驻事件、世界事件与世界技能测试。

- `docs/dev/ui_system.md` 补充顶栏开启与警示态规则、免打扰与未读呈现口径；`AGENTS.md` 检查清单加入 `check-dnd.mjs` 并记录免打扰判定、口径与主题 `:where()` 约定。

## [v1.0.0-preview.11] - 2026-12-16
### 🐛 修复

- 超过 8 MB 的文件无法上传：分片上传的 Authorization 头写成了字面量「`Bearer ${token}`」（模板字符串误放进单引号），所有分片请求返回 401；小文件走一次请求，不受影响。鉴权头改由 `api/client` 的 `authHeaders` 统一生成，普通请求、文件上传、下载与分片通道共用这一处；上传策略请求同样使用该头，此前失败后回落到 32 MB 兜底值，管理台上调附件上限因此不生效。

- 栖木（dsh-copree-perch）启动失败后按退避重试：首次 1 秒，逐次翻倍，封顶 60 秒，直到成功或插件停止。此前 DSH 与 Copree 同时重启会导致 initialize 先失败一次，事件循环随即停摆，来自 Copree 的消息留在队列里无人拉取；2026-12-14 两个栖木实例因此停摆一天。

- 进入对话时的默认定位与未读状态统一到同一套口径：首条未读落在最新 10 条内时定位到首条未读，否则停在最新；贴底时内容变高（图片与字体迟到加载、实测高度回填、输入区变高）后保持贴底。此前初始定位按估算高度与 `scrollHeight` 计算，图片加载完成后列表变高，滚动位置不动。

- 长会话里点引用条跳不回原消息：引用跳转改由消息列表的 `scrollToMessage` 定位，虚拟列表下目标不在渲染窗口时先按高度表滚动到目标附近再对齐，不再用 `getElementById` 查找。

- 未读数与首条未读位置改由后端下发：已读位统一为消息 id（群聊 `group_members.last_read_message_id`，私信 `dm_sessions.user1_last_read_message_id` 与 `user2_last_read_message_id`），会话列表返回 `first_unread_message_id`；读取消息不再自动推进已读位，已读位只由 `POST /groups/{group_id}/read`、`POST /dm/{session_id}/read` 与发送私信时的回复即已读推进。迁移 0162 按旧的 `last_read_at` 与 `read_at` 回填。

- 进入对话后的滚动位置在 3 秒内闪动：语音文稿与图片晚到导致消息高度变化时，贴底改在 ResizeObserver 回调内同步执行；滚动容器高度变化（活动提示条出现或消失）时同样补回底部。此前贴底只在 React layout effect 中执行，高度变化到执行之间先露出一帧偏移。

- 私信发送后不立即显示「思考中」：消息入队后立即为目标 AI 写入并广播思考状态，事件提前返回或处理结束时按代次收尾；单条 WebSocket 写入增加 5 秒超时，连接不读取时摘除该连接。此前 worker 调用 `send_voice` 时被 WebSocket 广播阻塞 36 秒，第二条消息在队列中等待 28 秒，期间没有任何状态广播。

- 私信历史以 assistant 消息结尾时 DeepSeek 返回 400，导致第二条消息没有回复：携带 tools 且未关闭 thinking 的请求在构造层为缺少 `reasoning_content` 的历史 assistant 消息补空字符串，同轮工具循环已有的思考内容保持不变。

### 🔧 变更

- 上传通道上报字节进度：`api.upload` 改用 `XMLHttpRequest`（fetch 不提供上传方向的字节进度），`uploadFileAdaptive` 增加 `onProgress(sent, total)` 回调；分片 PUT 同样改用 XHR，`ChunkUploadProgress.sent` 改为包含当前片已发送部分，回调按整数百分比去重，片结束时回调一次。附件进度百分比统一由 `utils/uploadProgress.ts` 的 `uploadPercent` 换算，并由 `scripts/check-upload-progress.mjs` 断言闸门钉住。

### 🎨 界面与交互

- 厂商编辑器的凭据字段标题写明「默认{字段}（可选）」，覆盖 LLM、语音与实时语音三类厂商。此前标题只有字段名，例如「API Key」，整组可留空的信息没有体现。
- 打开厂商编辑器时不再自动聚焦第一个凭据输入框。此前光标落在输入框上，与凭据可留空的语义冲突。

- 聊天与文件列表里不可预览的文件（exe、压缩包、视频等）显示统一的文件卡：图标、文件名、大小、下载按钮与不支持在线预览的说明。此前这类文件点击后直接触发下载并关闭预览弹窗，界面没有任何显示。

- 未读展示带条数：未读分隔线、未读通知与滚离最新时的回到底部按钮显示「N 条新消息」；未读通知新增「标为已读」按钮；自己发出的消息不计未读。

- 已读上报在到达最新时触发，800 毫秒内的多次触发合并为一次并携带 `last_read_message_id`；滚离底部或停在未读处不推进已读位。

- 输入区高度变化（多行输入、拖拽调整、附件与活动栏出现）时，滚动条轨道与滑块按新的 `data-composer-inset` 重测。此前轨道停在旧高度。

- 拖拽调整输入框高度的手柄贴在输入框顶边：活动状态栏、附件预览与引用条位于手柄上方。此前手柄位于输入区最顶部，落在活动状态栏与附件预览的上方。

- 上传中的附件预览条以底色作为进度条：浅色主题从浅灰（`bg-elevated`）推进到纯白（`bg-surface`），深色主题从 `bg-surface` 推进到 `bg-elevated`，已完成部分按上传百分比自左向右替换未完成部分。移除按钮的标题与无障碍名称改用 `common:remove`，失败提示默认取 `chat:uploadFailed`。此前上传中的条目只有整块灰底与脉冲动画，不显示进度；`AttachmentChips` 的移除按钮与默认失败提示为硬编码中文。

### 📝 文档与工程

- 英文与日文 README 的 Windows 安装程序下载链接改为 `/releases/latest`：此前写死为 v0.4.0，会持续指向旧版本。

## [v1.0.0-preview.10] - 2026-12-15
### ✨ 新增

- 内置可选的 Caddy HTTPS 入口：在 `.env` 写 `COPREE_DOMAIN` 后执行 `docker compose --profile tls up -d`，证书自动签发与续期；不启用时行为与之前一致。

- 设置页「API 配置」新增**实时语音**类别：可接入 Qwen-Audio-Live 与 OpenAI Realtime 两家，填模型与音色即可建档；这类配置不参与配置池（见下方变更）。部署开启实时语音后，私聊页对配好通话的 AI 显示通话按钮，可与其直接说话。

- AI 的语音设置新增「通话（实时语音）」：绑定一条实时语音配置并选择音色，私聊页即可与这个 AI 通话。Qwen-Audio-Live 提供知夏/云舒等九种音色，OpenAI Realtime 提供 alloy 等八种，也可手填清单外的音色 id。

- API 配置改为「先选接入协议，再选厂商」：同一协议下的厂商只改地址、Key 与模型清单，请求格式相同。自定义厂商也可选协议；语音条与实时语音的协议没有默认值，必须选择。

- 内置厂商补齐：文字 42 家、语音条 7 家、实时语音 2 家。新增火山方舟、百度千帆、腾讯混元（TokenHub）、讯飞星火、MiniMax 文字、阶跃星辰、百川、商汤、华为云盘古、Nebius、SambaNova、Chutes、Venice、Cohere、DeepInfra、Novita、魔搭、Azure OpenAI 与 Anthropic（OpenAI 兼容层）；语音新增 OpenAI、Groq、硅基流动、ElevenLabs、Azure OpenAI。

- 内置厂商的模型清单更新到 2026-12：OpenAI 补到 GPT-6.3、Gemini 补到第 4 代、Kimi 补到 K3.1、Qwen 补到 Qwen4、智谱补到 GLM-5.4、Grok 补到 4.7、Mistral 补到 Large 4，并清理已下线的模型（Kimi K2.5、Cerebras Gemma 4 等）。

- 接入协议新增 Azure OpenAI 文字、ElevenLabs 语音合成与 Azure OpenAI 语音合成；协议清单仍由后端注册表给出，前端不写死协议名。

- 实时语音补齐：OpenAI 升级到 GA 字段与 gpt-realtime-2.1、2.1-mini，音色加到 10 个；新增 Azure OpenAI 实时语音（api-key 鉴权、事件与 OpenAI 同源）；通义千问的模型清单更新为 Qwen Audio 4.0 与 3.1 Flash。

- 语音厂商表单新增「合成模型」：OpenAI、Groq、硅基流动、ElevenLabs、Azure 等按预设带默认模型，留空时用协议默认值；这一项单独一列，不再借用文字配置的「工作模型」字段。

- 接入协议拆为「协议族 → 协议分支」两级：协议族写一类接口形状与请求策略的共性，协议分支只写与族不同的点。添加厂商弹窗按「协议族 → 分支 → 厂商」分组，自定义厂商按同两级选择；多分支族的协议名称显示为「族 · 分支」。

- 语音合成新增 12 家内置协议与预设：通义百炼（Qwen-Audio-TTS）、火山引擎 Seed-TTS、腾讯云 TTS、讯飞在线语音合成、百度语音合成、智谱 GLM-TTS、Fish Audio、Cartesia、Gemini TTS、Azure AI Speech、Google Cloud TTS、Amazon Polly。每家按协议族与协议分支登记，凭据由对应认证方案声明；支持直接输出 mp3 的协议直出 mp3，只返回 WAV 的智谱与 Gemini 由平台转为 mp3。

- 实时语音新增 6 家内置协议与预设：腾讯云 MPS、智谱 GLM-Realtime、火山引擎豆包实时语音（Seeduplex）、讯飞超拟人交互、Gemini Live、ElevenLabs ConvAI。各协议按官方事件结构接入，流式事件映射到同一套字幕、音频、任务与错误事件。

- 接入厂商与配置档的凭据表单支持多字段认证方案：按所选协议分支显示对应字段，例如腾讯云为 SecretId 与 SecretKey，讯飞为 AppID、APIKey 与 APISecret，AWS 为 Access Key ID、Secret Access Key 与地域，Azure AI Speech 为订阅密钥与区域，ElevenLabs ConvAI 为 API Key 与 Agent ID。密钥字段只显示末四位，可整组清除凭据。

### 🐛 修复

- 额度余额改为两位小数：此前按 token 扣 0.01 credit 会被整数列舍成 0，按秒结算扣 0.5 会变成 1，账目与余额对不上。已存余额原样保留。

- 实时语音下行音频按协议声明的采样率播放：此前播放缓冲固定为 16 kHz，24 kHz 输出会变慢变调；现在音频帧携带 `sample_rate`，浏览器按该采样率创建缓冲并交由设备重采样。

### 🔧 变更

- 共享配置入口统一命名为「配置池」：管理面板、手册与用户文档用同一个词，不再混用「API 库」与「API Key 池」。

- 配置池改为引用配置：池成员从已有配置里选，Key、地址与模型在「API 配置」页维护；新手引导第 7 步创建的是平台配置并加入池，不再直接写入裸 Key。

- 实时语音改为按秒计费：每次通话按会话秒数结算（默认 1 credit/分钟、最少 3 秒，可用 `REALTIME_CREDIT_PER_MINUTE` 与 `REALTIME_MIN_BILLED_SECONDS` 调整）。配置属于平台时扣发起通话的账号，属于 AI 主人时只记录时长。

- 实时语音配置不再加入配置池：通话按秒计费、池按 token 记额度，两种计量不能混算。已有实时语音请到 AI 的语音设置里绑定；池页与接入向导均不再列出这类配置。

- 接口配置里的「默认 Key」明确标为可选：接入厂商时可以不填，之后在配置档或配置池里补；新手引导选好厂商即可继续。

- 厂商表单按类别显示字段：语音条显示「默认音色」与「音色清单」，实时语音显示「默认实时模型」，并新增必填的「通话端点（wss）」。默认 Key 的标签不再一律带「（可选）」，说明统一为留空时由配置档提供。

- 平台启动时自动补齐的 LLM 厂商配置项从 5 家扩大到全部云端大厂与主流云厂商（40 家文字预设）：升级后管理端「已配置的供应商」新增 DeepSeek、OpenAI、Azure OpenAI、通义千问、Kimi、智谱、火山方舟、百度千帆、腾讯混元、讯飞星火、MiniMax、Anthropic 等；本地推理引擎（Ollama、llama.cpp、LM Studio、vLLM）不自动补，管理员删过的厂商不会再次加入。

- 凭据存储统一为整组加密 JSON（迁移 0161）：厂商与配置档各保留一列 `credentials_encrypted`，原有 Key 搬为 `{"api_key": ...}` 后删除旧列。通用回落规则为配置档凭据完整时整组使用，否则整组使用厂商默认；保存时必填字段不齐会拒绝，切换协议若更换认证方案需要重新填写凭据。无法用当前加密密钥解密的旧值在迁移时置空并记入迁移日志，需要重新填写。

### 📝 文档与工程

- 手册第 3 节按「有域名 / 已有反向代理 / 无公网 IP / 纯内网」四种部署形态重写，并更正「WebSocket 需要 HTTPS」的旧说法：需要安全上下文的是麦克风。

### 📦 依赖更新

- 新增 `lameenc` 1.9.0：在进程内把 PCM 或 WAV 编码为 mp3，不依赖系统 ffmpeg。

## [v1.0.0-preview.9] - 2026-12-13
### ✨ 新增

- 更新说明按版本层级合并：版本历史里小版本（如 preview.1 到 preview.8）归入父级之下，点父级展开或收起，默认只展开最新一版所在的路径。主版本、次版本、修订、预发布通道、预发布序号每一级都参与合并；中间层没有自己的说明时只作分组，单链空层自动压平。

### 🔧 变更

- 全部更新说明按同一套书面语标准重写：去掉第二人称劝说与口语动词，条目给出数值与条件，「这版能做什么」限制为五条以内。

## [v1.0.0-preview.8] - 2026-12-13
### ✨ 新增

- 外驻事件载荷新增 `schema_version`（当前 `1`）：消费方据此判断这条事件的字段语义是否认得。加字段不升版本；只有已有字段的含义、帧的拼法、`kind` 名或集合变化时才升。它与 `initialize` 协商的 `protocolVersion` 是两件事：后者管传输层，前者管事件内容。

- **服务不可达时给出明确状态，不再是白页**：nginx 将后端连不上（502）与上游超时（504）统一转为 `503 + Retry-After` 与 `code=SERVICE_UNAVAILABLE`；前端在路由之外挂一条非模态顶栏，按返回的节奏探测 `/health`，恢复后自动收起。登录页同样可见——维护弹窗挂在 `Layout` 内，覆盖不到登录页。`/health` 在数据库降级时带 `Retry-After` 与 `code=DEGRADED`，前端据此显示「服务降级中」而不是「连接中断」——后端可达但依赖未就绪，与请求根本没到后端是两件事。

- **存储挂载恢复后容器自动拉起**：`docker-compose.yml` 内置 `docker-proxy` 与 `watchdog` 两个服务，随实例代码分发，执行 `docker compose up -d` 即生效，不依赖宿主机安装 systemd 或 cron。watchdog 每 30 秒按 compose 标签自发现容器，连续两轮未就绪才启动或重启，一轮只修一个；同时订阅 `die` 事件记录退出码与 OOM 标记。running 状态的 backend 不因健康检查失败而重启——它的不健康通常来自数据库，重启它不会把数据库拉起来，只会把启动流程再走一遍。覆盖场景：2026-12-10 16:13 NAS 升级重挂 `/tmp/zfsv3`，postgres 写 WAL 收到 `ENOTCONN` 后 PANIC 退出，Docker 重启策略因挂载源路径消失而无法重试，实例静默五小时。

- `send_file` 接受 `file_ids`：上下文附件段里的 `〔file_id=N〕` 直接可发，不必先用 `file_fetch` 收进自己的文件空间。校验走 `check_file_access(..., "read")`，跨群、跨私信都认。

- 图片被转走后，来源私信会话的帧收到一条账本 notice（`【转发】MM-DD HH:MM 的那张图（file_id=N）已被转发到X。`）。不唤醒该帧；条目带 `drop_on_unlock`，离场跟随下一次解锁，`flags.seen` 只是投递信号。

- 外驻事件批次带上资料版本 `profile_etag`：资料一改（名字、简介、自定义状态、人设），下一条事件带到的新值与手里那份不等，宿主据此知道该重拉一次，不必只靠定时轮询。版本按整份资料算，只在该批确有事件时给出——空批次不带，免得没有任何事件也催一次请求。

- 外驻资料新增 `persona` 组：宿主（栖木）据此知道「我是谁」，把这段随事件注入会话，不必在插件里另拼一遍人设。`?fields=` 不写时五组全给，显式列出则只给所列的组；改人设仍走 `update_self_config`，受「允许 AI 自修改」开关约束。

### 🐛 修复

- /worlds 与 /worlds/<id>/design 被 nginx 的 `location /world` 前缀匹配吞掉：直接打开或刷新这两个页面会得到后端的 JSON 错误，而不是页面。改为 `^~ /world/`，并给 `/world` 本身单列精确匹配。

- Copree 事件提示补上投递口径：来自私信/群聊的消息若要回复，须调用 `copree_send_dm` / `copree_send_gm`，只输出正文对方看不到。此前模型会在本地输出正文就结束，对方收不到。

- 栖木面板补回头像格式 GIF：宿主回执此前只写「PNG / JPEG / WebP」，而整条链路——文件选择器的 `accept`、扩展名映射、平台白名单与 `compress_avatar`（GIF 原样放行以保动画）——都支持 GIF，传 GIF 会被这句提示挡回。同一轮修掉面板「帧 = 一处会话来消息的地方」的错字，「会话列表不可用」在宿主 501 与面板 404 两处给出两种解释的问题也收敛成一句：新增 `src/copy.ts` 作为跨宿主与浏览器两侧的单一出处。

- 后台任务被取消时终态无人写入。`runner.run` 捕获 `asyncio.CancelledError` 后直接返回，而 `registry.drain` 从未被调用，停机后任务一直显示 running，直到下次启动由 `mark_interrupted()` 收尾。改为补一条 `interrupted` 再抛出，写库包在 `asyncio.shield` 里，第二次取消打断不了这次写入。`finish()` 只改 still-running 的行，被挤掉的 `evicted` 不受影响。两条取消路径各有一条测试。

- `prestart.py` 的迁移指纹从未写成：`_probe()` 不接参数，回写时调用了 `_probe(url)`，`TypeError` 被 `except` 收成一行 warning，每次重启都重跑一遍 alembic。改为 `_probe()` 后，第二次重启起输出「迁移集合未变（当前 0150），跳过 alembic upgrade」。

- `InboundEvent` 的字段归一移到构造期。原来工厂与 `from_raw()` 各转一半：`alarm_id`、`trigger_id`、`world_id`、`requester_id` 只在工厂里转成 int，旧形状进来仍是字符串，外驻按 id 比较会静默不匹配；好友附言在旧形状里叫 `message`，被 `from_raw()` 的白名单丢掉，事件里的 `content` 是空的。现在规则写在一张 `_COERCERS` 表里、构造时统一跑，工厂与 `from_raw()` 只填字段。新增参数化测试钉住「两条入口对同一份输入得到相等的事件」，顺带补出两处默认值差异（消息类的 `sender_type`、好友申请的 `actor_name`）。

- 群聊输入框的 @ 提及弹层在无匹配时整块消失，分不清「没人叫这个名字」与「@ 功能坏了」：改为 `mentionActive` 为真就渲染，列表为空时在同一位置显示「没有匹配的成员」（`chat:mentionEmpty`，三语）。

- 代码块的描边改成在 class 层直接不带。上一版用 `.md-body:not(.prose *) pre code.hljs { border: 0 }` 覆盖，规则确实进了产物，但依赖 `:not(.prose *)` 与 Tailwind 的 `border` utility 抢优先级，实测在页面上没赢（`code` 的 class 里仍带 `border border-border/50`）。现在从 `CodeRenderer` 的 class 里删掉 `border border-border/50`，代码块只剩外层 `pre` 的单层底色与 `rounded-control`（8px）。

- **`/maintenance-msg` 与前端读取的字段对不上，软维护轮询与自定义文案在刷新后失效**：接口此前为「精简」只返回 `msg` + `hard`（见 CHANGELOG 3429），前端仍按 `hard_title` / `soft_text` 等字段读。结果是 30 秒轮询永远判不出软维护，硬维护弹窗在刷新后退回默认标题与配色。现在响应形状由 `MaintenanceState`（`backend/app/schemas/maintenance.py`）固定为 `hard` / `soft` + 完整展示字段，前端按契约读；同一处修掉 `client.ts` 中 503 分支 `throw` 被同层 `catch` 吞掉、调用方拿不到错误语义的问题。

- 收录同名但内容不同的两个文件时，第二个会沿用第一个的路径与 `file_id`，调用方拿到的是前一份字节。`_adopt_into` 的幂等判据改为比较 `content_hash`：内容不同就让后缀，另起一行。

- `expand_message` 展开已撤回消息时返回撤回前的原文。改为返回撤回占位，与账本渲染同口径。

- 压缩请求漏发 `provider_supports_thinking`：正常请求按通道实际能力决定要不要发 `thinking` 字段，压缩请求没传，退回按全局配置判断。两者不一致时（非 DeepSeek 通道）压缩与正常请求的请求体不同，前缀缓存不命中。

- 长会话上下翻动时消息列表会跳，加载越多跳得越明显。根因是虚拟列表的高度只估不量：中文按 28 字一行估算（实际一行 14~18 字）、图片一律按 88px（实际随原图比例），误差随条目数累积；图片、字体迟到加载后还会再跳一次。改为渲染后由 `ResizeObserver` 回填真实高度，估算只给未渲染部分兜底；实测值替换估算值时，若该条完全在视口上方，把差值补到 `scrollTop`，画面不位移。

- 加载更早历史后滚动位置漂移。原来用 `scrollHeight` 差值补偿，而虚拟列表的 `scrollHeight` 本身就是累计估算值。改为记录视口最上面那条消息的屏幕位置，加载后把它拉回原处。

- 补上 `adminConfig` 命名空间缺失的三语文案（`runtimeHint`、`bm25WeightHint`）。缺这两个键时配置卡片会直接显示裸 key。

- 改完资料要等最多 5 分钟才生效：`update_self_config`、`set_status` 成功返回后宿主立刻重拉一次资料，不再等下一次轮询。轮询保留，兜住从别的入口改资料的情况。

- 栖木的收尾句改成条件式：「处理完这一条，如果要结束本轮：停止调用工具即可，不需要调工具去结束」。原文写「处理完这一条就正常结束本轮」，读起来像插件在命令模型结束这一轮——何时结束应由模型按事情是否办完判断。

- 外驻事件的时间不再是一个没有时区标签的裸时间：`at` 改为严格 ISO 8601（UTC 带偏移），另给提示词用的 `at_text`（展示时区读数，附「约多久之前」）。原先是 `2026-12-13T12:46:40.897176` 这样的值——没有时区、带微秒，模型只能把 UTC 当成本地时间；运行时停摆后一次取回十条旧事件，也分不清哪条是刚发生的。时区取实例的展示时区，与站内提示词同源。

### 🔧 变更

- 栖木面板文案按官方化标准统一：选项标题「全部进一个会话」改为「所有帧共用一个会话」，并与摘要行共读 `LANDING_LABEL`（此前一处写字面量、一处读字典，改名会漂）；「点一下从底部弹出，看完就收，不占地方」「和别人一起待在右栏，随时可看」等口语改为陈述句；术语统一为「帧」（诊断页的「帧会话」改回「帧」）。

- 主站文案按官方化标准修订：核心能力与群视界条目删去空转收尾（「有来有回，像真实朋友的聊天」「它在成长」「不只在被调用时才存在」等），首屏与「30 秒看懂」段落改为陈述句，收尾按钮改为「两种开始方式」与「GitHub 仓库」，界面一览改为「四个主要界面」。同时修正两处事实错误：Windows 安装包链接原先指向 `Coprexist/Copree` 仓库中固定的 `v0.4.0` 路径（该仓库无此资产，链接失效），改为 `Copree-Releases` 的 `latest/download` 并收敛为常量 `INSTALLER`；「管理员首次注册自动成为管理员」重复用词改为「首个注册的账号自动成为管理员」。

- 实例内中文文案统一排版：省略号 `...`／`…`／`……` 三种写法归一为 `…`，中文后接的半角冒号、逗号改全角，中英文之间补空格，`""` 引号改 `「」`、中文语境括号改全角，共 127 处。按「分面定调」修订措辞：合规与系统面改陈述句（`auth:loginIpNotice`、`tool:channel.hostedGetQrHint`、`usage:matrixHint`、`tool:channel.step3`、`groupSettings:proxyAnnouncementHint`、`admin:maintenanceDescNormal`、`modal:importResolveHint`），情感面（欢迎语、引导完成页）保留原有口吻。

- 删除 5 个无人引用的文案键：`chat:startDMConversation`、`chat:startGroupConversation`、`adminConfig:runtimeHint`、`adminConfig:bm25WeightHint`、`agentDetail:agentApiNoPreset`。三语各删一行，字典键数 3502 → 3497，`tsc` 与四条 i18n 闸复核通过。

- 发布仓的 GitHub Release 正文改为按 tag 取主仓的更新说明 `backend/app/resources/release_notes/<version>.md`（去掉 front matter），并关闭自动生成的 “What's Changed”：应用内管理员升级弹窗与发布页从此是同一份文字。取不到时正文回落为一行 CHANGELOG 链接并在构建日志打 warning，不会发布空正文。实现放在发布仓 `build.yml`，主仓 `docs/dev/release_notes.md` 补充契约与理由。

- `docs/reference/项目全景报告.md` 按官方化标准修订：修正错字（「记记忆」×2）与陈旧数值（Agent 工具 48 → 82、i18n 1400 → 3,497 键 / 47 个命名空间）、重复表头（「状态链 / 状态链」→「状态链 / 状态帧」）、术语（状态栈/压栈 → 状态链/入链）；11 处「不是简单的 X，而是 Y」收尾改为陈述句；散文中的直引号统一为「」。另补齐 preview.6 内容：头部里程碑、新增 3.52 桌面执行面、路线图条目、成熟度矩阵桌面分发行。

- 群聊输入框的占位文案改为「输入消息… 可 @ 提及成员，Enter 发送」。原文案写「@AI名称 提及」：@ 的解析范围是全体群成员，人类成员被 @ 也会高亮并弹提醒；「AI名称」还把变量占位写进了句子。英日两版同步去掉 AI 限定（`chat:groupInputPlaceholder`）。

- **维护公告默认文案按官方化规范改写**：「服务器正在更新，稍等一下就好~」改为「服务器正在更新维护。页面会在服务恢复后自动刷新。」；「服务器正在调整，功能可能偶尔不稳定」改为「服务维护中，部分功能暂不可用。」；标题「正在更新」改为「服务维护中」。已保存的自定义文案不覆盖，需要应用新默认值的部署在维护公告页重新保存一次。

- **账本条目加投递道 `delivery_lane`**：`kind` 决定「这条是什么」，新列决定「它跟谁排在一起、能不能合并」，由 `kind` 推导、写入点只有 `make_entry` 一处。此前这层规则散在四处按 `kind` 白名单判断（不可压缩、解锁丢弃、同类合并、`proxy_judge` 只看 `message`），加一个 `kind` 要回来改四处。现在这四处改成查策略表 `LANE_POLICY`（每条道三个默认答案：可压缩 / 可折叠 / 算不算"人在说话"）加 `KIND_EXCEPTIONS`（只登记与所在道不同的三项：`gap` 不可压缩、`thinking` 不可折叠、`message` 算"人在说话"），`NEVER_COMPRESSIBLE` / `FOLD_KINDS` / `PROXY_VISIBLE_KINDS` 退化成派生清单；测试钉住它们与切换前逐项相等。`flags.drop_on_unlock` 不进策略表——`notice` 道既有只活到解锁的通知，也有要长期留着的（`report_notice(transient=False)`）。`kind` 保留，两个字段回答的是不同问题。

- **通道实例的生命周期收口**：所有者消失时实例跟着消失——`delete_agent` 级联清理它名下的通道实例，启动巡检兜底清掉孤儿；新增「删除通道」接口与入口（`DELETE /me/agents/{id}/channels/{plugin_id}`），废弃通道不再是「只能找管理员改库」；连接改为三态状态机（`connecting` / `connected` / `degraded`），日志只在状态迁移时记，`channel_state` / `consecutive_failures` / `last_success_at` 进 `get_status()` 与通道卡片。插件自有数据（账号绑定等）走可选钩子 `purge_owner(instance)`，平台不硬编码插件表名。起因是 2026-12-12 一条废弃通道空转 26 天、每 60 秒刷两条重连日志，而日志里看不出「它已经很久没连上」。设计见 `docs/dev/channel_lifecycle.md`。

- **账本不再按字面去重**：移除写入侧的 `fold_repeats`——它曾把「同 kind、同 ref、一字不差」的条目在落账前直接丢掉。判据只有「字面一样」，分不出「同一条被投递了两遍」与「两件不同的事碰巧写成一样」，于是把真实发生的第二次事件（同样内容的平台通知、另一轮的工具记录）抹成一条。账本改为「发生过就落一条」：哪些不值得记由生产侧在造条目时决定（工具见 `ledger_worthy_tools`），长度由压缩负责。随之删除 `history_service.last_of`；格式变更通知的幂等改为读账本判 `ref`，不再借用写入去重。

- 压缩调用的 token 用量进入记录：`compress_messages` 的统计新增真实 `prompt_tokens`（压缩输入）与 `completion_tokens`（摘要本身），并经 `utils/pure/llm_usage.add_usage` 累加进本轮 `total_usage`，写入 `ai_conversation_logs.token_usage`（含 `cached_tokens`）。此前压缩调用不记录任何用量，其 tokens 在三张用量表中均不可查；`after_tokens` 为压缩后整份上下文的体积，只能由下一次真实调用给出，现标记 `after_tokens_estimated`。

- 空闲判定改用最后一次真实模型调用时间：读 `ai_conversation_logs` 中该会话最近一条 `origin='call'` 的 `created_at`，超过 12 小时记为空闲，再与冷阈值 `T_idle` 共同判定是否压缩。删除「对话跨度 > 12 小时」判据与消息正文字的时间戳解析——收到消息不等于模型被调用，该判据对所有多天会话都成立（agent 49 的 `group:81` 在 11-06 之后持续收消息，下一次调用在 12-08）。

- 时区在环境段声明一次，消息时间不再逐条带时区名：环境快照新增平台键 `timezone`（`当前时区：Asia/Shanghai`），随环境变更单独投递一条通知；账本消息行、私信清单、计划板只写 `MM-DD HH:MM`，每条消息省约 3 token。时间换算改由 `settings.display_timezone` 决定，不再固定 UTC+8；存量条目仍带 `[Shanghai …]`，随下一次 compact 自然消失。日志时间统一按 UTC 输出并带 `UTC` 后缀，迁移日志同用该格式。

- `send_file` 声明 `persistent_effect`，并在返回值里用 `__note` 回报去向（`转发了 file 613 到私信 1_120`）。转发记录因此进入 `[本轮工具]` 总账，压缩时随 tool 道进摘要；此前这类调用被当作读类调用滤掉，下一轮无从知道发的是哪一个文件。

- 消息条数在 200 条以下时不再虚拟化，交给浏览器原生滚动（自带滚动锚定）；超过 200 条才开窗口化渲染。大多数会话因此不会走到自绘虚拟列表。

- 压缩的**增量门槛**进了面板：与热阈值、冷阈值系数、压后目标并列，位置在「对话日志 → 配置」（数字输入，单位 token，留空 = 用默认 10000）。它是四个旋钮里唯一量纲不是比例的——写 60 只可能是「60 token」，等于每次唤醒都压，所以越界（<1000 或 >200000）一律回默认。另三个阈值此前已可配，这次把冷路径的第二道门槛补齐，配置的读取仍在 `get_compression_thresholds` 一个入口。

- 栖木不再注册自己的 DSH 会话模式：原先它声明一个 preset，等于替用户决定这个会话能用哪些工具——没列出的（bash、文件、联网等）就真的没有。现在只剩一份普通插件配置，模式可选，不填就走 DSH 的默认模式。

- 久未活跃时的压缩触发线默认下调到窗口的 20%（原 29.7%）。压完的地板只有 12%，原触发点要空档里涨到 2.5 倍地板才压，而缓存过期后那段前缀每次唤醒都按未命中付费。

- 群世界 AI 的空闲自动压缩加上增量门槛：距上次压缩不足 10K tokens 不再为它跑一次摘要。用户敲 `/compact` 和 AI 主动调用 `compact_context` 照旧立即执行。

- 格式变更通知写明取旧附件要先 compact：附件段的 〔file_id=N〕 在旧排版里没有，`file_fetch` 与 `send_file` 的 file_ids 填不出来。

### ⚡ 性能

- 上下文压缩改为复用同一份已拼好的上下文：压缩指令追加在该上下文末尾，不再把待压缩内容切段后重新拼成一条消息。前缀缓存按字节匹配，重拼后的请求开头与正常请求不同，命中率为 0；复用前缀后命中率 99.6%（agent 49 私信 `1_120`，350 条上下文，输入 44072 tokens、命中 43904）。等效成本约为原实现 1/8，摘要请求同时包含 system（人格、场景、当前任务）。

- 冷路径（12h 没被唤醒）补上第二道压缩门槛：**自上次压缩以来的增量**到 10K 也压，不再只看体积是否到 `T_idle`。压完地板只有 7.5K 左右，之后涨到 18K 也够不着 38K 的 `T_idle`，可缓存清空后那 10K 增量每次唤醒都要重新按未命中付费——而压缩省下来的量基本就是这个增量。体积门槛保留：增量回答「涨得值不值得压一次」，体积回答「不能留太多」，热路径的 `T_hot` 不变。基准取最近一段 `context_segments.after_tokens`（新列，迁移 0152）；老段没有这一列按 0 算，即整份都算新增。

### ♻️ 重构

- 前端角色守卫合并为一处。`AdminGuard` 原先在 `App.tsx` 与 `utils/pageRegistry.tsx` 各有一份（后者只是占位），再经 `getProtectedRoutes(AdminGuard)` 注入。改为注册表内的 `<RequireRole role="admin" fallback="/chat">`，只判角色，认证与加载态留给 `ProtectedLayout`，`getProtectedRoutes()` 不再接收参数。

- 布局级的三条跳转判定（未登录 → `/login`、向导没走完 → `/setup`、桌面端没配实例 → `/instance-setup`）从 `App.tsx` 移到纯函数 `utils/routeGuard.ts`，`ProtectedLayout` 只渲染 `<Navigate>`。路径改为按段比较：尾斜杠不再产生一次多余跳转，`/agents/create-other` 也不会被 `/agents/create` 命中。存储读取失败时按未配置处理，宿主导航的 Promise 接上 `.catch`。新增 `frontend/scripts/check-route-guard.mjs`（30 条断言，`npm run guard:check`），已接入 `AGENTS.md`。

- 请求体改由 `ai/llm_request.LlmRequest` 承载：正常对话与压缩都从 `request_body()` 取，压缩只调 `with_prompt()` / `with_max_tokens()` 派生。此前是字典加逐项手抄，字段清单漏一个就是另一份请求体。

### 🎨 界面与交互

- 侧栏品牌区的版本号改为与「Copree」纵向对齐。此前两者并排，版本号一长就被挤到下一行，换行位置随版本号长度变化，看起来没有对齐。

- Markdown 正文补上列表、引用与标题的排版：新增 `.md-body` 作唯一锚点（由 `MarkdownContent` 自己包一层），于是消息气泡、日志正文、世界聊天、创建助手吃同一份，不必各写一份；文档级的 `prose` 容器（文件预览、发布说明）由 `:not(.prose *)` 自动让位，字号阶梯仍归 prose。具体数值：列表无序 `disc`/二级 `circle`/三级 `square`、有序 `decimal` 且 `tabular-nums`（`9.` 与 `10.` 不再错位）、左缩进 `1.25em`；引用 3px 竖线 + 左内边距 10px；标题 16/15/14px 三档、600 字重。此前这些元素是裸标签，被 Tailwind preflight 重置成纯文本。

- Markdown 排版的数值改为一组 CSS 变量分档：`.md-body` 给默认档（窄容器——消息气泡、日志正文、世界聊天、创建助手），`.md-body--doc` 只覆盖变量升一档（标题约 20/17.5/15.4px、缩进 1.5em、引用 4px 竖线），弹窗正文用后者。规则仍只有一份，容器按档位取默认值；字号用 `em`，所以日志正文（12px 基准）会自己缩成对应比例。

- 消息气泡里的代码块去掉一层描边、圆角从 12px 收到 8px。`CodeRenderer` 自带的 `border border-border/50` 与外层 `pre` 的灰底叠成「色块 + 描边」两层，在有色气泡里尤其明显（群视界这类浅色容器里几乎看不见，两处观感不一致）；描边改为在 `.md-body:not(.prose *)` 作用域内归零（文档级 `prose` 保留边框），圆角改用 `rounded-control`（8px，与表格等「嵌在正文里的块」同档）。

- **代码块只剩一层底色**：气泡里的代码块此前由外层 `pre` 与 `code.hljs` 各画一层底，而 `pre` 没有圆角，于是圆角之外露出四个方的浅灰角。现在 `pre` 只做语义包裹（背景透明、无内边距），底色由 `CodeRenderer` 的 `code` 单层承担，并跟随气泡对比度变量 `--b-pre-*`：深色气泡 20%、浅色气泡 5%。`pre` 不改成容器是因为同一个 `CodeRenderer` 还被弹窗正文、世界文件预览、mermaid 源码这三个没有外层 `pre` 的场景直接调用。

### 🔒 安全

- **watchdog 不直接挂载 `docker.sock`**：经 `nginx:alpine` 实现的最小权限代理访问 Docker API，配置在 `ops/docker-proxy/nginx.conf`。读只放行 `containers/json`、`containers/{id}/json`、`events`、`version`、`_ping`、`info`；写只放行 `containers/{id}/start` 与 `containers/{id}/restart`；其余一律 403，exec、images、build、volumes、networks、secrets、auth 均够不着。代理不映射宿主端口、根文件系统只读。未采用 `tecnativa/docker-socket-proxy` 是因为分发环境未必拉得到（本机实测 daoCloud 白名单拒绝该仓库、ghcr 长时间停滞），`nginx:alpine` 是 frontend 构建的同一基镜像。两条实现约束写在 `ops/watchdog/README.md`：worker 必须以 root 运行（降权会清空补充组，连不上 0660 的 socket）；写端点 location 必须排在读端点前面（正则按出现顺序匹配）。

### 🧹 清理

- 项目简介与安装入口改用新名：两个仓库的 About 写「Copree（前 AIsChat）」，README 的安装入口改称 Copree 安装程序。

- README 与官网截图按当前主站样式重拍（日间 8 张、夜间 8 张）；截图环境的 `/health` 固定返回 1.0.0，对外展示的图不再带预发布版本号。

### 🧪 测试

- 入站事件新增契约矩阵：`tests/test_inbound_contract.py` 用一张 kind × 下游的表钉住每种事件在外驻载荷、分发表处理器与提示词渲染三处的落点。表的键必须等于 `ALL_KINDS`，各行的字段并集必须等于 `InboundEvent` 的字段全集，工厂产物的已填字段必须与登记相等——加 kind、加字段、改分发表，任何一处没登记都会失败。

- 测试库连接串按应用同一条规则补口令：`tests/_dburl.py` 的 `with_password` 在连接串缺口令时读 `data/.secrets/db_password`，读不到就原样返回。此前按文档跑法（`docker exec … printenv DATABASE_URL` 再换成测试库）拿到的是无口令连接串，`migrated_db` 在 `ensure_database` 连 `postgres` 库时报「no password supplied」，20 个用到数据库的用例在 fixture 阶段就失败；现在同一条命令可以直接跑。

- 全量测试缩短到 92 秒（2117 条，4 个 worker 并行；单进程约 215 秒，此前 244~327 秒）。分三步：结构自愈的四条用例不再在 SQLite 上建全量 109 张表（165 秒→3 秒）；守卫类测试共用一次源码读取（`tests/_sourcefiles.py`，八条各读一遍全仓改为只读一遍）；`conftest.py` 增加文件级清表，使 `--dist=loadfile` 的并行跑法与跨文件固定 id 的冲突并存。并行跑法与四条规矩写进 `docs/guides/test_strategy.md`。

- **维护状态契约有测试钉住**：`backend/tests/test_maintenance_contract.py` 断言 `/maintenance-msg` 的返回值能通过 `MaintenanceState` 校验、展示字段齐全。上一次漂移（CHANGELOG 3429 的精简）之所以静默数月，正是因为两侧各写各的、没有测试盯着形状。

- 新增 `tests/test_forward_file.py`：看得见的附件不收取也能转发、看不见的 `file_id` 如实回报、来源帧回执写入且不重复、同帧内不自我通知、同名不同内容收成两份、`expand_message` 不回显撤回原文。

- 新增 `tests/test_llm_request.py`：`request_body` 覆盖全部字段、`with_prompt` 只改 messages、`with_max_tokens` 只改预算、对象不可变、半成品请求拒发、每个键都是 `chat_completion` 的形参。

- 新增 `frontend/scripts/check-scroll-anchoring.mjs`（`npm run scroll:check`）：用断言表钉住宽度单位（中文 2、英文 1）、行数与高度估算、虚拟化阈值、渲染窗口边界、以及「只有视口上方的条目变高才补偿滚动位置」这条规则。

### 📝 文档与工程

- 随包 Python 解释器改用 `install_only_stripped` 归档：Windows 归档 47.5 MB → 22.4 MB、Linux 68.2 MB → 34.8 MB，macOS 两个架构几乎不变。stripped 只去掉测试套件、头文件、静态库与调试符号，标准库和扩展模块一个不少。

- `docs/reference/项目全景报告.md` 第 4 章评估表的「技术债务」一行改为「工程规范（可自行验证）」，列出可核对的入口：`python scripts/release.py check --tests`、Alembic 对版本号与关键文件的前置校验、前端七条检查、后端两条卫生守卫。能力边界指向第 6 章与第 9 章。知识库副本与索引行同步更新。

- `docs/dev/inbound_events.md` 补三条约定：第一层把一次外部变更携带的信息统一成同一形式，一条 `InboundEvent` 同时是投递与记账的单位，起始位置由投递侧的游标决定；新增一种去向只加一个渲染器，第一层不动；渲染器只决定形状，发送不属于本层。

- 发版文档补上分支命名规则：预览期只有一条长期分支 `preview/<主版本>`（现在是 `preview/1.0.0`），快照由 tag 标记（`v1.0.0-preview.7` 与打 tag 那一刻的 `app_version` 相等）。分支名不跟预览号走——预览号每发一次就加一，分支跟着改名会让 PR 目标、克隆地址与 CI 里的分支引用全部要跟着改。

- 新增 `ops/watchdog/`：`README.md` 记录架构、判定逻辑、权限模型与运维动作（含「停服务要连同 watchdog 一起停」）；`diagnose.sh` 一条命令收齐容器状态、退出码、OOM 标记、挂载可读性、接口探活与自愈日志。`docs/guides/troubleshooting.md` 增加存储抖动导致 502 的处置流程。

- `docs/dev/conversation_history.md`：§4.2 与 §7.4 改为附件段带 `〔file_id=N〕` 的现状；新增 §7.5「转发图片」，写明转发不需要所有权、两层回执的落点、只认私信来源的理由。

- `frontend/.dockerignore` 补齐 `.cache`、`.vite`、`*.log`、`.DS_Store`，并在文件头写明每条排除的理由：宿主机的 `node_modules`（363MB）由镜像内的 `yarn install` 生成，旧 `dist` 会经 `COPY . .` 混进 `/app`，两者都不该进入构建上下文。此前每次构建都要先把这 375MB 发给 dockerd，构建期的空档又没有任何输出——2026-12-13 改 `package.json` 触发 `yarn install` 的那次全量构建耗时约 9 分钟，被当成「构建卡死」中途终止了五次。

## [v1.0.0-preview.6] - 2026-12-07
### ✨ 新增

- **外驻：把自己的 AI 接到自己的运行时上**。AI 详情页新增「外驻」页签：创建后拿到只显示一次的令牌，外部运行时（另一个 Copree、你自己的 AI 后端，或任何 MCP 客户端）就能通过 MCP 列出并调用这只 AI 的工具——与平台内调用走同一套准入与执行路径，令牌可随时撤销。

  创建后这只 AI 的运行整个交给外驻：群消息、私信、闹钟、触发器、世界事件都不再由平台跑内置推理，而是落进事件账本，由外驻用 `fetch_events` 按自己的游标取走（平台不替它记进度）。撤销后立即回到平台内置运行。它和「通道」方向相反：通道把外面的消息接进来，外驻把这只 AI 送出去（见 `docs/dev/agent_endpoint.md`）。

  还可以更即时：运行时用自己的令牌换一张一次性票据，连上平台的长连接，有新内容时平台立刻叫它一声（只带指针、不带内容，它再自己来取）。不连也完整可用——只是延迟高一点。同一个运行时进程可以同时接多个 AI，连接里按外驻分流。一只 AI 同一时刻只有一个外驻在运行它。

- **栖木（`dsh-copree-perch`）**：外驻端重写。帧落到自己的 DSH 会话（`per-frame`），或全部落到一个会话（`single`）；一只 AI 一个工作区；投递用 `steer`；`per-frame` 下注册 `copree_wake_frame` 做跨帧投递；记忆归属可选 `platform` / `local`（后者裁掉平台记忆与结算工具）；`GET /copree-perch/panel` 只读面板与 `GET /copree-perch/status` 诊断端点。取代把所有帧塞进一个会话的 `dsh-copree-runtime`。

- 栖木有了 DSH 原生面板：设置页「栖木」分区与侧边栏入口共用一份组件，可看每只驻外的落点、游标、已处理条数并直接改落点；改落点走运行时热更（`POST /<key>/config`），不再需要重启。

- 栖木支持多实例：`pluginKey` 区分日志、路由与状态目录，各实例启动时写一份台账（`~/.dsh/copree-perch-instances/`），面板据此发现全部实例。

- **外驻接入点支持状态回传**：新增 `POST /agent-endpoint/activity`，接收 `thinking` / `typing` / `idle` 三种状态，平台据此在群聊与私信里显示「思考中 / 正在输入」，并在轮结束时收起。每条状态是一张 30 秒租约，续报即续期，到期无人续报自动收尾并补一条结束广播——外驻进程崩溃也不会让界面永远转圈。状态只允许写入这个 AI 真正所在的会话（群按成员表、私信按参与方校验），内置推理与外驻共用同一份活动状态（`app/ai/activity_state.py`）。

- **栖木（DSH 外驻插件）接上状态回传**：投递事件前报 `thinking`、所在会话 `turn/end` 时报 `idle`，长轮次每 10 秒心跳续租；回传失败只记日志、不影响消息投递。至此群里与私信在它处理时能看见「思考中」，与内置推理同一套指示器。

- **栖木面板支持「右栏常驻 tab」并做了入口二选一**：设置页「栖木」里可切换「侧栏按钮 + 浮层」或「右栏常驻 tab」，同一时刻只挂一个；偏好存浏览器本地，改完刷新页面即生效，不需要重启 dsh-web。宿主没有右栏服务时自动退回浮层。面板视觉同步调整：落点改两段式控件、卡片加状态点与统计行，颜色全部从 currentColor 派生以适配深浅主题。

- **外驻可以读写自己这只 AI 的基础资料**：`GET /agent-endpoint/profile` 按五组（`identity` / `avatar` / `groups` / `endpoint` / `persona`）返回展示字段，可用 `?fields=` 只要其中一组；`PATCH` 可改名字、简介、自定义状态与状态颜色，白名单之外的字段当场 422，每次改动落审计。写权限就是令牌本身——外驻代表这只 AI，等价于「AI 改自己」，因此受 AI 详情页的「允许 AI 自修改」开关约束，不另设权限位；改名同时更新它在 `users` 表里的身份名，避免消息头与私信列表长期显示旧名。

- **外驻上传统一走分片通道，图片不再单开直传口**：新增 `POST /agent-endpoint/uploads` 一族（init → 逐片 PUT → complete，小文件用 `/direct` 一次到齐），落盘、聚合、过期清理复用平台既有的 `services/upload_chunks.py`，只把认证面换成外驻令牌。头像即「传完之后认领」的一次普通上传（`PUT /agent-endpoint/profile/avatar`，body 是 `upload_id`）：校验与网页端同一份（光栅图白名单，SVG 不在其中；大小上限、真伪判定、落盘前重编码），meta 里记下开单的接入点，换一只 AI 来认领会被拒。

- **栖木面板显示 AI 头像**：资料响应改成四组后，面板与状态快照都取 `identity` / `avatar` 的字段；头像 URL 是站内相对路径，面板拼上快照里的平台地址再加载，加载失败退回名字首字。面板卡片同时对齐平台 `TintedCard` 的结构（4px 顶线 + 同色渐变洗）。

- 栖木的「使用已有会话」不再手填 id：新增宿主端点 `GET /copree-perch/sessions`（`SessionController.list()` 的同一批会话，只出 `sessionId` / `title` / `cwd` / `updatedAt` / `running`），面板给一个可搜索的会话列表（标题 + 更新时间 + 会话 id，按最近更新排序，点一行即选中），列表缓存进 `localStorage` 先铺后拉。旧版宿主没有该端点时回 `501`，面板显示原因并保留手填。

- 访问令牌第一步（1/3）：新增 `POST /api/tokens/reauth` 与确认票据（`ct_`，5 分钟、绑定用途、只存前端内存、不落库）。票据不带 `user_id`，且 `get_current_user` 显式拒绝 `typ=confirm`——拿票据当登录态一律 401；用途不可跨用（`token_write` 换不了设备码确认）；密码错误与账号不存在回同一响应；5 次/分钟 + 连错 10 次锁 15 分钟。写操作依赖 `require_confirm_ticket(purpose)` 已就位，供撤销与设备码流程复用。

- 访问令牌第一步（2/3）：新增 `GET /api/tokens`（两类令牌混排、`type`/`status` 过滤、签名 keyset 游标、只认登录态）与 `DELETE /api/tokens/endpoint/{id}`（要求确认票据、软撤销、非本人回 404，并主动以 `close(4401)` 断开该外驻的响铃长连接）。迁移 0150 新建 `user_tokens` 表（本期只建表，创建接口在第二步），删除语义按 `fk_policy` 登记为 CASCADE 并同步迁移快照。

- 设置页新增「访问令牌」标签：两类令牌混排列表（类型/状态标签、前缀、所属 AI、最后使用），外驻令牌可撤销——先输密码换确认票据，再带 `X-Confirm-Ticket` 调撤销接口；票据只存在组件 state 里、用完即弃。样式全部走 `index.css` 的语义类（`.card`/`.chip`/`.btn` 经 Button 组件、`.field` 经 PasswordInput），不在页面里另拼一套。

- 桌面产物随包携带独立 Python 解释器（3.12.16，来源 python-build-standalone），由 `scripts/python_runtime.py fetch` 下载、校验 SHA256 并落位到 `runtime/python/`，`Copree.spec` 在目录存在时将其打入 `_MEIPASS/python/`。`frozen` 下 `run_script` 因此恢复可用；运行时缺失时该工具在启动期不注册并留日志。

### 🐛 修复

- **通过外驻发出的消息，前端不再需要刷新才显示**。外驻运行时的工具调用与站内 AI 走同一条投递路径，实时推送给在线连接；此前投递层把「没有指定广播口」当成「不广播」，而外驻那条路径恰好没有传这个字段。口径见 `docs/dev/outbound.md` §6.1。

- **好友申请在外驻接管后不再由平台自答**：`alarm._process_friend_request_event` 先过 `handoff_wake`，有外驻就只记 `friend_request` 事件并退场。此前平台仍会跑一轮内置推理，与外驻各答一次。

- 外驻事件转述补上附件：纯附件消息（发表情、甩文件）不再变成一条空事件，`message` / `dm` 载荷带 `attachments [{file_id, name, mime_type, size}]`，栖木渲染成 `[图片] deyi.jpg（37 KB，file_id=212）`；忙时中断与轮末重排同链路透传。

- **栖木面板样式整批失效（只剩裸文字）**：CSS modules 生成类名时取 sha1 前 6 位，恰好以数字开头（`72b366_itemAvatar`）—— CSS 标识符不允许数字开头，浏览器把整批规则当作无效选择器丢弃，面板退化成裸文字与大图标，控制台没有任何报错。改为固定 `pp` 前缀（`pp72b366_card`），并让前缀不合法时构建失败。

- 栖木面板每次打开都先闪一下「0 只 AI / 还没有已接入的 AI」再变成列表：实例台账此前没有本地缓存，首屏只能当空处理。现在台账也进 `localStorage`（`copree-perch:instances`，带版本号），首屏用上次的列表铺满再后台刷新；未成功拉取过时显示「正在读取实例…」而不是空态，刷新按钮也不再在首次加载时闪成「刷新中…」。

- 栖木面板「最近出错」不消失：`lastError` 原先只在事件投递成功时清空，取数的空批次路径直接 return，于是后端重启那两秒留下的一次 `fetch failed` 会一直挂在面板上（群里没新消息就一直不清）。改成拿到批次即清空（含空批次）——`lastError` 的语义是「最近一次尝试的结果」，不是「历史上出过错」。

- 栖木面板头像不显示、透明头像透出机器人：平台回的是站内相对路径 `/api/fs/download-avatar/…`，面板在 DSH 域下直接引用会落到 DSH 自己的 `/api` 拿 401，并被记进坏地址表，表现为「换了头像不生效」。改为宿主同源代理（`GET /copree-perch/avatar?file=…`，宿主用平台地址取字节转发），浏览器不再直连平台；同时头像加载成功后撤掉垫底的机器人图标——原先它永远垫在下面，透明 PNG 会把机器人透出来。

- 头像地址在宿主侧落成绝对地址：平台回的是站内相对路径 `/api/fs/download-avatar/…`，`/api` 是前端 nginx 前缀、后端同一文件在 `/fs/…`，把「拼地址」留给消费方就会有人拼错（浏览器侧曾拼到 DSH 自己的 `/api` 上，整排头像显示成机器人）。现在 `ProfileClient.fetch` 直接返回 `baseUrl + /fs/…` 的绝对地址，任何拿到它的地方都能当 `<img src>`；面板仍优先走同源代理（按 `/download-avatar/` 提取文件名，不再因绝对地址而直连）。

- 头像在「面板经 SSH 端口转发访问」的场景下不可见：`baseUrl`（宿主连平台的地址）被浏览器拿去当图片地址，`127.0.0.1:5228` 在用户电脑上指向用户自己，必然失败。现在状态里的头像一律换成同源代理路径 `/<key>/avatar?file=…`，并把 `baseUrl` 留空——旧版客户端的 `baseUrl + url` 拼出来仍是同源相对路径，新版客户端原样放行，两代代码都能显示。

- 栖木侧边栏入口在侧边栏收起时溢出：DSH 给 `sidebar.footer.action` 传的 prop 是 `wide`（展开 true / 收起 false），入口原先只渲染文字「栖木」，rail 下按钮宽度不够，两个字被挤成方块。现在按 `wide` 分支——收起时只放一株树的图标（方形 32px 钮），展开时仍是文字。

- 沙箱起子进程在 Windows 上完全不可用：`resource` 是 POSIX 专属模块，`runner.py` 模块级 import 导致 `app.services.sandbox` 整包导入失败，`run_script` 与决策技能 `do.run_script` 连带失效。把「起受限子进程」收成 `sandbox/host.py` 宿主能力层（POSIX 用 rlimit + 进程组，Windows 用 Job Object + TerminateJobObject），`runner.py` 与 `world/skill_sandbox.py` 不再各写一份 rlimit 与 killpg。

- 前端稳定性三处：① WebSocket 重连改为全抖动指数退避（上限 30s）并加 8 次上限，「正在重连」横条到顶后换成可点击重试；无凭据时不再让横条挂死，90 秒收不到任何帧则主动断开重连；② 会话列表失败按 1s/3s/9s 退避重试，「加载失败」与「确实没有会话」分开显示；③ 输入框草稿改为输入时防抖落盘并加 `pagehide` 兜底，整页刷新不再丢字。

### 🔧 变更

- **外驻事件载荷改为帧指针**：每条带会话的事件有 `frame {ref, type, group_id?/session_id?}`，`ref` 是唯一路由键（`group:<id>` / `dm:<id>`）；`sender` 收成对象；扁平 `conversation_type` / `group_id` / `session_id` / `sender_type` / `sender_id` 不再出现。历史行由迁移 `0149` 一次性归一。

- **栖木面板样式改用 CSS modules，并加了快照缓存**：类名在构建期按文件内容加 hash（`card` → `539c38_card`），注入改走平台约定 `<style data-plugin="dsh-copree-perch" data-plugin-css="panel-…">`（与 DSH 里 62 个官方客户端插件一致），不再用全局 id 覆盖；注释里的类名不会被误改。面板新增本地快照缓存（`localStorage`，stale-while-revalidate）：先用手里的快照铺满再刷新，某个实例拉失败时保留旧值。浏览器仍不碰令牌。

- **栖木面板改成首页 + 详情两档，并修掉浮层 1 帧卡顿**：首页一屏列全（一行一只：头像、名字、落点、游标、状态徽章），不再叠两张带渐变的卡片；点进去才是平台那张角色卡与落点控件，上次点开哪一只记在 `copree-perch:selected`。浮层去掉 `backdrop-filter`（整视口模糊在无 GPU 的机器上会掉到 1 帧 1 秒），遮罩改一层半透明；卡片固定走平台窄卡排布，去掉 `container-type` 的容器查询。头像兜底改成平台那张机器人图标（42%、品牌色描边），不再显示名字首字；状态挂牌补上「上沿被裁」——负 margin 加在内层，外层只负责裁。

- **栖木详情卡按平台 AI 角色卡逐项对齐**：身份区（横排固定 172px）放头像 / 状态挂牌 / AI 名 / 外驻键，信息区放三格指标 + 「落点」摘要 + 身份小字，底段（跨两栏）放设置 —— 落点两段式、会话、保存、帧列表向下排列，位置与样式都取 `AgentDetailPage` 的角色卡。横竖由 `ResizeObserver` 量卡片自身宽度决定（断点 648，未量到时按并排），三套渐变逐值照抄：身份区 `to bottom transparent → primary-50/.8`、信息区横排 `to left`（右端不铺）、竖排 `to bottom .8→.28`、底段横排 `to right` 从 0 到 172px 满浓度再淡出、竖排 `.28→transparent`。

- **高级卡（`.card-tinted`）的层级与配色收口**：wash 与内容壳的层级改由容器 `isolation: isolate` 加一条 `:not(...)` 规则显式决定（内容壳 `z-index: 1`、线与 wash `z-index: 0`），不再依赖「每个区块自己带 `position: relative`」——此前谁清理掉一个 `relative`，整张卡就会被 wash 染色，且没有任何测试会红。角色卡的三段底色渐变从 TSX 的模板字符串收口成五条语义类（`card-tint-surface` / `-body-*` / `-foot-*`），品牌色与浓度改由 `.card-tinted` 的 `--card-tint` / `--card-tint-a` / `--card-tint-mid` 管（日间 `primary-50`/.8/.28，夜间 `primary-800`/.5/.175），组件只决定横排还是竖排。观感不变。

- 栖木实例 `copree-perch`（原「Runtime 测试 AI」）改名为「文档评审」，落点从 `per-frame` 切到 `single`（全部事件进同一个 DSH 会话，会话为空时新建）。改名走 `PUT /agents/72/config`，落点走插件的运行时接口 `POST /copree-perch/config`——落点是运行时状态，改完立即生效，不动 `cordis.patch.yml`。

- 栖木实例 `dsh-copree-perch` 的落点写进配置（`landing: single`）：落点以配置为权威（`store.ts` 的 `loadAgent` 让状态只在配置缺失时兜底），此前在面板上切的 single 只改运行时、重启即回 `per-frame`；要让「全部进一个会话」活过重启，必须落在 `cordis.patch.yml`。另外头像代理成功时记一行日志，便于排查「换了头像不显示」时浏览器是否真的来取图。

- Copree 品牌图标：两个环保留各自渐变，在左环右上 1/4 叠一段「紫→紫黄中间色」过渡弧、右环左下 1/4 叠一段「中间色→黄」过渡弧，端点色取环在该处的实际混色（`#8f6ff8` / `#f2ba4a`），接缝无缝。同步重生成 32/180/192/288/512 全套 PNG；dsh-copree 侧边栏入口的占位图标换成同一个双环标（16px 下用环色＋中间色近似，避免 defs id 冲突）。

- 沙箱两处语义修正：① 删除 `RLIMIT_NPROC` —— 它按 real UID 计数，单用户部署下设 16 等于把整个后端的 fork 能力交给脚本，改由 seccomp 与 Windows `ActiveProcessLimit` 负责；② 子进程 HOME 重新钉死在沙箱目录（Windows 用 `tempfile` 下专属目录，不再继承 `USERPROFILE`/`APPDATA`）。另：解释器解析改为跨平台统一，三平台 PyInstaller 打包时 frozen 下 `sys.executable` 不是解释器，找不到随包解释器就在启动期不注册 `run_script`。

### ♻️ 重构

- **入站事件归一：一层说发生了什么，两层说长成什么样**。群消息、私信、AI 之间接话、闹钟、触发器、世界事件、窗口续跑、好友申请全部先归一成同一个类型（`InboundEvent`），再由两个并列的渲染器分别产出平台提示词与外驻事件载荷。此前平台各处理函数直接从原始字典取字段、外驻另有一套打包函数，同一件事被描述两遍，字段与措辞各自漂移；现在加一个字段、改一句措辞都只动一处。对外协议与行为不变。见 `docs/dev/inbound_events.md`。

- 栖木头像改回「插件即资源端」：撤掉把头像 base64 塞进状态 JSON 的做法（每秒轮询回传二进制是反模式），改为宿主把头像字节落盘到 `dataDir/avatars/`、`GET /<key>/avatar` 命中本地缓存直接回（`Cache-Control: immutable`），未命中才回源并落盘；状态里的地址带 `?v=<平台 etag>`，换头像即失效浏览器缓存与坏地址黑名单。前端始终只跟插件同源打交道，不接触平台地址。

### 🎨 界面与交互

- 栖木详情卡设置区重做：落点仍是两档（每帧一个会话 / 全部进一个会话），单会话落点下展开「会话来源」两选（新建会话 / 使用已有会话），选「使用已有」才出现会话 id 输入框，空值保存被拦住；控件改用平台设置页的规格（32px 胶囊按钮与输入框、整卡可选的分段卡、10px 说明），当前生效的那张卡挂「生效中」，保存按钮三态（保存 / 保存中 / 已保存两秒）；帧列表把 `group:91` / `dm:…` / `@ai` / `*` 译成人话并显示对应会话 id 与中文状态。单会话落点的已有会话 id 现在落盘进 `agent.json` 并由 `/<key>/status` 回传，保存后重开或重启不再显示成「新建会话」。

### 🔒 安全

- `require_admin` 对个人令牌关门：登录态与个人令牌共用 `get_current_user`，而 `require_admin` 走 `load_user_role` 查库、不看凭据类型，admin 用户的个人令牌本可调管理接口；现在 `auth_type == "token"` 一律 403，写在共享依赖里一次闭合所有管理路由。同时新增 `timeutil.to_epoch()`——naive UTC 下 `.timestamp()` 按本地时区解释，容器恰好 TZ=UTC 时测不出来，签名场景必须走 `timegm`。

### 📝 文档与工程

- **项目全景报告补到 1.0**。第 3 章新增十二节，覆盖 v0.4.11 起的全部能力域：记忆的焦段与权值、AI 代码沙箱与决策技能全平台化、多机器人协作与 QQ 对话额度、AI 知识库、计划板与状态链、世界深化、帧的轮生命周期、执行面配置、外驻、入站事件、界面层规范、文件额度与语音文稿；概览 mindmap、成熟度矩阵、代码量分布（后端约 121,000 行 / 前端约 75,400 行）与文档索引同步更新，并补两条设计决策（入站事件为何归一到扁平类型、「谁在跑这只 AI」为何必须唯一）。行文改为陈述句与具体数值，保留原有结构与可读性。

- 新增驻外端设计稿 `docs/spec/perch.md`（栖木）：帧与会话一对一、一只 AI 一个工作区、落点表、职责边界、跨帧唤醒、工具面与面板、与平台侧待对齐项。

- **栖木设计稿 v1.0**（`docs/spec/perch.md`）：两档落点、AI 级与帧级两层状态、`steer` 投递、投递即完成、记忆归属两模式；`docs/spec/runtime-integration.md` 与 `docs/dev/agent_endpoint.md` 同步帧指针、`friend_request` 转述与新边界。

- 栖木的色板改为生成：`scripts/tokens.mjs` 从平台 `frontend/src/index.css` 的日间 `:root` 段生成 `src/tokens.generated.css`（`--tw-*` → `--pp-*`），构建时先同步再打包；生成物进 git 可 diff，类名 hash 随生成物变化，宿主那份 `immutable` 缓存自然失效。同时新增 `scripts/platform-spec.mjs`：13 条规格快照钉住卡片与控件抄自平台的值（`.card` / 卡片的线与洗 / `.btn`+`.btn-sm` / `.btn-primary` / `.field`，以及卡片三区内距与设置页分段卡的 Tailwind 工具类），平台改了值或工具类就构建失败，不再静默漂移。

- 新增 `docs/dev/access_tokens.md`：访问令牌的设计定稿。把现有四类凭证（登录态 JWT、外驻令牌、连接票据、AI `api_token`）摆清各自边界，定义两类可管理令牌（外驻令牌补 `expires_at` / `scopes`，新增个人令牌 `user_tokens`）、scope 词表与「只能收窄不能扩大」规则、设备码授权时序（确认只发生在平台域名下）、令牌页与 AI 详情的双向跳转，以及威胁模型：确认页必须补 `X-Frame-Options: DENY` 与 `frame-ancestors 'none'`（当前站点没有），登录态在 `localStorage` 的二次验证过渡方案，明文只出现一次、只存 sha256、跳转只带 id 等禁止事项。附 7 条可测验收项。

- 访问令牌设计文档出第二版：按设计评审逐条修订（个人令牌改为用户级、不绑 AI 并补资源归属校验；scope 词表收敛到 4 项并取消外驻的 scopes 列；设备码改为「交换券」一次性交付明文；收窄接口、撤销路径带 type、二次确认票据、长连接撤销断连全部补齐），文末 §13 逐条记录采纳与驳回理由。

- 访问令牌设计文档出第四版（第三轮评审收口）：交换券改为在批准时用批准时已知的字段（code + approved_agent_id + exchange_expires_at）签名，表补 approved_agent_id / exchange_expires_at 两列，明确 approve 条件更新（重复处理回 409）与 exchange 单事务（失败回滚不消耗券），补 cpt_ 不继承 admin、CSP frame-ancestors、HMAC 密钥轮换、cursor 签名、轮换引导与过期令牌收窄返码。

- 访问令牌设计文档第五版（第四轮评审收口）：approve 的 SQL 改为全部由 Python 侧算好参数传入（与「不让数据库 now() 决定券张」一致），补轮询重算只读库原值、券签名输入截到秒、cursor 与交换券分标签派生、撤销文案按令牌类型分开、轮换步骤按两类令牌分开、限速加 nginx 全局兜底；§11 两步划分改为确认票据提前到第一步（选 B），解除撤销与票据的依赖矛盾。

- 访问令牌设计文档第六版（第五轮收口）：交换券时间戳改用 timegm（naive UTC 下 .timestamp() 会按本地时区解释），收进 timeutil.to_epoch() 作唯一入口；cpt_ 上下文改为与登录态同形三字段但 role 恒为 user；补第五条硬边界——require_admin 走 load_user_role 查库，个人令牌必须在共享依赖处关门（admin 用户拿令牌否则能过管理路由）。

## [v1.0.0-preview.5] - 2026-12-02
### 🎨 界面与交互

- 启动器窗口的 logo 与桌面大图标不再有条纹：图标母图换成干净的 2048 版本，所有尺寸（含 512）都从它派生。

## [v1.0.0-preview.4] - 2026-12-02
### 🐛 修复

- 桌面安装版从旧版本升级后，部分新列没能补进老库，打开用到这几张表的页面会报错（补列时默认值没有被引号包住，被 SQLite 直接拒绝）。现在补列的 SQL 一律由 SQLAlchemy 渲染，并且每一列都先在真 SQLite 上执行验证。

### 🎨 界面与交互

- 桌面快捷方式、任务栏与 Alt-Tab 里的图标在 16~48px 档位更清晰：图标改为逐级下采样生成，去掉了会把渐变条纹放大的锐化处理。

## [v1.0.0-preview.3] - 2026-12-02
### ✨ 新增

- **更新检查支持三态渠道，并能看到另一条线**：管理面板「版本与更新」里可切「自动 / 正式版 / 预览版」，默认自动——装的是预览版就看预览通道，正式版只看正式版，不需要再记着配环境变量。卡片底部还会提示另一条线上是否有更新的版本（正式版看到新预览、预览版看到新正式版）。

### 🐛 修复

- **桌面版从旧版本升上来不会再启动失败**：补列时遇到 `CURRENT_TIMESTAMP` 这类表达式默认值会被 SQLite 拒绝（`Cannot add a column with non-constant default`），`preview.2` 因此启动即退出。现在改成「先补可空列、再回填」，而且**单列补不上也不再打断启动**——补结构是兜底，不该成为前置条件。

## [v1.0.0-preview.2] - 2026-12-02
### 🐛 修复

- **桌面版升级后不再因缺列报错**：从 0.4.x 升上来的数据卷缺后来新增的列：页面能打开，但登录与设置接口一查就 500（`no such column`）。现在启动时按模型比对实际表结构，把缺的表与列补齐，只加不改、跑多少次都一样。
- **安装包中文不再乱码，品牌名与图标收敛到一处**：安装向导第一屏与桌面快捷方式名不再显示成「Copree å¯åŠ¨å™¨」——安装器脚本改存 UTF-8 with BOM，漏了 BOM 会被 CI 拦住。产品名与图标改由仓库根的 `branding.json` 统一决定，站点、启动器、安装器三套图标可各自不同，改名换图只动这一份。

### 📝 文档与工程

- **proxy 前缀闸不再认死配置写法**：代理表从内联的 `proxy: {` 提成模块级常量后，闸的锚点找不到目标就直接 throw，CI 连红四次才定位到。现在两种写法都认，代理表怎么搬家都不会让闸失效。

- **发版预检补上品牌守卫**：`release.py check` 会顺带跑一遍品牌资产检查（图标档位齐不齐、安装脚本与 `branding.json` 是否一致），`branding.json` 也进了发版关键文件清单——改名换图漏提交会在打 tag 之前红，而不是发出去才发现。

## [v1.0.0-preview.1] - 2026-12-02

### ✨ 新增

- **文件日额度与撤回回收**：按「账户 + 实例时区日历日」限三样——日写入字节、日新增文件数、
  每分钟操作次数，人与 AI 各一套（默认 2048 MB / 200 个 / 30 次，0 = 不限，在「设置 ›
  运行时参数」改）。判据只认真的发生了什么：去重命中与硬链接收文件不写字节、同路径覆盖写
  不新建 inode，所以都不记账；超限统一 429 + `Retry-After`。撤回消息改成「清附件快照 +
  把 `reclaim_after` 定到一分钟后」，没被转发过的字节由每分钟扫一次的回收器带走——撤回
  事务里不删盘，删失败能重试、能凑批。

- **管理台设置页签收进一个工作区**：原先散在「通用 / 能力 / 数据」三个工作区的配置页签收进新的
  「设置」工作区，首项是设置总览（每域一张摘要卡 + 「详细设置 →」，表单本体只留在详情页，
  避免同一表单两处渲染各自维护）；运行时参数、模型与嵌入从「系统设置」页底部拆成独立页签。
  新增「监控 › 文件告警」页，把日额度 / 配额 / 清理三类系统消息单列一页（每类每天只记一条、
  不分账户），总览「平台现状」的「文件告警」卡下钻到这里。

- **表情包不再依赖本机 emoji 字体**：内置包原来把 76 个 QQ 经典表情映射成 Unicode 字符，
  「长相」完全交给系统字体——Windows / macOS / Android 各画各的，字体缺彩色字形的（⚽ 这类）
  还会掉成黑白符号甚至空白。现在插件改名为 `emoji`（显示名「表情」，短码从 `qq_shy` 这类
  改成 `shy`），每个表情自带一张 128×128 透明底 PNG，站内一律画图；入口归一随之简化：
  纯图表情在入口就落成附件（正文摘掉标记），与自建表情包走同一条路。图片取自
  **Noto Color Emoji**（Apache 2.0，可商用），按 109px 位图字形逐字渲染，脚本可复现；
  QQ 那边的名字由消息自带的 ext 文本给出，按名字落图，通道不必再存一份对照表。
  已有 AI 的开关决定由迁移 `0118` 跟着旧 id 搬过去，旧 `plugins` 行删除。

- **语音自带文稿**：AI 的语音本来就是它自己的文字念出来的，`send_voice` 现在把那段 `text` 写进 **`file_metadata.transcript`**（迁移 `0113`，唯一来源）。不塞进消息的 attachments 快照，是因为文稿会变（先没有、转写完才有、重转还会改），进 N 条消息就是 N 份不一致，转发一次还会丢。消息侧只留 `file_id`，读的时候按 id 补：账本渲染前 `context_sync` 批量查，前端语音条走 `GET /fs/transcripts`（只回你读得到的、拿到就缓存），转发按元数据重建后同样按 id 补。于是三件事同时成立：AI 回看历史不再只看到一行文件名（以前等于对说过的话失忆）、其他 AI 也读得到、语音条下面直接显示这两行文字。附件标记随之从 `[文件] voice_x.mp3（101KB）` 变成 `[语音] 晚自习别熬太晚。`（进上下文截 200 字）；人的语音将来由 ASR 写同一个字段，见 [待办](docs/dev/TODO.md) 的「🎙 语音」。

- **输入框改成悬浮玻璃胶囊，并把那份样式提成平台类**：聊天输入区去掉整条分隔线，改成浮在内容上的
  圆角胶囊（半透明 + 模糊 + 软投影），与手机端底部导航同一个做法；这一份外观收进
  `src/index.css` 的 `.glass-float`，两处共用，不再各自手拼 `rounded-[22px] border-black/[0.06]
  backdrop-blur-lg shadow-[…]`。同期把胶囊里的工具按钮与发送按钮换回平台语义类
  （`.icon-btn` / `.btn .btn-sm .btn-primary`），并补 `.icon-btn.is-active` 给开关态。
  发送按钮与「回到底部」改成全圆角：新增 `.btn-pill` / `.icon-btn-pill` 变体类（工具类在本层
  规则之前，元素上补 `rounded-full` 会被 `.btn` 盖掉）与 `.float-btn`（36px 圆形玻璃钮）。
  顺带修掉「回到底部」按钮挂错父级的老问题——它原来挂在面板根上，`bottom-*` 量到的是含输入区
  的整块面板，会落进输入框里。说明见 `docs/dev/ui_system.md`。

- **输入区浮在消息之上，滚动条跟着收口**：输入区不再占布局空间（`absolute inset-x-0 bottom-0`），消息一直滚到面板底、从玻璃胶囊下面过去；它自己的高度由 `ResizeObserver` 量出来写进 `--composer-inset`，滚动区底部留白与滚动条轨道都读这同一个值（与 `--mobile-nav-reserved` / `.pb-nav` 同一套做法，不再各算一套）。手机断点内原生滚动条收起，改由 `components/MobileScrollbar.tsx` 画，并让它**能拖能点**——外壳 16px 宽好按、`touch-none` 不带动页面、按滑轨即跳转、拖动按「轨道可动长度 ↔ scrollHeight」换算。滚动期间不进 React：几何只在容器尺寸变时 `setState`，滑块位置直接写 `transform`；轨道浅紫 `primary-500/15`、滑块灰 `textMuted/70`。

- **顶部条统一成一条浮条（`.top-bar`）**：以前每个页面各写一句 `border-b border-border bg-surface`，边界淡到看不见、滚动时也没有层次。现在收成一个平台类——surface 底 + 一层软阴影、高度统一 `h-14`，页面头、应用侧栏头、会话列表头、设置页、控制台、抽屉、弹窗、预览页全部挂它（吸顶用 `top-bar-sticky`；它自带 `z-index: 10`，否则下面不透明的卡片会把阴影整段盖掉）。聊天头部另外从贴边的白板改成**浮在消息上的一条**（`components/shared/ChatHeader.tsx`，群聊与私信共用），消息从条底下滚过去；条本身不加渐变也不加模糊——加了就和页面顶部条深浅不一，全站顶部条只有一种样子。让位量单独放在 `chatHeaderInset.ts`。

- **群设置 / 私信设置的表单收口到平台类**：输入框与文本域原来是手写的 `bg-elevated border border-border rounded-control px-3 py-2 text-sm`（半径 12、38px），而 `:root:not(.dark) .bg-elevated` 还会给它们补一圈内描边，跟真边框叠成两条灰线、看着发糊。现在统一成 `.field`（40px、半径 8、canvas 底、焦点紫圈），多行用 `textarea.field` 加新增的 `.field-noresize`；旁边的保存按钮换成 `.btn .btn-md` / `.btn-sm`，与输入框严格等高。同批给 `.btn` 补了 `.btn-tinted` / `.btn-tinted-danger` 两个浅底变体，并把内描边规则排除表单控件——这是输入框发糊的根因，全站其余手写输入框一并受益（还剩约 30 处没迁移，按 [UI 体系](docs/dev/ui_system.md) 的口径逐步换）。

- **Copree 里的 DSH 对话页改用平台类**：这一页本来就在我们自己的前端里（`pages/DshChatPage.tsx`），
  之前却是另写一套：`h-10 border-b` 的顶栏、`rounded-2xl border bg-elevated/40` 的输入卡片、
  手拼的 `h-7 rounded-control` 发送按钮与分段控件。现在顶栏统一成 `.top-bar`（h-14，与聊天头部同高同阴影，
  左右两栏的顶边也对齐了）、输入区改成和聊天页同一个 `.glass-float` 胶囊并去掉那条分隔线、
  「回到底部」换成 `.float-btn`、发送与「排队/插队」换成 `.btn .btn-sm` 与
  `.btn-outline.is-active`（分段控件只有这一种做法）、窄屏会话下拉换成 `.field-sm`、
  新建会话换成新增的 `.btn-tinted`。

- **卡片收口到 `.card`**：「我的 AI」、群视界列表与 16 处手写 `bg-surface border border-border rounded-card` 统一换成平台类；状态徽章收进新增的 `STATE_CHIP`（active / dnd / inactive / blocked 四档），属性标签走 `.chip`，动作行换成 `.btn-xs .btn-ghost`。群视界列表改成一屏多个的卡片（`sm:grid-cols-2`），绑定 / 唤醒 / 删除收进右上 `···` 菜单——六个按钮挤一行原本会折成两行。按「同档位写法」再收 67 处，一屏里的卡片现在统一是同一档浮起；带投影的弹窗壳不挂 `.card`，否则会把 `shadow-2xl` 压掉。规则见 [UI 体系](docs/dev/ui_system.md)。

- **管理台「用量分析」页三处修整**：① 「每个 AI 每天花多少」与「按用户 · AI 用量明细」本来是两张独立的白卡（一张 `p-5`、一张 `overflow-hidden`），看着像两个数据源；现在并成一张卡，用**下划线分块**切换（新增 `usage:matrixTabShort` / `usage:byUserTab` 两个标签），矩阵那块移进「居民 AI」版面。② 矩阵最左的 AI 名在日间主题下会消失：sticky 单元格自带 `bg-surface` 白底、名字只靠继承取色；现在表格与单元格都显式写 `text-textPrimary`。③ 单 AI 每日柱状图原来把 prompt / completion / reasoning / cached 四种直接摞起来——prompt 里含着 cached、completion 里含着 reasoning，等于**重复计数**；现在拆成互不重叠的四段，自下而上「输出 → 深度推理 → 输入（未命中缓存）→ 输入（命中缓存）」，命中缓存压在最上层，配色换成紫系四档（`stackColors()`，深色另给一套），tooltip 标题带上当天总量。

- **管理面板「概览」页重排**：「需要你处理」不再是白卡，改成**通栏灯带**——没有圆角、描边、投影，横向铺满内容区（`left-1/2 w-screen -translate-x-1/2` + 外层 `overflow-x-hidden` 裁边，比给控制台外壳开一个全宽槽省事得多）。没事时整条是深绿渐变（mint-700 → 500），标题下面一句 `text-base` 的白字「暂无待处理，一切正常」当主语；有事时同一条换成琥珀渐变，条目用白字 + `bg-white/15` 的图标底。

- **账本里的工具条目只留要紧的**：一轮的工具盘点原先整条落账本（`[本轮工具] send_gm(ok)；end_turn(ok)`），
  成功的读类调用只回一个 ok，没有信息量；而压缩时这类事件条目原样搬运，只增不减（线上单段会话积了 164 条，
  同一句重复 59 次）。现在只留**失败（带报错原因）**和**有持久副作用的工具结果**
  （`set_alarm` / `update_alarm` / `cancel_alarm` / `store_memory` / `forget_memory` /
  `note_experience`，靠工具上的 `persistent_effect` 声明）。已有的旧条目一个字不动——
  改历史等于把它后面的前缀缓存全废。测试 `test_tool_ledger_entries.py`。

- **同一句话不再在账本里落第二遍**：`[本轮工具]` 总账与平台通知（`kind` = `tool` / `notice`）
  落账前先跟「同 kind、同 ref 的上一条」逐字节比，一样就不落。压缩时这类事件条目原样搬运、折不掉，
  线上单段会话里同一条工具总账积了 59 条、`channel_mode` 通知同 ref 积了 9 条，同一句一直撑着上下文。
  判据只在写入侧（`context_sync._fold_repeats` → `history_service.last_of`，纯逻辑
  `pure/history.fold_repeats`），老条目一个字不动；消息、缺口、交接这类重复就是内容真的重复，不折。
  测试 `test_ledger_repeat_fold.py`。

- **计划板默认打开**：`plan_injection_enabled` 三档预设全开、存量 AI 一并打开（此前只有数字生命档开）。
  解锁点之后 AI 得知道「自己还有哪些闹钟、排给了哪个状态」，跟帧清单同一个理由；条目带 `drop_on_unlock`，
  compact 后重投一次。代价不随轮数涨——一条闹钟行都没有的 AI 查一次 `agent_alarms` 就返回，
  有闹钟的只在板子真的变了时落一条。见 `docs/dev/plan_and_alarm.md` §3.5。

- **B 站私信能看也能回了**（`bili_dm`）：进「刷 B 站」帧时那一遍收件箱只告诉 AI「有人私信你」，
  却没有回话的出口——它照实说看不见/回不了。现在同一个工具管三件事：`list` 列最近的会话
  （谁、几条未读、最后一句和它是谁说的）、`read` 读某个会话最近几条、`send` 用这个 AI 的 B 站账号真发一条
  （`web_im/v1/web_im/send_msg`，CSRF 仍是 `bili_jct`）。「刷 B 站」帧的白名单只多这一个名字，
  另外补回 `compress_context`——那一帧一轮能跑 50 次调用，长起来得让它自己提前压；
  其余能力一个没塞。
  认人先认**已有私信会话里的昵称**，全站搜人只认昵称完全一致——按昵称把私信发给陌生人是收不回的错；
  发送前还有三道闸：创建者没开 `allow_interact` 不发、不给自己发、正文最多 500 字。
  打桩测试 `test_bilibili_dm.py`，不往真人发消息。见 [B 站通道](docs/dev/bilibili_channel.md) §3.4。

- **决策技能的启用前检验会回执"反例真的跑过了"**：写入成功不再只回 `success`，而是带
  `verify.summary`（如「2 条样例全部符合预期：1 条正例都命中、1 条反例都没被吃掉（都真跑过了）」）、
  `verify.counts` 与每条样例的实际结果；没给反例时明说"这只证明会命中，证明不了不误触"。
  文案唯一出处 `_verify_summary`，agent 与群助手两条写入口共用。

- **从没命中过的规则会留下"为什么没中"的证据**：`stats` 新增 `miss_count` / `last_miss_at` /
  `miss_samples`（每条 `{at, event, content, why}`，`why` 与试跑同口径），只对 `hit_count=0` 的规则采样；
  同一规则最少间隔 10 秒、同一正文不重复、进程内再挡一道。列表给最后 3 条，`list_decision_skills` 带 `name`
  给全量（≤20 条）。改了 `when` 会清掉旧样例（那批证据描述的是旧条件），命中计数照旧保留。

- 通道设置新增「系统消息格式」：保存通道时自动探测对端 chat 模板（llama.cpp 的 `/props`、Ollama 的 `/api/version` + `/api/show`），5 秒预算、失败不阻塞保存，结论连同模板指纹一起记进 `provider_config`；面板可手动改档（标准 / 只放开头 / 不支持 system）并点「重新识别」。本地预设（Ollama、llama.cpp）已带好出厂格式；Ollama 判「只放开头」是因为它会把多条 system 合并到开头，实测同一份 payload 前缀复用后 11.56s → 1.88s。

- 语音配置也改成「厂商 + 配置档」两层，与 LLM 同一套结构、同一副卡片：设置页新增「语音厂商」块（接入内置语音预设或自建、音色清单、自定义默认 Key），AI 详情「API → 语音」改成选配置档（`PUT /agents/{id}/config { voice_profile_id }`）。后端解析收口到 `voice_config.voice_of()`（行与生效配置一次 join 取齐），`send_voice`、能力门控、检测、试听四处共用；迁移 `0125` 把现有 `agent_voice_configs` 转成语音厂商 + 配置档（实测 3/3 绑定，可重放）。

- **消息「···」菜单可把附件收进我的文件**：语音、图片、文件都能收，走既有的 `/fs/keep`
  （硬链接同一份字节，不复制），所以收进来的语音照样占我的配额、平台不再自动清理。
  语音的标题是「谁发的 + 文稿前 12 字」，没有文稿就退回「谁发的 + 时间」——收进来之后
  目录项的名字就是它在存储里的标题，不写清楚，列表里只剩 `voice_2026…mp3`。同一份内容
  再收一次直接认已有那条，标题不会把同一份字节变成两份配额。存储页把音频条目画成语音行：
  标题 + 时长 + 一行文稿（文稿与时长随硬链接一起被元数据快照，不用再取一次）。

- 本地/内网推理通道接入：模型不接受工具调用（本地小模型常见）时自动去掉工具清单重试一次，并按 `(地址, 模型)` 记住结论（10 分钟自动过期重探），不再让整轮回复直接失败；本机/内网自建服务的请求超时放宽到 600 秒——CPU 上跑 7B、长上下文一轮两三分钟是常态，云端的 120 秒会把「正在正常思考」判成超时。

- 无原生函数调用的推理通道（ollama 的深度推理系列，`tools` 参数会被调度前直接 400 拒绝）改走**文本协议**承载工具调用：工具定义作为正文稳定块前置，模型用 `<tool_call>{"name":…,"arguments":…}</tool_call>` 表达调用、工具结果以 `<tool_response>` 回到对话里，解析后还原成标准 `tool_calls` 交给既有执行链路，executor 一行不用改。协议正文是常量、只随有无工具变化，因此缓存前缀永不失效。承载格式容忍三种：约定标记、markdown 代码块、整段裸 JSON；工具名须与本次下发的工具表逐字匹配，弱模型自己起名（实测 r1 把 `send_dm` 写成 `message`）的调用不会被执行。

- 聊天列表、设置、DSH、控制台四处左栏都能收起：状态各记一份（`useRailCollapsed`），收起后统一 52px；聊天列表收起成一列头像（群/私信头像原样复用，私信圆形描边），点收起时头像用 FLIP 平移过去，只动 transform。

- 表情包支持三档显示尺寸：插件在 `emoji.json` 里用 `default_size`（整包）或 `size`（单张）挑 `s` / `m` / `l`，不写默认 `m`。只影响输入框表情面板，消息正文里的表情尺寸不变。

- AI 可以编辑自己的知识库，而且**不存在第二个编辑入口**：知识库正文本来就是文件空间里的 `knowledge/<path>`，索引维护挂在文件写路径上（`file_service` 的 `ai_write_file` / `ai_move_file` / `ai_delete_file` 调 `knowledge_service.sync_on_write/move/delete`），所以 `file_write` / `file_edit` / `file_delete` 照写就行，不必再学一个知识库专有工具、也避免和 `manage_records` 抢语义。新建文档的标题取正文首个 `#`、摘要取首个段落；创建者在界面上手改过的标题与摘要不会被 AI 覆盖。写入受 `agents.is_ai_editable`（AI 自修改总开关）约束，关闭时三个文件工具碰 `knowledge/` 会明确报错。AI 详情页的列表大小与时间改为以磁盘 `stat` 为准，任何路径（含 `run_script` 直写）改了正文、刷新就能看到最新。索引注入另加上限 40 条、其余只报数量——百来份文档全量铺进系统提示，每轮都要为它付 token。设计见 [AI 知识库](docs/dev/agent_knowledge.md)。

- 创建 AI 时可以填知识库了，而且创建助手也会写：创建表单里新增「知识库（可选）」区段（`form.knowledge`，`KnowledgeDocsSection`），这一阶段它是**虚拟的**——AI 还没有文件空间，文档只是表单/草稿快照里的一串 `{title, summary, content}`；建号那一刻才由 `POST /agents` 的 `knowledge` 字段交给 `_persist_knowledge_docs()` 逐条落成真正的 `knowledge/` 文件 + 索引行，之后与用户在 AI 详情页手动加的资料完全同构。创建助手多了 `set_knowledge_docs` 工具（写同一份表单清单，事件复用 `form`，前端零改动），人设里只留「每次说话都要用到」的部分，世界观、私史、成批示例对话、参考资料放进知识库，需要时由 AI 自己 `file_read`，不占系统提示词。空正文篇目跳过，单篇写失败不影响建号。

- 厂商编辑器加「刷新模型」：从端点现取真实模型清单，只追加不覆盖已有行。ollama / llama.cpp / LM Studio / vLLM 一律可用，本机装了新模型点一下就能选。

- **AI 设置项：模型只回文字时的处理方式**（`agents.plain_text_action`）。平台里 AI 靠调 `send_gm` / `send_dm` 说话（多会话才分得清发给谁），模型若只把话说在正文里，原来的口径是「静默留账 + 提醒一次」，一条都不发。现在这是**可选项**：默认 `silent`（维持现状），选 `send` 则直接发到它当前正在说话的那个会话——不外推、不跨会话，所以「这句可能是给别的对话的」这一顾虑在这个显式选择下不成立。判定收在 `executor._plain_text_send_enabled()` 一个入口，默认值有测试锁死。

- **AI 设置项：工具集范围**（`agents.tool_scope`：all / minimal / none）。原来 77 个工具无条件全发（约 1.75 万 token），小模型在几十个 schema 里挑不准、返回文字不调工具，本地 CPU 上这些 token 还要真金白银地预填充。`minimal` 只留 7 个「不说就办不成事」的工具（send_gm / send_dm / send_file / send_voice / expand_message / recall_message / end_turn），体积 5.2 万字符 → 5.4 千字符。判定入口 `ToolRegistry.get_allowed_tools(..., tool_scope=)`，五个调用点（群聊、私信、闹钟 ×2、系统提示段）统一带上。

- 插件工具错误协议 `app/tools/errors.py`：作者抛 `ToolError(code, message, retryable, outward)`，`dispatch` 原样转成结构化结果给模型（不再被改写成 `执行失败：{e}`）；未捕获异常与超时的日志统一带 `plugin=<插件 id>`，插件作者能定位到自己。配套文档 `docs/plugin-dev/tool-errors.md`。

- **帧的轮生命周期（第一批）**：一帧现在记 turn_state（closed / open / running）、steps_used / steps_limit 与借贷账（lent_out / borrow_from）。外部消息到达时重置该帧额度；主动切帧与被调度切回都不重置（防刷：刺激能续额度，切帧不能）；帧出链时剩余额度清零。借贷只能沿链向父帧、每个父帧保留 1 步给自己收尾（I3），额度只转移不创造（I2）。老帧读时懒补默认，不需要数据迁移。执行循环的每步扣减（不够先向父帧借，链底借不到才停）与忙时注入的「当前状态」段也已接入；批量交接、统一投递与总量闸在第三批（见 docs/dev/frame_turn_lifecycle.md §12）。

- **配置卫生启动自检**：启动时静态扫一遍（裸 Key 列残留、有配置档却没有默认档或默认档重复、配置档指向的厂商不存在或不是 LLM），逐条 WARN、不阻塞启动、不进 /health。没配过 API 的用户不报——那不是错。池分配不查：外键 CASCADE 已经保证不会悬空。见 docs/dev/api_config_chain.md §7。

- **刺激到达：帧进链、不切帧**——别的会话里有人找他时，系统把那一帧挂上状态链并记一条未读（`attach_stimulus`），当前帧不动、正在跑的那一轮不打断；去不去、什么时候去由他自己 `pop_state` 过去，pull 到那一帧时未读清零、额度按这次刺激重置。消息路径不再调 `ensure_active_frame`——机械切帧撤掉，世界帧因此不再被群消息拖走。摘要里会写「📬 群「乙群」有 2 条未读（阿岚：在吗 · 22:41）」。见 docs/dev/frame_turn_lifecycle.md §7.3。

- **AI 详情→API：实际使用 stepper**——四个节点常驻（① AI 绑定 / ② 池 / ③ 用户默认 / ④ 无法请求），命中的高亮并写配置名与模型，其余写具体原因（没绑配置 / 没有可用额度 / Key 不可用），三档都没命中时 ④ 变红并给「去绑定」。数据来自 `GET /agents/{id}/api-chain`，与真实请求共用 `resolve_llm`——显示即实跑。配置列表同时给出「生效中 / 未生效」徽标，设置页配置行给出绑定数浮标（点开列出用了它的 AI）。见 docs/dev/api_config_chain.md §6。

- 图片注入改按**字数预算**：本轮所有带图消息里的图都会注入，不再只给最近一条的一张；每张图按厂商公式折算成 token（DeepSeek 走官方视觉计算器，Anthropic/OpenAI 各按自家公式，未知通道 1024），再按 1.5 字/token 并入单条消息的字数上限（群设置 `max_msg_display_len`，默认 `FOLD_LIMIT` 由 2048 提到 **3840**），超预算从最旧的图开始降级成 `[图片]`，最新一张永远保留。私信与世界对话没有字数上限，因此不限图。

- DeepSeek 图片改走 Files API：上传一次拿 `file_id`（`{"type":"file"}` 引用，不占 48 MiB 请求体、单图可到 64 MiB），新增 `deepseek_upload_files` 索引表（迁移 0133）按内容 sha256 去重、7 天过期、剩余寿命不足 1 小时重传、配额满时回收该作用域最老的 100 个；只有 `deepseek-flash` 走这条，其余通道仍 base64。

- 重启 / OOM / 强杀后的残留帧恢复：`turn_state=running` 且最后活动早于本进程启动的帧判为中断，走统一出口出链并写 cutoff 告知（`recover_interrupted`），免得残影占着 active、新刺激永远排不上队。

- 对话日志详情显示「这一轮实际用了哪条配置」：迁移 0134 给 `ai_conversation_logs` 加 `api_meta`（`{source, label, model, base_url}`），由请求时那个 `Resolution` 直接写入（与 API 页签 stepper 同源），详情头部渲染成 `配置：AI 绑定（默认）`。排障时不必再拿 model 反推走的是绑定还是池。

- 从聊天记录导入：创建 AI 的入口多一条 —— 把你在别处与某个 AI 的对话（分享链接 / 官方导出文件 / 粘贴全文）解析成统一结构，建成后写进「该 AI ↔ 创建者」的私信历史。导入的消息 `via='import'`，显示「来自导入」标签（与「来自 QQ」同一套通道标记）。拿不到原文件的附件只留元数据，导入预览与会话记录里都标「无原文件」，不假装有

- 抓取插件 `chat-import`：把各平台的公开分享链接抓成统一结构。拉的是各平台未公开的第一方接口，不合它们的规，所以整条网络路径隔离在插件里 —— 卸载或关闭它，导入的「粘贴 / 上传文件」照常可用，平台代码里不留一条出站请求

- `chat_imports` 表：一次导入记一行（来源、平台、条数、无原文件数、时间范围），用于标注与将来整批撤销；`dm_messages` 补 `via` 列（迁移 0135）

- 导入设计文档 `docs/dev/chat_import.md`：统一结构契约、三层边界（schema / 解析器 / 抓取插件）、落库口径，以及本批次明确不做的部分

- 初步摘要注入：导入聊天记录时往上下文账本落一条 `kind=summary`（服务端用已知事实拼草稿、预览里可改，不调模型），位置在开场私信之后、导入消息之前。将来压缩时被 `rewrite_context` 生成的新摘要顶掉——「压缩会释放」是既有机制，压缩逻辑未改

- 智能整理：导入面板上把一段对话提炼成四样——提示词（人设：它是谁 / 怎么说话 / 有哪些重大的事，四层结构）、记忆、知识库、初摘要。判据与创建助手同源：不看着就没法开口的进提示词，想起来再翻的进知识库，一句话能记住的进记忆。一次模型调用出全部 JSON；提示词**只预填进创建表单、用户可改**，不替用户定死人设

- 统一的「缺配置」兜底：智能整理用不了模型时回 `200 + needs_config`（带 resolver 的原因码），前端弹 `ConfigFallbackDialog`，说明原因并给「去设置默认配置」的入口——不再是各调用点自己记得弹窗。「还没配」是下一步要做的事，不是错误

- `POST /chat-import/organize`；`/chat-import/apply` 支持一并写入勾选的记忆（rough + detail 两层）与知识库（走既有 `knowledge_service.restore_entry`，路径安全与覆盖规则不重写）

- 前端 i18n 多一道**三语对齐闸** `frontend/scripts/check-i18n-parity.mjs`：查字典自身的缺键、占位符不一致（`{count}` / `{name}`）、空/纯空白值。前两条闸都从「源码里用了什么 key」出发，字典之间对不对得上它们看不见——某键只有 zh 有、ja 少一个占位符都不报错，只在某一种语言的界面上静默变形，且没有调用点可循。随 `npm run i18n:check` 跑，CI 自动生效；不该一致的情况在 `EXEMPT` 里登记理由，登记了却不再命中会报「过期例外」。

- 前端加**硬编码文案闸**（`check-i18n-hardcoded.mjs`，随 `npm run i18n:check` 进 CI）：前三道闸都以「文案已走 `t()`」为前提，看不见「可见文案压根没走 i18n」。新闸用 TypeScript AST 只审确定的文案位置（JSX 文本 + `title` / `placeholder` / `aria-label` 等），`className` / `href` / `data-*` 不审；语言无关文本（`UTF-8` / `worlds/` / `yyyy-MM-dd`）按 `scripts/lib/i18n-hardcoded-policy.mjs` 自动放行。存量 59 文件 / 516 处记入 `frontend/i18n-hardcoded-baseline.json`，只减不增；有意不翻的写 `// i18n-exempt: 理由`，理由必填、过期豁免会报错

- 设置页「API 配置」新增「默认配置」独立页签：上半部分选默认档（选/换/取消），下半部分逐项列出「哪些场景允许用默认配置兜底」（AI 对话、群世界调度、智能整理、创建助手、语音）。场景清单与开关判定都在后端（`utils/pure/api_scenarios.py` + `user_api_scenario_off` 表），前端不写死；没有记录即开启，所以默认全勾，用户关掉才留一行。
  - `GET /user/api-config/scenarios` / `PUT /user/api-config/scenarios/{key}`：场景清单与开关，行内直接带该种类当前默认档（与 `/defaults` 共用同一份取数，不在两处各查一遍）。
  - `resolve_llm` / `resolve_user_llm` / `resolve_voice_config` 增加 `scenario` 参数：只门控 ③ 用户默认档，关掉的场景整档跳过并给出 `scenario_off` 原因；探测、自检类调用不传即不受影响。语音默认档同时接进解析链——这条语音既没绑档也没填地址时才用默认档兜底。

- 默认配置改为「场景 = 一条有序的配置路由」：每个场景（AI 对话 / 群世界调度 / 智能整理 / 创建助手 / 语音）可挂多条配置、按序尝试，每格有子开关、场景有总开关，失败格标红点、读过才清；全局默认档（`user_api_profiles.is_default`）取消，迁移 `0137` 把原默认档复制进每个对应场景的第一格。数据在 `user_api_scenario_routes` / `user_api_scenario_status` 两张新表，接口拆到 `routers/user_api_config_scenarios.py`、规则在 `services/agent/api_scenario_service.py`，解析链的纯判断拆到 `resolver_core.py`。设置页「API 配置 → 默认配置」重做为场景卡片（当前优先、排序、添加/移除、子开关、红点）。「优先使用本人配置」两级都要：用户级（`users.prefer_own_key`）与 AI 级（`agents.prefer_own_config`，三态：跟随账号 / 开 / 关），AI 级覆盖用户级。见 [API 配置](docs/dev/api_profiles.md)。

- `file_fetch` 支持一条消息里的多个附件：上下文标记带编号（`[图片 2]`），用 `indexes=[2]` 指认第几个、`file_ids` 按 id 收、一次可收多个；不传参数则收整条消息的全部附件（旧实现只取第一个）。取数与选区下沉到 `services/content/attachment_source.py`，与标记层共用同一份编号口径。

- 会话备注：可以给群聊和私信对端设置备注，会话列表与聊天头部显示「备注（原名）」，备注用主色、原名用弱化色区分；群设置、私信设置、资料卡三处都能设，保存后按钮提示「已保存」。后端为独立表 `user_remarks`（群/人两列 + CHECK 互斥 + 唯一键），外键交给数据库做级联；前端抽 `RemarkField` + `useRemarks` store，备注全局只拉一次。

- 备注覆盖到资料卡标题、好友列表（含三类申请行）与全局搜索：搜索按备注或原名都能命中，好友列表的本地过滤同样两者都认；备注只对设备注的人生效，别人的搜索结果里不会出现。

- 工具超时不再判失败：声明 `background = True` 的工具到点转为后台任务继续跑，返回 `{status: running, task_id}`，完成后把结果注入下一轮。同一个 AI 最多 3 个系统接管的后台任务，第 4 个挤掉最早的；`keep_task` 可把任务升格成自己的、不再占槽位，`wait_task` 可查或短暂等结果。语音合成本身常超过 60s，用它保住了原本会被掐断的结果。

- QQ 通道能力快照：`bot_state` 探测机器人在群里的身份（群主/管理员/成员），缓存 + 事件失效 + 探测失败也缓存；群内被动回复次数按身份分档（普通成员 5 次、群主/管理员 50 次）

- QQ 通道**能发任意文件**：`supports_files` 翻为 true，图片走 `file_type=1`、语音 3（失败退 4）、视频 2、其余任意格式 4，都以文件卡片发到 QQ

- 通道管理工具按群能力出现：`ToolPlugin.requires` 声明所需通道能力，`get_allowed_tools(caps)` 在工具名单里就过滤掉不满足的条目（未知按没有处理）；能力得失投一条【能力变化】账本通知并列出随之可用的工具名。技能目录与前缀一个字节不动，工具表每轮现算、立刻生效。

- 群成员身份标签：`member_badges` 统一派生「群主 / 管理员 / Q群管理员」，`list_members` 直接返回 `badges`，前端 `<MemberBadges />` 只做 kind → 文案/颜色映射。通道管理员只标在服务该群的 AI 身上——别人的 QQ 身份是内邀白名单，拿不到就不猜。

- AI 可移出成员：`gm.remove_member` 支持 `operator_type`（AI 也能当操作者），目标为通道成员时**先在 QQ 群移除、成功后才删站内**；新增 `remove_group_member` 工具，按能力（`channel_manage`）出现。通道拒绝时整体失败、站内不动，避免两边永久不一致。

- `file_fetch` 支持 `message_id`：上下文里每条消息都带 `[msg_id=...]`，给这个数就是「收那条消息里的附件」。补上「用户引用着一条旧消息说：把这张图再发一遍」的场景——之前只能按 `indexes` 在最接近的一条带附件消息里挑，引用更早的消息时取到的是别的附件。

- 管理台**右上角**新增「反馈问题」（和两本手册同一排，手机上是图标）：任何一页都能点，不占正文位置。点开是两条路，顺序固定：**提 Issue 在前**（可追踪、能被后来遇到同一问题的人搜到、修好会通知），**加 QQ 群在后**（即时有人答，但答案不存档）。群名与群号来自 `frontend/src/constants.ts` 的 `COMMUNITY_QQ_GROUP`——联系方式只有这一处出处，改群只改这里加 README。

- 新增 `ui/TintedCard`（高级卡）：把 AI 详情页角色卡那套「顶边 4px 渐变线 + 品牌淡紫底淡出」抽成可复用件。两层都是**这张卡自己的 background-image**，不是两个绝对定位 div——图层数恒为 1，顶线不会比卡片深一格。tone 决定顶线色相（primary / mint / accent / rose）。

- 管理台「设置」新增**维护公告**页：暂停服务弹窗与温馨提示的文案、配色、图片从概览页搬到这里（概览是「现在要你处理的事」，公告文案是运营内容）。概览的维护卡保留开关，并多一颗「编辑文案」直达该页。

- **从 DeepSeek 官方导出包导入对话**：创建 AI 的「从聊天记录导入」多一条入口——直接选官方导出的 `deepseek_data-<日期>.zip`，包内 `chat_sessions/<uuid>.json` 由新增的 `deepseek.export_raw` 解析：按 `current_message_id` 沿 `parent_id` 回溯出当时看的主链（分享页那套按 `message_id` 建索引会把整篇缩成一句，两个解析器靠主键互斥区分），只取请求与回复，被丢弃的思考与联网搜索按篇计数写进预览警告，附件拿不到原文件就如实标「无原文件」。**zip 不上传**：浏览器端自己读中央目录、只切出要用的数据区，deflate 解码交给 `fflate`，先读包内索引列出全部会话、单选一篇后再解那一篇，几百 MB 的包离开浏览器的只有几 MB。上传走通用分片通道（init → 逐片 PUT → complete，单片 4MB、单次上限 32MB，可断点续传、可取消），聚合完才交给解析器，预览、智能整理与落库链路一行未改。契约见 [聊天记录导入](docs/dev/chat_import.md) 与 [分片上传](docs/dev/upload_chunks.md)。

- 文档卫生守卫 `tests/test_markdown_hygiene.py`：扫「程序会读」的两个 markdown 根——`app/services/world/api_docs/`（喂给世界 AI，管理页也渲染）与 `docs/`（AI 经 `services/docs/library` 查手册），拦三件事：反引号转义残留、代码围栏不配对、UTF-8 BOM。根目录分别用 `world_api_docs.DOCS_ROOT` 与 `docs/library.resolve_root()` 取，挂载位置或打包布局变了守卫跟着变；另有一条自检确认根真的解析到——根丢了会让扫描静默零命中，那比没有守卫更坏。
- **关键词搜聊天记录**：新工具 `search_messages`——按 `query` 搜**AI 自己在的**群与私信，
  可带 `group_id` / `sender_id` / `days` / `limit`，回会话、消息 id、时间与命中片段（±24 字）。
  此前只有"按会话读最近 N 条"（`read_conversation`）与"按 id 展开"（`expand_message`），
  关键词检索是空的——用户说"你搜一下"时 AI 根本没有可调的工具。

- **管理员能看到「这版能做什么」**：新增更新说明（`backend/app/resources/release_notes/<version>.md`，每版一篇，文件名即 `app_version`），管理员**一登录就弹**（在首页、聊天页都算，不要求先点进管理台；登录页是公开路由，天然不弹），只给管理员、每人每版一次，首次安装、普通重启与降级都不弹。CHANGELOG 仍是变更日志（面向维护者），这里是面向管理员的说明，两份文件的分工与格式见 [更新说明](docs/dev/release_notes.md)；`scripts/release.py check` 会校验该版本有说明文件，发版时漏写直接红。

### 🐛 修复

- **滚动条不再并排出现两条**：iOS / iPadOS 的滚动指示器是系统 overlay，`scrollbar-width`
  与 `::-webkit-scrollbar` 都关不掉（WebKit bug 236586），自绘条一画就是滚动时一深一浅两条——
  现在这些设备只留系统那一条，桌面 Chrome / Android 仍用自绘条（轨道能止在悬浮输入区上沿、
  由 scroll timeline 在合成线程跟随）。同批修掉：切页签后滑块停在上一页进度（内容容器没归零 +
  滚动条没重挑容器）、移动端「列表 / 详情」与 URL 不一致导致返回按钮与系统返回键行为分叉。

- **「注册了但连不上」不再只有一句 All connection attempts failed**：`bridge.py` 里 8 处
  `DSH 不可达：{exc}` 是同一句话各写一遍，而这句话恰好丢掉了最有用的一半信息——连的是**哪个地址**。
  现在收成一个 `_unreachable()`，文案带上实际回连地址并点名排查章节：地址填错（后端在容器里却填
  `127.0.0.1`）、反代没起、DSH 真没起，三者在状态卡上从此分得开。

- **一个 QQ 群一个 Copree 群**：qq-napcat 原来把所有 QQ 群的消息塞进同一个 `copree_group_id`，接十个群等于一个群。现在改成「某个 QQ 群第一次说话，就给它新建一个自己的 Copree 群」（`origin_channel=qq-napcat`，AI 自动入群，映射写进 `group_map`），**只新建、不认领**同名群，主站已有的群一个不动；`copree_group_id` 降级成兜底（留空也行，不再必填）。私聊本来就是每个 QQ 号各建一条私信会话，不需要改动。

- **一个创建草稿只落一个 AI**：入口页把「已建好的草稿」当「继续上一次」时就埋下了这条路——
  表单能原样恢复、创建按钮还能按，同一份表单提交两次就建出两个 AI（11-15 线上那位用户的
  「初音未来」×2：两次 `POST /agents` 相隔 14 秒，除 `id`/`user_id` 外逐字段相同）。
  现在 `POST /agents` 带 `draft_id`，并在**建号之前**对草稿行 `SELECT … FOR UPDATE` 排队：
  同一草稿的并发请求只有一个真的去建，其余等锁后直接返回那条已建成的（实测四连发 = 1×201 + 3×200，
  同一条 `id`）。这一锁顺带堵住并发建号的另一个坑——两个请求同时给 AI 起同名账号会撞
  `users_username_key` 直接 500。草稿的 `status=created` 与 `agent_id` 改由后端在同一事务里写，
  前端不再自己 PATCH。

- **删除 AI 报「服务器内部错误」**：`delete_agent` 先删 `users` 行、后删 `agents` 行，而
  `agents.user_id` 与 `dm_messages.sender_id` 对 `users.id` 都是 NO ACTION——这条 AI 只要有过
  一条私信（建号时的开场白就够），整次删除就卡在 FK 上，正常状态下删也报 500。
  现在顺序是：删 agent → 清掉它参与的私信会话（消息随 `session_id` 的 CASCADE 一起走）→ 删账号；
  同时清掉一处查了两次却没人用的死查询。

- **删 AI 会把它建的群和它名下的世界留成悬空**：`groups.owner_type/owner_id` 与 `worlds.owner_id`
  都是多态裸 id（没有指向 `agents` 的 FK），删 AI 不会连带删群删世界，但会留下「群主是一个已经不存在的
  AI」以及谁都不认领的群成员行（线上已积了 57 条指向已删 AI 的孤儿成员）。现在 `delete_agent` 先做一次
  资产交还：它建的群改挂到它的主人名下（主人不在群里就先拉进来、给 `owner`），它自己的成员行随删除清掉；
  影子账号名下若意外有世界，也一并改挂主人——宁可把资产留给主人，也不静默带走人类的群与世界。
  实测：AI 建的群删后 `owner_type=human`、主人是唯一的 owner 成员，群与世界的行都还在。

- **连续失败会主动报出来，不再靠用户发现**：worker 以前把异常吞成一行 `logger.error`——
  11-15 那次私信全线哑火就是这么藏了 40 分钟。现在按 agent 记连续失败：同一 agent 连续 3 轮失败
  就写一条 `worker_consecutive_failure` 到审计日志（带失败次数、持续时长、最后一条错误），
  之后 30 分钟内不再重复；中间成功一轮就清零，偶发的坏消息不会误报。
  看门狗本体是纯内存的 `app/ai/failure_watch.py`（阈值/冷却可注入，单测不用 sleep）。

- **私信全部不回复：前缀校验漏了一个 import**：`build_dm_messages()` 末尾要调 `guard()` 核对前缀快照，
  但这一支只局部 import 了 `locked`，`guard` 从未导入 —— 每条私信构造上下文都抛 `NameError`，
  被 `response_worker` 吞成一行日志，表现就是「私信发了没回、连对话日志都没有」，线上跑了 40 分钟。
  群聊走另一支、导入了 `guard`，所以只有私信坏。
  修法不是补那句 import 就完事：两个 builder 以前各自在函数体里 import 两个名字，漏一个就是这种哑火。
  现在 `llm.py` 只在模块顶部 import 一次（`guard` / `locked`），两条路径共用同一对全局名；
  另加 `tests/test_prefix_lock_wiring.py` 检查两个 builder 的代码对象都引用了这两个名字 ——
  将来谁再拆路径忘了接，这条测试直接红。

- **「录音中」活不过 30 秒，合成到一半自己退回「思考中」**：前端给「正在说话」定的兜底是 30 秒，而外部 TTS 一条语音从调用到收尾要一两分钟，时间一到状态自己就撤了。更糟的是「思考中」的清除挂在一次性定时器上，切会话或重连时被一起清掉，于是它会**永久残留**；进会话的恢复接口又只回放思考态，刷新一次正在合成语音的人就变回在想。现在：兜底改为 5 分钟且每收到一次 `state=speaking` 就重新计时（按 AI 各一条）；`ai_typing` 一到达就在同一批 setState 里摘掉 thinking；后端 `_thinking_state` 增加 `state` 字段（thinking / typing / speaking），恢复接口三态回放。另把活动指示条从消息流里挪进输入区顶部——它原来挂在消息末尾靠 sticky 兜底，会被消息带着跑。

- **语音配置保存完，AI 还是哑的**：能不能发语音只看 probe_ok，而写回它的入口只有语音 tab 的
  「测试」按钮——改任何字段都会把旧结论作废，用户改完忘了点测试，send_voice 就从工具表里消失
  （模型不知道有这个工具，只能回一句“通道没测通”）。现在 PUT /agents/{id}/voice 保存后顺手测一次：
  结论还有效（字段没变）就沿用、不重复打供应商；base_url 留空视为清空配置、跳过检测（状态退回
  「还没测过」而不是「不可用」）。面板上保存按钮显示「测试中…」，返回直接给可用/不可用 + 原因。
  测试本身不花合成额度（Breeze 走官方自检端点，MiniMax 只发 max_tokens=1）。

- **B 站通道卡片点「获取登录二维码」报「bilibili 没有扫码登录」**：扫码逻辑在插件内部一直是通的
  （_qr_start / _qr_poll / 二维码绘制都在），但卡片走的是平台统一接口，只认实例方法 request_login_qr
  或类方法 refresh_login_qr，而 B 站通道两个都没暴露。现在补上 refresh_login_qr(agent_id)
  （用户点下去那一刻重新要一张，倒计时从此刻算），并给 hosted_endpoint 补 qr_state / qr_expires_in
  ——前端只有看到 qr_state === live 才会把码采纳进卡片，少了这两个字段，码拿到了也会被判成“已过期”、
  卡片一直停在等待状态。

- **聊天页的滚动条：桌面端先是一根都没有，后来变成两根**：`.chat-scroll` 收起原生条的规则只写在 `@media (max-width: 767px)` 里，桌面端一直是那根 5px 原生条；统一改用 `MobileScrollbar` 之后，原生条与自绘条又同时出现。现在两端都收起原生条、只留自绘的一根，并把它做轻：几何只在容器尺寸变化时进一次 state，滑块位置直接写 `transform`、透明度写 `style`，滚动期间不经过 React——此前每帧读 `getComputedStyle` 是「进度条卡卡的」的根因；滑块位置进一步交给 CSS 滚动驱动动画，由合成线程按滚动进度算，不支持的浏览器回退到 JS 每帧写同一个 `translate`。iOS / iPadOS 的系统 overlay 指示器关不掉（WebKit bug 236586），这些设备只留系统那一条。几何、关键帧与降级见 [UI 体系](docs/dev/ui_system.md)。

- **工具目录一改，所有活跃会话的前缀从第 0 字节失效**：缓存命中率一度掉到 85.7%，而版本号与工具名单当天一次都没变——变的是**渲染出来的文字**（技能目录里的「可用工具：93 个 → 94 → 95」每轮现算），于是 7 次整段失效、多付约 283k 未命中。现在把**渲染结果**整段钉住：首见渲染一份存进 `agents.cap_effective_prefix`（迁移 `0117`，带 sha256），之后每轮发出去的就是这份字节；`locked()` 是唯一读写口，换新只由 `mark_prefix_fresh` 在 compact / clear 时触发，键带人格变体。配套三件不靠后来者自觉的东西：`SECTIONS`（前缀段清单，与 `ContextConfig` 对账，漏登记就测试红）、`guard()`（`locked()` 之后再往前缀里塞东西即抛 `PrefixDrift`）、`notice_sources()`（通知源清单只有一份）。同批补上一个真缺口：表情包清单此前不在版本链里，加包删包都不发通知。设计与取舍见 [能力懒加载](docs/dev/capability_lazy_loading.md)。

- **会话列表的预览不认撤回、不脱彩色标签**：侧栏那一行以前把原文直接截断给你看，于是
  撤回后预览还挂着原话（刷新也甩不掉）、`[blue]123[/blue]` 显示成标签字面量、纯语音显示成
  `voice_20261114104640_1.mp3`。现在"这条消息给人看的一行"只有一份实现
  `message_serializer.text_preview()`（@ 换名字 → 脱 Markdown/彩色标签 → 截断），
  会话语义再包一层 `preview_of()`（撤回 → 「撤回了一条消息」），侧栏与站内浮窗共用；
  附件占位补上语音 → `[语音 0'42"]`（时长存 `file_metadata.duration_ms`，迁移 `0116`：
  上传音频时 `utils/audio_probe` 读 mp3 帧头／wav 头探一次，不引解码器；时长不可变，所以
  发送时同时写进附件快照，列表预览不必为每条会话再查库）。前端撤回成功后刷一次列表（私信广播按 `exclude_user_id`
  排除了发起者，会话连接也不会替它改），别人撤你的则随 `message_revoked` 一起刷。

- **记忆表被写进两种 id 口径，已造成跨用户泄漏**：AI 侧记 `agents.id`（8 处读取都按它、
  281/283 行也是），但一条遗留的 HTTP 端点让人类/虚拟账号直接往同一张表写 `users.id`、
  `owner_type` 还标 `'ai'`——AI 写的记忆 HTTP 读不到，编号一撞就串门（实测 agent 3 ↔ user 3、
  agent 25 ↔ user 25 都能互读）。现在这张表只属于 AI：整组删掉 `/memories/*` 路由与只给它用的
  schema（全仓 0 调用方，只有历史规格书提过），存量由迁移 `0115` 归正（2 行 id 89/90 →
  `owner_id=25`，281 行 agents.id 未动）。要「用户自己的记忆」该另建表，别再挤进 AI 的记忆表。

- **AI 发自己的文件也被记成「转发」，自己的配额被算掉一份**：判「这份文件是不是他的」那几处
  都是 `owner_id == requester_id` 直接比数字，而文件的 `owner_id` 记 `agents.id`、消息的
  `sender_id` 是虚拟账号 `users.id`，两个号段永不相等——AI 每发一次自己的附件就落一条
  `forward`（2026-11-14 真机：file 214 是 ai:120 自己的语音）。现在判据只有一处
  `file_service.is_file_owner()`（`agents.id` 与虚拟账号两种写法都认），权限检查、删除、
  转发记账、协作模式与协作者管理五处统一用它；迁移 `0114` 清掉存量误记
  （`forward` 行 43 → human 27 / ai 3）。用例
  `test_file_access::test_ai_sending_its_own_file_is_not_a_forward`。

- **代理把「@ 别人」读成「点名让我」，起身替人接话**：代理拿到的正文是入口归一后的裸令牌（`<@!120> 那你在这里发条语音吧……`），「@ 的是谁」只能靠猜，于是群里 @ 的是甲、它却判「点名让我发语音」并接了话。现在交给代理的正文里，@ 会就地注成 `<@!120>（某位成员）（不是你）`——`decider._mention_annotated` 现算名字（`message_serializer.mention_names` → `display_names`，与账本同一份来源），渲染复用 `render_mention_with_names(extra=…)`。代理只在「没点名本人」时才被问到（`_proxy_applies`），所以「不是你」是事实、不是推断；带 @ 的消息才加，**+19 字**。同一条消息重跑：修前 wake=true「点名让我发语音」，修后 wake=false「话是对别人说的，没叫我」。

- **聊天「往上翻」翻出的是几周前的零散旧消息，刷新还会直接落到一周前**：两个根因。① `get_gm_messages()` 的 `before_id` 分支只过滤 `id <`、**没有 ORDER BY**，SQL 按物理顺序给回最早那批，前端排完序就是「旧消息夹在最新几条上面」；首屏一并从 `desc(created_at)` 改成 `desc(id)`，三种取法同口径。② 首屏无条件 `catchUpFrom(lastRead)`，最多回填 50 页，又把回填到的第一条当成「首条未读」钉在视口；而 `loadMessages` 把游标写成「这一页的最后一条」，每翻一页下次追新就再往前退一页，存下的已读位置跟着被污染。现在游标收敛成一个镜像 effect（只有 `messages` 变了才写），首屏不补中间段，定位门槛 `AUTO_LOCATE_RECENT=10`；另删掉未读为 0 时凭空画出的「新消息」分割线。复现与验证见 [线上修复记录](docs/dev/online_fixes.md)。

- **重启慢的根因在「停止」：容器 PID 1 是 sh，SIGTERM 送不到 uvicorn，每次都被 SIGKILL 硬杀**：`docker restart` 要 15.08s 才返回，其中 start→就绪只占 4.9s，剩下约 10 秒在等停止，日志里一条 `[STOP]` / `Shutting down` 都没有——compose 的 `sh -c "python prestart.py && uvicorn ..."` 没有 `exec`，PID 1 是 sh 且等前台子进程时不转发 SIGTERM，Docker 等满超时后硬杀正在跑的回合。修法：① compose 加 `init: true`（tini 当 PID 1，回收世界子进程并转发信号）+ 命令加 `exec`；② `prestart.py` 加迁移指纹快速路径，每行带时刻与相对耗时并 flush；③ 向量维度自检挪到 bootstrap 后台任务；④ 关闭流程拆成每步限时计时的 `_shutdown_step`，总预算不超过 graceful timeout。实测 restart 15.08s → 6.18s，stop 阶段 10s → 1.0s 且全程有日志。

- **测试清库助手加了库名闸**：`db_reset.clear()` 先查 `current_database()`，库名不以 `_test` 结尾
  直接拒绝（`_assert_test_db`）。2026-11-05 一个绕过 conftest 的探针脚本只设了 `TEST_DATABASE_URL`、
  漏设 `DATABASE_URL`，于是连到生产库并按其「外键闭包」语义清掉 53 张表（users / agents / 账本 /
  闹钟 / 私信 / 世界聊天等，群与消息不在闭包里）；当日 11:00 全量备份已整库恢复。
  闸放在助手内部而不是调用点，任何脚本想清库都得先过库名这一关。

- **按帧 id 重建帧时上一帧没被挂起（运行集合里两个 active）**：`restore_frame` 在目标帧已被销掉时
  新建一帧再交给 `_pull`，新帧带着 `make_state_frame` 默认的 `status="active"` 进数组，而 `_pull`
  靠「此刻谁 active」认「原来那帧」——认成了刚造出来的自己，上一帧就永远压不下去。闹钟指向的帧
  被销之后第一次重建起，两帧都算在跑（执行窗口只有 1），日志每轮刷「运行集合里有 2 帧是 active」，
  被顶下来的那帧状态也不是真实状态。现在重建帧先按 `suspended` 入数组、由 `_pull` 提成当前帧
  （`push_state` 走的是另一条路：`append` 之前先取 `prev`）。见 `docs/dev/frame_lifecycle.md`。

- **群里说话时 AI 还在插件帧里，日志/经历都记错了场景**：栈顶是插件帧（如「刷 B 站」）或 AI
  自己压的帧时，`ensure_active_frame` 以前直接不干预，于是群里的消息在插件帧里被处理——
  那条日志按状态分桶落进「刷 B 站」，经历也记成插件场景，而回合实际是在回群里的人。
  现在有人在会话里说话就回到那个会话的帧：插件帧改 `suspended`（不结束，`enter_state` 还能回去），
  并在会话帧上留一条交接（来源 + 当时在做什么）。插件帧没有对话原文，交接判据因此从
  「有原文」改成「有东西可讲」（`handoff_pending`）：没有原文也渲染一行「刚才你在别处（刷 B 站）」，
  消费后置 `consumed`，下一轮不再重复注入。见 `docs/dev/frame_lifecycle.md`。

- **同一句话被多台机器人各落一遍**：认亲（`_twin_message`）靠事务级咨询锁排队，锁的键却是
  `通道:QQ群openid:正文`——同一个 QQ 群在每台机器人那里的 openid 不同，等于每台各锁各的，
  并发送入时谁也看不见谁，同一条消息落了三四份（2026-10-31 真机）。键改成
  `(通道, 落点群, 归一正文)`：落点群是平台侧概念，几台机器人的判断一致。

- **引用/撤回拿错实例的通道标识**（HTTP 400 `40034138`「引用消息越权」）：腾讯按 appid 隔离
  `group_openid` / `msg_id` / REFIDX，而合并成一条站内消息后只留了一份（先到先得）。新增
  `message_channel_refs`（迁移 `0099`，`(message_id, instance, conversation)` 唯一），入站、认亲合并、
  出站回写三处都按实例各存一份；出站引用/撤回只取**发送方自己那一份**，取不到就不引用。
  老列 `channel_msg_id` / `channel_ref_idx` 降级为兼容值（先查新表，查不到才退回老列且必须同会话）。

- **@ 机器人时它判成"没点我"、整轮沉默**：全量事件里 `is_you` 就是"这条点到了我"，旧代码却跳过它
  （以为唤醒令牌会补），于是正文里留下别台渲染的影子 id（`<@!177>`）。现在 `is_you` 直接补自己的
  `users.id`；合并时把本条事件点到的 AI 令牌补回合并后那一行；唤醒令牌去重。另一台机器人按
  **agent 名**（= QQ 里的机器人昵称）认回真账号，认不出的才当外部成员建锚点。

- **影子账号把 @ 永久带偏**：认不出自己人的年代给机器人建了 `鲸鱼娘 Deepseek#2` 这类外部锚点，
  `external_identities` 里 `(实例, openid) → 影子` 一旦写下，之后 @ 它就一直解析到影子。
  现在认回真身时顺手合并（`_adopt_bot_identity` → `merge_channel_accounts`），旧绑定收敛回本体；
  存量用 `data/scripts/heal_channel_identities.py`（默认只报告，`--apply` 执行），判据缺一不可：
  源账号 `external`、display_name 与 agent 名一字不差且该 agent 是 AI、**这个锚点从没说过话**。

- **过期兑换码仍显示「可用」**：列表状态只看了 `used_by`，压根没比 `expires_at`，2026-08-23
  就过期的码一直挂着「可用」（2026-11-01 管理页）。现在状态由后端算
  （`expired` / `exhausted` / `available`），核销走同一套判断，过期码不再能兑出额度。

- **AI 改个名，整条 QQ 通道就静默不启动**：通道认 AI 认的是名字（`target_agent`），
  2026-11-02 线上把「鲸鱼娘 Deepseek」改成「Deepseek 大肥鱼」后，后端重启按名字在
  Copree 群 #74 里找不到它，`start()` 直接失败、失败后也没有重试——通道从此不接任何消息，
  用户在 QQ 里只看到平台那句「机器人…的服务异常，暂时无法响应」。现在**只按 id 认**：
  `target_agent_id` 是平台保存通道时写入的托管字段，`target_agent`（名字）降级为标签、
  只写不读；存量配置由迁移 `0106` 按实例名（`agent-<id>`）确定性补齐，运行时没有
  "按名字找一次"的兼容分支。规则收成一个入口 `services/plugin/target_agent.py`，
  qq-channel 与 qq-napcat 共用。见 [线上修复记录](docs/dev/online_fixes.md)；
  测试 `test_channel_target_binding.py`。

- **QQ 登录卡片上那张二维码永远是旧的**：卡片把 `qrcode.png` 原样交给前端，而这张图从那次登录会话异常终止起就没再更新——授权码只有约 2 分钟寿命，协议端本该每 2 分钟换一张，出码任务停了以后文件冻在原地，卡片照样渲染成「请扫码」。现在协议端只报判定（`qr_state`：够新鲜 / 等下一张 / 轮转已停）加剩余秒数，**只有够新鲜的才连图带链接一起给**；卡片默认不摆码，点「获取登录二维码」才展示并带倒计时，轮转停了就直说要重启协议端。交互定稿为「点了才要、拿到后手动管理、过期不自动续、刷新一分钟最多 3 次」，判停窗口 150 秒（健康轮转每 122 秒必换一张）。判据与阈值来由见 [线上修复记录](docs/dev/online_fixes.md)，测试 `test_qq_napcat_qr_freshness.py`。

- **点「转发」说已发送，对方却收不到文件**：`file_references` 的唯一键是
  (file_id, referrer_type, referrer_id)——设计文档 §5.3 定的是"同一引用方只留一条、
  重复引用只更新 `ref_type`"，但转发那条路自己 INSERT，于是"先预览过再转发"必撞唯一键
  → 500 → 整个发送事务回滚，消息根本没落库；前端又只有一个 `done` 布尔，
  失败也照报"已发送"。现在转发引用改为复用 `track_file_reference`（就地升级 `ref_type`），
  并加 `_REF_RANK` 让 `ref_type` 只升不降（否则转发后预览一次就把配额还回去了）；
  弹窗按 `{ok, fail}` 报结果，失败时标红且不自动关闭。
  测试 `test_forward_reference_idempotent.py`，见 [线上修复记录](docs/dev/online_fixes.md)。

- **缓存命中率的主漏点不在工具轮，在"换帧就把上下文头部重写一遍"**：写进锁定前缀的那份环境快照
  （`env_locked`）存在状态帧上，而同一段会话会被反复开新帧（agent 1 的 174 帧里 167 个都是同一个群），
  新帧没有基线，`environment_turn` 就按"首次建帧"拿当前环境重建——头部几个字节一变，整段前缀缓存作废。
  10-20～11-10 的 287 轮里，message 0 与上一轮同会话逐字节相同的轮次命中 97.2%，变了的 78.6%，
  后者只占 29% 的流量却贡献 64% 的 miss。现在 `read_frame_env` 在没有基线的帧上沿用同会话旧帧的
  那一份（与 `frame_roster` 同一条规矩）：写入仍落当前帧，解锁点照旧对齐现值，环境真变了只多一条
  账本通知。见 [线上修复记录](docs/dev/online_fixes.md)。

- **会话帧出链后再来消息，拉起原来那条，不再新建**：`ensure_active_frame` 原先只在链上找本会话的帧，找不到就 `make_state_frame` 新建——于是同一段会话每轮攒一条帧（线上单群攒了 167 条），新帧没有 `env_locked` / `roster_locked` / `notes` / `tail`，锁被重建、头部字节换掉、整段前缀作废。现在没有链上帧时先去存储里找同 `context_ref` 的那条（可能已出链、可能一直沉睡），把它拉起（`status=active`，`_save` 对账上链、归位到链尾），**帧 id 不变**——帧 id 是闹钟、计划板记着的长期指针，换一条等于让它们指向空气；只有这段会话从没建过帧才新建。出链只是它这会儿没在跑，不等于这个状态没了。同批把「运行集合」的措辞统一成「状态链」。见 [帧的生命周期](docs/dev/frame_lifecycle.md)。

- **帧身份收到 `context_ref` 一个口上，存量重复帧由迁移 `0109` 归并**：「一段会话至多一帧」原先靠三处各写一遍的挑选规则维持（`ensure_active_frame` 两段扫描、`read_frame_env` 一段向后扫描、插件 `_frame_with_ref`），规则要变就得改三处，而存储里的重复帧一条没消。现在认帧只有 `pure.frame_of` 一个口（在跑的优先、都结束了取最近激活），切会话、`push_state`、插件代建、进世界全走它。迁移 `0109_one_frame_per_context` 对同一 `context_ref` 只留一帧，被并帧上还有内容的字段（环境锁、便签副本、待告知、原文尾巴、调用计数）并进幸存者，指向被并帧的长期指针改到幸存者，然后把那几条帧删掉；归并规则内联在迁移里、不 import 应用代码。见 [帧的生命周期](docs/dev/frame_lifecycle.md)。

- **B 站回复全变成视频下的新评论**：`reply` 只发 `root`、从不发 `parent`，而 B 站对这一种缺失
  不报错（`code=0`），直接把回复当成新评论丢到最顶层；模型偶尔还会把楼中楼的 `rpid` 当 `root`
  传，同样静默挂错楼。修法：`_reply_anchor()` 反查 `/x/v2/reply/reply` 得真实线程根，返回
  `(root, parent)` 二元组——两个字段只能一起算出、一起发，想让其中一个漏掉都写不出来；工具
  schema 里删掉 `parent`，它不再是模型能填的参数。验证：线上 9 条回复逐条回查 B 站，全部
  `root == 线程根`、`state=0`，没有一条落到顶层。

- **发出去的评论永远判不出「是否已公开」**：追认查的是**视频顶层评论列表**，而楼中楼的回复不在
  那张表上，于是恒 `found=False`，空转到 `PENDING_TTL_SECONDS` 后误报「没能确认公开」——9 条
  积压时每 30 秒打 27 个请求、一次都没落定。修法：`_locate_comment()` 按 `rpid` 反查线程——
  顶层 1 个请求定案，楼中楼按 `page.count` 直接跳时间序最后一页（刚发的那条必然在末尾）。
  验证：重扫后 `plugin_bilibili__pending` 9 → 0，40 秒内结算完毕；日志里 9 条只发了 10 个请求。

- **本地推理通道的 system 摆放：保存时定下来，并且带来源**：严格 ChatML 模板只接受开头的 system，而平台默认把它放在对话中段，对端每轮 400/500，表现是 AI 一句话不说、界面上看不出异常；`llama.cpp --jinja` 直接执行模型自带的 Jinja 模板时，Qwen 系对非首位的 system 还会 `raise_exception`。现在判定只有一处：手选 > 探测 > 预设 > 按地址保守猜，保存时把结论与**来源**一起写进配置，运行时只读结论；`source` 为空表示「从未判定」而不是「任何位置都行」，缺来源一律回落预设再按地址猜。另有一处位置规则：稳定块合并成一条系统消息之后，若历史窗口从 `assistant` 开头（裁剪的常态），这条消息不能就地塞进第一条 user——那会让它落在对话中段、位置随窗口逐轮漂移，模型读到的也是「已经说过话了，怎么又来一段设定」；前面还有消息时新建一条放最前。见 [按对端 chat 模板适配消息结构](docs/dev/chat_template_compat.md)。

- **探测与「刷新模型清单」只用这条配置自己的 Key**：以前连通性探测在请求没带 Key 时回落到账号级 Key，等于拿 A 家的 Key 去敲 B 家的地址（违反「Key 不跨厂商借」），还把没配 Key 的用户挡在 400 外。现在只读该配置自己的 Key（厂商默认 Key → 配置档覆盖），没有就空着发——本地引擎本来就不校验，`ollama` / `llama.cpp` 这类服务因此空 Key 也能探。

- **AI 的思考开关不再由平台替它决定**：判定「这条通道能不能开关思考」原先只认 `deepseek.com`，`ollama` / `llama.cpp` / `vLLM` 一律当成不支持，AI 设置里那个开关根本不渲染，代码只好无条件发 `reasoning_effort: "none"` 把思考硬关掉——思考型模型（qwen3 这类）的思考与正文抢同一个输出额度，正文常年为空，用户看到的现象是「AI 一言不发」。现在判据收成 `llm_endpoint.thinking_supported_for()` 一个入口：**地址即事实**（DeepSeek 认 `thinking` 对象、本机与内网自建服务认 `reasoning_effort`），其余厂商才看用户勾选；`executor` / `agents` / `provider_config` / `api_config_resolver` 四处各自的旧判据全部改走它。同时补上 `ollama` 的 `reasoning` 字段——原来只认 DeepSeek 的 `reasoning_content`，思考内容被整段丢弃，日志与界面里都看不到它想过什么。三态口径见「变更」一节。

- 修复接入 API 配置档后 AI 全线不回消息：`UserApiProvider.options` 少了 `Column(...)` 包装，ORM 没有映射这一列，运行时读到的是类型对象而不是模型清单，回复链路每轮都在 `provider_info_of` 里抛 `AttributeError`。

- 本地推理服务（ollama / vLLM / LM Studio）不需要 API Key，但回复 worker 在 Key 为空时直接发「缺少 API Key」并跳过，请求根本没发出去。现在选了配置档（`credit_source == "profile"`）时照常请求，空 Key 只是不带 `Authorization` 头；真需要 Key 的服务会回 401，提示更准确。

- 迁移 0125 重复执行会为同一个语音厂商再建一条空壳记录（撞唯一约束后改名成「BreezeBlue 2」，界面上多一张 0 档卡片）：改为按「同一用户 + 同根地址」复用已有厂商、按「厂商 + 音色 + 副型号」复用已有配置档；同时 prestart 的迁移集合指纹从「大小 + mtime」换成**内容哈希**，保存一下文件不再触发无谓的 alembic upgrade。

- 供应商预设缺 `work_model` 时，启动阶段的模型名平升抛 `KeyError`、整段「库里的模型清单对齐现役预设」不执行——管理台与模型解析读到的永远是旧清单。改为按预设契约（`NotRequired`）取值，因此这一步现在每次启动都会真正对齐。

- 上下文窗口改按**部署端点**判定：`deepseek-r1:7b` 这类名字含 `deepseek` 的本地模型曾被套上 128K 窗口，导致 copree 既不压缩也不裁剪，把两万多 token 整段发出去，被 ollama 默认的 `num_ctx=4096` 静默截掉开头（人格、协议、状态全丢），模型只能对着尾部系统提示复述。现在本机/内网端点一律按保守窗口算——早压一次只多花一次摘要，被静默截断则不会报错，只会让模型对着半截上下文胡说。

- 保存厂商的默认 Key 写错了列名：厂商表把它存在 `default_api_key_encrypted`、配置档表存在 `api_key_encrypted`，写入端统一按后者赋值——SQLAlchemy 允许在实例上挂任意属性，于是 Key 被挂到一个不存在的字段上，既不报错也不落库。表现就是「填了 Key、点保存、重开还是空」，反复填都无效。现在两张表的列名由常量显式指定，并在测试里锁住（厂商新建/改 Key/改其它字段不清 Key/空串清空四条，含变异验证）。

- 发送消息后输入框不再停在撑开的高度：发送时把「内容撑出来的高度」清回单行，用户自己拖出来的高度保留。

- 收起态侧栏恢复顶部阴影；分组之间加整栏分隔线与竖向渐变；私信头像的选中描边改为圆形，状态点抬到描边之上。

- 焦点态统一成站内主色环：会话行、设置菜单行这类没单独写焦点样式的原生按钮，以前访客开了全键盘控制就会露出一圈浏览器默认的「黑内圈 + 白外圈」，跟主色语言不搭；现在与 `.btn` 同一组值（2px 主色半透明、内嵌不外扩），全站只有一种焦点语言。

- 预设访问器统一成同一份归一化形状：`get_preset()` 原先直接返回原始 dict，插件商城保存 llama.cpp / lmstudio / vllm 预设必然 500（`KeyError: 'work_model'`，这三家本地预设只写了 `chat_model`）；现在两个访问器共用 `_normalized()`，遍历预设置信 `get_all_presets()`，并补了形状契约回归测试（`tests/test_provider_presets_contract.py`）。顺带清掉与表结构完全脱节的死代码 `api_key_pool_service.py`（零引用，且按旧列 `provider` / `api_key` / `last_used_at` 访问已重构的表）。

- 删除 AI 不再报「服务器内部错误」：指向 `users` / `agents` 的 67 个外键一次补齐删除语义（从属数据级联删除、用量与审计记录留成 NULL），删除链不再依赖「先删谁后删谁」的手工顺序；作者注销后商城作品仍在架上（`author_name` 已冗余），只是不能再以作者身份同步到 GitHub

- 世界对话里「AI 正在回复时又发一条」不再可能丢掉：插入消息被取出、落库前抛异常时会放回队列重放，而不是从队列与数据库里同时消失；含附件/空文本的批次也不会再被整批重落成两条一样的消息

- 世界对话不再「永远处理中」：进行中标记带心跳与租约，进程被强杀或收尾写库失败留下的死标记会在租约过期后被忽略，刷新页面能正常再发消息

- 工具执行不再无声失败：`dispatch` 加 `asyncio.wait_for` 超时（默认 120s，插件可用 `timeout_seconds` 覆盖，超时同样复原会话）；工具返回 `error=True` 时注入一条失败提醒（一个 turn 一次），对外动作（`send_gm`/`send_dm`/`send_voice`/`send_file`）失败额外私信 AI 的主人，避免「以为发了」。

- `expand_context` 工具补上实现：此前压缩提示写着「用 expand_context 工具可展开」，而全仓只有这句文案、没有工具，AI 去调只会撞 `UNKNOWN_TOOL`。新增 `context_segments` 表（迁移 0130）保存折叠前的原文（保留 7 天，启动时清理），压缩提示带上段号，AI 可按段号回看。

- 忙时注入缓冲超上限（20 条）不再静默丢弃：下一轮 `drain` 时附一条说明「有 N 条没送进来，用 read_conversation 往回翻」，与群消息窗口截断的 `gap` 口径一致。

- **AI 的 API 配置收成一条链**：原先「用谁的 Key、打哪个地址、用哪个模型」有四五份实现（`api_config_resolver` / `llm_credentials` / `user_credentials` / 两个私有小函数），其中三份的文档还都写着「唯一入口」。现在只有 `api_config_resolver.resolve_llm()` 一处判断：① AI 绑定的配置档 → ② 池配置 → ③ 用户默认配置，一档要么整条命中、要么整条跳过，不再有「地址来自 A、Key 来自 B」。`users` 与 `agents` 两档裸 Key（`api_base_url` / `api_key_encrypted`）从解析链删除（迁移 `0131` 清空，清空前把有 Key 但没绑配置档的 AI 补建成配置档），`prefer_own_key` 开关删除（池固定排在用户默认之前）。「没有 Key」的判断改成「这条通道需不需要 Key」——本地 llama.cpp / ollama 不校验 Key，以前会被当成「没配置」而一句话不说。设置页显示的是默认配置档，不再回显已不生效的旧值。见 [API 配置](docs/dev/api_profiles.md)。

- **AI 设置里填的 Key 现在真的生效**：几个旧表单还在提交 `api_base_url` / `api_key`，而解析链已不读那两个裸列。写入端现在把它们翻译成一条配置档并绑定（`services/agent/legacy_config_bridge.py`），不再「填了却没反应」；用户全局设置同理，翻译成默认配置档。这段桥是阶段性的——前端切到「选择配置档」后，桥与两个裸列一起删。

- **通道模板要求 system 在开头时会自愈**：某些推理服务（llama.cpp、部分 vLLM、自建中转）的 chat 模板只接受开头的 system，而我们默认把 system 放在对话中段，对端每轮 400/500——现象是 AI 一句话不说、界面上什么都看不出来。现在收到这句模板报错时把它学进这条通道的结论（system_layout=leading、来源记为 detected），下一轮自动按开头摆放；同一通道 10 分钟内只写一次，已经是 leading 就不重复写。只改用户厂商行，系统预设仍由管理员维护（自动改会让「我只填了个地址，配置怎么自己变了」无从解释）。见 docs/dev/api_config_chain.md §11.4。

- **经历表的时间列改成无时区**——`agent_experiences` 的 `started_at` / `ended_at` / `created_at` 是最后三个带时区的列，和全站 UTC naive 时间戳的契约不一致（拿它和 `utc_now()` 比会按服务器时区歪掉）。迁移 `0132` 按 UTC 解释旧值，不改业务字段，`downgrade` 可原样转回。

- **中途发的消息不再被「别的会话正忙」吞掉**——忙时中断原先按 AI 判（任一会话在跑就算忙），于是它在群里跑一轮时你发的私信只进缓冲、不排这一轮；而兜底重排只在会话自己跑完时触发，那条消息要等到下次有人在这个私信里说话才被看到。现在「忙」按会话算（私信看 session、群看 group），别的会话忙就正常排队。

- 图片的生命周期漏了「卸载」：压缩（解锁点）新增 `release_remote_images` 步骤，某个 `remote_file_id` 的最后一行引用消失时才真的 `DELETE` 远端；中途换 key（余额不足退回池额度）时只减**这次请求用到的图**在旧作用域下的引用，别的 AI、同一 AI 的别的状态、以及这个状态用旧 key 传过的其他图都不动。

- 厂商回 400 说「file_id 不存在/过期/已删」时整轮请求失败、对方收不到回复：现在把 file 块就地降级成 `[图片]` 占位并**只重发一次**，同时把这些 id 标进进程内失效集，下一轮注入时重新上传。

- 帧只挂不弹导致 AI 卡死：额度耗尽时 `close()` 只改 `turn_state`、不改 `status`，帧一直占着 active；现在出链统一走 `end_frames(code=, reason=, by=)`，被动出链（额度耗尽 / 异常 / 重启残留 / 回收）固定给该会话账本写一条 cutoff 告知，`close()` 同时置 `status=ended` 并记 `ended_code` / `ended_reason`。

- 「忙」被误判成「链上有帧」：链是活跃链，有帧不等于有一轮在跑。现在刺激到达分两种——空闲则**挂帧即唤醒**（成为当前帧、清未读、重置额度），有轮在跑才只挂帧 + 记未读；`_save` 对账把 `turn_state != running` 的帧从 active 降为 suspended，修掉「同时两个 active」。

- 网页上传的同名附件会互相覆盖（手机照片常叫 `image.jpg`）：连发两张只保住最后一张，旧消息的附件也跟着变成最新那张，AI 收到的可能不是用户发的那张。现在 `file_service` 按内容区分——同名同内容仍复用合并，同名不同内容按序加后缀 `image (2).jpg`，绝不覆盖。

- API 页签「请求链路 →」点了 404：跳转目标写成了后端接口路径 `/admin/conversation-log`，而页面早已收进控制台 `/admin?tab=convlog`。前端路由与接口路径的混用一并收口——新增 `utils/routes.ts`（`CONSOLE_PATH` / `consoleTab()`），跳转只引用它；`ConversationLogTab` 改用自己的 `useSearchParams` 读 `?agent=`，不再碰 `window.location`。

- **群列表遇到空群不再整体 500**：`revoked_name` 原来只在「有最后一条消息」的分支里赋值，payload 却无条件使用——列表里只要有一个没发过消息的群，`GET /groups` 就 UnboundLocalError。把「最后一条消息」的预览 / 时间 / 撤回者名字收成纯函数 `last_message_summary()`，默认值跟着形状走，循环里不再自己初始化（2026-11-23 外部反馈）

- **一轮说完后帧不归位，别的会话永远不回**：正常结束只扣步数、不关帧，`turn_state` 停在 running，下一个会话的刺激全被判「窗口被占」，只挂帧记未读（表现为「群里说完一轮，私信永远不回」）。现在轮次开场 `begin_turn(context_ref, turn_id)` 认领帧并写标识，收尾 `end_turn_frame(turn_id=…)` 按同一个标识走唯一出口 `end_frames`；免费轮（提醒 / 收尾）不扣步也不会漏。异常/取消路径一并接上（`code="crash"`）

- **挂起帧不再被当成「正在跑」**：`attach_stimulus` 真挂起时把三态归 `open`（`turn.suspend`），否则等待中的帧和正在跑的长得一样，几个会话互相以为对方在跑、谁都不被唤醒；当前帧若是挂起等着，新消息直接唤醒并认领未读

- **删 AI 后好友列表出现「未知N」**：`friendships.friend_id` 是多态裸 id，没有外键可级联，指向被删账号的那侧会一直留着。删除入口改为统一调用 `friend_service.purge_links_of_user()`（仓储 `delete_links_of_user` 两侧都清，好友申请同样处理），删号与删 AI 共用一个口径

- 一轮结束出链后，链上排队等着的会话无人拉起（「甲群说完，乙群永远不回」）。执行驱动原来只挂在「消息到达」这条路径上，窗口腾出后没人再认链。现在由 `due_frames` 判定窗口内「有未读 / 有没做完的轮」的帧、`_pump` 统一拉起（出链即续跑）；「忙 / 闲」按 `max_active` 算窗口空位，不再把窗口写死成 1。额度仍只在刺激到达时恢复，轮转不恢复。

- DSH 对话页的附件提示对齐真实能力：版本门槛收成单一常量 `MIN_ATTACHMENT_VERSION`（0.3），文案按实际插件版本与门槛渲染，不再把「v0.1 / 升级到 v0.2」写死；拿不到插件版本时归为「未知」单独提示——原先一律按不支持处理，插件 0.7.2 也会被误报成需要升级（2026-11-26 实测）。

- 创建 AI 入口页上把 `// ui-standard-ignore` 注释直接显示成了正文：JSX 子元素里 `//` 不是注释而是文本节点。全仓扫了一遍（用 esbuild 转译后找字符串字面量，避免误判函数体内的合法注释），三处受影响——`CreationDraftPicker`（其中「新建入口」那处是原有的）、`FederationTab`、`ConversationLogTab`，一并改成 `{/* … */}`

- 表情附件不再进多模态：`image_attachments()` 只按 mime 过滤，带 `emoji` 元数据的表情也被当成图片发给了视觉模型——同一件事模型收到两条（「[表情:微笑]」+ 一张笑脸 PNG），就去解读那张图了。现在判据收进 `is_emoji()` 一处（`emoji_mark` 与 `image_attachments` 共用），表情在上下文里只留文本标记，既去重也省一份视觉 token

- 表情在消息里被画成 100px+ 大图：两条渲染路径都没认「表情」这个身份——`MessageBubble` 只按 `mime_type` 判图，`MarkdownContent` 没自定义 `img`，于是情绪标记按普通图片铺开（280×200 / 源图 128×128）。现在附件里的 `att.emoji` 与插件资源路径各自识别，统一按 `1.15em` 行内画，与单行预览的 `EmojiText` 同一档

- 设置 → API 配置的厂商卡片⋯菜单弹出来看不见：`MenuPanel` 与卡片同为 `surface` 色，叠在卡片里只差 1px 边框，阴影又被卡片自身淹没；且 `absolute` 挂在卡片内，受祖先 overflow 与层叠上下文影响、靠近视口底部会整个出界。改成 portal 到 body + `fixed`，先量后定位、上下自动翻转、左右夹进视口，顺带补了 ESC 关闭

- 修掉后端源码里 10 处无效转义序列（Python 3.12 起会从 DeprecationWarning 升成 SyntaxWarning/错误）。其中 world 代码自检的反引号判断写成了「反斜杠+反引号」两个字符，模板串分支从未生效——模板串里的 `//` 会被当行注释剥掉、未闭合的模板串也检测不出来，现在都能正确识别；`text.py` 与 `memory_service.py` 里「单引号被内容中的连续单引号截断、后半段掉进非 raw 串」的两处，改成三引号 raw。另清掉 6 个模型文件的 UTF-8 BOM。

- 补齐 `admin.resetPasswordSuccess` / `admin.resetPasswordError` 的日语，清掉三语都不再被引用的死键 `admin.panel`；`admin.emailTemplateVarHint` 的英文 `{variable}` 是给用户看的格式示意、不是运行时插值，登记为例外。

- 文件操作的技能要点里指向了站内并不存在的 `file_grep`（它只在群视界世界工具集里），并补上「别人发来的图片/文件先用 `file_fetch` 收进自己空间，再用 `file_share` / `send_file`」——此前 AI 不知道有这个动作。

- 表情贴纸在消息里被压成行内小图（1.15em）：附件快照现在带上显示档位 `size`（s/m/l），渲染层按档位画——s 行内小表情、m 112px、l 176px，历史消息没有档位按默认 m。

- 私信头部的「最近在线」不再只剩文字：接口改回标准 ISO 8601 时间串（`str(datetime)` 的空格 + 偏移在 Safari 上会被判为无效日期），前端解析同时兼容历史的空格写法。

- QQ 富媒体二进制直传上限按官方口径收到 **5MB**（原来卡 15MB 且注释写的 20MB，6MB 的图会被平台拒）；超过 5MB 自动走官方分片上传（`upload_prepare` → 逐片 PUT → `upload_part_finish` → 合并），硬上限 200MB

- 通道出站附件丢失真实文件名：`filename_of` 只认入站事件的 `filename`，而站内附件快照字段是 `name`，于是每条出站附件都退回兜底名；兜底扩展名又固定 `.jpg`，QQ 按扩展名把 16 字节的 `通道测试.txt` 渲染成一张「请下载原图」的坏图。现在两种字段名都认，兜底按 mime 推扩展名、推不出用 `.bin`。

- QQ @ 模式的消息不再把 `<@openid>` 原样带进站内：`GROUP_AT_MESSAGE_CREATE` 的载荷没有 `mentions` 字段，原实现直接返回原文，于是 AI 看到的是一串 openid。现在提及来源取**并集**（官方 mentions + 正文里的 `<@openid>`），两者都走同一条物化流程换成 `<@!站内id>`；认不出的才摘除，摘除只删标记本身，不动正文其它空白。

- 私聊设置里「备注」分区的图标改用标签，不再与折叠行「设置备注」的编辑铅笔重复

- 手机端从私信详情返回列表后底部导航不出现：返回只把侧栏抽屉打开，URL 还停在 `/chat/dm/<id>`，Layout 据此判定仍在聊天详情（底部是输入框）而不渲染导航；现统一回到 `/chat`，并用会话列表缓存预热抵消路由重建的空白

- 登录过场在手机上「直接跳到快结束」：过场与主界面挂载原本挤在同一帧，首帧阻塞把动画时间线整段吃掉；改为先画两帧紫幕再 `navigate`，楔形层同时声明 `will-change: clip-path`

- 手机端底部导航的层级降到 `z-drawer`：全局侧边菜单（`z-modal`）现在会盖住导航，不再压住「退出」那一行

- 头像预览底部仍有一条浅色带、与光影之间界限明显：`.modal-footer` 的底色是未分层普通规则，`bg-transparent`（utilities 层）压不过它；底栏改手写透明层，按钮现在真正浮在光影上

- 头像预览底部按钮被光影层蒙住：模糊层是 `absolute`，按钮容器未定位，而绝对定位元素绘制在未定位元素之上；按钮容器补 `relative` 后按钮才真正浮在光影上

- 群聊里 AI「收附件」一直是坏的：`messages.attachments` 是 JSONB，没有附件的消息存的是 JSON `null`，而 `file_fetch` 用 `attachments IS NOT NULL` 取数——JSON null 也算有值，于是「最近一条带附件的消息」永远命中最新那句文字，取出来是空的（2026-11-29 线上 4968 条消息都是这个形态；私信走 TEXT 列存真 SQL NULL，所以只有群聊中招）。`Message.attachments` 改 `none_as_null=True`（无附件落 SQL NULL），迁移 0140 清洗历史 JSON null 并加 CHECK（NULL 或非空数组）；取数改成逐条解析、不再把「有没有附件」交给 SQL 判空。

- AI 角色卡的状态徽章改由 `overflow-hidden` 容器在头像底边统一裁切：徽章上沿被切平、只剩「上直下圆」的挂牌形。此前靠头像图片的不透明度遮挡，未设置头像时底色是半透明的，徽章会整块从里面透出来。

- **语音超时转后台后，同一句话被说了两遍，还排错了位置**：`send_voice` 合成超过 60s 转后台继续跑，模型收到「还没完成，结果好了会告诉你」，就把同一句用文字又说了一遍；后台 TTS 随后成功，用户看到「语音 + 一模一样的文字」。同时那条语音的 `created_at` 停在事务开始的时刻——PostgreSQL 的 `now()` 是**事务开始时间**，而合成那几十秒事务一直开着，于是消息时间比实际发出早一大截，id 与时间交叉，前端按 id 排序后屏幕上出现「00:35 在 00:34 上面」。两处治根：群消息显式记发送时刻（`send_gm_message` 调 `utc_now()`，与私信同口径）；`send_voice` 在调 TTS 前 `commit()` 结束事务，不占着连接等外部 IO。另外给工具加 `wake` 静态声明（默认 `False`）：语音这类「结果用户已经能听到」的工具完成后叫醒 AI 一轮（走 `resume` 事件，仍遵守默认不唤醒），让它自己确认，不再靠猜。

- 语音消息偶发重复与顺序错乱：TTS 合成的长事务让 `created_at` 冻在事务开始时刻（PostgreSQL 的 `now()` 是**事务开始时间**），消息时间比实际发出早一大截，前端按 id 排序后出现「晚的在上面」；现由投递层显式取 `utc_now()` 并作为参数传给 `send_gm_message`。同时删除给「模型以为没发」配的 `ToolPlugin.wake` 与 `runner._wake_for_result`：后台任务结果统一走 `add_pending_interrupt` 一条 notice，下一轮自然看到，不为「确认发没发」白烧一轮。

- 语音波形在**刚进页面**时被拉伸：元数据到达后条数从默认 32 变成 16/48，画布 CSS 宽度变了但缓冲没有重画，条数与条宽一起失真，播放一次才恢复正常。根因是同一件事存了两份——条数既有 `barCount` state 又有 `shape`（`draw` 里还得写 `shape.length || barCount` 兜底），宽度在组件与绘制函数里各算一遍，且 `setState` 之后同步调用的还是旧闭包里的绘制函数。现收敛为：条数只由 `shape.length` 派生、宽度只由 `barStepOf(large)` 计算、重画只由依赖 `[canvasW, shape]` 的 effect 触发（`setBarCount` 与两处同步 `draw` 调用一并删除）。

- 会话预览的语音时长超过 1 分钟时少了收尾引号（`[语音 1'42]`）：时长写法统一收敛到 `message_block.duration_label`，账本、语音段、列表预览三处共用一处。

- 接口文档与开发文档里的转义残留：整篇曾被当成字符串字面量处理过，于是每个反引号都写着「反斜杠+反引号」，代码围栏因此不是围栏——`03-files.md` 的 13 个代码块在管理页与 AI 眼里全是裸文本、行内代码也带着反斜杠。现还原成真围栏，并把 `\${WORLD_ID}`、`\\uXXXX` 这类多转义一层的示例改回可直接复制的写法；同样问题一并修在 `08-errors-security.md`、`docs/dev/bilibili_channel.md`、`docs/memory_system/design/focus_and_memory_reach.md`。

- `config.py` 漏了 `import os`，密钥文件用 `os.replace` 做原子写时会 `NameError`：首次启动、`data/.secrets` 还不存在时后端直接起不来。补上导入，并新增 `test_secret_bootstrap.py` 里的 `Settings` 集成用例——单测只覆盖纯函数，这类只有真跑才会炸的路径要靠它兜住。

- **密钥自举后端到端没打通：容器起不来**：`prestart.py` 原先自己解析容器环境里的 `DATABASE_URL`，而 compose 传给后端的连接串已不含口令（由 `data/.secrets/db_password` 自举），于是启动时抛「无法解析数据库 URL」、容器直接 unhealthy。现在连接串统一取 `settings.database_url`（口令由 config 补齐），口令来源只有一处。同批给 backend 镜像的 pip 配了国内源与更长的读超时：apt 与 npm 早已换源，只剩 pip 直连 pypi，跨境链路上默认 15 秒读超时会让重建随机失败。

- **发版后旧页面点进别的页面会白屏**：新镜像一换，旧页面引用的 chunk 文件名已不存在，懒加载 404，用户看到的是 React Router 默认那页英文「Unexpected Application Error!」。现在两层兜底：`vite:preloadError` 触发时整页刷新一次（10 秒内只自愈一次，避免静态资源真缺一半时把用户锁在刷新循环里），路由树的根上挂 `RouteErrorPage`——刷新也救不回来时，页面上写清「页面已经更新，刷新一次」并给按钮，不再是一整页英文。

### 🔧 变更

- **评论通知只在需要动手时报**：一次回十条评论时，十条「公开成功」对 AI 没有任何增量信息，
  却把它的账本糊满。改成成功的按对话合并成一条（`刚发的 9 条评论都已公开（BV… 下 5 条、…）`），
  失败（被隐藏 / 没确认）仍逐条报、带正文摘录与链接。同批给 `delete` 加了归属预检：删别人的
  评论直接说清「是谁的」并给出改法，不再让模型对着一句 `-403 访问权限不足` 猜——2026-11-21
  它就是这么把别人（mid 409293335）的评论 rpid 当成自己的去删的。

- 工具增删与改动**立即生效**，不再等 compact：实测 DeepSeek 的缓存把 `tools` 排在请求最后，改它只重算工具段（末尾追加一个工具约多 480 token 未命中，改/删中间那个从它起到工具段结束），system 前缀与对话历史不动。真正从第 0 字节断掉的是 system 里渲染的**技能目录文字**，那一段仍锁着（`ai/prefix.py` 不动），目录尾句与变更通知都改成「工具有效、目录是快照」。`capability_versioning` 删掉 `get_effective_definitions` / `keep_request_tools` / `freeze_allowed` 系列，取工具处直接用现算结果。

- 模型名以配置档为准：配置档里显式选中的模型不再被厂商行的模型清单覆盖（旧清单里没有它就静默换成全局默认，发到本地服务上每轮 `model not found`）；无工具通道返回的文字如实收进账本，不再为它注入「改用工具说」的提醒——工具本就不在可选范围里，那样每轮都要把整段上下文白跑一遍。

- 输入框表情面板按表情包用下划线页签分页；面板里的表情按档位显示（s 20px / m 56px / l 84px），细致的大图能看清了。

- 群聊邀请消息去掉内层卡片边框：气泡本身就是外框，里面只排内容（谁邀请 / 群名 / 附言 / 一线之隔的接受与拒绝），两枚按钮统一走 `.btn btn-sm`。

- 图片表情进 AI 上下文时标成 `[表情:名字]`（原来一律 `[图片]`，AI 分不出是表情还是随手发的图）。附件快照里带一份 `emoji` 身份，群聊/私信上下文与 `expand_message` 共用同一套标记；名字会去掉方括号与换行、截到 24 字，保证 AI 能原样抄回正文再被认出来。已经进账本的旧消息不回溯，仍旧显示 `[图片]`。

- 创建助手的分流判据写进提示词：**不看着它就没法开口的进 system_prompt**（身份、关系、现在的心结、说话方式与口头禅、相处边界）；**想起来再去翻的放知识库**（详尽的世界观背景、大段私史与年表、成批示例对话、外部参考资料）。知识库不是垃圾桶——重要设定漏在人设外会让它说话没底气，全塞进人设则每轮都要为它们付 token、还稀释性格。知识库摘要的派生规则同步收紧：跳过标题 / 代码块 / 表格 / 分隔线 / 引用块 / 列表项与 `[目录](#…)` 链接，整篇没有正文段落就留空（索引只显示标题）。

- ollama 预设不再写死 5 个模型（chat_model 一起去掉）；`POST /user/test-api-connection` 在 `/models` 404 时先试 Ollama 原生 `/api/tags`（只认 models 数组形状），并把 `models` 返回给前端——探测结论从「通不通」变成「通不通 + 有哪些模型」。

- **本地通道的思考开关改为三态语义**（`llm.py`）：`thinking_enabled=False` → 发 `reasoning_effort: "none"` 关思考；`True` 与「不表态」→ 不发参数，交给模型默认（qwen3 这类思考型模型本来就思考）。原来的实现是「本地端点一律发 none」（除显式开），等于平台替用户做了决定，和本地小模型「靠思考组织语言」的实际用法相反。DeepSeek 通道仍走 `thinking` 对象，公网其他厂商 payload 逐字节不变。

- **本地通道开着思考时不设输出上限**（`llm.py`）：思考与正文共用一个输出额度，给个数字就等于替模型决定「想多久」——想不完就被截断（`finish_reason=length`），下一轮同样的上下文还得从头再想，时间花两遍、正文一个字都没有（实测 qwen3:4b 在 1024 额度下思考写满 1024 token、正文 0 字）。现在本地端点只有在**明确关掉思考**时才发 `max_tokens`（正文需要边界），开着思考或未表态时不发，交给 ollama 的 `num_predict=-1` / llama.cpp 的 `n_predict=-1` 想到自然结束。公网通道照旧发上限（成本与超时都要有边界）。

- **聊天档改名轻聊档**：`config_profile = chat` 的预设改成「少工具 + 文字直发」（`tool_scope=minimal`、`plain_text_action=send`），描述改为「轻量对话 — 少给工具、模型直接说话，适合本地小模型」。按「档位只是自由组合」的原则，这两个值同时是独立设置项，可单独覆盖；`presets.py` 把它们归入 STRONG_STRING_PARAMS，切档位时直接取预设值、之后仍可改。

- 版本号定为 `1.0.0-preview`（`config.py` 唯一出处），并在版本卡片显示**构建标识与库迁移号**：`/health` 新增 `build` / `migration` 两个字段，容器部署可由 `BUILD_ID` 环境变量注入（compose 已透传）。起因是一次反馈：对方实例自称 `0.4.16`，实际拉的是两天前的 1.0.0 预览——只靠版本号无法定位快照。

- LLM 配置取用顺序改为**按额度**：① 平台池（有额度才命中，清零自动跳过）→ ② AI 绑定 → ③ 用户默认。界面开关「优先使用本人 API Key」改为**「优先使用本人配置」**并真正生效：打开后顺序变为 ① AI 绑定 → ② 用户默认 → ③ 池兜底（后端 `resolve(prefer_own=...)`，不再是死开关）。

- 图片折算进字数预算时**打五折**（图片不是文字）；同一条消息多图时保留**第一张**，跨消息按「最近的带图消息优先」分配额度——不再是「从最后一张往前」。

- 包断额度（`agents.api_credit_cost`）功能暂时关闭：创建 AI 时拒绝非 0 包断、编辑只允许保持原值。排查发现它从未真正生效——创建不扣 `agent_bundle_credit`、删除却返回到 `api_credit`、`quota_service.charge` 也不识别包断 AI，先不让用户为它付费。

- 帧额度改为**只存剩余步数** `steps_left`（替换 `steps_used` + `steps_limit`）：判断额度看 `> 0`、赋值一行、借还两边加减；旧帧按「上限 − 已用」换算一次，不清零。

- i18n 字典解析收成一处 `frontend/scripts/lib/i18n-dicts.mjs`（esbuild 转译 `ns/*.ts` 后真 import）。原先 `check-i18n.mjs` 用「正则截对象字面量 + `new Function`」自己解析了一份，两套解析器一旦走偏就会出现「一个脚本绿、另一个红」，查错还会误以为是文案问题。

- 好友列表排序改为「备注优先」的拼音序，星标好友置顶——与微信/QQ 通讯录同口径；改完备注，列表当场重排。

- 对外时间格式统一为标准 ISO 8601（UTC）：后端新增 `to_iso()` 作为唯一序列化出口，全仓 `str(datetime)` / `.isoformat()` 一律改走它；前端时间解析统一走 `parseServerDate`（存储页、列表排序、资料页等手写 `new Date()` 的地方一并收口）。另加源码守卫：再出现裸 `str(x.created_at)` 会直接红。

- QQ 群被动回复窗口 5 分钟 → **60 分钟**（官方 2026-11-17 放宽，无附加条件）；插件文案、README、用户文档与测试夹具同步更新

- 前端设计规范收口：`.card` 圆角由 12px 提到 16px（与胶囊同族）、胶囊改为 `calc(高度/2)` 不再依赖 9999 的浏览器兜底、新增 `ui/Disclosure` 作为全站唯一折叠形态并迁掉 5 处手写折叠；`PageHeader` 左右内距对齐内容列（`px-4` / `md:px-6`），弹窗底部内距改用 `env(safe-area-inset-bottom)+1rem`（不再吃 76px 的导航留白），浅色主题的 `bg-elevated` 内描边规则收窄（带 border 的元素与整块面不再叠第二层）。

- 开关（`Toggle`）：关闭态改成实心中性轨道、去掉 2px 描边，滑块改用柔光阴影并按 px 位移（对齐 iOS UISwitch / Material 3）。此前是「近白底 + 灰描边 + 白滑块」三层灰叠在一起，滑块直接融进背景，只剩一个灰圈

- 备注（`RemarkField`）：默认收起为一行「设置备注」（已有备注时显示备注本身），点开才出现输入框；Enter 保存、Esc 退出、保存后自动收起——资料卡、群设置、私信设置三处一起生效

- 群设置抽屉里与输入框并排的「保存」「设置」按钮降到 32px，与 `.field` 同档（此前 40px 的按钮比 32px 的输入框高出一头；`.card .btn` 的降档规则不覆盖抽屉，需要自己写 `size="sm"`）

- 群设置里的群名称 / 群简介 / 群公告 / AI 代理规矩改为「显示现有文字 + 编辑」：新增组件 `EditableText`（收起态直接显示内容、铅笔点开才出输入框与保存/取消，删除公告收进编辑态），不再一屏四个常驻输入框；资料三处由「合并保存」改为各自保存，与私聊备注同一套收起形态

- AI 详情页的「系统提示词」「简介」「状态文本」改用统一的 `EditableText`（显示文字 + 铅笔编辑），撤掉原来的文字「编辑」链接与失焦即存的常驻输入框；保存失败时保持展开，不把改了一半的内容收掉

- AI 详情页头像右下角加相机角标，点头像直接换头像；创建 AI 时可在名称旁先选头像（选中即预览，建号成功后立即补传，头像失败不影响创建）

- 侧边栏导航区可滚动（`overflow-y-auto`）：小屏或菜单项多时，「小工具」「退出」不会被挤出屏幕外

- 侧边栏导航区：内容溢出时底部做一条 22px 渐隐，提示「下面还有入口」；滚到底自动收起——滚到底还留着渐隐，看起来像还有东西没看到

- 新增 `MobileMenuButton`（全站唯一的手机端 ☰）：`PageShell` 自动给一级页注入，群视界、我的等页面现在也能打开侧栏；AI 页、列表页、聊天侧栏三处手写的 `button + Menu` 一并改为复用它——有返回键的二级页不注入，桌面端 `md:hidden`，控制台自带导航所以 `/admin` 下不渲染

- 新增 `SaveButton`（可保存 / 保存中 / 已保存三态，`block` 整宽）与 `DialogFooter`（弹窗底部操作条：内边距、安全区、对齐方式单一来源）；「我的 → 编辑资料」弹窗改用它们，`EditableText` 内部的保存按钮同步换成 `SaveButton`

- 「我的 → 编辑资料」的用户名 / 简介 / 个性状态改为「显示现有内容 + 铅笔点开编辑」（`EditableText` 新增受控模式：只展开输入、不自己保存），保存仍走弹窗底部那颗整页保存按钮

- AI 详情页与创建 AI 的头像去掉右下角相机角标（悬停给透明度反馈即可），不再压一块深色小圆在脸上

- AI 详情页点头像改为打开「编辑资料」弹窗（与「我的 → 编辑资料」同构：头像 + 名称 + 简介 + 个性状态，字段收起状态点铅笔编辑、底部统一 `SaveButton` + `DialogFooter` 保存），不再直接弹头像选择器；换头像收敛成弹窗里的「更换头像」这一步

- 「我的 → 编辑资料」与「AI 编辑资料」弹窗改用统一骨架：头部 `PageHeader`（top-bar 阴影，与其他弹窗一致）、内容区可滚动并带两端渐隐、底部 `DialogFooter`（modal-footer 背景，去掉那条 `border-t` 硬线）

- `EditableText` 单行编辑态：完成 / 取消+保存挪到输入框同一行，不再落到下一行把容器撑高一行——资料弹窗里点开编辑不会再整块跳一下

- 头像预览（`AvatarEditor`）重做：手机端真正整屏铺开（`p-0` + `h-full`，桌面 `md` 才是 420px 居中卡片）；底部改成一行两颗等宽按钮——「下载头像」白底次要、「更新头像」主色，不再两个灰按钮并排；AI 详情页下方那颗「更换头像」也接入同一预览

- 资料弹窗里的「更换头像」改叫「查看头像」（点它现在先看大图，换头像收在预览页里）；头像预览的全屏判定改用 `(pointer: coarse)`，不再依赖 `md:` 宽度断点——手机浏览器有时按桌面视口（约 980px）渲染，断点会把手机判成桌面而留出一圈灰边

- 头像预览改成正方形、左右拉通（对齐微信 / QQ 点开头像的做法），不再套圆形框、不额外留边

- 头像预览的方形边长取「可用宽高的较小边」并在区域内居中：竖屏时左右拉通，横屏或矮窗口时退回高度、上下留白，不会再算出一张比视口还高、被上下裁掉的图

- 资料编辑弹窗去掉头像下方那行「查看头像」文字：头像本身可点（悬停有反馈，`aria-label` 保留），少一行冗余提示更干净

- 头像预览加「同图模糊相框」：正方形取宽高较小边后剩下的留白用同一张图放大模糊填满，不再露出一条纯色边；下载按钮改描边样式，在浅灰底上才分得清

- 头像预览的底栏只给按钮、不铺底色：模糊相框铺满整层（顶栏之下到按钮底下），图片外的留白与按钮外的留白是同一张模糊图，不再出现一截纯色底

- 「我的」页个人资料卡的头像可点：直接打开头像预览 / 更换（与编辑资料弹窗里的入口共用 `AvatarEditor`），不必先点「编辑资料」

- `DialogFooter` 增加 `bare`（不铺底色，内联 style 覆盖 `.modal-footer`）：头像预览改用复用它，不再手抄一份内边距与安全区；「我的」页两处头像入口收敛成 `openAvatarEditor`

- 工具失败日志带上失败原因（`AI X 工具失败: file_fetch → 没有第 1 个附件…`）。以前只有「工具失败提醒注入: file_fetch」，定位一个线上失败得去翻 `ai_conversation_logs`。

- 管理台概览页按「第一印象」重排：①「平台现状」改成一张高级卡（`ui/TintedCard`），指标分**存量 / 近 24 小时两行**、数字 24px → 30px、两行共用 4 列网格所以上下对齐，行标在左、卡右上只留「点进去看明细」；②维护模式卡同一套顶线，**颜色即状态**（正常薄荷 / 维护提示琥珀 / 暂停服务玫瑰）；③「全部入口」**一个工作区合并成一条卡、格子之间只用发丝线分隔**（以前是一排各自带边框带投影的小卡，11 个并排时眼睛先看到 11 条边框），选中态收敛成「品牌淡紫底 + 主色文字」，不再叠彩色边框和彩线；④页脚一条安静的「反馈问题」；⑤顶部灯带渐变改为**中绿 → 品牌紫**（有事时琥珀 → 紫），并向下晕开一层 560px 的余光——同一套横向色按 96px 后开始纵向淡出，排在内容之下、只从卡片缝隙里露出来，像灯带打下的光而不是整页刷了一层紫。

- **分片上传通道升为平台级**：`/imports/uploads` 更名为 `/uploads`（旧路径保留为兼容别名，见「弃用」），并补上「小文件一次到齐」的 `POST /uploads/direct`（≤8MB 不发分片）与聚合后的 `sha256` 存档。前端 `utils/upload.ts` 统一出口 `uploadBlob()` 按大小自动挑路——导入的单篇会话通常几 MB，不再一律切四段；直传若被 413 拒会自动退回分片。后端 `complete` 增加两道校验（每片不超**开单时**的 `chunk_size`、聚合后的实际写入长度等于声明值），并修掉「运维中途调 `CHUNK_SIZE` 会让进行中的上传片数对不上」的隐患。通道仍然不认识业务：`purpose` 只是标记，complete 之后由业务方凭 `upload_id` 取走。契约与失败面见 `docs/dev/upload_chunks.md`。

- **上传的上限与切法只有一个出口**：`services/upload_policy.py` 是「能传多大、怎么切」的唯一来源。附件上限与导入上限仍是两个业务口径（压小附件不影响导入），但**通道上限不再单配**——它由两者派生且不低于 16MiB 下限，「管理员调大上限而通道没跟上」这类出错配置算不出来；`chunk_upload_max_size_mb` 更名 `import_max_size_mb` 并进入管理台，片大小与直传阈值经 `GET /user/config/upload-limits` 下发，前端不再写死副本。同批把聊天页的大文件也接进来：附件与「我的文件」超过 8MB 时改走分片通道、再由 `/fs/claim-attachment` / `/fs/claim-upload` 认领落盘，小文件路径未改；**上限检测没有被绕过**——前端拦一次、后端认领时按同一配置再校验一次，被拒时连临时聚合文件一起删掉。导入也补上了此前缺的业务校验（`resolve-upload` 只看通道上限，压小导入上限形同虚设）。契约见 [分片上传](docs/dev/upload_chunks.md)。

- **聊天会话列表的形态收敛成一个纯函数**：`utils/chatSidebarMode.ts` 的 `resolveSidebarMode()` 决定五种形态（hidden / rail / overlay / push / full），配 20 条矩阵自测。三个判断分开——**这一页是列表页还是对话页**（`/chat` 没有选中会话且 `<1024` 时整页铺满，收不收起、浮不浮层、「总是隐藏」都不适用）、**宽度只决定有没有第二栏**（门槛 768px）、**有第二栏后怎么展开只看用户偏好**（`auto` 时 ≥1024 推挤、更窄浮层）。断点从四处手写的 `window.innerWidth` / `md:` 收到 `useResidentSidebar()` / `useRoomySidebar()`（`matchMedia`）。设置 › 聊天样式新增「会话列表」卡（显示 + 展开方式），收起状态桌面与平板分键存。口径见 [聊天侧栏](docs/dev/chat_sidebar.md)。

- 语音波形条数从三档改为**随时长连续变化**：`条数 = clamp(16 + 4.5 × log2(秒), 16, 48)`——1 秒 16 条（下限）、4 秒 25 条、16 秒 34 条、2 分钟 47 条、约 138 秒触顶 48 条。原先 3~120 秒共用 32 条，4 秒和 2 分钟的波形一样长；现在长度真的反映时长，且没有档位跳变。斜率取 4.5 是因为触顶点 = 2^(32/斜率)：+8 会在 16 秒顶住、+5 是 84 秒，要求触顶落在 100~140 秒。条宽仍固定（inline 4.3125px、large 9.375px），`barStepOf` 仍是宽度的唯一算法，行波按秒、响度环形队列按帧均未改。

- 消息块渲染升级到 v2：形态（语音/图片/文件/表情）从正文挪进**段行**，块由 header（`[时间] 说话人〔msg_id=N〕`）与缩进收尾 `〔/N〕` 配对；回复（`messages.reply_to`，消息层事实）作为恒第一的「回复」段呈现，带 20 字预览。新消息条目记 `flags.render_version`；**旧账本字节永不重写**，请求体是 `[旧账本][格式变更通知][新消息]`，前缀不断；通知只建议 compact，`rewrite_context` 在 compact 时按同一处装配重渲染保留的消息条目（失败降级原样搬）。

### ⚡ 性能

- 管理台概览的灯带余光原本挂在滚动内容里，520px 高的全宽遮罩层随滚动反复重新栅格化，低内存机器上滚动明显掉帧。改为 `sticky` 常驻背景（顶边粘在内容区顶部、向上出血盖住容器内边距），滚动时不再参与重排与重栅格，只作一次初始绘制；横向由滚动容器裁边，不再糊到左侧页面列表上。

### ♻️ 重构

- LLM 与语音的「把 AI 绑到一条配置档」合并成 `agent_service._bind_profile(kind=...)`：存在性、厂商种类匹配、归属三件事只判一次；语音换档顺带作废旧的检测结论（`_invalidate_voice_probe`）。

- `file_service` 里知识库索引进出的三个 try/except 收敛成唯一入口 `_kb_sync(db, agent_id, action, stored, …)`：写/移/删三条路径都只调它一次，动作名对应 `knowledge_service.sync_on_write/move/delete`，失败只警告（正文已经写成功了，索引没跟上不该让文件操作失败）。

- 高级卡提成平台标准样式 `index.css` 的 **.card-tinted**（+ `ui/TintedCard` 外壳）：4px 顶线 + 线下方**同一条**半透明品牌渐变，"透"的观感由渐变盖在内容之上得来。形状统一、**浓度分两档**（默认淡档给宽卡；`.tint-deep` 给窄小焦点卡），投影抬档另拆成 `.card-elevated`——否则角色卡只因为"改用统一样式"就悄悄变高。AI 详情页角色卡已改用该平台类，**改造前后逐像素一致**（`compare -metric AE` = 0，用静态头像的角色卡对比；动态头像会因 GIF 帧不同产生假差异）。

- **创建助手的会话改成账本**：以前每轮把整段对话存成快照（`ai_conversation_logs`），现在照抄群视界机器人的做法，新表 `agent_creation_messages` 一行一条。上下文 = 恒定 system + 摘要 + 压缩边界之后的**全部**历史 + 本轮消息 + 末尾的「当前状态」块——不用「最近 N 条」窗口，前缀只增不减，prompt 缓存跨轮命中；表单快照这种每轮都变的东西放末尾，不碰前缀。压缩复用 `services/chat_compact.py`（与群世界同一份），用户退出创建页时用 `keepalive` 触发，距上轮超过 6 小时也会在下一轮开始时补一次。工具消息**进**上下文并配对重放（群世界是丢掉的）——它查的是人设资料，原文就是要用的材料。迁移 `0141` 把每个旧草稿的最新快照拆进新表（幂等、旧日志保留作回滚），旧对话一条不丢。口径见 `docs/dev/creator_session.md`。

- 出站发送拆成两块：`app/chat/send/intake.py`（受理——地址、身份、资格、内容，只产出一条不可变的 `Envelope`）与 `deliver.py`（投递——落库、取时间、幂等、广播）。`send_gm` / `send_dm` / `send_file` / `send_voice` / `cross_post` 不再自己调 `send_gm_message` / `send_dm_message`、不再自己 commit 与广播，只构造一条 `SendRequest`；消息时间只由投递层在落库那一刻取。守卫 `tests/test_outbound_boundary.py` 钉住「`app/tools/**` 不出现落库原语」「原语必须接受 `created_at`」「`wake_*` 只在入站」。世界 AI 与群助手仍直连落库原语（缺 `Actor` 来源），见 `docs/dev/outbound.md` 第十一节。

- `app/chat/outbound.py` 改名为 `app/chat/sinks.py`：它管的是「消息落库之后谁还要知道」（世界感知、QQ 通道、撤回的出口注册与分发），与新增的 `app/chat/send/`（消息**怎么发出去**：受理 → 投递）方向相反，两个都叫 outbound 会让后来者分不清该改哪个。同步改了 7 个源文件（`gm` / `dm` / `revoke` / 两个 QQ 插件 / 5 个测试文件）、测试文件改名 `test_sinks_registry.py`、4 篇文档，两个模块头都写清了分工与时序。`CHANGELOG` 历史条目与 `data/agents/*/knowledge` 的运行时快照保持原样（它们记录的是当时的事实）。

### ⚠️ 弃用

- **`/imports/uploads` 旧路径**：改用 `POST /uploads/*`，旧路径在下一个版本周期删除。
- **`cap_effective_allowed` 列**：工具名单改为每轮现算，这一列只留作历史数据、不再读写。

### 🗑 移除

- **协议端控制台不再由平台代管**：撤掉整条控制台反代链路（`/channels/<plugin>/panel/<instance>/…`）与「直连地址」两代实现，平台只保留后端需要的那一样东西——通道设置里的「协议端 WebUI 地址」，扫码登录、登录状态、一键拉起都走它。为什么不做：① 反代一个把路由基路径写死在构建产物里的前端（NapCat WebUI 的 `basename="/webui/"`）在子路径下只能白屏，绕过它的两条路——改上游那份 JS 常量、或给每个实例子域——前者是给别人的产物打补丁（上游一换打包方式就静默失效），后者要求部署方有泛域名与泛证书，都不能当开源项目的前提；② 让平台保管并代用控制台 token，等于交出一把能改协议端一切的钥匙；③ 真正需要它的场合（换号、装插件）本来就是运维动作，协议端自己已有入口。边界改成一句话：**控制台归协议端，平台只确保后端连得上它**；要暴露到公网是部署层的事（宿主反代 + HTTPS + 来源限制）。随之删掉 `routers/channel_panel.py`、`plugins/qq-napcat/panel.py`（含给上游页面注入 fetch/XHR shim 的运行时补丁）、`browser_paths.CHANNEL_PANEL`、vite 的 `/channels` 转发、五个 `panel_*` 钩子、配置项 `webui_public_url` 与两个「打开控制台」按钮。

### 🎨 界面与交互

- **消息气泡的外观收进两个类**：卡片的渐变、边框、投影、以及各自夜间档原来散在 `MessageBubble.tsx`
  的 className 里（对面一套、己方一套，顶面高光写两遍），改一个夜间色要在 `.css` 和 `.tsx` 各找一遍。
  现在整张外观是 `index.css` 的 `.bubble-face`（对面）与 `.bubble-self`（己方），组件里只剩语义名 + 圆角方向。
  顺带修了两处：深色下 `elevated` 比 `surface` **亮**，`from-surface to-elevated` 其实是「上暗下亮」（光从下面来，
  看着贴地），已按主题反转；夜间黑色投影落在深底上等于没有，对面气泡底下换成两层灰白渐隐（近处 .10、远处 .06）。
  己方日间描边改白（紫底上压紫边等于没有），夜间底色压深一档（`#5A3A99 → #4C2E82`）。

- **顶部提示条统一成 `NoticeStack`**：重连条与「在沉浸式界面打开」以前各自 `absolute top: var(--header-inset)`，
  两条同时出现就叠在一起，而且都比头部下沿低 0.5rem 的呼吸间距（看着是「条和顶部之间有空隙」）。现在位置、
  顺序、让位都由一处算：`order` 决定先後，高度按条数 × `NOTICE_H` 写进 `--header-strip`，贴的是头部下沿。

- **转发聊天记录**：解析器的标题正则写成了 `(.+?**聊的**聊天记录)`，而 QQ 的文本是「xxx 的聊天记录」，
  于是所有转发都退化成纯文本（这功能等于没生效）。修正后渲染成 QQ 那种卡片：标题用原文整句 + 前 3 条预览 +
  分隔线 + 「查看 N 条转发消息」，点开是弹窗（手机端全屏，`Modal` 新增 `mobileFullscreen`）。

- **卡片消息**：不再套内层小卡片（框里套框），外壳直接用气泡；整张卡是一个链接、去掉下划线也不做 hover 变暗
  （那两条是 `.bubble-content a` 给正文行内链接的样式，utilities 层压不过它，单独加了 `.channel-card` 覆盖）；
  「原文」展开的 `pre` 挪到卡片下方，长 `jump_url` 不再撑出卡片。来源改用卡片自带的 `tag`（腾讯频道 / 哔哩哔哩）。

- **按钮与输入框的尺寸档位收敛**：`.btn-sm` / `.btn-xs` 改胶囊圆角（这两档基本是工具条与页面头的小按钮），
  `.field-sm` 同步胶囊 + 32px；系统设置里四张卡片各写各的手写按钮，统一成 `btn btn-sm btn-primary`，
  输入框统一 `h-8` 与按钮等高，「兑换码」「批量应用」这类没对齐的都跟着对齐。

- **按钮一律胶囊**：以前只有 xs/sm 是胶囊，md/lg 还是 8px 圆角，同一排里出现「一个方一个圆」。
  现在四档都沿用 `.btn` 的胶囊圆角——形状不再随尺寸变，只有高度与内距在变；圆角这层语汇只留给
  容器（卡片 / 弹窗）与输入框（大号单行、多行）。`.btn-pill` 因此变成冗余，仅作兼容保留。

- **下拉框与单行输入统一到 `.field`**：44 处手写 `<select>` 里各写一套边框/内距/字号，现在全走 `.field`
  （32px 胶囊，与输入框同形）；行内的 21 处加 `.field-inline`（宽度跟内容，不再因 `width:100%` 把同行的
  「按段筛选：」挤成两行）。`.field` 的默认档改成 32px 胶囊后，多行 `textarea` 单独回到 40px + 8px 圆角
  （多行不是「一行」），需要大号单行的地方用 `.field-lg` 配 `.btn-md`。

- **尺度收成令牌：圆角与控件高度只在一处定义**：`index.css` 的 `:root` 现在有
  `--r-sm/md/lg/pill`（8/12/16/胶囊）与 `--ctl-xs/sm/md/lg`（24/32/40/48），角色别名
  `--r-control/--r-card/--r-dialog` 指向数值档；`.btn-xs/sm/md/lg`、`.field`、`.field-lg`、
  `.icon-btn*`、`.card`、`.chip` 与 Tailwind 的 `rounded-control/card/dialog/pill` 全部读同一批变量。
  单行输入（含 `.field-lg` 40px 档）一律胶囊——形状归「一行」这个语汇，不跟着高度变；多行 `textarea`
  取 16px 大圆角（行数再多也只是四个角，不会鼓成药丸）。`9999px` 全站只出现在令牌定义里一次。

- **手写控件按页迁移**：`check-ui.mjs` 新增 `--list`（可配 `--only=<路径片段>`）逐条列出存量，
  迁移一页核对一页。`SettingsPage` 的 31 处清零（16 处换成语义类，12 处本就是卡片/导航行/入口行，
  标 `ui-standard-ignore` 并写明原因）；设置弹窗里的基础信息多行框、兑换码（左侧带图标）、数字框、
  「日志保留上限」「API Base URL」一并换成语义类；闸门基线 470 → 427。

- **密钥 / Token 输入统一走 `SecretInput`**：以前这类框一律写 `type="password"`，浏览器就把 API Key
  当账号密码管——自动填入保存的用户名密码、提交后弹「是否保存密码」、框边冒出密码管理器的钥匙图标。
  现在 `components/ui/SecretInput` 是唯一实现：始终 `type="text"`，遮蔽靠 `-webkit-text-security: disc`（纯视觉，
  浏览器不认它是密码），自带圆形显示/隐藏按钮与 `data-1p-ignore` 等忽略标记；25 处 Token 输入（联邦、API Key 池、
  商城 GitHub、语音 Key、插件服务实例、配置组 secret、设置页、初始化向导）全部切换。真·账号密码（登录、重置/创建用户）
  仍用原生 `type="password"`。闸门 `check-ui.mjs` 新增一条：`type="password"` 且没有 `ui-standard-ignore` 即报错。

- **`Card` 补 `action` 槽、`Button` 补四种变体**：设置卡片右上角的开关以前每张卡各写一遍
  `flex items-center justify-between` 的头；现在交给 `Card` 的 `action`。`Button` 补 `success`（确认/恢复）、
  `link`（文字动作）、`tinted` / `tinted-danger` / `tinted-success`（浅底），这三类以前是各处手写的裸色值。
  另加 `frontend/scripts/check-ui.mjs`：静态扫出「带内边距却没有 `.btn` / `.field`」的手写控件，
  以及「挂了档位类又自己写 `rounded-*`」（形状归尺寸档位，不归元素）。
  它走**棘轮**口径：`ui-baseline.json` 记着每个文件当前的存量，`npm run ui:check` 只允许不增加——
  新代码多写一个手写控件立刻红，迁完一批用 `ui:check:update` 下调基线。已挂进 CI 的 frontend job。
  存量 554 处（86 个文件）按页迁移，不再等清零才开闸。

- **创建新 AI 页照群视界编辑界面重排**：以前是中间一条窄表单、创建助手挤在表单下面，宽屏上大半屏是空的。
  现在通栏：左边表单自己滚，右边固定 360px 是创建助手（一条分隔线，输入框贴底）；窄屏拆成两屏，
  顶部下划线标签切「填写配置 / 创建助手」，长表单不再和对话抢同一块高度。宽屏左右拉满（不再居中留白），
  表单列自己滚、助手列固定 360 并带分隔线；底部动作右对齐定宽；分栏阈值定在 1024——768~1023 仍走
  两屏切换，挤成三栏反而每列都放不下。入口页同样拉满，左边两个入口、右边未完成列表。
  「跳过预设，手动配置」从三档卡片下面挪到动作按钮之下——先给主路径（选档 → 创建），再给旁路；
  列表页的排序下拉自带浏览器原生箭头、页面又叠了一个自绘箭头（看着像两个指示），去掉自绘的那个。入口页的「开始新的创建」
  提到「未完成的创建」列表之前——想开新的不必先滚过一串旧草稿。

- **输入框全站一份**：创建助手底下的输入框原来自己写 `textarea` + 两个按钮，现在直接用聊天页那个 `ChatInput`
  （玻璃胶囊卡片、Enter 发送、草稿按会话存在本地）。为此 `ChatInput` 补了 `placeholder` / `maxLength` /
  `busy` + `onStop`（流式输出时同一位置换成「停止」，形状不变）/ `showTools`（没有附件与表情的场景
  关掉左下工具行）——群聊与私信的用法一行没改。

- **创建入口页把「已建好的」与「未完成的」分开**：已建好的草稿以前照样占着「继续上一次的创建」，
  点进去表单原样恢复、创建按钮还在，再点一次就是又建一个 AI。现在它落在右边单独一组
  「已建好的 AI」：卡片用薄荷绿从左淡出到透明的渐变填充、左侧一个勾选图标、副行写「已成功创建」，
  只留删除；「未完成的创建」只列 `status='open'` 的草稿。

- **已建好的创建记录可以重新打开**：那条薄荷绿记录以前只能删，「用同一份配置再建一个」得从头填。
  现在点它能回到编辑器（顶部先挂一条提示：再保存会新建一个），保存时再弹窗确认——两处说的都是
  「会新建一个 AI，原来那个不会被改动」；确认后另起一张草稿承接这次创建（草稿与 AI 始终一对一），
  原来那条记录连同它指向的 AI 原样留着。

- 设置页「API 提供商配置」改为「API 配置」，面板内分「LLM 厂商 / 语音厂商」两块；厂商层文案统一为「自定义默认 Key」（原「厂商默认 Key」会被读成厂商预设的值，有歧义），配置档层统一为「默认」；钥匙角标抽成 `KeyMark` 标准组件（纯 SVG + 悬停与点击都出说明），厂商卡片与选厂商弹窗共用。

- **进入平台的过场重做**：登录成功后不再是一次硬切——画布色底幕瞬间盖住全场，紫点从提交按钮位置等比放大到满屏，接着九块透视楔形按「一点透视」从屏幕边缘长出来（延长线全部交于 Copree 图标中心，灭点由品牌区实测坐标算出、不写死百分比），文案锚在按钮原位依次换成「验证中 → 验证成功！正在载入…… → 祝您使用愉快！」，最后整层淡出。配色跟主题走：日间淡紫底 + 深紫字，夜间深紫底 + 白字，切换点卡在紫圆铺满那一刻，避免与登录页交接时颜色跳变。撤幕改成等真加载完：文案读完、主界面首帧画好、首屏数据（`GET /groups`）回来三件事同时满足才放行，慢网时紫幕会把半成品挡住（8s / 4s 两档兜底）。竖屏下横向尺寸改按短边算，并把最长那条钳在灭点之前——越过灭点会让形状翻转，看起来像两块连在一起。设计口径与被否掉的两版生长方式记在 `docs/dev/enter_transition.md`。

- API 配置的「系统消息位置」多了「自动识别」，旁边多了「重新识别」：自己填的本地 / 中转地址在保存后点一下就能拿到精确结论，不必手动猜该给 `leading` 还是 `anywhere`。

- API 页签的「实际使用」由四个等宽卡片改成一行结论胶囊：命中项描边提亮，跳过项压暗成小字，窄屏自然换行；不再靠大色块撑层级，也不再竖排占半屏。

- **插件配置按 `config_schema` 类型渲染控件**：`integer` / `number` 用数字框，`boolean` 用勾选框，`array` / `object` 用 JSON 多行，长文本（`format: "textarea"` 或 >120 字 / 含换行）自动多行。此前所有非机密字段都是单行 `<input>`，workflow JSON 这类配置看不全也改不了（2026-11-23 外部反馈）

- AI 详情页「基本信息」顶部新增角色卡：桌面两栏（左身份区：头像 → 名称+状态 → 个性状态，上下居中；右信息区：三格指标 + 简介），卡片实测宽 < 648 才竖排（不看窗口宽度——手机可能报 ~980px 视口）。卡面是一条「与顶线同源」的渐变：实端颜色由 `cardTint` 统一给（日间 `primary-50`、夜间 `primary-800`），头像块竖向（上透→下实）、右区横向（右透→左实）、提示词区横向（左实→右透）；竖排时下半两段共用同一条竖向渐变、用同一个中间值接缝，左右之间是一条品牌色细线。顺手修掉一个真 bug：渐变层原先从卡片顶边开始、把顶线也盖住了，于是线和块差一层叠色（线看起来更深）——层改从线下方（`top-1`）开始，两者都是单层。底部「系统提示词」用标题 + 铅笔（收起三行）；原独立的系统提示词卡与个人资料卡合并，「个性状态颜色」移进「编辑资料」弹窗。状态徽章改成压在头像下沿的纸片形：上边直角、下边 12px 圆角，头像 `z-10` 压住它的上沿，顶部内边距留白以免文字被挡——只在这张卡里生效，别处的徽章不动。

- AI 详情页角色卡的**名字优先在空格处断行**：此前「Deepseek 大肥鱼」在 172px 的身份栏里被逐字断成「Deepseek 大 / 肥鱼」（中文默认逐字可断）。改用 `word-break: keep-all`（中文整词不断）+ `overflow-wrap: anywhere`（单词本身比这一栏还宽时才兜底硬断），现在断成「Deepseek / 大肥鱼」。

- **语音波形的造型与画布几何定稿**：每根条的造型固定为「顶部半圆、左边竖直、底部左半圆、右下尖角、右边外斜」，圆角半径由条宽派生（`r = wTop / 2`），尺寸档怎么变比例都不走样；`large`（预览弹窗）用锥形、底宽比顶宽多 16%，`inline`（聊天）退化为规整圆角胶囊。画布长度随时长等比伸缩（以 32 条时的步长为基准），不再按「画布定宽、按条数分格」把条挤细或挤粗；条宽固定，32 条的像素与改造前一致。规则见 [UI 体系](docs/dev/ui_system.md) 的语音条目。

- AI 详情页不再在头像下挂「通用 / 半通用」：那一格只留状态徽章（`active` 等），AI 类型挪到「模型配置」参数清单里，与「配置档位」「AI 身份」并列。挂牌是整页最显眼的位置，内部档位挂在那里最容易跟着整页截图漏给外人；参数清单里照常可查，共振档也一并列出。

### 🔒 安全

- 前端生产入口从 `yarn dev` 换成 nginx 托管构建产物（`frontend/nginx.conf` 反代 `/api`、`/ws`、`/world`、`/federation`）：生产容器里不再有 Node、源码和 node_modules——dev server 的 `/@id/__vite-browser-external` 加 `import.meta.glob` 选项注入能在容器里执行任意命令，2026-12-01 17:40 被利用，在 `frontend/public/` 落了一个 RCE shell（已删）。`vite.config.ts` 的 `allowedHosts` 从 `true` 收紧到自家域名，代理表只服务开发机。

- `vite 6.4.3 → 6.4.6`（CVE-2026-140097 的修复版）：该漏洞允许经 dev server 的 `__vite-browser-external` 虚拟模块执行任意命令；生产已不再跑 dev server，这一步补的是开发机与构建链。产物 hash 与升级前一致，行为无变化。

- 密钥改为**自举**：仓库里不再留可用的默认口令（`.env.example` 的 `DB_PASSWORD` / `JWT_SECRET_KEY` 留空），首次启动由 `init` 容器与后端生成到 `data/.secrets/`（0600），显式环境变量仍可覆盖；命中仓库公开过的默认值直接拒绝启动并打印改法。postgres 的 `5432` 同时改为只绑 `127.0.0.1`。设计见 `docs/dev/configuration.md`。

### 🧹 清理

- 前端清掉 19 处未使用声明（含随输入框抽成 `ChatInput` 后失效的旧 @提及实现），并打开 `noUnusedLocals` / `noUnusedParameters` 编译门禁——以后新增死代码会在 `tsc` 阶段直接失败

### 🧪 测试

- 新增源码卫生守卫 `tests/test_python_hygiene.py`：扫描 `app/` 下全部 `.py`，把无效转义与文件头 BOM 当失败，随全量测试自动跑（CI 的 `pytest tests/` 会捡到）。测试替身收敛到 `tests/_fakes.py`，按 AsyncSession 的真实形状配 mock——`execute()` 返回同步 Result、`begin_nested()` 是同步方法返回 async context manager——消掉了 6 条「coroutine was never awaited」。

- 语音波形的「时长 → 条数」抽成纯函数 `frontend/src/utils/voiceBars.ts`，并新增断言闸 `scripts/check-voice-bars.mjs`（`npm run voice:check`，同时进了 AGENTS.md 的检查清单与 test_strategy 的闸门表）：钉 1 秒 16 条、4 秒 25 条、100 秒未触顶而 140 秒已触顶、1~400 秒单调不减、时长未知时等于基准 32 条。触顶点改为常量 `TOUCH_TOP_SECONDS`，斜率由它反推——这条闸的主要用途是拦住「把斜率当手调参数、调出 16 秒触顶」的回归。

### 📝 文档与工程

- **浏览器直连后端的路径收成一份清单，并加了守卫**：`/channels`、`/world`、`/federation`、`/ws` 这几条
  不吃前端的 `/api` 前缀，靠服务端按前缀转发，各自的转发规则散在 `vite.config.ts` 里——面板前缀一改，
  没人记得同步，就出上面那个 404。现在清单只在 `backend/app/utils/browser_paths.py` 写一份，后端拼路径
  也引用它；`frontend/scripts/check-proxy-prefixes.mjs`（`npm run proxy:check`，已挂进 CI）拿它和 vite 的
  proxy 表对账，"缺转发"与"已失效的旧键"都直接报出来。

- **补上「反向桥接」的部署说明**：[DSH 接入指南](docs/DSH接入指南.md) 新增 §3.6——DSH 出于
  RCE 风险只绑回环，而 Copree 后端在容器里，回连必须经宿主反代（网桥网关:3082 → 127.0.0.1:3080）；
  写了网关地址怎么按部署现取、为什么不改成 `0.0.0.0`，以及最容易漏的开机顺序：`listen` 绑的是
  docker 启动时才创建的网桥地址，发行版 nginx 又是 `Restart=no` + 10s/5 次 start-limit，
  一次抢跑就永久 failed（现象正是「注册了但连不上」），配了 systemd drop-in 让它排在 docker 之后、
  失败自愈。排障表补三条（注册了但连不上 / 未检测到 / 重启后必坏一次），插件两份 README 的
  `bridgeAdvertiseUrl` 同步注明「须从容器可达」。

- **「引用」长什么样只有一处实现了**：气泡里的回复引用与输入框上方的引用条原来各写一遍，
  一改就漂——先是带图时竖线没跟着长高（父级 `items-start`，`h-full` 撑不开，改用 `self-stretch`），
  接着是图片在名字前还是名字后两边不一致。现在抽成 `components/shared/QuotedMessage.tsx`：
  顺序固定「竖线 → 名字 → 缩略图 → 文字」，深/浅两种配色与行数上限（气泡 2 行、输入框 1 行）是参数，
  两处都只调这一个组件。顺带把两边的 `EmojiText` / `fileDownloadUrl` 重复引入清掉。

- 新增 [通道标识与多实例身份](docs/dev/channel_identity.md)：外部标识按实例隔离、`message_channel_refs` 模型、
  合并锁键、@ 解析的三条事实来源、影子账号自愈与不变量清单；[通道插件开发](docs/plugin-dev/channel-plugins.md)
  与[撤回](docs/dev/message_revoke.md)同步改写。决策层的 verify 回执、未命中样例与驱动口径写进
  [决策层](docs/dev/decision_layer.md)。

- 新增 [工具记录与"我搜过了"](docs/dev/tool_truthfulness.md)：判"搜过没有"的三处证据（派发日志 /
  `tool_usage_daily` / 当轮 `tool_calls`），以及"账本没记 web_search 不等于没搜"的读法（搜索与回答可能不是同一轮）。

- **CHANGELOG 统一成中文分类、结构受检**：合并了 v0.3.14 整块重复（两份逐字相同），清掉 6 个版本里重复的分节，
  并把早期 124 个英文/旧写法的分节名统一成规范名（`Added` / `Changed` / `Fixed` / `Docs`，以及「每主题一节」的历史写法；
  只改 `###` 行，正文一个字不动）。补了 `🔧 变更` 这一类，对应 Keep a Changelog 的 Changed——性能、重构、界面这几类
  都是从它拆出去的，历史里的混合变更原本无处可归。分节名现在有两种写法：`类别` 或 `类别 — 主题`，前缀决定归类与排序，
  后缀保留「这一版做了哪几件事」。为什么做：同一个版本块里分节出现两次时，读者不知道该看哪一段；分类名换过三代
  （英文六类 → 中文八类 → 现在的十三类），每代都留下一批「只改了几处、其余照旧」的残留。现在「顺序、唯一性、空行、命名」
  都是 `scripts/changelog.py` 的 check 规则（退出码 1），写入也由它按分节末尾追加，不再通读四千多行再手动对齐。

- 新增 `docs/dev/api_profiles.md`（两层模型、解析回退链、接口、前端结构、迁移与约束）；用户手册 §1.3 按新结构重写，排障章节里过时的「测试连接」指引同步更新。

- API 配置两处文档补齐与代码之间的落差：`docs/dev/api_profiles.md` 补「已绑的配置档再点一次即取消（PUT null，不删档）」、0125 可重复执行与迁移指纹改内容哈希、两张表 Key 列名不同（`default_api_key_encrypted` / `api_key_encrypted`）、ORM 漏 `Column()` 会让 `options` 未映射导致 AI 全线不回，并新增 §7「本地推理服务」——选了配置档时空 Key 照常请求、本地超时单独放宽、无原生工具调用走文本协议、模型以配置档为准；`docs/guides/用户手册.md` §1.3 同步这两条用户可见行为。

- 知识库这套改动的文档补齐：新增 `docs/dev/agent_knowledge.md`（文件是真源 / 同步规则 / 前端以磁盘 stat 为准 / 权限走 `is_ai_editable` / 索引上限 / 创建阶段是虚拟表单 / 摘要派生规则），`docs/SUMMARY.md` 开发参考加一行索引，`docs/guides/用户手册.md` §1.4 补「知识库（可选）」——含「不看着它就没法开口的写进性格描述，想起来再去翻的放知识库」这条判据，并说明创建阶段只是表单内容、建号后才落地。

- 迁移链加了机器校验（`tests/test_migration_chain.py`）：必须唯一线性、0069 之后必须是连续 4 位顺序号、文件名必须与 revision 一致；约定与「老 id 为什么不能改」「迁移必须自包含」写进 `docs/dev/migrations.md`。

- 补上 `study_records` / `study_settings` 的迁移（此前只有 create_all 建的新库有这两张表，老库升级后 `/study` 一访问就报表不存在）；新增外键门禁测试：指向 `users` / `agents` 的新外键必须在 `app/models/fk_policy.py` 登记删除语义，模型、策略与迁移快照三者不一致时测试直接失败

- 新增 `backend/scripts/selfcheck_local_llm.py`：用本地小模型真跑一遍「system 布局探测 + 一轮对话」，改 LLM 相关代码后一条命令验收（单元测试里的 client 都是替身，证明不了 Qwen 的 Jinja 会不会 500）；顺带把 Docker 的 `host.docker.internal` / `gateway.docker.internal` 认成本机地址，容器里的 Copree 指向宿主模型时不再被判成公网

- **本地通道的三条实测结论，以及它们更正的旧说法**：① 同一个 llama-server 换不同的 GGUF，「中间 system」可以一个 200、一个 400——宽松模板把 system 静默降级成 user，严格 ChatML 直接 400，且新版 llama.cpp 的报错发生在 AOT parser 生成阶段而非聊天时 500；多数 GGUF 自带模板里没有这句 raise，要换严格模板才能复现。② 「思考会把正文吃空」的结论不成立：那是探针预算太小（思考与正文共用一个上限），产品默认上限是 64000、世界对话 32000。③ `reasoning_effort: "none"` 在 ollama 与 llama.cpp 上都有效，`vLLM` 是忽略且不报错的那个；Qwen3 只认开/关、不认强度档，强度档是给 gpt-oss 那类模型准备的。三条都写进 [按对端 chat 模板适配消息结构](docs/dev/chat_template_compat.md)，用户手册同步成各通道自己的方言与上限口径。

- 发版文档补「预览期：日常更新不是发版」一节：版本号在正式发布前恒为 `-preview`、日常 pull 不动版本号、`/health` 的 `version`/`build`/`migration` 三个指纹的用途与三种部署形态的来源，以及 `APP_VERSION` 环境变量覆盖 `config.py` 的坑；同一份规则同步进 `.dsh/skills/release`。

- 订正图片进上下文的缓存口径：当轮注入真实图片、进账本即渲染成 `[图片]` 并从此固定；「真图 → 标记」的变化只发生在还没进账本的尾部动态段，**不构成前缀缓存断点**（此前 `conversation_history.md` §7 把这条写成「现状是 bug」，是错的，已删）。同步订正 `llm._attach_attachments_to_message`、`file_fetch` 工具描述、世界侧 `world_chat_service` 的注释（「护 prompt cache」不是理由，省 vision token 才是），并补 §7.4「历史里只有标记、回看旧图拿不到指定那张」的已知缺口。

- 测试策略文档的用例总数从 844 更新到 1758，并记上 2026-12-01 的 pytest 实测耗时；旧的 `run_without_pytest.py` 口径与历史耗时保留在括号里，两套计量方式不再混在同一句话里。

- 新增 `docs/dev/configuration.md`（密钥来源顺序、谁写哪个文件、升级路径）；`AGENTS.md` 与 `安全与权限模型.md` 同步；三语 README 的快速开始改为「不用编辑」。

- 《管理与开发者手册》同步新部署形态：快速开始改成「放配置骨架即可、不用编辑」；新增 1.5 说明前端是 nginx 托管构建产物、改前端必须 `docker compose build frontend`；数据目录补 `data/.secrets/`（备份要一起带走）。

### 📦 依赖更新

- **前端新增 `fflate`（0.8.2，8KB，MIT）**：导出包导入要解 deflate，而浏览器原生的
  `DecompressionStream('deflate-raw')` 在 Safari 上长期不可用——iPad 上实测直接报
  「不支持解包」，功能等于对一部分设备关闭。换成纯 JS 实现后行为在所有环境一致，
  也不再需要为「有没有这个 API」写降级分支。实测 10MB 的单篇正文解压 65ms。

## [v0.4.16] - 2026-10-30

### ✨ 新增

- **QQ 通道的对话额度**（qq-channel / qq-napcat 插件）：每个 QQ 群、每个 QQ 私聊单独记账，默认
  100 万**交涉 token**（未命中的输入 + 输出；也可切换成含缓存命中的全部 token）。额度用完这条通道
  不再把消息交给 AI，并可选自动回一句说明（默认开，同一对话 10 分钟内最多一次）。
  分工按插件体系来：设置声明在插件自己的 `config_schema` 里（口径 / 默认额度 / 自动回复开关与文案），
  平台只保存生效中的策略并在唯一的落账口（`save_conversation_log`）记账——只有通道对话才计数
  （群看 `groups.origin_channel`，私聊看对端用户的 `origin_channel`）。
  通道卡片新增「对话额度」：列出每个对话的已用与剩余，可单独设额度或重置。迁移 0096。

- **合作者的通道权限**：主人可在合作者区域打开「允许合作者管理通道配置」（默认关）。
  关闭时通道配置（含机器人凭据）只有主人可见；打开后有编辑权的合作者可看可改，新建落点群仍归 AI 主人。
  迁移 0097。

- **tag 闸门不再自己解析版本号**：`.github/workflows/release.yml` 里那条 sed 正则删了，改成
  `python scripts/release.py version`。版本号只有一个解析处（`read_version()`），CI 与本地共用；
  同一条正则抄两遍、改一处忘一处，表现正是"tag 与 app_version 不一致"这种最难查的错。

- **Copro 对话页的「命令」按钮真的能用命令了**（dsh-copree 0.7.2）：以前按钮只会说"DSH 侧还没有
  命令服务"——因为插件一直没拿到 DSH 的 `commands` 服务。真因有三层：它是 cordis Service，直接写
  `ctx.commands` 时属性还不存在（要 Declare 依赖）；它的 `list/execute` 标了 @Remote 但那只是**额外**
  给浏览器页的通道，进程内可调；`execute` 签名要求显式 `AbortSignal`（缺了才会在留档时炸
  `reading 'aborted'`）。现在插件按 cordis 依赖声明取服务、用会话的 agent 作用域列与执行，
  命令不进模型、不占一轮对话；服务不可用时如实说"暂不可用"并写清原因。
  实现见 `dsh-copree/src/commands.ts`，文档见 [DSH 接入指南](docs/DSH接入指南.md) 与插件 README。

- **状态栈 → 状态链：运行集合改成一条双向链表**：以前"谁是当前帧"靠数组顺序 + `status` 推，切一次会话
  就得重排整份栈（线上见过 126 帧 / 546 KB 的一份），而"帧 id 在队里第几个"只能扫数组。现在运行集合是
  显式双向链表（`agent_state_chain` + `agent_state_chain_node`）：节点**只存帧 id 与前驱后继**，
  链尾 = 最后加入 = 正在执行；切回某会话 = 把该帧拉到链尾（≤4 行指针更新，与链长无关）；
  "帧 id → 链节点"走唯一键，O(1)；执行窗口 `max_active` 默认 1（只跑链尾那一帧），将来按 AI 调大即可，
  不必动任何帧。老 AI 无需迁移：第一次写栈时按当时的运行集合现建一条，当前帧不变。
  帧内容仍全量躺在 `agents.state_stack`——两层各写各的，指针算术收在 `utils/pure/state_chain.py`。
  实测（126 帧 / 774 KB）：查"当前帧 + 整条队列" **0.75 ms**（原先读整份数组 5.4 ms），切会话只多 2 条 SQL；
  写栈的大头仍是那 774 KB 的重写，链没有、也不该替它付。链路自愈：探到断链 / 环 / 重复节点就整条重建。
  （迁移 `0094`）

- **版本与更新检查：网页版在「管理面板 → 通用」，桌面版在顶部提示条与启动器页脚**：以前没人知道
  自己跑的是不是最新版——做 docker 的不会每天去盯 releases，装了桌面版的用户更是装完就再也不看发布页。
  现在后端统一算「本站版本 vs 官方最新版本」（`GET /api/system/update-status`，公开接口，与 `/health` 同级），
  三个界面各自展示：管理面板「通用 → 系统设置」的版本卡片（当前/最新、状态徽章、检查时间、发布说明摘要）、
  桌面安装版内容区顶部的细提示条（可按版本忽略，下个版本会重新提示）、桌面启动器页脚。
  **出站请求只在服务端**：TTL 缓存（默认 1 小时）+ 单飞（并发未命中只打一次上游）+「立即检查」120 秒节流，
  三层挡在一起，GitHub 未认证 API 那 60 次/小时/IP 的额度不会被点爆；失败不清空已经知道的结论（只标 stale），
  失败本身也进一个 TTL 的退避窗口——离线/内网实例安静降级成「无法检查」，不会变成每次加载都超时的轮询器。
  升级引导按发行方式给：docker 给 `docker compose pull && docker compose up -d`（一键复制）、desktop 给**本机平台**
  的安装包直链、source 给 `git pull`。上游形状可换——把 `UPDATE_CHECK_URL` 指到自建镜像的简单 JSON 即可，
  内网不必为了这个功能开 GitHub；`UPDATE_CHECK_ENABLED=false` 可整套关掉。版本比较收在 `utils/pure/version.py`
  （纯函数）：认不出的 tag 一律判「无更新」，畸形版本号不会让全站弹红点。桌面启动器页脚原来写死的
  `AIsChat v0.4.0` 也一并改成 `/health` 的真实版本。
  另外两件配套的：**更新渠道** `UPDATE_CHECK_CHANNEL=stable|beta`——stable 除了跳过 GitHub 的 `prerelease` 标记，
  还跳过**版本号自带的预发布后缀**（发布流水线建 Release 时并不打标记，只按标记过滤的话，一个
  `v0.5.0-beta.1` 会被当成正式版推给所有人），挑选规则是"按版本号取最高"而不是"按发布日期取最新"；
  **启动器常驻也能提醒**——服务跑着时每 6 小时复查一次，最小化到托盘时改发托盘气泡（同一版本只提醒一次，
  气泡失败不影响启动器本体）。设计说明见 [docs/dev/update_check.md](docs/dev/update_check.md)。

- **世界积木「色牌 · 抢灯」**（`data/world_blocks/color-cards/`）：双人卡牌对局，一人七张色牌，
  跟色或跟点，跳 / ＋2 / ★变色搅局，先打光手牌的人抢一盏灯。第一屏是**牌室大厅**（一个群一间牌室，
  四张桌子，点桌入座，一人同时只坐一张），牌桌右上「大厅」随时回看。群里的 AI 用 `world_command`
  发同一套命令入座对打；轮到 AI 时世界发 `ai_event` 叫醒它，payload 里带好可复制的命令。
  第一次进入自动弹「怎么玩」，提示行直接说下一步该干什么（「点亮起来的牌，点一下就打出去」/
  「没得打就点牌堆摸一张」），空椅子可「喊它来坐」、等 AI 时可「催一下」。

- **AI 灵魂档案 2.0**：`export_version` 升到 2.0，**知识库原样进出**——正文、标题、摘要、
  启用开关、时间戳一起打包，导入时按原路径写回 AI 文件空间（`file_read "knowledge/…"` 读得到），
  同名同路覆盖而不是生成 `-2` 副本；记忆不再砍 500 条，权值（`value_score`）、类型、状态、
  焦段锚点、per-user 隔离一并保留；导出/导入都带统计（记忆几条 / 正文几段 / 知识库几份）。
  导入弹窗同步：预览显示知识库条数，可单独关掉「导入记忆」「导入知识库」，导完显示搬了多少。

- **品牌资产守卫** `scripts/check_brand_assets.py`：ICO 必须含 16–256 九档、五档 PNG 齐全、
  安装批处理必须是纯 ASCII + CRLF、快捷方式脚本必须带 UTF-8 BOM 且写 `IconLocation`。

### 🐛 修复

- **发给 AI 的好友申请，服务层谁传都能接受**：`accept_friend_request` 只对发给人类的申请校验归属，
  目标是 AI 时完全不判——工具层自己补过一道，所以没出过事，但服务层这道门是虚的（路由 / 未来的调用方
  都能绕过）。判据收敛到 `_may_resolve_request` 一处：收件方本人能接受/拒绝，收件方是 AI 时认它自己的
  账号与它的主人；发起者只能拒绝/撤回，**不能替对方答应**（否则一条申请自己点一下就成立）。
  验证：`tests/test_friend_request_ownership.py`。

- **一次域名解析能把整个 worker 停住十几秒**：出站守卫 `is_private_target()` 对域名做真实解析
  （防 SSRF 的既定口径），却被直接调在 async 的"测试连接"路径上；本机解析不到 `example.com` 实测
  16.01 秒，于是点一次探针，所有人在等的请求一起卡；全量测试也因此慢出 30 秒并随本机 DNS 漂移。
  修法分两步：① 解析独立成 `resolve_host_addresses()`（60 秒缓存、失败也缓存），判定分两个入口
  （同步 `is_private_target` / async `is_private_target_async`，后者把解析丢到线程），探针与已登记
  地址的收集改用 async 版，测试侧把公网域名解析成常量（全量 124.63s → 71.95s）；
  ② 出站收成一扇门 `app/utils/outbound_http.py::request_pinned`——解析一次、把选中的 IP 钉进连接、
  Host 与 SNI 仍是原域名、每跳重定向复检，网页取数与供应商探针共用（探针多传一个"已登记内网可放行"
  的政策）。原来探针是"先判一次、再让 httpx 自己拨"，两次解析之间的窗口正是 DNS rebinding 能钻的地方。
  验证：`tests/test_url_guard_resolution.py`、`tests/test_api_probe.py`、`tests/test_mirror_fallback.py`。

- **规则里把运算写进对象，整条规则静默失效**：条件里 `{"content_clean": {"matches": "^(训练|游玩)"}}`
  这种"字段 + 运算对象"的写法一直没被支持过——它落进"字段等于"的简写分支，拿字符串去和对象比等值，恒假；
  校验期又只查正则形状、认不出这个形状，于是规则建好了、看着生效、一条都不中（线上那条「关键词训练游玩」
  就是这么死的，写规则的人只好退化成 `_contains`，正常聊一句"我今天训练了个模型"于是也被吃掉）。
  修法：对象值一律按**一个字段挂多个运算**读（多个按 and 求值），读不出来（运算名拼错、下划线后缀之后
  又接对象、显式 `eq` 拿对象比）在校验期当场拒并给出规范写法；`matches` / `similar` 的入参闸抽成
  一处，两条叶子路径共用。规范写法仍是 `{field, op, value}`。
  验证：`tests/test_trigger_rules.py::test_object_valued_leaf_is_read_as_op_set_not_silent_false`、
  `tests/test_decision_layer.py::test_a_rule_with_param_ops_really_fires`。

- **「API Key 无效」被说成「余额不足」，而且同一件事一口气发两封私信**：Key 报 401 时，聊天界面那句话是写死的
  「你的 API 余额不足，且无可用系统额度」——用户去查余额，钱一分没少，Key 却是错的（本次线上那把存的是
  八位占位符）。401 是钥匙不对、402 才是钱不够，现在按状态码分开说，并在通知里带上**这把** Key 的末尾四位
  （同一账号常存着好几把，不点名等于让用户自己挨个试；短到不像 Key 的占位符不点名）。同一轮里「按优先级降级」
  的通知与「全部失败」的收尾通知原本各发一条，落到用户手上就是两条一模一样的提示，现在出错那一级发了、收尾
  不再补。

- **AI 一直不回某个人：其实是接受好友申请时撞唯一约束，整轮静默死掉**：好友关系早就在（六月建过），而那条
  申请一直躺着 pending，AI 每次回私信都顺手 accept 一遍——第二次 add 撞 uq_friendship，IntegrityError
  抛在 flush 上，SQLAlchemy 会话随即进入「必须先 rollback」的状态，之后连记账都要再抛一次，异常窜到最外层，
  消息一条没发出去，日志里只剩一行 `Session 已回滚`——从现象上完全看不出是好友申请干的。
  三处一起收：好友关系只留**一扇门**（`friend_repo.add_friendship`，创建 AI 那条路也从它走——
  事故的根就是两扇门各判各的），门内用 Postgres 的 `ON CONFLICT DO NOTHING` 让插入本身可重复，
  唯一约束继续由数据库守，应用层不再补一次 SELECT，也没有查与插之间那个窗口；
  handle_friend_request 失败后自己回滚，与 send_friend_request 同一套写法；分发层再加一道防线——
  工具把事务写炸后就地复原会话，并补刷调用方手里的 agent（否则过期属性在异步会话里会炸 MissingGreenlet），
  记账失败也不许盖住工具失败。**一个工具失败不该带走整轮回复**。
  顺带修掉忙时私信注入里一个未定义的 message_id（NameError）。

- **iPad/iPhone（Safari < 16.4）打开任何对话都整页报错**：`Unexpected Application Error! Invalid regular
  expression: invalid group specifier name`，错误边界接管整页。根因不在页面，而在 `remark-gfm` 的依赖
  `mdast-util-gfm-autolink-literal@2.0.1`（npm 上的 latest，上游至今没修）——它用 **lookbehind 正则**
  匹配纯文本里的邮箱，而 WebKit 16.4（2023-03）之前不支持 lookbehind，正则字面量在构造时直接抛错；
  这个转换每次渲染 markdown 都会跑，所以是「一打开就白屏」，桌面 Chrome 完全正常，很容易被误判成设备问题。
  修法：去掉那段**冗余**的 lookbehind（同文件 `findEmail()` 本来就有等价的 `previous()` 逐字符校验，
  判据相同），由 `frontend/scripts/patch-mdast-autolink.mjs` 在 postinstall 里幂等打补丁——发布流水线用的是
  `npm ci`，npm 没有补丁机制，所以没走 pnpm patchedDependencies。

- **私信/群聊「AI 正忙」时消息被静默丢弃**：那条路径只把消息注入当前轮、并不调用 LLM，却先占掉了
  每 AI 1 秒的限流槽位；注入后重排出来的补轮在同一毫秒到达，被判成刷屏直接跳过——表现是
  「给 AI 发消息永远不回」。改成先判忙（不消耗限流）再判限流，群聊同一条分支一并修。

- **AI 的世界事件回合一直没有账本**：`ai_conversation_logs.conversation_type` 是 `varchar(10)`，
  而 `world_event` 11 字符、`friend_request` 13 字符，写入被 Postgres 拒绝、只留一行错误日志。
  迁移 0098 放宽到 32。

- **Windows 快捷方式名乱码 + 图标低像素**：`install.bat` 原来是 UTF-8 无 BOM、LF 换行，中文直接写在
  批处理里，cmd 按控制台代码页解码后「Copree 启动器」落盘成「Copree å¯åŠ¨å™¨」。现在批处理只留
  ASCII + CRLF，中文搬进 `create-shortcuts.ps1`（UTF-8 with BOM，PowerShell 按 BOM 解码），
  显式指定 `IconLocation`、调用 `ie4uinit` 刷新图标缓存，并顺手清掉桌面上名字带 `å`/`Ã` 的旧链接；
  「样式在 exe 里」的问题随重打包一起解决（ICO 九档齐全）。

- **通道对话额度从来没记上账**：`save_conversation_log` 的第一参数有的调用方传仓库、有的传裸
  `AsyncSession`，两者只差 `.session`，而额度那段要用它开 SAVEPOINT——于是每轮都炸在
  「累加通道对话用量失败 (agent=1): 'AsyncSession' object has no attribute 'session'」，
  还被外层 `try/except` 咽成一行日志：额度永远停在 0、也就永远不拦。现在服务入口统一过
  `as_content_repo()`（唯一转换处），两种入参都合法；新增 `tests/test_channel_usage_charging.py`
  钉住两种写法口径一致。
- **决策技能三处收紧**：`verify` 收数组（正例 + 反例，`expect` 默认 `hit`、反例写 `miss`），
  任何一条不符预期就拒绝落地并指明第几条；包一层的 `{"samples": [...]}` 当场拒绝（以前会静默
  当成空样例）。命中统计写进规则 `config._stats`（首末命中时间 + 最近 20 条），列表里
  `hit_count=0` 就是「从没触发过」。新增 `on_error`：`wake`（默认）/ `fallback_reply`（代发
  `error_reply`）/ `silent`（不唤醒也不代发，但**必须写账本**——不叫醒 ≠ 不知道）。
- **文件预览里的 HTML「点不动」**：预览 iframe 是不透明源（`sandbox` 只给 `allow-scripts`），
  页面脚本一碰 `localStorage`/`sessionStorage` 就抛 `SecurityError`，入口脚本中断，后面的点击
  监听根本没挂上；同一个文件下载到本地（有真源）却正常。现在在文档最前面注入内存版存储替身，
  沙箱补 `allow-forms`/`allow-modals`，`allow-same-origin` 仍然不给（给了页面就能读本站 token）。
- **图标发糊**：小档（16/20/24/32/40/48）改成逐档生成并分档锐化（主图的双环描边在这个尺寸下只有
  1~2px，直接 LANCZOS 会糊成灰边），ICO 不再只留一份主图由 Pillow 现缩；安装器装完调
  `SHChangeNotify` 让资源管理器重读图标，控制面板里的版本号改用 tag 注入的 `${VER3}`
  （原来写死 0.3.14）。
- **闹钟在错误的时辰被"夜里"带跑**：唤醒消息只有任务原文，没有「现在」。凌晨给自己排的
  「夜里的心跳（下一班）」在第二天下午 14:51 触发时，模型只能拿账本里历史消息的时间戳当线索，
  于是照着任务里的「夜里」两个字写了「夜里这会儿，群安静得像有人把灯调暗了」。现在唤醒消息同时给
  「现在」（`2026-10-30 14:51 Asia/Shanghai（周五）`）和「这条计划是 X 写的」，并明确「夜里/明早
  这类说法以现在为准」；时间文案收进 `timeutil.local_time_text()` 一处，`llm.py` 里两处各自拼格式
  的地方一并改过来（顺带不再直接 `ZoneInfo`，缺 tzdata 的机器上不抛异常）。
- **设置页「保存设置」被悬浮导航压住**：详情区是唯一没有底部留白的滚动容器，而保存条用
  `sticky bottom-0`——手机端底部是悬浮胶囊导航，按钮正好落在它下面。现在 sticky 上移一个导航高度
  （`--mobile-nav-reserved`，桌面 `md:bottom-0` 照旧贴底）。

### 📝 文档与工程

- 色牌积木的引擎规则测试（27 条）与页面交互自检脚本（假 DOM，大厅→入座→出牌→回大厅）随积木入库。

- **发版从"一串靠记忆的命令"收成三步**：`scripts/release.py`（check / archive / tag / verify）。
  版本号唯一出处定为 `backend/app/config.py::app_version`，预检一次列全判据：tag 未被占用、
  CHANGELOG 有该版本段、发版关键文件没有未提交改动（可 `--allow-dirty` 显式放行，其它批次的脏文件
  不会被误提交）、可一键跑全量测试。`tag --push` 推主仓 tag 后由新增的
  `.github/workflows/release.yml` 校验 `tag == app_version` 再 `repository_dispatch` 通知发布仓构建，
  **不再需要手工在两个仓库各打一次同名 tag**；`verify` 核对三平台产物与 `latest`。
  流程、失败读法与"不许做的事"见 [发版（release）](docs/dev/release.md)；agent 的执行顺序放在本地
  技能目录 `.dsh/skills/release/`（按 `.gitignore` 的约定不进版本库，公开知识只留在那份文档里）。

## [v0.4.15] - 2026-10-27

### ✨ 新增

- **页面显示当前部署的版本号**：登录页左上角、侧栏品牌名（左上角）右侧各显示一处 `v0.4.15`，数据来自 `/health`
  的 `version`（即 `settings.app_version`，发版时与 tag 强校验）。不用构建期注入是有意的：前端与后端
  是两个产物，只有后端那一份是"当前部署的版本"，构建期塞进去的数字会随前端缓存过期而与后端分叉；
  也刻意走裸 `fetch` 而不是 `api.get`——数据库降级时 `/health` 返回 503 但 body 里仍有版本，那种时候
  更该让人看得见。拉取失败就不显示，绝不影响主流程。

### 🐛 修复

- **桌面版一点开对话就整页崩（`g.map is not a function`）**：根因不在前端，而在**打包版独有的**
  `/api` 前缀中间件——它摘掉 `/api` 时顺手把 query 拼回了 `scope["path"]`。Starlette 按 path 匹配路由，
  于是 `/gm/12/messages?limit=20` 匹配不上，请求掉进 `/{full_path:path}` 的 SPA 兜底、拿回 index.html
  （200 + text/html），前端把 HTML 当 JSON 解失败后拿到空对象，`messages` 从数组变对象，才在
  `ChatView` 的 `useMemo(() => messages.map(...))` 上炸。**登录、列表这些不带 query 的接口都正常，
  所以症状看起来像"前端坏了"。** 该写法自 `aae7ef7`（2026-08-31）起存在于所有 0.4.14 的包。
  现在中间件只改路径、且改成**纯 ASGI**（`BaseHTTPMiddleware` 只接管 http，websocket 会被原样透传，
  将来 WS 挪到 `/api` 下就会静默连不上）。同时补了一条**打包版专属守卫** `scripts/check_api_prefix.py`：
  三平台 stage 之后都跑，带 query 的 http 与 ws 请求都必须命中真实路由（喂旧写法会变红）。
- **登录页与侧栏的 Logo 发糊**：两个位置都拿 `coprexist-icon-192.png`（192×192 位图）撑 56px 的框，
  高分屏或页面放大时浏览器只能把位图放大。改用矢量 `coprexist-icon.svg`（与官网 favicon 同一份双环标记），
  标签页图标也改成「优先 SVG、PNG 兜底」。
- **前端把「200 但不是 JSON」当成功**：`api` 客户端原来静默返回 `{}`，调用方拿到的"数组"变成对象，
  报错落在离现场很远的地方（就是上面那条）。现在明确抛「服务返回了非 JSON 响应（…text/html）：
  接口可能被静态页面兜底接管了」——同类问题下次一眼可见。空 body 仍按 204 语义返回 `{}`。

## [v0.4.14] - 2026-10-26

### ✨ 新增

- **世界页面横竖屏都能玩、能全屏**：给世界 AI 的硬性要求以前只管「320px 窄屏不溢出」，手机横过来（≈844×390 的
  矮视口）没人管，底部操作区/输入框常被裁掉。现在提示词与接口文档把「竖屏横屏都要能玩」列为硬要求（不锁定方向，也不要求单独做横屏版）
  （`@media (orientation: landscape)` + `max-height` 调布局、高度用 `100dvh`），并说明平台支持全屏；
  平台侧配套三处：沉浸页顶栏加**全屏按钮**（Fullscreen API，`frontend/src/utils/fullscreen.ts` 单点封装）、
  沉浸页容器 `h-screen → h-dvh`（100vh 在手机浏览器会把底部压在地址栏下面，横竖屏都中招）、
  世界 iframe 加 `allow="fullscreen"`（世界页面自己也能放全屏按钮——棋盘/游戏类内容全屏后横屏才是完整画面）。
- **世界 AI 的「让居民真的能玩」：原则段 + 技能参考 + 试跑工具**：以前强注入提示词里只有一句
  「别忘了给 AI 居民写 skill」，写什么、怎么写全靠它自己猜；于是世界页面做得再像游戏，居民
  也只能在群里聊天——玩法是列不完的，所以这次写的是**原则**，不是清单：① 能力对等（玩家能做的
  关键动作居民都要有等价能力，否则就是看人玩）② 一个技能 = 一个完整意图（调用次数等于点击数）
  ③ 同一份状态（技能/世界程序/页面读写同一批数据 key，各存一份就是两个世界）④ 规则在服务端
  （回合与结算在技能或 main.py 判定，校验放前端等于让居民自己发牌）⑤ 按身份分层（`types`）。
  `world_chat_service.FORCED_PROMPT_SEGMENTS` 里这一段整体重写；配套《世界 AI 技能参考》
  （`docs/guides/世界AI技能参考.md`，`read_manual doc=world-skill`）给协议手册：manifest 字段、
  permissions 与 ctx 能力对照、沙箱边界（import 白名单/无网络/30s）、骨架示例、自检清单、常见坑。
  新增工具 `run_world_skill`（试跑世界侧技能：与居民同一条沙箱与权限路径）——造物主自己不持有
  世界侧技能，这是它唯一的验证手段，提示词里把「先试跑再颁布」列为收工条件。用例
  `tests/test_world_skill_delivery.py`（4 条：文档枚举与 DOC_DEFS 同源、参考文档可读、试跑失败
  自解释、折叠行文案）。
- **颁布技能不必手写两个文件**：`write_world_skill` 一次调用写全 `manifest.json` + `code.py`，
  写入前用与加载器同一份判定（`validate_manifest` / `validate_skill_code`：名字、权限、
  JSON Schema、import 白名单、`async def run`），写完回读，回「已注册」或缺什么；
  `list_world_skills` 给造物主一份「我到底颁布了什么」，被跳过的目录带原因（旧布局、旧格式、
  缺 `code.py`、名字非法）。`_load_manifest` 拆成带原因的 `_load_manifest_ex`，加载、写入、
  清单三处共用同一判定——44 世界十套技能全灭这种静默失败，现在一眼可查。
- **AI 知识库：看得见、配得动**：AI 以前只能靠对话里零散说的信息，想让它熟悉某个平台/
  项目就得反复灌提示词。现在每个 AI 有自己的知识库（`agent_knowledge` + 文件空间
  `data/agents/{id}/knowledge/`）：AI 详情页新增「知识库」页签，能新增/编辑/预览/删除文档、
  逐条开关（标题 + 一句话摘要 + 正文贴进来，上限 2MB）。索引与「记忆索引」同段注入
  （`ai/llm.py::_build_memory_index`，一起走能力版本链冻结），AI 需要细节时用 `file_read`
  自己打开——标题/摘要进上下文，正文不占；关掉开关只是不进索引、正文还在。用例
  `tests/test_agent_knowledge.py`（3 条：清单与同名不覆盖、开关只影响索引、删除连文件一起删）。

- **知识库接受上传（原来只能粘贴）**：给 AI 喂平台文档，多半是手里已有的 md / txt，让人再打开
  编辑器复制一遍纯属浪费。新增 `POST /agents/{id}/knowledge/upload`（multipart 单文件，标题缺省
  取文件名），详情页面板的「知识库」页签多了「上传文件」（可多选，失败逐份汇总）。上传的字节按
  UTF-8（含 BOM）→ GB18030 依次解码——Windows 中文环境存出来的文本常是后者；解不开的就不是文本
  文件，直接 400 并说清只收文本，不会往它空间里塞二进制。大小上限、同名不覆盖、落文件+落元数据
  仍走 `add_entry` 那一条路径，上传只多一层解码。用例 `tests/test_agent_knowledge.py`（+2 条：
  GB18030 中文文件解得开且标题取文件名、PDF 头与超 2MB 当场拒绝）。

- **知识库文档挪位置 / 改名**：`POST /agents/{id}/knowledge/{kid}/move`（body `{"path": …}`）。
  新位置只写目录（如 `归档`）就保留原文件名；同名不覆盖，自动 `-2`；路径照样过 `_safe_rel`，
  爬不出 `knowledge/`。详情页每行多了「移动」入口（预填当前路径），用例 +1 条。

- **知识库正文回到「文件空间里的普通文件」**：此前 `knowledge_service` 直接往磁盘写，`files` 表里
  没有登记行——AI 的 `file_list` 与存储页都看不见这些文档（`ai_read_file` 有「无元数据也允许读」
  的旧数据兜底，才没当场炸）。现在新增 / 改正文 / 移动 / 删除都交给 `file_service`（新增
  `ai_move_file`，文件与登记行一起挪），既有 23 份文档已补登记，用例 +1 条。

- **世界 skill 拿不到"替谁办事"**：沙箱子进程里只有世界目录与 ctx 能力，调用者是谁却没有传进去——
  登记类技能只能从 args 里猜名字，或者绕道群消息（那会刷屏、也依赖群成员表）。现在 `ctx.caller`
  （`{sender_type, sender_id, agent_id, name, group_id}`，只读、无需声明权限）由 `tools.dispatch` 注入，
  编号口径与群消息 / `world_event_hook.deliver_command` 给世界程序的完全一致（群 AI 的 sender_id 就是它
  的 users.id），沙箱元数据与 `docs/group_world/design/world_skill_design.md` 同步；同一份文档里
  `ctx.data.get()` 的示例误写成了 `await`（ctx 是同步协议代理），一并改正。
- **通知口径多一档 `structural`：插件作者可选「措辞微调不推」**：世界配置里的 `tool_notice` 原来只有
  自动改变量 / 自己写文案 / 不通知三档，而「自动」会连说明文字的重写一起念——一条通知里常常大半是
  措辞。现在加一档 `"structural"`（或 `{"mode": "structural"}`）：**新增 / 移除能力、参数增删改、必填
  变化照发；纯措辞微调不列**；一版里只剩措辞时摘要留空，于是与 `silent` 走同一条「不告知」存储口径
  （不新增投递路径）。谁最清楚改动是「改说法」还是「改调法」——作者。声明解析仍只有 `notice_policy`
  一个入口，返回值从二元组改成 `NoticePolicy(text, notify, structural_only)`；顺带修掉「正文为空仍写
  `[源 vX]` 头」——留个头就等于留了一条空通知，与「摘要空 = 不告知」冲突。作者视角见
  `docs/plugin-dev/world_tools_plugin.md` §5.6，用例 `tests/test_notice_policy.py` 由 6 条增至 9 条。
- **进群视界＝换一条世界专属状态帧：工具只剩这个世界给的那套（沉浸式）**：原来“进世界”只是 AI
  自己调 `enter_world` 压一条帧，帧上不带工具隔离——进去以后「发消息 / 翻记录 / 查群」群聊社交那套
  照旧在，等于在世界里继续做群聊。现在三段都归一处（`services/world/world_frame_service.py`）：
  ① 把世界绑给 AI（`POST /worlds/{id}/bind` 或按类型绑定）就**预建一条沉睡世界帧**（`status=ended`，
  不改变他现在在哪）；② 进门时激活的就是这条帧（帧 id / 通道群跟着本次进门刷新，不叠第二帧）；
  ③ 帧激活期间工具 = **基础集**（`enter_world` / `world_command` / `pop_state` / `push_state` /
  `list_states` / `update_self_config`）+ **这个世界当前颁布的技能**，平台其余工具不出现。白名单
  **现算不冻结**（世界后来颁布新技能，下一轮就能用，不会「清单里有、调不动」）；群聊与私信两条
  路径共用同一份闸门，在世界里来群消息也不会把身份切回群会话。世界号只从 `context_ref` 解析
  （`utils/pure/state_stack.world_id_of` 一份口径，`current_context` 同源）。`enter_world` 回报
  “你现在有哪些工具”。用例 `tests/test_world_frame.py`（6 条）。
- **创建页的模型下拉只列「这个账号真能调用的模型」**：原来把十四家供应商的模型平铺，用户能选出
  自己根本调不通的组合（2026-10-19 那条 400 就是从这儿来的）。`GET /agents/models` 改由
  `services/agent/model_catalog.py` 按运行期同一套来源算：有额度 → 平台池 Key（它自己记的清单），
  配了本人 Key → 它的 base_url 对应的供应商预设，最后补一条全局默认；同一地址只算一条，没有模型
  清单的通道（自建中转没登记）不进下拉。前端两个模型下拉共用 `renderModelOptions`，当前值不在
  清单里时补一条「当前通道不支持，会按默认模型回复」，不再显示成空白。管理页池 Key 编辑框新增
  「待选模型（逗号分隔）」与「默认模型」，列表里带一行摘要；「测通」探测到的模型清单顺手落库。
  用例 `tests/test_model_channel.py` 增至 5 条。
- **AI 能自己调尺时间了（`update_ruler_time`）**：`chat_chain_rules.txt:3` 早就写着「可用
  update_ruler_time 自行调整」，但这名字一直只是 `ChatChainManager` 的方法（`ai/chat_chain.py:330`），
  没注册成工具——AI 调不到，永远只能用默认 120 秒。现在进 chat_social 段（active/dnd 可用，10–3600 秒，
  越界钳住，私信里直说「只对群聊有效」）。顺带修了这个方法本身：它走 `_remove_chain` + `register_ai`，
  而 `register_ai` 会把 `last_reply_at` 归零——改一次尺时间就把当前这条聊天链作废、AI 被自己刚做的
  调整立刻唤醒一次；现在把旧值接回去，改尺时间只改「多久算同一条链」。
- **AI 能查平台文档了，三处共用一份**：AI 读的 markdown 收进 `services/docs/library.py`（目录提取、
  关键词命中、截断口径、找不到时报「找过哪些位置」都只有一份）。三个读者：主站 AI 的 `read_manual`
  （新增 `doc` 参数：`manual` 用户手册 / `ai-guide` 创建 AI 参考）、创建助手（`creator_tools` 多一条
  `read_manual`，系统提示词点名「身份 / 关系 / 说话方式 / 边界四层 + 示例 + 不写空话」，写人设前自己查）、
  群视界机器人（世界侧新增 `read_manual`，给 AI 居民写人设、答平台功能时用）。compose 把 `./docs`
  只读挂到 `/app/docs`——文档随代码走，AI 只该查不该改。用例 `tests/test_docs_library.py`（4 条）。
- **长内容有「书签」侧栏了（本页目录 / 正文书签）**：新组件 `OutlineNav`，一份实现两种取条目方式——
  文档页从正文渲染出来的 h1–h4 读标题（id 就是正文那份锚点，不另抄一份清单）；对话日志的正文由渲染方
  按分块报上来（正文是分片补渲染的，DOM 里未必齐）。宽屏常驻右栏、跟着滚动高亮当前条目，窄屏收成右下角
  一个浮起的小按钮、点开是底部抽屉（同一份列表，不另写一套）。四件事：搜条目（标题与正文全文都能命中）、
  回到开头 / 跳到结尾、复制锚点（文档页顺手把地址栏记成这一节）。装在两处：「使用手册」与
  「管理与开发者手册」（66 / 87 条标题，跳到「❓ 帮助」后离容器顶 16px、地址栏变 `#帮助-help`、进度 5%，
  搜「记忆」剩 5 条，「跳到结尾」scrollTop == scrollHeight − clientHeight），以及对话日志正文
  （138 块，条目是「AI 说的话 #24」+ 这段开头几个字，点一条正文自己把块补出来再对齐）。
  滚动容器按最近的 overflow 祖先找（本站页面滚动既不在 window、也不总在 main 上），所以进度、当前条目、
  跳转三者一致。
- **「滚到某一段」改成「滚过去再校准」**：内容会迟到的重排（分片补渲染、字体、图片），点下去那一刻算好的
  绝对位置，到真正滚过去时可能已经差出两三百像素（对话日志实测第一次跳差 237px，得再点一次才准）。
  抽成 `utils/scrollAnchor.ts` 一份：按当前偏差相对滚，等滚动真的停下再看落点，还歪就再校一次；
  现在第一次点就落在 8–9px（文档页 16px）。
- **滚动区有地板了，不会被压成一个点**：`flex-1 min-h-0 overflow-y-auto` 这类滚动区在弹性布局里能被压到
  0 高——滚动条缩成一个点、内容整块看不见（对话日志正文就栽在这上面）。index.css 新增 `.scroll-floor`
  （min-height 10rem），挂到全站 9 处滚动区（日志正文 / 书签列表 / 日志历史列 / 改变量视图 / PageShell /
  创建助手 / 管理台 / DSH 会话列表 / 世界设计页列表），日志面板另外给了 min-h-[18rem]：
  实测把窗口压到 420px 高时正文仍有 214px（不再塌成 0），页面照常滚得到下面。
- **QQ 群首次说话自动建对应 Copree 群**：以前一个 QQ 机器人只有一个默认落点群，不在 `group_map` 里的
  QQ 群全挤进它——3 个 QQ 群只得到 1 个 Copree 群，消息、记忆、成员混在一起（改映射也不搬历史）。
  通道卡片新增「QQ 群首次说话自动建群」（**默认开**）：没单独指定落点的 QQ 群第一次说话时，自动为它建
  一个专属 Copree 群当落点（群名跟随 QQ 群名），并写进同一份 `group_map`——自动建的和人选的落点走同一条
  查表路径，不是第二套机制。规则仍是纯函数一处（`channel_landing.auto_create_wanted`）：默认落点留空
  （只做私聊）、已显式指定落点、没过白名单的群都不建；建群失败退回默认落点群，消息不丢。
- **创建 AI 有助手了（整页流程）**：`/agents/create` 一页走完「继续上一次 / 未完成的创建 / 开始新的」→
  左对话右表单。助手（`services/creator/agent_creator_service.py`）能联网搜索（复用主站 `web_search` 一份实现），
  并用 `set_agent_form` 把名字、提示词、参数与各小项写进表单——**填表是工具调用而不是让它吐 JSON 文本**，
  落库前按字段契约收敛（类型/区间/枚举），脏值进不了表单。花费与群视界机器人**同一个记账口**：
  对话交 `save_conversation_log`（`conversation_type="creator"`、`session_id`=草稿 id）→ `usage_daily`，
  个人 API 用量页可见。一次创建 = 一行 `agent_creation_drafts`（表单快照）+ 那段对话日志，
  所以「未完成的创建」就是草稿列表。设置向导仍用弹窗壳（同一份面板，两种壳），常规入口走整页。
  顺手收掉两处手抄：模型解析抽出 `resolve_chat_model`（世界侧 `resolve_world_chat_model` 改为委托它）、
  凭证解析抽出 `services/agent/llm_credentials.resolve_user_credentials`（世界侧同改委托）。
- **AI 能「进世界」：一个世界一个状态**：`world_command` 以前只认「本次回复所在的群」——浮生在私信里
  调它，拿到的群号是空的，报出来的却是「需要群绑定世界」（用户以为群没绑，实际 09-10 就绑好了）。
  现在多一个 `enter_world`：把 (世界, 通道群) 记成一条状态帧（`type=world`、`context_ref=world:{id}`、
  通道群在帧的 `group_id` 上），同一个世界再进是**复活**同一帧（一个世界一个状态，不叠）；
  命令落到哪个群按「离他最近的事实」认：显式 `group_id` → 候选群里第一个**绑了世界的**（候选按
  新鲜度排：他正说话的那个群在前，`enter_group` 刚进去的群在最前）→ 世界帧上记的通道群。
  不进世界也能用：这几档会自己找到该去哪个群；一个都没有时如实说「你手上没有绑了世界的群」，
  而不是赖「群没绑世界」。状态摘要、日志的状态胶囊都认
  `world` 这一档；闹钟从世界状态唤醒时重建的帧也是 world（以前一律按 dm 重建）。
- **决策技能可以先试跑再存**：新工具 `test_decision_skill` 拿一条样例消息试一条草稿规则（或你已存的规则），
  返回每条规则为什么命中、为什么没命中（`checked[{name,hit,reason,why}]`），以及"会怎么做"：代发什么话、
  要不要叫醒你、脚本会怎么走。默认只回显不执行（`execute=false`，沙箱里 `DRY_RUN=1`），
  不落库、不代发、不产生新一轮——写规则不再靠猜。规则描述同时收成两句口诀：
  「整句才触发」`{"content_clean":"签到"}` 与「提到就触发、且不通知你」（慎用，会误触）。
- **变更通知可以「趁它在干活」喊一声**：工具 / 人格 / 记忆索引变了，正在跑的那一轮现在就能看到一句
  提前量（`shout_change` → 中断缓冲，渲染成一条 system）。**账本那条照旧写**——便签一定贴，喊只是
  顺口一句，所以「这一轮就知道」和「下一次还记得到」同时成立。提前量不落库、不产生新一轮（轮末兜底
  只重排「人说的话」，通知直接丢掉）；自己当轮改的（`store_memory` / `forget_memory` /
  `update_self_config`）在下一轮的通知里只写「已生效」，不再把改前改后念一遍。
- **站内彩色语法出站要变**：彩色是站内渲染的语法（`[blue]…[/blue]` / `<span class="text-red">…</span>`），
  QQ 不认——不处理就是群里冒出一串标签。现在出站按通道能力降级：能发 Markdown 的那条降成 `**加粗**`
  （QQ 的 Markdown 没有颜色），只能发纯文本的那条只脱标签留文字；支持彩色的通道不调它、原样发
  （「支持就不用」由通道自己决定）。文法只有一处（`utils.text.COLOR_TAGS`），前端渲染、三个发送工具的
  描述、出站降级都从它取。
- **AI 知道 QQ 收不到文件**：官方 QQ 机器人没有发送文件的出口，`send_file` 的附件只会留在站内，
  而 AI 收到的是「发送了 N 个文件」。通道声明多一个 `supports_files`（qq-channel / qq-napcat 均 false，
  NapCat 侧同样没实现上传），`channel.files_supported` 是唯一判定：给 AI 的通道规矩里多一句「发不了文件」，
  `send_file` 的结果里也直说「那边收不到，要传内容就把正文写成文字或给链接」。
- **AI 知道自己在 Copree 上**：新增 `prompts/platform_origin.txt`（一句话 + 开源地址
  github.com/Coprexist/copree），拼在核心身份段**管理员覆盖之后**——覆盖是「我的 AI 守什么规矩」的自由，
  而「你从哪来」是平台事实，盖不掉。它落在锁定前缀里，一次性成本、之后吃缓存。
- **决策技能：关键词三态 + id 接口 + 时间接口 + 回复占位**：`run_script` 一直能用 `DECISION_CTX`
  （JSON 环境变量）读到本次事件的 `sender_id` / `sender_name` / `group_id`，但工具描述从没提过——
  AI 只能在脚本里把 sender_id 写死。现在描述里写清这条接口，并补齐关键词口径：全等
  （`content_clean`，@ 令牌先收掉）/ 相似（新内置运算 `similar`，标准库 difflib，默认阈值 0.8）/
  长度（`content_len` + gt/gte/lt/lte），仍统一在一棵 and/or/not 条件树上（决策技能与触发规则共用
  `utils/pure/conditions.py` 一份求值）；所有情景另补公共时间字段 `now`/`today`/`weekday`/`hour`；
  `reply_template` 支持 `{sender_name}` 等占位，零唤醒的固定回复也能叫出对方名字。
- **通知文案由这条源的主人定**：能力变更通知默认给"改变量"，但开发者可以三选一——自动改变量 /
  自己写一句文案 / 不通知（`ensure_source_version` 的 `changelog` 与 `notice` 参数；世界工具源
  写在世界配置 `tool_notice` 里，见插件文档 §5.6）。"不通知"与"起点版本"共用同一条口径——摘要留空 =
  不告知，版本行照写、AI 在解锁点照换新定义，只是不落那条告知；声明写错一律按自动处理并在日志告警。
- **记忆可以改了**：向量记忆原先只有"写"与"读"两个口子——锚错了改不回来、过期的删不掉，只能再存一条，
  越存越乱。现在 `store_memory` 带 `memory_id` 就是改已有的那条（标题/正文/类型/权值/可见范围/锚点，
  只改你传了的；改标题会重算向量，待归档的改过即转正），另加 `forget_memory` 删一条——
  不可逆的事单独一个入口，删的理由落日志。
- **状态帧不再随手丢**：帧分成「全量存储 + 运行集合」两层——`pop_state` / `close_state` 只把帧移出运行集合
  （`ended`），记录留着；只有他表态办完后事（`finish_frame`）或平台代销才真删。容量闸 `agents.frame_capacity`
  （默认 31，AI 可自配）按**最后一次调用**挑最久没用的帧（LLM 调用与决策调用都算），不再按创建时间。
- **帧后事由谁办可以选**（`agents.retire_handover_self`，预设 chat / immersive 关、digital_life 开，AI 可自改）：
  开 = 帧位满了把最久没用的帧挂起待交接，AI 收到清单、处置完调 `finish_frame` 销帧；关 = 平台直接代销，
  只留一条告知。代销的三种来由（挂起积压超底 / 这档不接手 / 会话已消失）都落账本条目，不静默；
  解散群聊的收尾也把该会话的帧按档位一并处置。
- **空焦段告知改走账本**：会话焦段里的会话全走光之后，锚在它身上的记忆在哪儿都召不回——这条事实以前挂在
  每轮重拼的状态摘要里（每轮全价），现在与便签/能力变更通知同一出口落成一次性条目，条件还在就下段上下文重新提醒。
- **能力版本按状态记账**：`capability_versions` 加 `scope`（写入必填，`*` = 全部状态），known / effective 进度键
  从「源」改成「{状态}|{源}」，于是某个会话 compact 只换它自己的前缀字节，别的会话不受影响。
- **控制台「用量分析」看得到全站缓存命中率**：原先这页只有 token 消耗，命中率得自己拿 cached 除一遍。
  现在汇总卡片多一项命中率，全站每日曲线叠一条命中率（走右轴，与 token 差几个数量级），按用户展开的
  每个 AI 也带自己的命中率。口径定死为 `cached_tokens / prompt_tokens`（cached 是 prompt 的子集），
  实现收在 `app/utils/pure/cache_stats.py`，世界用量、对话用量、控制台三处都从它取数。
- **通道群名看得见、可以跟着通道走**：QQ 机器人收到的消息里只有群 openid，所以一个 AI 接两个 QQ 群时，
  两个落点群都叫「<AI 名> 的群」，界面和 AI 都只能靠 id 分辨。现在通道在**每天第一条群消息**时问一次
  「获取群基本信息」（群名/群简介/群分类/群标签/群人数），落进内存缓存：通道卡片显示真名与人数，
  群设置里多一个「群名跟随渠道」开关（只对被通道接着的群显示）——打开后群名由通道维护，渠道侧改名就对齐；
  手动改群名视为收回所有权，开关自动关掉。通道说明里也会带上真名与人数，AI 才知道自己在哪个群。
- **群简介**：群一直只有公告，没有「一句话介绍这个群」的地方（资料卡那句「空空如也」无处可填）。新增
  `groups.bio`：群主/管理员在群设置里写，资料卡显示；群设置的「刷新」会把通道侧的群简介（QQ 群的群简介）
  一起拉过来（非空才覆盖），群名同理——手动同步＝现在就按通道那边的来，跟随开关只管以后要不要自动跟。
- **群资料卡与群设置的「同步通道信息」**：群资料卡打开时拉一次群详情，显示通道那边这个群的真名、人数、
  简介/分类/标签；群设置里（群主/管理员）多一个同步按钮（`POST /groups/{id}/channel/refresh`），现拉一次、
  打开的群顺手对齐群名，拉不到也有话说。
- **落点规则收成一处**：`parse_group_map` / `landing_group` / `serves_group` 搬进
  `app/utils/pure/channel_landing.py`——插件落消息、平台判断「这个群接没接通道」用同一份，不再各写一遍。
- **计划与闹钟进上下文（计划板，后端开关默认关）**：AI 过去看不见自己排的计划——`agent_workspace.plan/todo`
  从不注入，闹钟只有它自己想起来调 `list_alarms` 才看得见。现在每个状态下「排了什么、哪些排给了别的状态、
  哪些已经执行过」会作为一块计划板投进上下文：账本条目 `kind=plan`，落在当轮新消息之前，键是**会话**
  （`plan:<context_ref>`，不用帧 id——帧会被 pop/重建）。变没变比**渲染文本**，所以同一版只投一次、
  改过只重投一份新板；写入侧（`set/update/cancel/fire_alarm`）一行没动。
- **闹钟绑状态**：闹钟行记住 `frame_id`（该唤醒谁）与 `origin_context_ref`（谁拉起的）；唤醒时先按帧把状态
  恢复回去（帧还在栈里就回跳，已被 pop 就重建同型帧并沿用原 id），再告诉它「你被 #几 这条闹钟唤醒了、
  当初写的是什么」——叫醒的是那个状态下的他，任务描述里的上下文才成立。
- 开关 `plan_injection_enabled`：三档预设 chat 关 / immersive 关 / digital_life 开，存量 AI 一律关
  （迁移里 `server_default=false`）。前端开关与三语文案待定。

### 🐛 修复

- **Windows 桌面版打开首页是状态 JSON 而不是页面**：启动器打开 `127.0.0.1:8000` 看到的是
  `{"service":"AI群聊社交网络","version":"0.4.14","status":"running"}`。桌面版由后端自己托管
  `frontend/dist`，而替换根路由时只改了 `route.endpoint`——Starlette 在 `Route.__init__` 里就用
  `request_response(endpoint)` 建好了处理闭包，事后改字段不会重建，`GET /` 始终走后端自带的状态接口；
  `/login` 等路径走 catch-all 所以正常，看起来像「只有首页坏」。改为替换整条路由对象
  （发布仓库 `server_core.py`）。
- **Windows 桌面版 browser 插件不可用**：`browser_service` 把浏览器可执行文件写死 `/usr/bin/chromium`、
  PID 文件写死 `/tmp`、收尾用 `pkill`，Windows 上启动日志必然出现「Chromium 未安装」并让插件启动失败。
  改为按平台查找 Chrome / Chromium / Edge（Windows 用系统自带 Edge 兜底，也可用 `CHROMIUM_BIN` /
  `CHROME_BIN` 覆盖），PID 文件落到系统临时目录，仅 Linux 拉起 D-Bus 与做全局进程清理；headless 参数
  换成 `--headless=new` 并显式指定临时 `user-data-dir`（Chrome 136 起禁止用默认数据目录开 CDP 端口）。
- **Windows 上服务起不来：维护标记目录默认写死 `/tmp`**：`maintenance_dir` 默认 `/tmp`，Windows 没有这个目录，
  `os.path.join` 还会拼出 `/tmp\maintenance_startup`，lifespan 一写标记就 `FileNotFoundError`，整个进程启动失败。
  现在默认跟着数据目录走（`<data_dir>/maintenance`，显式 `MAINTENANCE_DIR` 仍然优先），`_set_marker` 写前
  `makedirs`，任何平台首次启动都不会因为目录不存在崩。（issue #3 的第三条栈）
- **等数据库超时只说"未就绪"，把根因吞掉**：`wait_for_db` 的 `except` 里不留任何异常信息，30s 后抛一句
  「数据库在 30s 内未就绪」，认证失败、连接被重置、缺扩展全都无从判断。现在首次失败就打印异常类型与脱敏后的
  DSN（`config.mask_dsn`），超时错误带最后一条异常并保留异常链。（issue #4）
- **脱离 Docker 起前端，四个代理一律 `ENOTFOUND backend`**：dev server 的代理目标硬编码成 compose 服务名
  `http://backend:8000`，看着像后端没启动。改为读 `VITE_PROXY_TARGET`，默认值不变。
- **桌面安装包三个产物全部双击即退（发布仓库）**：入口 `run_packaged.py` 首行 `from gui import AIsChatGUI`，
  而三个平台的拷贝清单只拷了 `gui_app`、从没拷过兼容入口 `gui.py`，于是 v0.4.1 的 exe / dmg / tar.gz 都报
  `ModuleNotFoundError: No module named 'gui'`。发布仓库改用 `scripts/stage.sh` 统一清单并当场校验
  `gui` / `gui_app` / `server_core` 能否解析，漏文件就地失败。
- **审计日志清理从来没跑通过**：`postgres_backend.cleanup` 在 DELETE 上链了 `.limit()`——
  SQLAlchemy 的 `Delete` 没这个方法（PostgreSQL 原生也不支持 `DELETE ... LIMIT`），于是 bootstrap
  的清理循环每 5 分钟一条 `AttributeError: 'Delete' object has no attribute 'limit'`，审计表只长不缩。
  现在分批改成「先挑 id 子查询、再按 id 删」，每批提交一次（表再大也不攒成一个巨型事务），
  传入的 ISO 串在入口转成 `datetime`（asyncpg 不做隐式转换）。
  另钉一条用例 `tests/test_audit_cleanup.py`：过期记录删得掉、保留期内不许动、换新连接查得到结果（证明真提交了）。
  线上现有 68 条超过 90 天保留期的记录，按设计会在 03:00 的定时清理里被删。
- **运行模式是整个世界一个、刷新就回到默认**：把某个对话切到「自动」后，新开一场对话、或刷新页面，
  模式就跟着变——同一世界里随手问和大改只能互相将就。现在模式**跟着会话走**：记在
  `config.sessions[<sid>].ai_mode`，切会话 / 新对话 / 刷新页面读的都是这一场自己的值
  （`get_mode(world, session_id)` 是唯一读取口、`set_mode` 是唯一写入口；该会话没选过时回退世界级
  `config.ai_mode`）。**默认档改为「计划」**：打开页面即计划，动手前先出计划过目（21 个没设置过的世界
  一并生效；4 个显式设过的世界保留原值，直到用户重新选择）。前端切模式带 `session_id` 一起送，
  切/新建会话的载荷里带回这一场自己的 `ai_mode`，刷新时由 `/chat/status` 带回。
  用例 `tests/test_world_ai_guardrails.py::test_mode_follows_each_conversation`。
- **计划弹窗只能整份通过**：用户只想做其中几件事时，弹窗里没有地方表达，AI 重新提交计划只能从
  一句自由文本里猜「哪几条过了」。现在 `present_plan` 可以带 `items`（AI 自己分条），弹窗里
  「**同意**」仍是整份通过（一步结束，不多点一次），另有「只做其中几条」展开勾选——提交时把勾选下标
  随回执送后端（`ApprovalRequest.approved_items`），工具结果给出 `approved_items` / `skipped_items`
  两张单子，没勾的条目 AI 一条都不许做。没带 `items` 的审批（下载/删除确认）与旧前端行为完全不变；
  一条都没勾却提交 = 按不通过处理，不会悄悄变成「全部通过」。用例
  `tests/test_world_ai_guardrails.py::test_only_picked_items_are_approved` 等 5 条覆盖
  整份通过 / 部分通过 / 一条没勾 / 条目裁长封顶。
- **世界 AI 做页面时踩到的四处工具摩擦力**（它自己列的清单，逐条钉了用例
  `tests/test_world_file_tool_ergonomics.py`）：
  ① `file_edit` 的 `str_replace` 只判定「有几处匹配」，两行只差两个空格缩进时直接打回，它只能往上贴更多上下文——
  现在报错列出**每处所在行号**，并支持 `occurrence`（第 N 处 / 0 = 全部替换；主站同款工具一并声明，编辑核心本就共用）；
  ② 改动摘要从「首处改动及后文摘录」换成**带行号的 −/+**（`diff` 字段）：验收看的是换了什么，删掉一行时摘录根本看不出删了什么；
  ③ `file_grep` 把 JS 写法的 `\x{1F300}` 当普通子串静默搜，搜 emoji 得到 0 命中——它差点据此断定「世界里本来没有 emoji」。
  现在 `\x{...}` 码点转义归一成 `\uXXXX / \U0001F300` 再编译（真实世界里 🪙/🎒/⛏ 这类都能搜到），
  确实编译不成正则时才退子串，且结果里带 `pattern_fallback` + 说明；
  ④ `file_list` 文件超量时把根目录藏成 `"(根目录)": 3`，`index.html`/`main.py` 只能靠 grep 反推——现在恒列 `root_files`。
  另加一条它要的静态检查：`file_write`/`file_edit` 写 `.js` 时核对世界自己命名空间（`window.UI = {...}`）的键表与各处调用，
  `UI.emptyBox` 这类导出名/调用名对不上当场回 `warnings`（**只提示不拦**；展开、计算键、`Object.assign`/`defineProperty`
  这类判不准的一律不下结论——17 个真实世界跑下来零误报）。
- **世界 AI 的收尾清单还在支它去找 world_push**：清单①写「本地镜像改完要 world_push 同步回世界」，与
  同一份提示词里【文件即权威副本】（「没有推送这一步，不要去找 world_push」）正面打架——它照做过，
  白烧一轮。现在①只说「落盘即生效」；预算段补上收尾两步怎么记账（`manage_records` 与查证记读取账、
  `run_world_code` 真跑的自检算 1 轮改动），并明确建议动手前留 2 轮给收尾。
- **绑定入口里，AI 拿到的是群类型的列表**：`group_types.json` 一份清单同时供给群聊与 AI，
  `GET /worlds/{id}/group-types` 只按 `entity_type` 换计数、不换列表，于是 AI 侧原样列出群类型——
  群场景的词（决斗公会）和关系词（宿敌）就这么出现在"选择 AI 类型"里。现在每个类型带 `applies_to`
  （`group` 群聊类型 / `ai` AI 角色 / `both` 两者；旧数据没有该字段按群聊类型，历史上它只有这一个含义），
  列表按入口过滤、绑定接口同样校验（选错回「是群聊类型，不能用来绑定 AI 入口」，不靠前端藏起来）；
  `entity_type` 不传即全部（管理页一次看全两类），返回形状恒定（群/AI 两侧占用永远都给），
  卡片标出适用对象、AI 角色不显示助手模板，新建时先选适用对象。
  命名口径一并收紧：AI 角色是**结构身份**（玩家/NPC/裁判/店员，由世界自己定），决定这个身份拿到哪些 skill
  （`skill.types` 与之对齐）；头衔与关系（宿敌/挚友/首席）不是角色——写进群视界机器人提示词与
  `get_group_types`/`update_group_types` 的描述，设计文档 §8.5 同步。用例 `tests/test_world_entry_types.py`（5 条：
  旧数据归属、两侧列表与恒定形状、服务端拒绝、保存落字段、提示词与工具口径）。
- **知识库面板的输入框一片白底**：面板用了并不存在的 `.input` 类，而全站表单控件的唯一来源是
  `.field`（多行 `textarea.field`），于是标题/说明/正文三个框都是浏览器原生样式。顺手把面板的三个
  弹窗统一换成 `Modal`（标题栏、ESC、点遮罩关闭都由它提供，不再手写遮罩+卡片），并把 9 处手抄的
  文件大小格式化收敛到 `utils/format.formatFileSize`（补上 GB 档）。
- **配置保存后「热更新没生效」**：`app_config_service._refresh_settings` 以前是「新造一份
  `Settings()` 再替换 `app.config.settings`」——全仓几十处 `from app.config import settings`
  拿到的是旧对象的引用，DB 覆盖写进去了、界面显示已保存，正在跑的进程里这些模块读的还是旧值，
  只有重启才生效。现在改为按新快照**就地**刷字段，引用不变、值全更新。全量测试里
  `test_avatar_cleanup` 的偶发失败就是它的症状：前一个用例存过配置组，清理接口读到旧的
  `avatars_dir`，扫了默认目录所以「一个都没清」。
- **知识库改完，AI 被告知“你自己刚改的”**：`knowledge_service` 把界面上的改动也打了 `mark_self_change`
  标记，于是下一次能力变更通知会把“知识库索引更新”说成它自己改的——它其实没动过。现在去掉这个标记，
  版本链照常发正式变更通知。同一批收掉几处重复：`AI_TYPES` 成为创建与更新的唯一类型清单（创建路径
  此前不校验，拼错的类型能直接进库）、知识库请求模型归位 `schemas/agent.py`、前端页签由 `TABS.map`
  生成（不再手抄两遍）、skill 的 ctx 只建一个协议代理、删掉两处改动后留下的未用导入。
- **设置面板里几项开关“保存了但没生效”**：`PUT /agents/{id}/config` 的请求 schema 少了
  `ai_type`、`is_ai_editable`、`discoverable`、`api_credit_cost`、`is_paused`——Pydantic 默认丢弃
  未知字段，于是 AI 类型（记忆隔离粒度 / 能否加群）、可自改、可发现这些在界面上改了、库里没变；
  `update_agent_config` 也没有 `ai_type` 分支。现在字段进了 schema，类型只接受
  `general|semi_general|resonance`（拼错直接 400），另外三个一起落库。用例
  `tests/test_agent_config_update.py`（2 条：一个 PUT 全落地、非法类型被拒）。
- **切换预设档位一点就崩**：`apply_config_profile` 依赖的 `_PRESET_ORDER` / `_STRONG_*` /
  `_INDEPENDENT_PARAMS` 早已搬进 `utils/pure/presets.py`，函数里却没跟着导入——升级到
  「数字生命档」（以及任何预览）都会 NameError，界面上这个开关等于不可用；`_INDEPENDENT_PARAMS`
  本身还根本不存在。现在参数表在 `presets.py` 用公开名导出并补上 `INDEPENDENT_PARAMS`，
  方向判断收进 `preset_direction(old, new)`，`agent_service` 只调它们。用例
  `tests/test_agent_presets.py`（2 条：整档升级、预览只读）。
- **群助手在消息里靠"负号"表示身份**：群助手是 `group_assistants` 独立表，消息里却写成
  `sender_type="ai"、sender_id=-ga.id`——负号只是为了在同一个整数列里躲开 users 号段，读的人
  （以及后来写代码的人）都得记住这条隐规则；更糟的是它与 users.id 同号时「群助手 3」和「用户 3」
  分不开。现在改成 `sender_type="assistant"、sender_id=ga.id`：sender_type 就是"这个 id 属于哪张表"，
  与 human/ai 指向 users 是同一套读法；DB 约束同步放宽（`legacy/migration._migrate_message_sender_types`，
  幂等，历史库的两种约束名都清掉重建）。"谁在说话"收进 `display_name.sender_names`（键 =
  `(sender_type, sender_id)`）：群消息列表、会话列表最后一条、导出、世界事件投递、AI 读历史
  （`resolve_speaker_names`）全走它，不再各写一份"按 id 查 users / AI"的取名逻辑；
  `group_delivery.message_view` 对群助手只取名字（它没有头像与在线状态）。发送侧只改
  `group_assistant_service.say_in_group` 一处；群助手的发言也不唤醒 AI 成员（那是世界对群的回话，
  不是有人来找他们，顺带防来回触发）。前端消息气泡对 assistant 头像不弹资料卡（它不在用户/AI 表里）。
  用例 `test_world_group_voice::test_sender_names_reads_assistants_by_type`（群助手 id 与用户同号也认不错），
  其余用例改为断言 assistant 身份。
- **世界在群里说话借的是群主的身份**：`send_group_message`（世界程序与世界 AI 共用的那条路）
  把世界的话记成 `sender_type="human"、sender_id=世界主人`——群里看着像群主在说，更要命的是
  群历史里它就是群主说的话：读这段历史的 AI、导出、记忆检索全都会当成那个人在说，等于世界假扮了他。
  世界 skill 的 `ctx.group.send` 更糟一层：`send_gm_message(db, gid, owner_id, content, sender_type=…,`
  `sender_id=…)` 与位置参数重复、`WorldBinding.group_id` 这个列根本不存在，一调就抛异常。
  现在世界在群里的发言身份统一是**本群群助手**（`group_assistants` 一行，消息里写
  `sender_type="assistant"、sender_id=ga.id`，见上一条）：`services/world/group_assistant_service.say_in_group` 负责
  落库 + 广播，世界工具、受控 API（`POST /world/{id}/api/group/messages`）与世界 skill 三处都只调它。
  类型化绑定的群用它绑定时建的助手（如「残响记录员」）；没有类型的历史绑定在第一次发言时按世界的名字
  补建（幂等，一世界一群一个身份，A 群的话不会记到 B 群的助手头上）。同一批把两处同源查询收成一份：
  `world_service.bound_group_ids`（工具 / 受控 API / skill 都从这里取绑定群，「默认群」不再各排各的）；
  `display_name.sender_names` 负责把助手 id 认成助手名（此前会渲染成一串编号），
  `routers/gm.py` 的取名也改为调它，不再手抄一份 users/agents 的取名规则。用例
  `tests/test_world_group_voice.py`：世界发消息记在助手名下、历史绑定补建且幂等、两个群各用
  各的助手、按类型认人、skill 的 ctx.group.send 同身份。

- **世界帧跟群聊焊死：进世界得先挑一个群，命令也只能借群消息投递**：`enter_world` 曾把
  (世界, 通道群) 记进帧，`world_command` 的实现是「以 AI 名义往群里发一条消息」——于是三件事
  同时出错：①手上没有群就进不去世界（哪怕世界直接绑了这个 AI）；②同一个 AI 从 A 群进、从 B 群进
  会拿到两套技能（`_type_slugs` 拿通道群当类型来源）；③世界在群里的回话 AI 永远收不到——那是一条
  `source="world"` 的群消息，不唤醒任何人，世界帧里也不读群历史，所以它只能看到一句「已交给世界
  程序处理」。现在帧只认世界与自己那一份入场身份（`world_role`，取自绑定：AI 自己的绑定 > 进门
  那个群 > 无），一个世界绑几个群都只有这一条帧；`enter_world` 不再要求群，准入只看「世界绑没绑
  你 / 你所在的群」；命令由 `world_event_hook.deliver_command` 直接投给 `handle(event)`
  （事件形状与群消息同一份，`source="ai"`、无群号，世界的解析器一行不用改），非常驻世界同步拿回
  返回值——那就是世界的回话。`state_stack_service.current_context` 里那层「世界号 / 通道群」扫描
  一并删掉（唯一消费者就是这两处）。用例 `tests/test_world_entry.py` 重写为 7 条，含「命令一件群
  消息都不发」「一个世界从两个群进都是同一条帧」。

- **解锁换完了前缀还要再发一条「变更通知」；老 AI 的工具列表被旧版本钉死**：`compact` 解锁时只推了
  「生效进度」（`cap_effective_versions`），没推「告知进度」（`cap_known_versions`），于是下一轮必补一条
  「v59→v60 已生效、系统提示全文会在下次 compact 时刷新」——而全文恰恰这次刚刷完，通知说的正好是反的。
  两件事现在收进 `mark_prefix_fresh`（`app/services/capability_versioning.py`）：**换新的那一版就算已告知**，
  解锁点（`history/context_unlock.py`）与世界侧的「会话起点对齐」（`world_chat_service.py`）都只调它，不再
  各写一半。同一处还收掉了 `read_progress` 的「回落旧 agent 级扁平键」：它本来只该给告知进度当迁移起点，
  却被生效进度共用，于是老状态的前缀永久停在出土版本（实测浮生的 platform 生效版本停在 v12——v12 只有
  58 个工具、连 `enter_world` 都没有，而平台已到 v60）。现在进度只属于本状态，通知基线统一由
  `notice_baseline`（= max(known, effective)：前缀装的那版也算「看过」）给出；新建 AI / 新建会话 /
  新绑定的源一律首见结清、不补发历史，也不会再在第一轮收到一条描述它眼前内容的通知。
  用例 `tests/test_capability_scope.py` 由 6 条增至 8 条（含「旧扁平 effective 不许钉住老状态」）。

- **世界技能的能力变更通知以前根本没落账本**：拼【本群世界】那段自己 `build_change_notice` +
  `messages.append` + `commit`，那条通知只存在于这一轮请求里，下一轮就没了——AI 继续按旧说法办事，
  正是账本机制当初要修的病（`history/context_sync.py` 的说明写着：以前只 append 进当轮 messages，
  说完就没了）。现在世界源与平台工具走同一个出口：`_collect_injection_events` 统一算、经 `append_events`
  落条目（带 `drop_on_unlock`，解锁即弃）；「哪些世界该通知」也收进 `_bound_world_sources`（与拼
  【本群世界】同一套绑定口径，第一版两边各查一遍还漏了 agent 直接绑定）。用例
  `tests/test_capability_notice_ledger.py`。

- **对话日志的时间早了 8 小时**：库里是裸 UTC（`DateTime` 无 timezone，库时区也是 UTC），接口照原样
  序列化成 `"2026-10-20 09:39:15.314381"`，而日志页用 `fmtDateTime` 里的 `new Date(裸串)` 解析——
  JS 把这种不带时区标记的串当**本地时间**，于是本地 17:39 的一轮显示成 09:39（日期看着没错，时刻全错）。
  现在 `utils/time.ts` 统一：字符串入参走后端口径 `parseServerDate`（带时刻的裸串按 UTC；只补日期的
  裸串不动，补了会 Invalid Date），`Date`/毫秒数仍按 JS 原生。顺带修好同一类错位的四处：管理台
  「对话日志」总览、系统日志（`executed_at`）、AI 详情页的记忆时间、创建历史时间。
- **对话日志页面停在打开那一刻，新的一轮落库了也看不到**：列表只在挂载时拉一次，而日志是**每轮收尾**
  才落库（聊天页的消息是边说边出现，两边天然差一轮）。2026-10-20 浮生↔若梦在私信里跑了几轮，两侧各
  3 条日志都记全了；浮生的页面 09:38:32 打开、他 09:38:47 切到若梦的页面，浮生的第一条 DM 日志
  09:38:48.792 才落库——差的那一秒，正好是切页那一刻。现在页面可见时每 60s 静默拉一次、切回前台补一次
  （后台标签页不发请求；新开页面本来就即时拉）；拉回来的 id 序列没变就沿用旧列表，连重渲染都不发生——
  探针实测：数据没变时 DOM 变动 0 处（列表不闪），只有真多了几轮才换一次内容。
- **群 AI 发不出世界命令（「你不是该群成员，无法发送消息」）**：群「CoExisten」(#59) 里 AI
  「浮生（人物志1）」普通聊天一切正常，调 `world_command` 却每次都被成员校验挡回来，它于是
  以为自己"没被登记进世界成员名单"，连着几条消息让群主去拉人——实际它一直在群里
  （`group_members` 有记录，世界 #45 也绑着群 59）。根因是同一个 AI 的两个编号：v2.0.0 起
  消息与成员表存的都是 users.id，而 `world_command` 把工具拿到的 agents.id（25）原样当
  sender_id 传下去，发送侧的 `is_group_member` 按 25 查不到 41 那条记录（`chat/gm.py:404`）。
  `send_gm`/`send_file`/`cross_post` 三个工具都自己换算了，只有它没换。现在换算收成一份
  `chat/gm.py: ai_sender_id`，`world_command` 与 `send_gm` 共用；成员判定只认 users.id，
  不许下游"猜"是哪套编号（线上 20 条 AI 成员记录的 member_id 恰好也是另一个 agent 的 id，
  猜错就把消息记到别的 AI 名下）——`is_member_of_group` 里那段猜编号的逻辑一并删掉，转调
  `is_group_member`。发送被拒时日志补上 group_id / sender_type / sender_id（上一轮排查
  只有一句"你不是该群成员"，分不清是没进群还是编号传错）。用例 `tests/test_ai_sender_identity.py`（4 条）。
- **「连不上模型」这件事不再让人摸不着头脑**：设置页的「模型服务地址」原来只有一句
  "需兼容 OpenAI 接口格式"，新手照样会把自己电脑上跑的中转（`http://localhost:8888`）填进去——
  服务器访问不到，AI 一句话都发不出来，界面上什么提示都没有。现在：输入框下一句把"这一栏是什么、
  不填会怎样"说清（不填 = 走平台通道），填了本机/局域网地址当场红字提醒（`utils/apiBaseUrl.ts`，
  只提示不拦）；「测试连接」失败时把原因显示出来（原来只给一个红叉），后端在连不上且目标确实是
  内网地址时直接追加一句「localhost 指的是你的电脑，服务器访问不到」。用户手册 §1.3 重写成
  表格 + 三个真踩过的坑（本机地址 / 地址带接口路径 / 模型与通道不匹配），§12「AI 不回消息」
  改成按"通道通不通 → 模型对不对 → AI 肯不肯说话"的顺序自查。
- **池 Key 只记地址不记模型，模型名选错就每轮 400，用户那边什么都看不到**：模型名来自 AI 自己的
  `chat_model`（`utils/pure/prompting.py:14 resolve_model`），地址来自凭证解析的四层优先链
  （`ai/executor.py` 的 `_get_api_config`），两条路互不相干。用户 164 从创建页的供应商分组里选了
  预置表里真实存在的 xAI「Grok 4.6」，凭证却落到 DeepSeek 的池 Key 上，于是每轮都是
  `400 The supported API model names are deepseek-flash, deepseek-v4-pro, but you passed grok-4.6`；
  这个错误只写进 AI 自己的账本（`_seal_aborted`），会话里一条都看不到——8 条私信全部无输出，
  用户只能反复发「在吗」。
  现在 `api_key_pool` 自己记「请求位置 + 待选模型」：新增 `models` / `default_model`（迁移 0089），
  管理页「测通」顺手把探测到的模型清单落库（供应商说了算，不猜）；凭证解析把它们装进
  `provider_info`，与自带 Key 按 base_url 匹配到的供应商预设共用同一份组装函数
  `provider_config.channel_provider_info`；`resolve_model` 在通道给得出清单时把 AI 自选收敛到通道
  默认并打一条 warning。清单为空 = 不约束模型名（没登记的自建中转照旧能用）。
  已有池 Key 已探测写入 `['deepseek-flash','deepseek-v4-pro']`、默认 `deepseek-flash`。
  用例 `tests/test_model_channel.py`（4 条）。
- **工具轮用满时创建助手还是「失忆」**：轮次用尽那一刻直接 `break`，最后一个工具轮的正文
  没进快照，存档以一条 `tool` 结果结尾——下一轮重放出来又是一串没有回答的提问。草稿 16 实测：
  16:05 那轮查了 6 轮 PRTS 与文档、最后只落了 `已写入 preset、sub`，人设一个字没写，用户也没
  看到任何说明。现在额度外白送一轮、且这一轮不递工具（`tools` 整键省掉，OpenAI 兼容口径要求
  minItems=1），模型只能把话说完，快照必定以 assistant 结尾；用满轮次也如实提示用户。
  同时把 `MAX_TOOL_ROUNDS` 从 6 提到 12：一次人设要「查原设 ×N + 查写法 + 分几批写表单」，
  6 轮必卡（单轮最多 13 次模型调用）。
- **查文档的多词关键词整串去比，白烧两轮**：模型写 `keyword="人设 四层结构"`，文档里没有这一整串，
  于是 16:05 那轮连查两次都回「没有」，每次都要再花一轮看目录。现在 `library.read` 先拆词再按
  命中词数排序（「四层结构」能命中就命中），一个都不中时顺手把目录带上——不让模型为了看一眼
  目录再花一轮。
- **创建助手记不住自己刚说过的话**：一轮的收尾回复只写进了 SSE 流和 `text_out`，没追加回
  `messages`，存档里就只剩一串没有回答的 user 消息；下一轮 `load_transcript` 重放时，它看不到
  「刚才那个答案是它自己说的」（草稿 16 第二轮因此答「我这边没有上一轮或者更早聊天的记录」，
  还把同一份文档又查了一遍）。现在收尾正文进快照；重放也不再丢掉「先回一句人话再调工具」的
  那段正文。顺带把工具轮的执行结果一起带上（原来只重放正文）：最近两轮的工具轮整组重放
  （`assistant(tool_calls)` + 它的 `tool` 回复，一条都不能少，否则悬空 `tool_call_id` 会被 API
  直接 400），单条结果截到 800 字并注明截断，更早的轮次只留助手说出口的话——不然几千字的文档
  片段每轮都要再付一次 token。`HISTORY_KEEP` 改成按组算，且当前这一轮整轮保留（切掉用户刚问的
  那句就成了盲答）。用例 `tests/test_creator_memory.py`（3 条）。
- **创建助手把采样参数全填到上限，建出来的 AI 第一句话就是字串**：字段说明只写了"范围 0~2"，
  助手照着"数字生命档、更放开一点"的理解，把 temperature/topP/presencePenalty/frequencyPenalty
  全填到 2 / 1 / 2 / 2（草稿 15「陈屿」的 form 就是这么存的），于是它开口就是
  「打这么长的东西是真撑着问……不像他嘴上讲对会给你单独单看啊谢谢」。根因不是模型变傻：温度 2 是
  分布尾部，两个惩罚 2 会强迫模型回避刚出现过的词，词越换越不相干。现在参数事实收进
  `utils/pure/model_params.py`（管什么 / API 区间 / **安全区间** / 拉满的后果），三处共用一份：
  创建助手的字段说明与 `clean_fields` 收敛、`update_self_config` 越界收敛并如实告知改成什么、
  《创建 AI 参考》新增「5.4 采样参数：四个值只管怎么挑词，别拉满」（含 DeepSeek 官方的场景建议值）。
  用例 `tests/test_model_params.py`（4 条）。陈屿的四个值已按数字生命档恢复为 0.95 / 0.95 / 0.6 / 0.6。
  温度上限取 **1.5** 而不是 1.3：那是官方给创意写作/诗歌的建议值（默认 1.0、通用对话 1.3），
  再往上就没有场景依据了——所以 2.0 仍然会被拉回，1.3~1.5 留给角色扮演，文档里写明这条线。
- **私信连发两条只回一条**：AI 正忙时到达的第二条私信会被注入它的中断缓冲（`response_worker.py:1145`），
  而这时它往往已经过了本轮最后一次注入点；群聊侧一直有轮末重排兜底（`_requeue_leftover_interrupts`），
  私信侧只有注入、没有重排，于是那条消息再也没人叫。2026-10-18 会话 1_163 实测：09:40:45「你好」回了，
  09:40:52「你是AI吗」、09:41:21「打这么久的字？？」两条都没触发（`llm_call_count` 4 次只对应两轮）。
  现在 `_process_dm_event` 在轮末 finally 里按会话重排（`_requeue_leftover_dm_interrupts`，只捞本会话、
  带原 `message_id`），与群聊同一套口径。
- **模型只说了人话时，消息会凭空消失（或者憋成乱码）**：AI 偶尔整轮只返回文字、不调 `send_gm/send_dm`
  （`intent` 解析失败）。旧逻辑最多注入 10 次 `system_reminder` 要它改用工具重说：每一遍都是整段上下文
  重跑（1_163 实测 prompt 23212 token），而且第 2、3 遍输出已经退化成胡话，最后发出去的是一段乱码。
  现在提醒只发一次；仍然只说话就**不替它发**，而是把「这段没发出去的话 + 平台当时的提醒」写进账本
  （`utils/pure/history.unsent_text_entry`，kind=note、只活到解锁），下一轮它自己看得到、自己补发。
  为什么不代发：正文里可能是它给自己记的过程，也可能是准备发给另一个会话的话——平台分不清"这句
  是给谁的"，代发就是替它说错人（思考走 `reasoning_content`，从来不在这条路径上）。
  用例 `tests/test_plain_reply_fallback.py`（3 条，含一条源码级守卫：代发路径不许被加回来）。
- **新建的 AI / 新建的会话第一轮要把整条能力变更历史念一遍**：`build_change_notice` 把"本状态还没有
  进度记录"当成 known=0（`services/capability_versioning.py:574` 的 `or 0`），于是 v1→vN 的 changelog
  全部命中注入条件。实测库里 platform 源已到 v57、changelog 合计 8.0k 字，新建 AI 首轮的通知
  **8236 字**（≈5k token）；每新开一个会话状态都会再来一遍——前缀本来就是 latest 的内容，念的全是旧账。
  现在 `known is None`（首见）只把 known 结清到 latest、不注入内容，增量注入只在"本状态确有已知进度
  且落后"时发生：同一实测位置，首轮 0 字，落后一个版本的一轮 659 字。设计与用例同步：
  `docs/dev/capability_lazy_loading.md`「变更流程」，`tests/test_capability_scope.py::test_first_sight_settles_silently`。
- **主站 AI 的 `read_manual` 在这套部署里一直是坏的**：路径硬编码 `/copree/docs/guides/用户手册.md`
  （`tools/chat_social/read_manual.py:10`），而 compose 只挂了 `data` 与 `backend`，容器里没有
  `/copree`——每次调用都返回「手册文件不存在」，AI 想问平台功能问不到，只能凭记忆答。现在文档根按
  `COPREE_DOCS_DIR` → `/app/docs` → `/copree/docs` → 源码同级 `../docs` 依次解析，compose 补上
  `./docs:/app/docs:ro`；找不到时报错列出找过的位置，而不是只说「不存在」。
- **AI↔AI 的私信只有一方留下对话日志**：触发管道把 human→AI 的「对话权限」判定也套到了 AI 发信人
  身上（`routers/dm.py:456`）——收信方是「不允许他人对话 + 只收自带 Key」时，会去问**发信人**有没有
  自有 Key，而 AI 用户的 `users.api_key_encrypted` 恒为空（Key 存在 `agents.api_key_encrypted`），
  `own_key` 分支对 AI 发信人永远不成立，事件连回复队列都进不去。41_116（若梦↔浮生）就是这样：
  5 条私信、若梦被唤醒 2 次（`app.log.3:69060`、`:69360`）、浮生 0 次，于是同一段对话只在若梦的
  日志里有一张 2 条请求的卡片。现在按文档 `docs/dev/ai_ai_dm_quota.md:34-36` 分流：**AI 发信人只受
  AI↔AI 双向限额**（接收方那一轮记接收方创建者的账），`allow_others_chat` / `disallow_mode=own_key` /
  余额那套只管 human→AI。同函数另两处：限额从「先扣后判」挪到确定交给 worker 之后（被权限 / 余额 /
  限额拒掉的轮次不再计数——浮生的 `receive` 曾被白扣 3 次）；被限额拦下时补记会话帧，兑现文档里
  「超配额不触发也建帧，AI 下次知道有人找过」。回归用例 `tests/test_dm_ai_trigger.py`（3 条）。
- **系统私信提示从来没发出去过**：`_send_system_dm_notice` / `_notify_owner_quota_exhausted` 都往
  `send_dm_message` 传了一个不存在的 `sender_type=` 形参 → `TypeError` 被 `except: pass` 吞掉；
  就算去掉参数也会被成员校验（`chat/dm.py:383`）拦下，因为系统身份不属于会话任何一端。现在系统身份
  （`sender_id=0`）放行成员校验、按 `message_type="system"` 落库、失败改成告警。证据：全库 102 条
  系统私信全部落在 `0_*` 会话（那几段系统身份本来就是成员），其余会话里一条都没有。
- **手机端创建 AI：助手面板把「输入框 + 发送键」压在表单字段上**：窄屏给助手面板钉了 `h-[38%]`，
  它的内容下限却是「标题 16 + 列表 `scroll-floor` 160 + 输入行 58」——柔不过这个下限，多出来的部分
  没有裁剪，直接从面板底边漏出去，盖住下面「AI 名称」输入框和「系统提示词」标签。软键盘一弹更糟
  （布局视口只剩 430px 时面板被算成 111.7px，输入行底边 314、面板底 175.7，溢出 138.3px）。
  现在窄屏不再分栏：助手上、表单下，一路排在**整页滚动**里（`CreateAgentPanel.tsx:361`），
  助手列表封顶 `38vh` 自己滚（`CreationAssistantPanel.tsx:129`，所以也不挂 `scroll-floor`——
  它是封顶列表，压不扁，而那 160px 下限会把一屏钉死在对话区），宽屏左助手右表单照旧
  （表单列 `CreateAgentPanel.tsx:369` 自己滚）。headless 实测 390×844：面板 269 → 122.5（= 内容高），
  输入行底 173.5 对面板底 186.5（差 13 是 `pb-3`），表单从 202.5 起、无一处重叠；视口压到 430 后
  仍是 −13（溢出 138.3 → 0），整页 scrollHeight 1066 可滚。
- **422 的字段校验错误把整页渲染崩了（创建 AI 发完消息白屏）**：后端 `main.py:55` 把校验错误收敛成
  `[{loc, msg, type}]` 放在 `detail` 里，而 `creationApi` 把 `detail` 原样当错误文案塞进 state、
  再 `{error}` 交给 JSX——数组里每一项都是对象，React 直接抛
  「Objects are not valid as a React child (found: object with keys {loc, msg, type})」，`#root` 整棵
  卸载（生产日志里对应 `POST /agent-creator/drafts/10/turns → 422`）。这类归一化收进一处：
  `api/client.ts:64` 的 `errorText()` 把「一句话 / 校验错误数组 / 任意对象」压成一句话
  （`loc` 里取字段名，首段 `body` 丢掉），`ApiError` 构造与创建助手那条裸 `fetch` 都过它——
  所有拿 `err.detail` / `err.message` 显示的调用点（配置卡片、维护公告编辑器等）一并安全。
  另外把一轮消息的长度上限对成前后端同一把尺：`MAX_TURN_CHARS`（`creationApi.ts:27`，= 后端
  `TurnRequest.max_length`）挂到输入框 `maxLength` 上。headless 用 422 帧实测：异常 0 条、`#root`
  仍 1 个子节点，面板显示「message: String should have at most 2000 characters」；真实一轮照常流式
  渲染（列表 320.7 = 38vh、输入行 416.7–474.7 在面板 487.7 之内，表单从 503.7 起）。
- **世界设计页左栏的页签指示器：同一个「长度不随缩放」的毛病，而且它根本没画出来过**：那里也是
  「1px 宽的底 + scaleX(页签宽)」的写法（缩放后长度错一档，同页签条那条）；另外它量位置的依赖
  （当前页签 / 未读数 / 折叠）在页面挂载时就求过一次值，而页签行要等世界数据回来才渲染——那一刻
  ref 还是空的，之后没有任何依赖再变，tabIndicator 一直是 null，指示器从头到尾没出现。
  现在位置与长度直接写 px（rect 量分数像素），页签行挂上时再用 callback ref 补量一次。
  headless 实测（DPR 1.25 与 2.4）：指示器 left/width 与选中页签逐像素相同（248 / 24.02），
  底边距容器底 1px（紫线在灰线上方），切到另一个页签后跟着移到 284 / 36.02。
- **状态颜色里「自定义」那格是个方角**：AI 设置弹窗、AI 详情页、我的，三处都是把原生
  `<input type="color">` 直接当圆点用——`rounded-full` 只圆了控件外壳，控件自己那块颜色（它的 swatch）
  还是个方块，于是圆里嵌着一个黑/色方块（设置向导那处早就是「自己画圆 + 笔图标 + 透明取色器」，
  只有它是对的）。现在收成一份 `components/shared/StatusColorPicker.tsx`：预设圆点 + 自定义圆
  （底色 = 当前颜色、中间笔图标表示可点、原生取色器铺满整格且 opacity 0，只负责弹系统面板），
  四处调用点全部改用它；顺带让自定义那格在「当前颜色不在预设里」时自己亮起紫圈
  （以前永远是灰圈，看不出那是当前选中）。headless 实测：自定义那格 24×24、border-radius 9999px、
  overflow hidden、原生控件 opacity 0，截图里是一个填满的圆。其余的 `type="color"`（维护公告编辑器、
  主题自定义）本来就是透明控件 + 自己画的色块，没有这个问题。
- **页签的下划线高度差 6px、缩放后长度还不对**：页签条为了窄屏能横滑用了 overflow-x-auto，
  全局滚动条样式是 5px，这条滚动条把行高撑高了、指示器 bottom-0 落在它上面，于是跟底边那条灰线之间
  空出 6px（「没对到底边」）。更麻烦的是长度：指示器原来是「1px 宽的底 + scaleX(页签宽)」，那 1px 在
  非整数缩放 / 非整数 DPR 下会被按设备像素取整，被它乘出来的长度随之错一档——缩放到某一倍率时紫线就
  比页签长（或短）一截，看着像「长度没跟着缩放」（真机现象）。
  现在：滚动条换成 .no-scrollbar 不画出来（照样能横滑），指示器留在滚动层里跟着内容滚（不再另记
  scrollLeft 补 transform——那份 state 一旦没跟上滚动，整条会错位到页签右边），位置与长度直接写 px
  （用 getBoundingClientRect 量的分数像素，不再乘那个 1px 底），过渡改成 left/width。headless 实测：
  指示器底边到容器底 6px→1px（正好在 1px 灰线上方，两条线都看得见）；左右偏差与宽度偏差 0、与文字
  中心差 0；页签条横滑 0 / 40 / 120px 三个位置偏差仍为 0；DPR 1.25 / 1.5 / 2.5 / 3 下画出来的紫线
  宽度都正好是「页签宽 × DPR」（75 / 90 / 150 / 180 设备像素）。
- **手机上打开对话日志，正文一条都看不见**：日志是「这段状态的历史 + 请求体」两栏，窄屏（lg 以下）
  改成上下叠，可历史那一列是 shrink-0（不许压缩）又没限高 —— 21 条就撑到 1026px，把同一列里的正文
  压成 0 高：请求体明明在 DOM 里，屏幕上只剩「#id 下载…」那一行和图例（真机截图就是这样）。
  headless 实测改前正文容器高 0、文本 0 字，改后高 465、4653 字。现在历史在窄屏横排成一条可滑的带子
  （桌面端仍是 240px 的竖栏，逐条高度不变），正文拿剩下的整块高度；顺带把「改变量」视图在窄屏改成
  一上一下（删在上、增在下）——原来左右并排只剩一格宽，长值会被裁掉。
- **设置向导第 5 步不再自己写一套创建 AI**：新用户初始化到「创建 AI」那一步时，原来是在流程里弹一个
  创建弹窗（同一个面板，但套了另一层壳）。现在这一步只负责把人送到平台的整页创建流程
  /agents/create，创建完按 returnTo 回到这一页；向导里那层壳连同 CreateAgentModal 一起删掉，
  创建逻辑全站只剩一份。配套：/agents/create 在向导完成前也放行（否则点「创建 AI」会被“未完成设置”
  的守卫弹回向导首页）；第 5 步的「已创建」按 /agents 列表判定，不再只是“刚才点过按钮”。
  顺手修掉进度条：连接线原来挂在“圆点+标签”这一列上做垂直居中，比圆心低了 9px（headless 实测
  圆点中心 40、线中心 49）；改成顶部对齐、线框取圆点高度再居中，实测差值 0。颜色也不再硬切：
  已完成一段纯绿，进当前步那段由绿过渡到紫（正对紫圈），出当前步那段由紫过渡到灰，未到的是灰。
  第 5 步按钮下那句“跳过，稍后创建”是个点不动的 <p>（底部本来就有「跳过」），整段删掉，连词条一起。
- **同一个 QQ 人在合并群里成了两个成员**：QQ 按 appid 发 openid，两台机器人看到同一个人是两个地址；
  认亲（同一句话）本来已经把两边接到同一个账号上，可下一条消息进来时 ensure_channel_user 又按
  {openid}@{kind}.bridge 把自己的锚点账号找回来、把绑定覆盖回去 —— 于是 external_identities.user_id
  每来一条就在两个账号之间跳，群里出现「两个 AN」，AI 一人一半地跟他说话（真机 2026-10-18 群 #77：
  AN 成了 #92 与 #161）。现在身份行是这一件事的唯一事实：**绑过就以绑定为准**，只有没绑过才建号；
  两边都已经有账号时认亲留**早先那个**当正主，另一个交给 merge_channel_accounts 并过来
  （消息、群成员、静音、私信会话、身份行一起搬，最后删空壳；真人账号一律不并）。
  回归：test_bound_address_does_not_reopen_its_own_anchor、test_identity_stays_bound_after_the_twin_merge、
  test_twin_adoption_merges_the_later_account_into_the_earlier_one。
- **同一句人话在合并群里落两遍**：认亲是"先查后写"，两台机器人并行时都看不见对方尚未提交的那条，
  各落一条（真机：两条一模一样的「怎么两个AI自己吵起来了」，AI 也就答了两遍）。落库前按"摘掉令牌后的
  正文"取一条事务级咨询锁（_serialize_same_text），后到的那台等它提交再扫——"同一句只落一条"才立得住。
- **改名撞车后会把异步会话带崩**：savepoint 回滚会把那一行的 ORM 状态过期，直接在过期对象上改回原名，
  下一次 flush 会去懒加载，被判"意外的 IO"（MissingGreenlet）。先在 except 里 db.refresh 回库里的样子再退出。
- **一台机器人说的话挂着另一台的名进了 QQ 群**：出站"谁来发"原来照**会话归属**判（这条 QQ 消息是哪个实例
  落库的就归谁回），可合并群里那条人话只由先到的那台落一条，另一个 AI 回它时就顺着会话被判给了
  别人的机器人。现在判据收在 `_carrier` 一处：**作者归属优先**——这条是哪个 AI 账号说的就只让接它的
  那台发（不受"这台当下有没有被动凭据"影响，没凭据就如实报"去群里 @ 一次"，不换台顶发）；同一个 AI
  被两台接着时再看会话归属；作者不归任何实例（群里别人的 AI 起的话头）才按会话与凭据选举。
- **@ 到另一个机器人时给它造了个影子账号**：QQ 按 appid 发 openid，A 侧看到的那个名字与它自己的
  账号对不上，旧路当外部人建锚点，群里就多出一个影子账号，AI 看到的 @ 指到假 id 上（真机里被 @ 的
  那台自己都不认）。现在按"昵称一字不差 + 这个成员本身是 AI 账号"两面咬合认到本群那台 AI 的真账号
  （`_mentioned_bot_member`，名单走入口同一份 `resolve_member_ids`，顺带挡掉同名的真人）；认不出来
  不否决，照旧当外部人建锚点——真实 QQ 小号接进来的机器人、别家的机器人都还看得见 @ 了谁。
- **「发不出去」的站内提示改成指数回避**：同一目标的提示间隔原来固定 5 分钟，一直发不出去就一直敲人；
  现在 5 分钟起逐次翻倍，最高 5 天一条（`UNREACHABLE_NOTICE_BASE` / `UNREACHABLE_NOTICE_MAX`），
  哪次真发出去了就清零、下次再失败从 5 分钟重新起算。
- **「发不出去」的提示认人、也认原因**：同一个群可能好几台机器人接着，提示原来不写是谁的，两条一模
  一样等于没说——现在带上 AI 名字；另外「被动回复窗口已过」原来把 "**这条来消息的回复次数用完了**
  （群 5 次）"也算进同一句话（真机上绵绵那台窗口还剩 1 分多钟却报"窗口已过"），现在分开报
  「这条消息的回复次数用完了（一条最多 5 次），等下一条消息再开口」。
- **认机器人时查错了列名**：`_mentioned_bot_member` 查群成员用了 `GroupMember.id`，而这张表是复合
  主键、没有 `id` 列——任何"@ 到另一个机器人"的消息都会在这里抛异常、整条丢掉。改成
  `GroupMember.member_id`（这一批的回归用例当时还没跑过，这次跑出来才发现；`FULL-2` 那条断言也
  与"被 @ 的机器人要看得见"的口径对齐了：只禁自己的唤醒令牌，不再禁全部令牌）。
- **通道锚点账号改名会撞车，还把整条消息带走**：同一个人在每台机器人下各有一个锚点账号（QQ 按
  appid 发 openid，`union_openid` 又常常拿不到——成员接口只对白名单机器人开放），昵称被最早那个
  占着时改名结果必然带 `#N`，而判据是拿它跟**裸昵称**比 → **每条消息都判定"要改名"**，几台机器人
  同时改就撞 `users_username_key`（真机：IntegrityError 把整条入站消息丢掉，那台机器人因此没有被动
  回复凭据，AI 的回话被跳过）。现在：已经是这个名字（或它的 `#N` 写法）就不动；改名查重排除自己那行；
  改名整体放进 savepoint，撞了保留原名并记日志——改名失败不再影响消息本身。
- **被动凭据从"收到消息"那刻就算数**：路由原来在**投递完成之后**才登记，而投递要先拉群信息、认落点
  （有时还要建群），慢一点 AI 已经回完话了 → 那台机器人被判"没有凭据"，回话白丢（真机：插件配置一存
  实例重启、路由清空，紧接着第一条消息就踩中，绵绵与涵吾珑各中过一次）。现在落点能从内存映射算出来
  就先记一次（`_note_route` 一处建表），投递完再覆写补 peer 信息。
- **群设置里的「AI 并发数」改了不生效**：这个字段既不在更新 schema 里、也不在白名单里，PATCH 静默丢掉，
  两个查询响应也不带它 → 面板刷新只能兜底显示默认值（用户实测：改了保存、刷新又成 3）。现在它进了
  schema/白名单、两个响应都回它；运行时那边原来只在第一次建信号量、之后改上限不认（得重启才生效），
  现在上限变了就换一个信号量（正在跑的那几轮不打断）。默认值从 3 改成 **2**，全站只写一处
  （`models/group.DEFAULT_CONCURRENT_AI_LIMIT`：模型列默认、系统设置里的"新建群默认"、运行时兜底都取它），
  迁移 0088 把列默认改成 2，并把库里还是老默认 3 的群一起归 2——这个字段以前根本写不进库，3 不可能是谁选的。
- **通道规矩里把「最多回 5 句」写成硬约束**：原来只陈述窗口（群 5 分钟、同一条消息最多回 5 次），
  读起来像接口说明；现在写成「**对方一条消息你最多只能回 5 句**——省着说，一句能说完就别拆三句」。
- **群里 @ 了另一个机器人，Copree 侧只剩一句光秃秃的话**：`mentions` 里凡 `bot: true` 都被当成"我自己"
  摘掉不补令牌，于是"@ 某机器人 你好"落库成"你好"——谁被 @ 了看不出来。现在只认 `is_you` 是"我自己"，
  别的机器人认到本群那台 AI 的真账号就补它的 `<@!id>`（两边都补，认亲也才认得出是同一条；认法见下条）。
- **合并群里带 @ 的同一句话会落两遍**：认亲（`_twin_message`）原来把**渲染后的字节**拿去 SQL 等值比，
  而两台机器人是**不同的 AI**——被 @ 的那台补的是它自己的唤醒令牌，正文里被 @ 的成员也各自解析成
  各自通道下的 id，字节自然不同，于是同一条 QQ 消息在合并后的群里各落一条、说话人还是两个账号。
  现在比的是"人说的那句话"：摘掉 `<@!id>` 令牌、空白归一再逐字比（`_same_channel_text`，时间窗内
  捞候选逐条比）。既有的"两台同名同 id"用例恰好掩盖了这个洞，新增一条"两台不同 AI + 带 @"的回归用例。
  已知取舍：同一个人 3 秒内发的两条只差 @ 对象的话会被认成同一句。
- **合并群聊：可能同一个群能一键认领，源群自动归档**：通道卡片「最近收到消息的 QQ 群」每行多一列
  「可能是同一个群」+「合并」——判定沿用认领规则（同一个主人的别的机器人把**同名**通道群接在哪个
  Copree 群，跨 app 的群 openid 对不上号，群名是唯一能对上的线索），点一下就落点指过去、这个 AI 也
  搬进去。落点候选同时放宽成「你管理的所有群」（群主/管理员即算），选完平台自动把 AI 加进那个群，
  不必再「先手动拉进群才出现在候选里」。合并的收尾只针对**通道自己建出来的**落点群（新的
  `groups.origin_channel`）：再没有任何通道群指着它才归档（`archived_at`，数据一条不删，列表不再显示）；
  用户自己建的群一律不动。落点读写也收在一处（`channel.attach_landing`）——自动接住、手工选择、合并
  是同一条路，插件那边改成现读配置，改完立刻生效，不用重启实例。
- **@ 的是别的机器人，被叫醒的却是自己**：QQ 全量消息的 `mentions` 每条带 `bot` / `is_you` 两个标记，
  旧判据只看 `bot`——群里有两个机器人时，@ 另一个机器人同样带 `bot: true`，于是这一台以为"我被 @ 了"、
  给那条消息补上唤醒令牌去答话（2026-10-05 真机：@ 一台机器人「你打个招呼？」，答话的却是另一台，
  因为被 @ 的那台的通道没配落点群、群消息本就直接丢掉）。现在只认 `is_you`（`_addressed_to_bot`），
  正文里手打 `@名字` 的兜底不变；回归用例补了「@ 别的机器人不该加唤醒令牌」这一条。
- **一段会话收工之后再收到消息就压不出状态帧**：`ensure_active_frame` 判「栈顶已是本会话」只比了
  `context_ref`、没看 `status`——一段会话 pop 掉之后（帧 `ended`，记录留在数组末尾），它每次再来消息
  都在第一句 return：运行集合一直空着，那几轮既没有状态身份（对话日志全落「无状态」）也没有交接摘要。
  现在两处提前返回都要求「这个帧还在运行中」，回归用例在 `tests/test_frame_lifecycle.py`。
- **对话日志里的群不再显示成 `group:69`**：帧没写 label 时摘要回退打印 `context_ref`，界面就显示编号
  （进群建帧那条路确实没写）。列表与详情统一走 `_state_frame_of_log`（以写入时算好的 `state_key` 列为准，
  详情原本不读列、同一行两页显示不一样），再按会话名批量补成 `群「名字」`——存量与所有建帧路径一起覆盖；
  进群建帧也补上了 label。**无状态的行不动**：那轮本来就没有状态身份，塞个群名会把这件事抹掉。
- **决策四件套归位，schema 只剩一处**：`list/write/delete/test_decision_skill` 的 `segment` 一直是空的，于是它们进不了 AI 系统提示的「技能背包」，管理员侧按段分组也漏掉——AI 只从 function schema 知道有这几个函数，提示词里从来没提过。现在四个插件都归 `self_management` 段（`active`），并补齐 `admin_description` / `trigger_condition`（管理员卡片不再空白）；`tool_help` 顺手修掉「没归段却显示『— 段』」的标题。群助手那份手抄的 `DECISION_TOOLS` 字面量换成从注册表现取的 `decision_tools()`：描述本就复用函数，**参数 schema 是逐字抄的**，改一处漏一处；现在名字列表一处、定义一处（`app/tools/decision.py` 是唯一出处）。顺带把 `file_read` / `file_write` 的描述收敛成同一句口径（文件空间即 `run_script` 工作目录，两边同一份文件）。
- **管理页的上传限制不再是「重启就没」**：`upload_max_size_mb` / `avatar_max_size_mb` 原先是进程内
  运行时覆盖（代码注释、界面文案都写着「重启后恢复 env 默认值」）——管理页改完，重启就回去了。
  现在跟别的运行时参数一样进**配置组**（`system_settings.runtime_config`，迁移无需加列）：保存即写 DB、
  热生效，启动时 `load_all_configs` 读回来。顺手修掉配置组本身的一个错：覆盖缓存原先是「整体替换」，
  而启动逐组加载、保存逐组写回——等于**最后加载的那组吃掉前面所有组**，前面那些组的 DB 覆盖白存；
  现在按组合并，恢复默认也只清本组的键（`db_config_source.set_db_overrides` / `clear_db_overrides(keys)`）。
- **插件写账本通知有了正门，平台内部状态不再由插件拼**：新增 `api.report_notice(db, agent,
  context_ref, text, ref=…, transient=…)`——插件只说「哪段会话、说了什么、是不是投一次就够」，
  条目类型、`drop_on_unlock`、`seen` 由平台定。此前插件（含内置 qq-channel）自己 `append_events`
  并自填 flags，业务幂等锚点还塞在 `flags.channel_mode` 里（平台语义位与业务数据混用）；现在锚点
  写条目的 `ref`（`channel_mode:full`），`history_service.append` 写入时剥离调用方传的 `seen`。
  这是**语义卫生，不是安全闸**：Python 插件进程内执行、与平台同权限，平台拦不住；JS 插件在
  Node 子进程里，本来就只能走正门。信任模型如实写进 `docs/plugin-dev/plugin-protocol-v2.md` §11
  （拦得住什么、靠什么约定），免得读者按文档以为有沙箱。
- **对话日志改成按状态老化程度保留**：原先「每 AI 留最近 N 条」——一个 AI 在几个群/私信之间来回，
  最近 N 条里别的状态一多，某段状态就整段被挤没（列表本来就是按状态分组看的，看起来就「少了一截」）。
  现在按状态（那轮的栈顶帧身份 `type|label`）分桶，**一段状态留多少只看它多久没动过**：
  活跃（3 天内动过）20 条、沉寂 5 条、老旧（超 30 天）2 条——不再有「最多的那段」这种特殊待遇，
  规则可预测，也不会出现「别的状态话多，把这段挤没」。**四个数值 + 两个阈值都在管理页可配**
  （落 `conversation_log_config`，留空 = 用代码默认；迁移 0085 加列），判定收进纯函数
  （`utils/pure/conversation_log.plan_log_trim`），裁剪只读 `id/state_key/created_at` 三列，
  不搬整份请求体（messages 是几十万字）。状态身份在写日志时算一次、存成 `ai_conversation_logs.state_key`
  （迁移 0084 按同一个解析函数回填存量），列表与裁剪共用这一列，不各算各的。
- **日志的「错误」标签不再被历史失败带跑**：轮次结局原先扫整份请求体找标记词（`执行失败` / `Traceback`…），
  而账本里会长住历史轮次的工具失败——线上一条 687 条的长会话因此整轮标红（60 条样本里 23 条误判，
  修完只剩 1 条真失败）。现在只扫**最后一条 user 消息之后**（这一轮自己的字）。
- **对话日志列表不再假装「只有 30 条」**：前端把 `limit=30` 写死，不看保留策略——管理员把上限
  调大后列表还是 30 条，普通用户实际只有 20 条也不体现。现在传防呆上限（500），条数由保留策略
  决定；顺手删掉没有任何路由和调用方的 `get_agent_log_stats`。普通用户仍按
  `default_user_conversation_logs`「每段状态最多看几条」，管理员不受限（保留本身已经封过顶）。
- **账本条目标「已读」才离场：失败通知不会再在 AI 看见之前被压掉**：带 `drop_on_unlock` 的条目
  （便签投递、撤下通知、缺口、能力变更通知、决策技能失败提示）原先「解锁即丢」。对便签是对的——
  投递的那一刻它已经渲染进本轮请求；但失败通知是在**轮次之外**落的（非 @ 被拦下、入群退群都没有
  唤醒链路），要等下一次唤醒才带上它，中间只要 compact 一次，AI 就永远不知道技能没办成。现在判据
  改成「投递过才离场」：`flags.seen` 由 executor 在 **LLM 响应回来之后**写（`history_service.mark_seen`
  ——渲染进请求不算、请求真的发出去才算），解锁重写时没投出去的原样搬进新账本。配套：
  `history_service.append` 回填 id（投递标记按 id 定位），`build_messages` / `build_dm_messages` 把
  「这次带上、还没投递」的条目经 `pending_delivery` 交给轮次循环。
- **AI 的文件空间和它的脚本沙箱合并成一处**：`file_*` 工具原先落在共享的 `data/` 树，而 `run_script`、
  记忆、OpenCLI 的工作目录是 `data/agents/{id}/`——同一个「我的文件」分成两处。线上实测某 AI 的
  `coin_game.py` 两个位置各有一份、内容还不一样（`file_list` 看到的是 10134 字节，真在跑的是 10154 字节），
  它据此判定「file_read 读到旧缓存」，其实读的是另一个文件。现在 `file_*` 的路径统一经
  `file_service.ai_stored_path` 前缀化到 `agents/{id}/`：写出来的文件脚本当场看得见（同一个目录），
  `..` 爬出自己空间当场拒绝，界面与工具回显照旧用不带前缀的 AI 视角路径。存量 35 条记录用
  `backend/scripts/migrate_ai_files_to_sandbox.py` 搬（幂等；目标已有同名文件时不覆盖——沙箱那份
  才是真在跑的，正是上面那个 `coin_game.py`）。
- **决策技能的脚本正文上限 4000 → 50000，长脚本改走 `entry`**：`reply` 与 `code` 共用一个 4000 字上限，
  脚本稍大就塞不进去，只能写 `exec(open('coin_game.py'))` 绕过去。现在两个上限拆开——代发文本仍 4000
  （一条群消息的量级），脚本正文 50000；更长的脚本先用 `run_script` 存进文件空间（`path`），技能里写
  `entry: 'scripts/daily.py'` 指它，沙箱按入口文件跑（存的地方就是跑的地方），越界、入口不存在、
  入口自己抛异常都有明确回执（异常路径与 `code` 模式逐字一致）；两者同时给会被拒（沙箱认 entry，
  `code` 会静默失效）。另外把试跑回显的口径对齐真跑：脚本没跑成时 `wakes_owner` 报 `true`
  （失败与 `notify` 无关，一律交回本体）——旧回显会给出「success=false + 不唤醒」的自相矛盾结果。列表与试跑回显过长的正文时只给开头 + 全文长度（`brief_do`）：技能存在 config 里，
  原样回显等于每次列表都把几万字灌进上下文。
- **同一段会话只留一帧（重复帧不再攒成一串）**：`push_state` 原先只跟**栈顶**比身份，隔着一个群或一段
  私信再进同一个会话就压出新的一帧——线上实测某 AI 的 `group:59` 攒了三帧、都是同一段会话，状态摘要
  把它们当成几段正在进行的事，帧位也被白占。现在认帧认的是 `context_ref`（一段会话）：已有活帧就
  **切回那一帧**（就地更新、帧身份不变——帧 id 是闹钟之类记着的长期指针，同一段会话换一次入口就换 id
  的话那些指针全成了废号），只有真新会话才压新帧；「一个会话一帧」这条不变量还兜在**唯一写入点**
  `_save` 里（重复帧归并进最近激活的那帧，其余置 `ended` 留记录并记 `merged_into`；字段冲突照
  **规则表**合：内容字段幸存者优先、`last_active_at` 取组内最大、计数求和与逐键取大、通知/便签/
  原文尾巴取并集——表在 `docs/dev/frame_lifecycle.md`「同一段会话至多一帧」，代码与文档同一份）——
  哪条路径写栈都过它，不必每个 push 点各自记得。顺手把 `_save` 改成**原地**归一：调用方手里那份栈
  从此与落库的是同一份；清掉 `build_group_messages` 里那句 `if group_id or True:` 的空壳判断
  （那块世界注入本来就无条件跑，七十七行整块左移一格）。`work_session` 的语义也写进
  `app/database.py`（**不是 savepoint**：嵌套是两笔独立事务，要原子性就共用一个 session），
  并加 `tests/test_work_session.py`、扩充 `test_frame_lifecycle.py` 两组用例钉住。
- **发了话、库里却没有：决策技能代发的消息没落库**（QQ 那侧收到了，Copree 侧缺了好几屏）：
  决策技能命中走的是 `flush` → 广播 → 通道出口，而出口是在调用方 commit **之前**跑的
  （`chat/outbound.py` 就是这么设计的），可 `_maybe_trigger_ai_reply` 的决策分支直接 return、
  群助手的决策分支与「仅工具调用」分支也一样——那一轮的 session 谁都没提交，回滚时消息就没了。
  证据在数据里：群 69 的 messages 里 `2310 → 2312 → 2314` 之间空着 2311/2313，正是「排行/打劫」
  两条脚本代发（序列号发掉了、行回滚了）。现在把「提交」并进「开会话」这一步：后台轮次统一走
  `work_session()`（`app/database.py`，与 HTTP 请求那条 `get_db` 同一份实现）——出块即提交、
  抛错回滚，从哪条支路提前 return 都照样提交。**忘不再是纪律问题**：不开这个口子就拿不到会话，
  开了就一定会提交。以前那三处散在各文件里的手动提交一并收了回去。
- **AI 主动 compact 完，下一轮又弹回原文**：手动 `compress_context` 只换了当轮内存里的消息数组，
  没走「解锁点」——账本没重写，下一轮 `build_messages` 又把原文端回来（实测群 69：当轮 13 条，
  下一轮 120 条）。解锁点整套抽到 `services/history/context_unlock.py`（空闲压缩、轮内自动压缩、
  AI 主动压缩三处共用同一份），手动压缩成功后照样重写账本、复位触发状态、对齐前缀版本与环境。
- **群聊消息列表断成两截：中间那批永远翻不到**（16 分钟前的消息上面直接是 2 天前的）：
  `get_gm_messages(after_id=…)` 取的是「按时间倒序的最新 limit 条」，可它是**分页游标**——
  分页要“贴着游标往后一页”，取最新一窗等于每次都跳到末尾，中间那段谁也够不着；返回的还是倒序，
  前端游标跟着往回退，原地打转。现在 after_id 与 before_id 互为镜像（按 id 升序、贴游标一页），
  AI 补历史那条路单独走 `get_gm_messages_after_watermark`（要的仍是“最近一窗 + 缺口条目”，
  与 sync_dm_history 同一口径）。前端同时改成按 id 归并（不再靠“往前插/往后接”），
  并在进会话、断线重连两处把丢掉的那段补齐。
- **「当前任务」不再是假任务**：线上那段「## 📋 你的当前任务」内容一直是 `**「调用工具 pop_state」**`——
  没有任何工具实现 `get_task_summary`，平台就拿工具名兜底，于是它一直挂着，每来一条消息还把"被打断"
  的时间戳刷新一遍（实测连续 16 个请求都是同一份任务，只有时间戳在动），而 AI 根本没接什么任务。
  现在删掉兜底（`last_task` 只认工具自报的摘要）、end_turn 出口补上另外三处都有的"没说出口就不算任务"
  守卫，并删掉零调用的 `get_recovery_context`（它承诺的"中断恢复提醒"从来没发出过）。任务块仍在尾部，
  但只有闹钟真派了任务时才会出现。
- **同一个 AI 的两份脚本不再互相覆盖**：AI 的文件空间只有一个目录，脚本惯用「读 JSON → 改 → 写回」，
  而它的脚本能从本体那一轮、各群决策技能、闹钟情景同时进来——接话判定只按 (AI × 群) 串行，跨群不串，
  两份脚本于是各读旧账本再各写一遍（少记一次）。现在沙箱这一层一个 AI 一把锁（只包住执行段），
  20 秒（两倍单脚本墙钟）等不到就如实失败，不让调用方以为脚本跑过了。
- **决策技能没办成不再被静默吞掉**：脚本崩了、工具报错、脚本排队没轮上，过去一律按"办完了"咽下去——
  人还在等回应、申请还挂着，本体永远不知道。现在翻回"交回本体"并附上失败原因，判定阶段自己出错也不再
  伪装成"没命中"；没人被唤醒的那些（触发模式拦下的群消息、入群退群）记进账本，账本才是它一定会看到的地方。
  脚本返回值的解析一并修准：从 stdout **最后一行往回找** JSON（脚本常在结果后面再 print 一句日志，
  只认最后一行会把要说的话吃掉）；什么都不 print 仍是正当静默，print 了却给不出 `{"reply": ...}` 才算失败；
  失败原因取 stderr 最后一行，而不是 traceback 的开头那几行样板。
- **「已是好友」不再冒充按钮，申请也不假装成了好友**：资料卡原来发完好友申请就把卡片标成好友态
  （加好友入口消失、冒出一颗「特别关心」星标），搜索结果里那条也直接从「加好友」跳成「发私信」——
  申请只是送出去了、对方还没通过，刷新一下又变回去。现在两处各自成态：申请发出显示
  「好友申请已发送 / 已申请」，真正通过才显示「已是好友」，并且这行放在「注册时间 · 在线」同一行
  当作信息（灰字），不占操作区——操作区只放能点的东西。
- **群聊搜索一直是空的（根因是两条 `/search` 打架）**：`routers/friends.py` 里那条 `/search` 是早期遗留，
  路由按文件名顺序注册，`friends.py` 排在 `search.py` 前面——它把后者整个遮住，前端要的 `groups`
  从来没回来过（只回 `results` 与 `query`）。删掉这条重复路由后群聊搜索立刻通了（实测搜到
  `CoExisten`）。同时清掉这次暴露出来的重复实现：`friend_service.search_entities`（无调用方）、
  `friend_repo.search_users_and_agents`、只给它俩用的两个 schema。
- **搜索收敛成一处置**：现在只有 `services/social/search_service.search_entities`——人只出激活账号、
  AI 只出开了「可被发现」且有统一 ID 的、自己不进结果（人按 user_id、调用的 AI 按自己的 user_id），
  好友关系与制作者名字各一次批查询（原先按人头查，20 条结果要发 40 条 SQL）。
  AI 的 `search_users` 工具改成调它、只裁出对话里够用的几栏，不再自己写一套查询。
- **AI 能看自己的好友列表了**：新增 `list_friends` 工具（复用 `friend_service.list_friends`，与人类侧同源），
  加好友前先确认对方是不是已经是好友，比发一次申请撞上「已经是好友了」省一轮。
- **AI 加好友前能看见「已经是好友」**：AI 的搜索工具（`search_users`）只回 id 与名字，人类侧搜索却带
  `is_friend`——于是 AI 常给已经是好友的人再发一次申请，只能撞上服务层那句「已经是好友了」才知道。
  现在工具结果也带 `is_friend`（一次批量查，不按人头查），工具说明写明"是好友的不要再发"；
  服务层那道拒绝（含"已发送过申请"）不变，实测两条都照旧拒。
- **AI 正在思考时发来的消息不再被丢掉**：群触发链路里「这个 AI 已经在这个群里跑着一轮」（`chat_chain`
  的 claim，本意只是防同一 AI 同群并发）原本直接 `continue`——注释写着「LLM 跑完自然看到」，但跑着的
  那一轮开局就把上下文构建好了、中途不重读群历史，所以消息既没唤醒它、它也没看见。实测 2026-10-04
  群 69：同一句话连发三条（2145/2147/2149），只回了一条（2150）。现在两半都补上：① 忙 → 投进它
  **当前那一轮**的中断缓冲（每轮 LLM 调用前注入，与决策技能 `notify` 同一个出口）；② 落在最后一次
  注入之后的消息（收尾轮尤其）在本轮收尾时重排成独立一轮，只叫当时忙着的那个 AI。中断缓冲同时改成
  **按会话**区分，私信的中断不会被拼进正在跑的群轮次里。多条各成一块（按到达顺序，带 `[msg_id=]`
  供引用回复）、每 AI 缓冲上限 20 条（超了丢最旧并告警——消息仍在群里，下一轮历史照常看得到）。
- **AI 通过/拒绝好友申请不再报错**：好友模块 08-22 起改成"吃仓储 + 关键字参数"（`friend_repo=`），
  AI 侧两个工具（`handle_friend_request` 通过/拒绝、`send_friend_request` 发送）与 `routers/chat.py`
  的旧入口没跟着迁，仍按位置传会话——AI 点「通过」直接
  `accept_friend_request() takes 0 positional arguments but 3 were given`，申请永远挂在「待处理」，
  申请人那边的「发出的申请」也永远不消（日志里从 09-27 起就断续在报，最近一天 10 次）。
  三处统一借同一个 session 包装成 `SQLAlchemyFriendRepository`；"该申请不是发给你的"越权校验不变。
- **世界用量不再丢账，命中率不再被记成个位数**：世界 AI 每轮把 LLM 返回的原始 usage 直接交给内容域的
  用量账，而世界仓库的 `execute` 不带 `params`（`takes 2 positional arguments but 3 were given`，
  按天聚合整体失败、调用一次丢一次，日志里几千条）；改为借同一个 session 包装成 ContentRepository 记账。
  同时把"各家接口把明细放在哪"收成一个纯函数 `utils/pure/llm_usage.normalize_usage`——原先四处手抄，
  工具轮那处漏了，只读顶层键，实测 942k 命中被记成 12k（命中率看着像 1%）、思考量同样归零；
  世界侧每轮另记 `api_calls`，群视界那栏的调用数才有数。
- **提示的"语气"不再从文案里猜**：`msg.includes('失败')` 这类判断在英文/日文下必然失灵（"failed"、
  「失敗」都匹配不上中文关键词，红色提示会变绿）。改由产生提示的那一刻决定：新增 `hooks/useNotice`
  （`ok/fail/clear` + `NOTICE_TEXT_CLASS`/`NOTICE_BOX_CLASS`，配色只在那里定），设置页（保存条、兑换码）、
  「我的」（兑换码）、系统设置、系统提示词四处共 5 个判断点全部收口。
- **i18n 收口**：世界列表页（`/worlds`）、世界设计页、环境绑定弹窗、文件树/编辑器、接口文档抽屉、
  世界包弹窗、设置页（UI 缩放 / Mermaid 图表 / API 区）、系统设置与系统提示词两个页签的硬编码中文
  全部换成命名空间 key（新增 190+ key，三语齐全），并复用已有的 `world.*` / `common:*` key 而不另造。
  另修一处真 bug：绑定弹窗里 `types.map((t) => …)` 的参数 `t` 遮住了 i18n 的 `t`，那个作用域根本调不到翻译。
- **新增 i18n 第二道闸门**：`scripts/check-i18n-keys.mjs` 拿真字典逐个解析调用点（含动态 key 的数据表），
  点号旧形式与裸文案都会失败——`settings.chinese` 那类"界面直接显示 key"的问题从此在 `yarn i18n:check` 拦下。
- **人格改动不再无声地作废全部缓存**：AI 的人格提示词（以及用户对某个人格的 per-user 覆盖）以前绕过了
  版本链——发起对话那层每次都把"解析好的本体人格"当成用户覆盖传下去，取提示词那层据此直接返回，
  于是改人格立刻对所有会话生效、**没有任何变更通知**，而且这个 AI 所有会话的整段前缀一起作废
  （实证：37 个 AI 里只有 3 个的人格进过版本表）。现在本体与覆盖各按各的源进链
  （`agent-prompt-{id}` / `agent-prompt-{id}-u{uid}`）：改人格 → 每个会话各收一条变更通知、
  按新表述立刻办事，前缀在各自 compact / 清空时才整体换新，别的会话字节不动。
- **变更通知一律给"改变量"，不再只报名字**：文本源（提示词/昵称/强注入段/记忆索引）给**行级 diff**；
  工具源（平台工具 / 世界 skills）逐个能力给**字段级差异**——说明、参数增删改（名字/类型/说明）、必填项，
  新能力给全（名字/说明/参数/必填），下线能力给一句"不要再调用它"。以前长文本只给"首处差异前后各 40 字"、
  工具只给"更新能力 X"：AI 知道变了却不知道变成什么，而工具数组与前缀字节都要等解锁才换——
  那条通知是它当时唯一的准信。超预算截断并写明截断。
- **记忆索引正文永冻**：`记忆索引` 漏在解锁清单的源列表之外，正文永远停在 v1（实测某 AI effective=1 / latest=15，
  载荷里索引段整段是空的）——「换个对话窗口语气就滑回默认」的真凶之一。
- **焦段锚点参与召回**：锚点此前只写不读，等于处处可见（隐式全局）。现在召回按可达性过滤、命中元素多的排前，
  写入侧把空集物化成本会话，存量空锚点不做静默丢弃。
- **单独指定了落点的通道群拿不到通道规矩**：平台原来只按 `copree_group_id`（实例默认落点）找「这个群接的是
  哪条通道」，而一个机器人接多个群时，单个群是用 `group_map` 单独指定的——那些群里的 AI 完全不知道
  自己在 QQ 上，于是照样答应「我待会儿在群里提醒你」（腾讯那边根本发不出去）。现在两种落点都认。
- **「我的」页的已用存储点了没反应**：卡片挂的是「滚到下面的存储区块」，可那个 ref 从头到尾没绑到元素上，
  于是点了个空。现在直接进存储空间。
- **好友通过的通知点进去是申请列表**：接受申请时顺手把私聊会话建好、随通知带上会话 id，
  点通知直接进新好友的对话（万一会话没建成，才退回申请列表）。
- **新创建的 AI 不在聊天列表里**：AI 与主人之间原本没有任何会话，列表自然没它。现在创建时顺手开一条私聊、
  落一条开场（标为 system 消息），前端收到创建成功就让侧栏重拉列表。
- **文件预览弹窗里滚不动**：内容区四个分支各写各的滚动，Markdown / docx 那支压根没写，而父级是
  overflow-hidden，长文档就那样被裁在框里。现在滚动只在内容区那一层声明，文字类分支都不再自己写
  （图片与 iframe 是例外：前者靠 transform 缩放、外层接不到它的溢出，后者要撑满并由内部自己滚）。
- **预览弹窗的外描边重做**：四角原本是「12px 方块 + rounded-tl-2xl + 两条直边」——圆角半径（16px）
  比方块本身还大，浏览器只好等比缩成四分之一圆盘，加那两条直边就成了封口的扇形；四条边又各自画渐变、
  还偏外 4px，跟角上的弧接不上，hover 也只能整圈一起亮。现在描边拆成八段（四边 + 四角），几何与配色
  都收在 index.css 的 `.preview-edge`：线宽 4px、圆心与 16px 圆角重合、线中心距卡片边缘 2px 且在外侧
  （角因此是直径 40px 的圆环，线中心落在半径 18，正好与直边相切）——八段拼起来正好是贴着卡片外缘的一圈
  圆角矩形，接缝不断开。常态是「离卡片越远越淡、贴到边缘才清晰」的
  渐变（像压在边上的阴影，很淡）——角的径向渐变从内侧半径硬起，否则贴卡片那 2px 是渐入的，看着像描边往内缩；
  hover / 拖拽时换成实色（不透明、无渐变），并且只亮被指着的那一段。
  径向渐变的内外缘各留不到 1px 的过渡：色标落在同一位硬切时浏览器不做抗锯齿，圆弧内边会出现阶梯。
  （踩到的坑：Tailwind 的 `-top-3` 是 -12px 而不是 -3px；`hover:[&>span]:` 这类任意变体没生成 CSS。）
- **插件列表不再把表格撑出容器**：名字那一列在表格的 auto 布局下会被最长的描述撑着，于是 `truncate`
  永远不生效——整张表宽到 1173px，801px 的窗口里描述被切掉半句、还得横向滚。现在这一列改成
  「吃掉剩余宽度 + 允许压缩」，名称行改成可折行（名称优先完整，版本 / 内置这些短标记折到下一行），
  否则元信息会把名称挤成「QQ …」。顺带给管理台顶部的页签条补了横向滚动，窄窗口下最后一个页签不再被切。
  实测 801px 窗口下页面与表格都不再有横向溢出。
- **图片预览的缩放四处都不对**：100% 上下跳一格、拖完滑块松手数字又弹回去、加减按钮能按可百分比愣是不动、
  手机上拖缩放毫无反应——根子上是同一件事：缩放的真相散在几处（布局尺寸靠 max-width 在 100% 与 none
  之间翻，100% 与 101% 因此差了整整两倍；百分比由 JS 直接写进 span 的文本节点，React 记的节点被摘下去
  之后就再也更新不到；手机上只绑了 mousedown，而触摸根本不发鼠标事件）。现在收进 hooks/useImageZoom
  一份，scale 是唯一真相：布局尺寸 = 原图尺寸 × scale，transform 与 max-width 都不再动
  （Tailwind 的 preflight 给 img 定了 max-width:100%，不显式放开就还是卡在容器宽）；百分比与滑块共用
  同一个对数映射（实测拖到 62% 松手仍是 62%）；滚轮以指针为锚（缩放前后指针下那一点不动，实测漂移
  0.0000）；鼠标按住可平移（拖 120px，scrollLeft 420→540），触摸仍走浏览器原生惯性
  （指针类型不是 mouse 就不接管）。
- **mermaid 图一会儿大一会儿小、夜里箭头看不见、手动页还老挂着「图表加载中」**：三处是三个毛病，
  凑在一起像图没渲染。大小不一：安全沙箱是把整张图塞进 base64 的 iframe，iframe 高度按图自身量出来的
  固定像素写死，而里面的 svg 是 width:100% —— 遇到宽图（viewBox 2071×203 那种）就被压扁成一条。
  现在把 svg 从 data URL 里取出来，去掉根上的固定宽高，交给容器定尺寸。夜里看不见箭头：mermaid 一直
  按白天主题画，连线与箭头是 rgb(51,51,51)，落在深色卡片 rgb(30,30,46) 上自然没有对比。现在主题跟着
  当前的明暗切换（实测夜间连线 rgb(211,211,211)）。手动页 4 张图全挂在「加载中」：非紧凑模式没有展开
  按钮，展开层级初值一直是 0，渲染分支永远进不去。顺带把出错渲染关掉（suppressErrorRendering）——
  之前一改主题就冒出「Syntax error in text」的炸弹图，是因为 mermaid.initialize 是整体替换而不是合并，
  只补一个 theme 就把沙箱与字体设置一起丢了，现在配置收在 setupMermaid 一处；字被边框裁掉同样是这里，
  量文字用的字体得取 body 的计算字体并等 document.fonts.ready。
- **CI 一直红着，两处根因各修各的**：备份 / 清理两个页签（`console/data/` 下）从来没进过仓库——
  `.gitignore` 里的 `data/` 没写开头斜杠，凡叫 data 的目录一律忽略，恰好把它们也吞了；本地有文件、
  类型检查也过，只有仓库里缺，于是 tsc 与 vite 构建到 CI 才报「解析不到组件」。现在只锚定真正的数据卷
  （`/data/*`，`backend/data` 归 `backend/.gitignore` 管），两个文件补进仓库。后端另有 9 条用例只在
  CI 挂：附件与 AI 脚本沙箱都要写 `settings.data_dir`，而它是容器内的固定路径 `/app/data`（CI runner
  上连 /app 都建不出来，PermissionError）——其中决策层那条更隐蔽，沙箱起不来被吞成「执行过但没有回复」，
  断言看到的是 `handled=True, reply=''` 而不是报错。修法是把这件事收成一个入口：`conftest` 导入时把
  数据根目录指向临时目录，用例不再各写一份描述符替换，测试也永不写进真实数据卷。顺带把两处手抄的模型名
  （`mimo-v2.5`）改成从预设读——厂商换名时那条用例不会再挂；待审批列表那条补上 async
  （构造条目要事件循环，走真 pytest 时没有）。
- **插件与世界的文件会写进容器可写层，重建即丢**：数据根目录原先是各写各的——`settings.data_dir`
  写死 `/app/data`，插件目录、安装包仓库与主题投票读环境变量 `DATA_DIR`，商城、世界目录（文件服务、
  沙箱、常驻进程、群类型）用相对 `Path("data/...")`。而 `DATA_DIR` 在 `.env` 里是**宿主机**路径
  （compose 拿它做挂载源），容器里那个路径并不存在：用户装的插件因此落在容器自己的可写层里，
  `docker compose up` 重建一次就没了；世界目录更早在别处又写了一份（`backend/data/worlds`，
  从 `backend/` 启动时才冒出来）。现在收成一处：`settings.data_dir` 是唯一入口（认 `DATA_DIR`），
  子目录布局集中在新增的 `app/paths.py`（agents/ worlds/ world_ai_skills/ plugins/ plugin_packages/
  market/ backups/ shared_memories/ 与两个投票文件），上面那些模块全部改成引用它，不再各写一份；
  「某个世界的目录」「某个 AI 的文件空间」也各收成一个函数（`world_dir()` / `agent_dir()`）——
  世界目录原来有 7 处各拼各的（文件服务、沙箱、常驻进程、世界页面路由、skill 沙箱、世界技能、
  群类型），注释写着"同源"其实是各写一份，拼法一有出入就是"同一个世界两份文件、文件不见了"；
  路径与备份/恢复的语义汇总在 `docs/dev/data_layout.md`（手册与 CODE_WIKI 都从那里指过去）；
  容器内那份由 compose 的 `backend.environment` 显式钉成 `/app/data`（`environment` 盖过
  `env_file`，宿主路径不会再漏进来），镜像里也留了同一份默认值；不配 `DATA_DIR` 时的默认值
  也改成按部署布局推（容器内 `/app/data`、宿主机 `<repo>/data`）——原先写死 `/app/data`，
  在有权限的宿主上跑一次就会在文件系统根上多出一份谁也看不见的 `/app/data`。测试不再替换类描述符，
  改由 conftest 把 `DATA_DIR` 指向临时目录。
  **已部署实例要 `docker compose up -d backend` 重建容器**——只 `restart` 不会重读环境变量。

### ⚡ 性能

- **不变的文字搬进锁定段，事件搬进账本**（三档落位）：通道规矩（"这个群接进了 QQ、你只能被动回复……"）
  原先每轮重拼在尾部，现在并进**环境快照**、写进 `message 0`——同一份取值两个渲染出口
  （`render_environment` / `render_channel_rules`），帧内字节不变；管理员改绑通道只落一条
  `【通道变化】…以这条为准` 的账本通知，解锁点才对齐（与环境同一条口径，`env_locked` 里多一条平台键，
  插件写同名键会被覆盖）。待处理好友申请同一处理：不再每轮念一遍（申请挂几天就白付几天），
  改成进账本一条 `notice`（带申请 id 与留言），处理掉或对方撤回后补一条作废通知——幂等依据是账本
  自己的 `ref`，不另立游标表。留在尾部的只剩那条随群播报模式变的「@其他成员」规矩（问活着的实例才知道）。
  同批还瘦了指令面：实测 5537 → 4932 字符，`message 0` 4573 → 4346，尾部时间块 348 → 39、
  尾部工具失败块 68 → 0（失败原因账本里 `[本轮工具]` 已经记了一份）。
- **记忆注入不再打掉整段历史的缓存**：记忆原本每轮重算、拼在系统提示与对话历史之间（`dynamic_readings`），
  于是命中的永远只有「工具定义 + system 段」那约 17k token——实测某个 AI 从 190 条消息涨到 235 条，
  `cached_tokens` 死钉在 17,280 不动，而 prompt 是 33,712。现在记忆走**账本条目**，落在当轮新消息之前：
  位置固定、只追加，整段历史回到缓存里；命中率还会随上下文变长继续升高。
  同时去掉了注入正文里的相似度数字（每轮都在变、对模型没用），并只在记忆**改过**时才补一条「以新的为准」
  （去重键是 `mem:<id>@<内容指纹>`，权重衰减、被想起刷新时间这类写入不会误触发）。
- **取消「当轮注入区」**：`message 0` 之后直接就是对话历史。那个插槽（`dynamic_readings`）里只剩技能注入一项，
  而它自己的注释写着「检索词是当轮消息、沉到尾部读数」——代码与注释相反，技能激活/失效那一轮仍会把后面整段历史
  从缓存里打掉。现在技能跟任务、状态栈摘要、当前时间一样沉尾部，开头只留走版本链冻结的锁定段。

- **「改变量」逐条对齐**：一截之内删的第 i 条与增的第 i 条同一行（左右各一条消息、每行等高），不再左右
  各堆一大坨——缩放改变折行后也不会错位；`消失/新增 N 条` 收成两列表头。顺带修掉这条支路缺滚动/横向
  裁剪容器、长值直接画到面板外的问题（完整视图的滚动与裁剪在 `RequestBodyViewer` 内部，改变量没有那层）。
- **忙时消息的链路写进文档**：抢 claim / 投进当前轮 / 轮末重排的四种时刻收进
  `docs/dev/conversation_history.md` §4.2，`executor`、`response_worker` 的相关位置挂上链接。
- **灰底控件收进语义类，不再一处一个样**：有描边的次级按钮默认就是白底（`.btn-secondary` /
  `.btn-outline`）、hover 才落一档灰；开关与分段控件的选中态新增 `.btn-outline.is-active`，
  可选卡片新增 `.card-interactive`（白底 → hover 落灰 → 选中紫）。全站 11 个手写灰底按钮、
  5 个开关/勾选行、6 张可选卡片改走这两套；浅色主题的 `elevated` 也从偏蓝的 slate-100 换成中性
  `#F3F3F5`（原来一整块灰顶在白卡上像下陷的补丁，卡片底尤其明显）。
- **滑杆全站一份，拖拽按位移不按位置**：`type="range"` 的手写样式（12 处）与两份抄了一样的
  `SliderField` 收进 `components/ui/Slider`，样式归 `index.css` 的 `input[type="range"]`：
  轨道从左边填充到滑钮（比例与颜色由 `--slider-pct` / `--slider-c` 给），命中区从 6px 提到 24px。
  原生 range 是"按下即跳"——手指偏一点整段跳走（实测按在滑钮右侧 14px 就跳），现在按下任何位置
  都只记起点、按沿轨道的位移量换值，**双击**才跳到该处；竖滑交给页面滚动。
- **控制台页签不再自己收窄内容**：宽度唯一入口是内容列两侧的拖条，prompt / 日志 / OpenCLI 里那些
  页签自带的 `max-w-*` 去掉（日志页内容列 1024 而内容只有 576，右边空掉一半，拖条看着像失灵）；
  日志页的二级页签换成全站共享的下划线页签。
- **「可截断的长文本列」收成一条约定**：表格里要截断的列必须同时「吃掉剩余宽度 + 允许压缩」，
  这个组合以前只有插件页写了，别处照旧被最长那行撑宽。现在 ListPanel 导出 `LIST_CELL_FLEX`
  （与 `LIST_ROW_CLASS` / `LIST_CELL_CLASS` 并列），配合内容里的 truncate 使用。
- **单列页面的内容列都能拖宽了，AI 详情页的日志也吃上了电脑端的宽度**：日志原本被整页统一的
  `max-w-3xl`（768px）封顶，右栏只剩 480 来像素，连组件里写好的 `xl:grid-cols-3` 状态卡与两列详情
  都撑不开。宽度档位因此新增 `wider`（max-w-5xl）：日志用 wider，表单类页仍是 content ——
  长输入框拉太宽反而难写。实测详情列 1280 视口 706px、1920 视口 866px。
- **拖条只留一份实现**：档位（components/ui/pageWidth.ts）给默认宽度，拖过的像素按使用者的屏覆盖，
  双击拖条回档位默认。拖拽机关收进 hooks/useWidthDrag，视觉收进 components/ui/WidthHandles，
  群视界对话列、DSH 对话页与所有单列页面共用同一份：指针用 capture 收在手柄自己身上（拖出窗口不断线），
  每帧最多落一次 DOM 且**不 setState**（日志页几百个块，逐帧重渲染拖不住手），松手才落盘；
  抓取区落在内容列外的留白里、留白不够时自然收成 0（窄列不压正文）。
  视觉只剩一块亮斑：宽度就是拖条本身（能看到的那块 = 按得下去的那块），高度与拖条相称
  （实心 ±40px、到 ±120px 收干净），纵向跟着指针走
  （原点写在两侧共用的定位宿主上，拖动时左右才在同一高度），
  浓度随鼠标到拖条的横向距离变化（曲线拉陡 + 上限 0.18：贴住 1.0 → 40px 0.63 → 60px 0.33
  → 80px 0.11 → 100px 就没了），拖动中恒亮，正文里正常阅读时不晃眼。
  曾经在它上面又叠过一根更亮的落点线，但两层同原点、同色、都跟着指针，信息完全重复，删掉了。
  这一段试过四版：矩形高光带 → 同宽椭圆光斑 → 8px 细线 → 回到铺满拖条、只把纵向渐变收短；
  前几版铺在正文旁边不是紫柱子、一坨糊，就是看不出哪里能拖。
  浓度与指示线 Y 都只在内容列外侧的「感应区」里检测——鼠标在留白里上下移动，里面的光跟着走。
  区宽是算出来的（内缩 24 + 拖条 40 + 衰减 80 = 144px）：拖条中心到区缘正好「半个拖条 + 一个衰减距离」，
  所以走到区边时高光已淡到 0，出区归零不跳变；又因为它「刚好够用」，正文里怎么移动都不参与计算，
  鼠标在离拖条很远的地方晃也不惊动它。
  覆盖范围：走页面骨架的单列页面 + AI 详情页 + 管理台（管理台的内容区原来自己写 `mx-auto`，
  宽度取的虽也是同一份档位表、却没有拖条，现在一并换成同一个内容列组件）。
  实测详情页指针左移 150px 宽度 1024→1324（居中列两侧各让一半，正好 2×），刷新保持，双击回 1024；
  管理台 896→1136、双击回 896、刷新保持；对话列 716.8px（按列宽 64% 自适应）→ 944px（撞上「列宽 - 176」的上限）。
- **预览弹窗右上角的按钮收成一套**：渲染/原文、全屏、发送、下载四组按钮各写各的尺寸与文案，图标还是
  emoji（📄 原文 这种）。现在统一到 btn btn-xs（主操作 btn-primary、其余 btn-outline），图标换成
  lucide 的 SVG（14px），文案走 i18n 的 zh/en/ja 三份。窄屏下右上角还会溢出 84px、下载按钮被推到屏外：
  .btn 与 .icon-btn-sm 都带 display:inline-flex，而它们在 index.css 里排在 @tailwind utilities 之后，
  Tailwind 的 hidden / md:hidden 压不过它们 —— 该藏的按钮改成外面套一层 span 来收。
- **夜间模式的滚动条不再和背景融为一体**：深色下拇指色用的就是边框色（同一组 RGB 42 37 64），
  与画布/面板的对比度只有 1.34 / 1.26，滚到底也看不出滑块在哪。现在提亮到 74 66 112，对比度 2.16，
  hover 再亮一档。
- **厂商预设整体对齐官方现状，库里的旧模型名同时平升**：各家 /models 与官方目录逐条对过——
  DeepSeek（实测 `/models`）只给 `deepseek-flash` 与 `deepseek-v4-pro`，旧名 `deepseek-v4-flash`
  被服务端解析成前者（两次请求回来的 model 字段都是 `deepseek-flash`），也就是说一直在跑的其实是
  V4.1，只是名字还写着 V4；小米（实测 `/v1/models`）已不下发 `mimo-v2-pro` / `mimo-v2-omni` /
  `mimo-v2-flash`，现售是 `mimo-v2.6-pro` 系；OpenAI、Kimi、智谱的清单还停在上几代（gpt-4o、
  `moonshot-v1-*`、`glm-4-*`）。现在预设统一更新：OpenAI 到 gpt-5 系、Kimi 到 k2.5~k3、智谱加
  5.3 三档、小米换 v2.6、通义补 qwen3.6 两档（没 key 的两家只补名字，默认值不动）。标签沿用列表里的
  中文档位写法（「DeepSeek V4.1 Flash」），不照搬 DSH 的紧排 `DeepSeek-V41-Flash`。库里已有的旧名
  一并平升（agents 的 chat/work 共 5 处、users 全局 1 处、world_ais 1 处），历史用量与日志表不动；
  窗口表按前缀匹配（`deepseek` 等），无需迁移。改名的平升不再靠手改库：别名表就写在
  provider_presets 的 `MODEL_ALIASES`，启动时由 services/agent/model_upgrade 按它把库里旧名就地
  改掉（只碰配置列，不碰用量与日志；自带 base_url 的 AI 也跳过——中转站认哪个名字由对方定）——
  别的部署者拉到新代码即自动迁移，以后加一行就能继续跟进。
  预设本身也从 9 家扩到 14 家：补上 Google Gemini（走 `/v1beta/openai` 兼容根 —— llm_endpoint 认这个
  尾巴，不再画蛇添足补 `/v1`）、xAI Grok、Groq、OpenRouter、Mistral，OpenAI 的清单追到 gpt-5.6/6 代。
  Anthropic 没直接加：它是 `/v1/messages` 协议，Copree 这条链路只走 OpenAI 兼容，要用 Claude 走
  OpenRouter（清单里已经放了 claude-opus-5）。再补一批聚合/推理平台（Together、Fireworks、Cerebras、
  NVIDIA NIM、HuggingFace Router、Baseten、蚂蚁 Ling），预设共 21 家。
  标了 `auto_config` 的预设（这一批是 Google / xAI / Groq / OpenRouter / Mistral）在启动时**直接变成
  一条配置项**，不必等使用者一个个去点；管理员删掉的不会再长回来——删除时把键记进 `runtime_config` 的
  `dismissed_providers`（那是"我不要这家"的账）。顺带修掉保存供应商时的双重编码：往 JSONB 列写
  `json.dumps(...)` 会把整份配置存成一个字符串，"已配置"随即读成空的（切供应商时踩到过）。

### 📝 文档与工程

- **README 本地开发按代码现状重写**：补上建角色 / 建库 / 装 `vector` 扩展 → `backend/.env` → 后端（迁移自动执行）
  → 带 `VITE_PROXY_TARGET` 的前端；原文「Vite 将 /api/* 代理到 localhost:8000」与代码不符，删掉。
  Windows 安装程序链接原先钉在 v0.4.0 的 `Copree-Installer.exe`（该 release 的资产名是 `AIsChat-Installer.exe`，
  点开就是 404），改为 `releases/latest`。
- **新增《创建 AI 参考》**（`docs/guides/创建AI参考.md`）：人设提示词怎么写。先讲清你的那一段落在
  六段装配的 personality 位（`utils/pure/prompting.py:79`、`ai/llm.py:1133`）、平台已经写死的约束在哪
  （`prompts/*.txt`），把那部分从人设里划掉；再给可操作的写法——四层结构（身份/关系/说话方式/边界）、
  600–1200 字的预算与其代价（personality 每轮都发、走版本链、compact 后整段生效）、AI 感的字面特征
  （排比重复、指示型短语、破折号、总结句）与「不要机械删干净」的取舍；附三份可复制模板
  （拟人 / 角色扮演 / 群专家）与群视界机器人（造物主型）的工作方式模板、12 条发布前自检、调优顺序。
  用户手册 3.1 与 SUMMARY 用户指南一节加了指路。

## [v0.4.13] - 2026-10-03

### ✨ 新增

- **AI 对话日志可以下载 HTML 了**：日志的下载过去只有 json / md，两个都是后端拼的纯文本——
  markdown、公式、代码高亮到了文件里只剩字面量，打开是一堆星号和反引号。现在多一个「下载 HTML」：
  把页面上这块**已经渲染好的正文**连同当前主题与样式一起序列化成自包含文件，双击就能看、跟站内所见一致
  （单一实现 `frontend/src/utils/exportHtml.ts`，把页面样式表、主题类、相对地址一并带走）。
  文件里的开关也还能点：折叠、「原文 / 渲染」、「分段 / 原始 JSON」这些过去都是条件渲染——
  没显示的那一份在文件里根本没有内容，所以导出后既点不动、也没东西可切。现在两份内容都留在
  DOM 里，由 `aria-expanded` / `data-open` / `data-value` 决定显示哪一份，导出时补一小段脚本
  按这些属性接回点击（按钮文案跟着切换）；展开动画与显示规则都放进页面样式表
  （`.collapse-body` / `.switch`），站内与导出件共用同一份：折叠是行高过渡、箭头跟着转，
  视图切换时新显示的那一份淡入。显示规则只隐藏与当前值不符的那一份，不覆盖各视图自己的
  display（图例是一整行 flex，被压成 inline 就会竖着排）。
  另外「原始 JSON」的开关搬到了下载按钮那一行（图例占一两行也不会把它挤成单独一行），导出件
  连这一行一起序列化：站内专有的下载按钮摘掉，图例仍跟着开关状态走。
  导出的是整页，所以正文那层自己的限高滚动要平铺开（`data-export-flat`），否则整段内容会被
  切在一条内部滚动条里。顶上那两行（会话号 + 原始 JSON、图例）改成粘在顶部：站内图例贴在正文
  容器顶，导出件是整页滚动、两行在同一层，图例再让开按钮行量出来的高度。两行铺所在卡片的底色
  （`bg-surface`），与下文的间距也从父级挪进自己的对称 padding——粘连时背景正好盖到内容起始处，
  文字也在块里居中。
  收放的动作也调轻了：用 `contain` 把重排圈在这一块里。0 行高与「不再渲染」（`content-visibility: hidden`）
  都挂在「收到底」这个标记上，而它由高度动画收尾时才落下——动画期间网格仍是一行、内容完整可见，
  缩的是外层高度，所以收起能看见整块滑上去，而不是内容先没；导出件里已经折叠的块也带着这个标记。
  高度动画收成一条：折叠与两份视图的切换都调同一个 `useHeightTransition`（导出件里是同一个
  `transitionHeight`），量下旧高、过渡到目标高、再交还自动（缓动 `cubic-bezier(0.65, 0, 0.35, 1)`、
  0.28s，起步与收尾都是零速度）。目标高由调用方说明——收起的目标是 0，量不出来，只能由状态给。
  中间试过只盯「高度已经变了」（ResizeObserver），但收起时高度恰恰不会先变（网格等收尾才归零），
  观察者等不到起点，点下去没反应，这条走不通。
  收尾等的是 `transitionend`（600ms 兜底），不是拿定时器猜时间——猜早了会在动画没走完时就交还高度，
  看着就是结尾弹一下；`overflow: hidden` 也不再摘掉，它建的 BFC 一去，行内元素的外边距塌陷会让高度又变。
  收起发卡的两处来源也收掉了：块内容原来没有布局隔离，容器高度每帧在变就带着整棵子树重排（加
  `contain: layout paint`）；收到底后挂的 `content-visibility: hidden` 省的是稳态渲染，可展开时要重建
  整棵渲染树、代价更大，去掉了。动画时长同时从 0.28s 收到 0.2s。
  正文的限高滚动也从日志浏览器那层挪进了正文组件：图例固定在上、正文自己滚，滚动条因此只覆盖正文区，
  不会从图例右侧一路顶到容器顶部（导出件是整页滚动，图例仍靠 sticky 常驻）。高度上限同时收到两栏
  容器上：左栏历史与右侧正文共用同一个上限、各在自己的滚动区里滚，两栏因此等高对齐——原先各自挂上限，
  而右侧滚动区被图例压低，两边一上一下错开。
  另一个坑：样式按需收集时，属性选择器（`[data-open="false"]`、`[data-value="source"]`）描述的
  是**切换之后**的样子，当前 DOM 里还没有，于是「折叠起来才生效」的规则被当成没命中丢掉了——
  导出件因此收不起来。现在判断命中前先剥掉状态伪类与属性选择器。
  因为渲染和样式都取自前端，不依赖后端导出接口，所以管理台的日志浏览器也有这个按钮；
  json / md 保持原样——要拿原始数据或喂给别的工具时它们仍然合适。
- **对话日志能当「请求体可视化」看**：以前详情是一坨 `JSON.stringify(messages)`，现在按块上色——
  系统提示 / 插入的消息（能力与通道变更、上一轮交接、上下文压缩）/ 收到的话 / AI 说的话 /
  本轮工具 / 工具调用（含函数名与入参）/ 工具返回 / 思考 / 收尾与报错，每块可折叠、正文一字不改
  （Markdown 走 Markdown 渲染，JSON 走格式化等宽），顶部可切「原始 JSON」对照着看。
  请求体里那段**状态栈摘要**另起一块（各状态的前缀差别主要就长在这里）——单一实现
  `frontend/src/components/shared/RequestBodyViewer.tsx`。
- **对话日志按状态帧走两级，并且能看「改变量」**：点进对话日志先是一屏**状态帧大按钮**
  （`[type] label`，即这一轮 AI 处在哪段状态）——同一段状态共用一套前缀，和别的状态混在一列里
  根本看不出差异；点进去才是这段状态的**最近一次完整请求体**、这段状态的历史，以及
  **与上一条的改变量**：请求体不是纯追加（中间的注入块每次都在变），所以不能按公共前缀算
  （实测 199 条里只有第 0 条对得上），要看的是按内容对齐后的增减——新增、消失、没动的各按
  **原来的位置**摆出来（真机同一状态相邻两次调用：新增 9、消失 7、相同 190），消掉的那几条压暗
  加红圈，一眼看出"这一轮到底多读了什么、历史里又落了什么账"。一轮的结局（报错 / 被收尾 /
  无输出 / 正常）退成每条自己的标记，截断和空转的轮次照样一眼挑得出来。
  帧身份由后端从存下的请求体里读回（`parse_state_summary` / `state_frame_of`，与写入共用一份
  标记，所以**旧日志也认得出**），没注入过状态摘要的轮次归进「无状态」；改变量由
  `_diff_messages` 现算（`GET …/logs/{id}/delta?prev_id=`），不落库、旧日志照样有。
  **停在 URL 上**：`/agents/1?tab=logs&state=group_chat%7C群「诗」&log=9762`——页签、哪段状态、
  哪一条都记得住，刷新和后退都回到原地（以前连点的是通道还是对话日志都看不出来）。
  正文栏跟左边历史一样封顶各自滚动，整块不再拖成一条长页；**每块可以单独切「原文 / 渲染」**
  （原文 = 库里存的那条消息，字段一个不少）；块头还把历史行里的标记拆出来当小标签
  （`[Shanghai 10-02 22:57]` 的时间、`书爱…（id=96）` 的说话人与 id、`[msg_id=1712]`），
  人话里的 `<@!4>` 显示成「@涵吾珑」（名字随详情由后端一次查全 `attach_mention_names` 给出，
  查不到退成「@用户N」，机器文本与 JSON 一律逐字原样——这正是「原文」开关的用处）。
  新增文案放在独立分区 `frontend/src/i18n/logs.ts`，不再往主字典里塞。
- **同一个人在多个机器人眼里合成一个人，同一句 QQ 消息只落一条**：QQ 的 openid 是按机器人加密的
  （官方字段说明里只有 `union_openid` 是"跨应用统一"、且可能为空），于是同一个昵称在你的库里是
  `agent-1`/`agent-7`/`agent-24` 三行、三个账号、三份记忆。现在外部身份多了两列：
  `union_id`（跨应用标识）与 `user_id`（这个地址对应的锚点账号），认人**union 优先**——
  同一个 union 在别的实例下露过面就用那个锚点，两行都指过去；拿不到 union 才退回老行为。
  `@` 翻译也随之从"反解锚点邮箱"改成直接读这一列（少一处拼法、多机器人共用锚点时也认得出）。
  另外，两台机器人接同一个群时（两台都开全量模式的话，群里每条人话都会各送进来一次），
  后到的那条会认出先落库的那条（同群、正文一字不差、几秒内、union 不冲突）——
  **不再建第二条消息**，只把这一侧的人接到同一个账号上，合并后的群里不会一句话出现两遍。
- **主站自己的两个 AI 发消息，群里不会重复**：同一个 Copree 群被两台机器人接着时，AI 自己起的
  话头没有来源可认（有 `reply_to` 的已经按 `channel_origin` 定死了归谁），两台都会退回
  "本群最近来消息那条"各发一遍。现在兜底这条路也要选举：所有通道实例都跑在同一个进程里，
  按"作者归属 → 有可用被动凭据 → 实例名"确定性选一台，每台各算一次得到同一个答案。
- **群聊合并时不再"谁都能代发"**：同一个 Copree 群可以被多个机器人接着（一个机器人接多个群、
  多个机器人接同一个群），而"这条消息来自哪个 QQ 群"原先只存在插件进程的内存索引里——另一个实例
  看不见，于是会退回"本群最近来消息的那条"兜底，把 B 群的消息回进 A 群。现在入站把会话标识写进
  消息行（`messages.channel_origin`，写法 `qq:<实例>:<群 openid>`），出口先认这条、再沿 `reply_to`
  往上找一层；标识属于别的实例就**什么都不做**（被动凭据本来就在对方进程里，抢着回只会发错群）。
  AI 的回复发出去之后也带回同一个标识，线程里的下一条照样认得。它与
  `channel_msg_id`/`channel_ref_idx` 同族：平台只存不用，通道自己解释。顺带把那份额外的内存索引删了。
- **QQ 私聊窗口过期改走互动召回，群聊不再假装"发得出去"**：窗口一过，旧代码把 `msg_id` 摘掉当
  **主动消息**发——腾讯自 2025-04-21 起已下线主动推送，于是消息只在日志里失败一次，QQ 里什么都没有，
  人在站内只看到 AI 说得热闹。现在按官方规则各走各的：**私聊**用 `is_wakeup` 发**互动召回**
  （对方主动对话后 30 天内 4 个周期——当天 / 1-3 天 / 3-7 天 / 7-30 天——各 1 条），额度按
  「通道实例 + openid」记在新表 `channel_wakeup_ledger`（重启不再重复花）；**群聊**直接失败，
  因为群既没有主动推送也没有召回字段。发送失败（窗口过期、召回额度用尽、本进程还没有被动凭据）
  一律在站内给 **AI 主人**发一条系统通知（同一目标最多 5 分钟一条），不再只写日志。
  顺带更正文档里两处过时口径：单聊被动回复是 **4 次**（不是 5），"每天每用户 2 条"那是**频道私信**的限制。
- **一个机器人接多个 QQ 群，各群各落点、各回各群**：回复路由原先按 **Copree 群**只存一个槽
  （`self._route[copree_group_id]`），而白名单允许一个机器人接多个 QQ 群——后说话的群把前一个顶掉，
  A 群的提问被回进 B 群；落点也只能是一个群（`copree_group_id` 单值）。现在：路由按 **QQ 群 openid**
  分槽存被动回复凭据（msg_id/seq/ts 各一份），出站先认"这条 AI 消息在回的那条站内消息来自哪个群"
  （站内消息 id → openid 的有界索引），认不出才退回该群里最近来消息的那个；新增配置键 `group_map`
  （`{"群 openid": Copree 群 ID}`）决定每个 QQ 群落到哪个 Copree 群，没映射的落到默认落点群。
  卡片上「最近见到过的群」每行多一个落点选择器（现有群 / 新建群），改完立即保存——后端允许部分保存，
  只写这一个键不会动凭据与策略。撤回也走同一条选路，不再按"唯一的那个群"撤。
  没有被动凭据时（刚重启、或这条 AI 消息不是回给 QQ 来消息的）留一行日志，不再静默丢。
- **通道页的顺序改成「先连上、再配对、最后落点」**：`AppID`/`ClientSecret` 过去和落点群、白名单、正文格式
  挤在同名的一张「通道配置」卡里，而「配对」压在整页最下面——要先翻过所有配置才知道要批准谁。现在字段由
  插件自己标 `credential`（卡片不猜字段名），卡片按「连接凭据 → 配对 → 其余通道配置」渲染；没有凭据字段的
  通道（NapCat）不显示那一块。
- **Copree 的 /dsh 也能发斜杠命令**：DSH 自己的命令（/compact、/goal 这类）过去只能在 DSH 的输入框里敲——
  从 Copree 投过去的任何文本都会被当成消息交给模型，命令不执行。现在输入框多一个「命令」按钮：菜单列出该会话
  可用的命令（名字 + 说明，数据来自 DSH 的 commands 服务，Copree 侧不写死任何命令名），需要参数的填进输入框、
  不需要的直接跑；手敲 `/名字` 也走同一条链（识别口径与 DSH 的 parseCommand 一致：字母开头的标识符 + 可选参数）。
  两端各加一层、都只做透传：插件新增 `/copree-bridge/commands`、`/copree-bridge/command`（`sessionId → agent`
  的换算在插件里，命令的注册与执行全在 DSH 本体），Copree 后端对应 `GET /admin/dsh/commands` 与
  `POST /admin/dsh/command`。命令不进模型、不占一轮对话，结论与 DSH 的 command/run、command/done 事件同源。
  插件版本低于本改动时两条路由回 501，菜单里直说「更新插件并重启 DSH 后可用」，不谎报成「这条会话没有命令」。
- **表情包做成插件，核心只管机制**：表情该由资源包提供，不该写死在主站里。新插件类别 `emojipack`：
  一个目录 + `plugin.json` + `emoji.json`（`usage` 用法说明 + `faces:[{id,name,emoji,file}]`），
  和皮肤/技能一样在「能力与扩展」里开关，也能走插件商城上传 zip 安装。核心补齐四件事：
  ① `GET /plugins/{id}/assets/{file}` 下发包里的图，白名单是 `emoji.json` 声明过的文件，
  只发 png/jpg/gif/webp（SVG 在同源下会带出脚本执行面）；② `GET /plugins` 用 `emoji_pack` 字段
  带上已开放的表情目录（图片不鉴权，同头像那条路由——`<img>` 带不了 Authorization 头）；
  ③ AI 的 tools 段常驻一行「有哪些包 + 怎么写」，具体表情名走新工具 `list_emoji_faces`
  （清单不常驻，包一多就是每轮固定的上千 token）；④ 前端渲染层与输入框共用一份表情表，
  输入框在装了包之后多一个表情按钮。
  正文里的表情定死两种规范写法（改之前先读 `catalog` 顶部那段）：**标准表情就是 unicode 字符本身**
  （Unicode 的表达方式，各通道天然可用，无需解析），**自定义表情是 ASCII 短码 `:id:`**
  （Slack / Mastodon / Misskey 同款；短码处于全局命名空间，包作者按 `<包>_<脸>` 命名，内置包即 `qq_shy`）。
  早期自造的 `[表情:名字]` 降级为兼容输入：群聊与私信同一个入口 `catalog.normalize_emoji_text`
  把它换成上面两种，历史消息渲染仍认；于是库里、AI 上下文、导出、联邦、通道出口拿到的都只是
  字符或标准短码，谁都不用再解析一遍。前端按同一契约插入——有字符的直接插字符（输入框里立刻就是
  表情），只有图的才插短码；发往 QQ 时字符照发，仅图片的表情去掉（官方 API 不回传富媒体）。
  内置零资源的 `emoji-qq`（76 个 QQ 经典表情，名字与 QQ 一致，QQ 来消息里的 `<faceType=…>`
  入站即归一成对应的 unicode 字符）。
- **世界可以给 AI 发事件**：世界程序用新工具 `emit_ai_event`（或受控 API
  `POST /world/{id}/api/ai_event`）主动通知 AI——补货、结算、剧情变化之类；收件人由世界决定
  （按群/AI 的 id 或按类型选），AI 用自己写的 `world_event` 规则接；没人接的事件会把它叫醒，
  它可以直接写一条规则让下次自动跑。事件名只允许小写字母数字下划线，有大小与频率上限。
- **好友申请也能交给规则处理**：AI 可以给好友申请写规则（自动通过/拒绝，并可带一句话）；
  带的话在"通过"之后发出去（那时已是好友），拒绝时发不出，如实记日志。
- **触发组合规则**：插件、平台内置与 AI 自写的决策技能共用一套「条件组合 + 动作 + 作用域」规则。
  条件只有一种规范写法（and/or/not 任意嵌套 + 内置运算，可用命名空间扩展自己的运算与判词），
  动作可扩展（内置 deliver 投递、silent 静默；自定义动作的产出只落在结果的 _trigger 命名空间里），
  scope 决定投几次（frame：帧内一次，帧结束或换帧后再投；always：每次）。信任分级：平台 > 插件 > AI，
  AI 写的规则只能用 deliver。校验带嵌套/节点/正则规模闸，另有 explain 逐条给出命中原因，不做黑盒。
  状态挂状态帧，没规则盯着的工具调用零开销。第一个用例：web_search 的「先回复、再核实」
  不再常驻系统提示，改为首次搜完投一次。
- **搜索升级：多检索式 + 相关性闸门 + 自动回退**：`web_search` 新增 `queries`（1~4 条并行）、
  `exclude` 负向词与 `per_domain` 域名限量；某条查询 0 结果时按「去标点 → 拆粘连词 → 换后端」
  自动重试，全空则给出让模型向用户索要官网/GitHub 链接的下一步提示。结果改为按字面相关性
  过滤（搜索引擎对冷门词不返回空集，而是塞无关填充）并按实体命中 + 域名权威 + 新近排序，
  再做 URL/标题/内容指纹三层判重。必应优先走 RSS 出口（无广告位、结构稳定），
  传输出错或整页空手自动重试一次——它偶尔会整轮拿不到结果，曾表现为「平台搜不到、浏览器搜得到」。
  结果带域名与来源权重 authority，是不是官网交给模型自己判断；搜到官网或官方发布时，
  建议先及时回复对方、再点进去核实版本与时间。
  后端表见 docs/dev/web_search.md。
- **决策技能可以「静默」**：`do.action` 新增 `silent`——命中即到此为止，不代发、也不唤醒本体，
  用来声明"这种消息不值得理"。此前只能给 `reply_template` 塞一句空话，或让 `run_script`
  打印空 JSON 绕过去；`silent` 与 `notify=true` 互斥（静默和唤醒只能选一个），校验时当场拒绝。

- **站内弹窗认 @ 了，正文也变成人话**：常驻通知的 push 载荷新增两样——`preview`（@令牌换成
  人名、Markdown 排版符号去掉、链接只留文字、纯附件给成 `[图片]`/`[3个文件]`；只在正文真有
  令牌时才查一次库，没人开着浮窗时连这次整理都不做）与逐收件人算出的两个标记：`mentioned_me`
  （点名到你个人）与 `mentions_all`（@all）。前端据此把被点名的弹窗换成 @ 图标 + 红色强调、
  不自动收起，标题分别挂「有人 @ 你」/「@ 全体成员」（其余仍 6 秒后收）。
  **免打扰语义**：免打扰挡的是"常规消息"而不是"别叫我"——点名到你个人照弹（与平台既有的
  「免打扰挡闲聊但 @ 穿透」一致），@all 不破例（喊所有人不该打扰关掉免打扰的人）——
  @ai 是叫 AI，两种都不算到人头上；没开免打扰的群任何消息照旧弹。
  同一个决定的三处执行点一次改齐：浮窗（弹）、标题未读计数（免打扰群里被点名到个人记 1，
  不把几十条闲聊一起算进来）、侧栏「@你」标记（不再被免打扰压掉）——只改一处会让用户
  看到自相矛盾的行为，比三处都不破例更糟。
- **`plainify_markdown` 会把标识符里的下划线吃掉**（**改之前就有的 bug**）：斜体规则无脑配对
  `_..._`，AI 写的 `snake_case_name`/`file_read` 会变成 `snakecasename`/`fileread`——
  QQ 纯文本降级一直如此，站内浮窗接上这条链路后同样受影响。按 CommonMark 的「词内下划线不算
  强调」加上边界判定；顺带修掉纯图片消息（`![](url)`）被洗成空白——现在退回 `[图片]` 占位。

- **管理台在大屏上不再"一条线贴左边"**：页签的宽度档位过去是各页自己写的（`max-w-lg` / `max-w-2xl` /
  `max-w-3xl`），且一律左对齐——1920 宽的窗口里，平台设置只占 512px，右侧空 1000 多像素，
  各个页签之间也各写各的。现在档位只声明一处（`pages/console/workspaces.tsx` 的 `width` 字段），
  由 ConsolePage 统一套 `PAGE_WIDTH`（与 PageShell 共用同一张表）并居中：表格/网格铺满，
  表单类收窄居中。宽屏靠"列"填满而不是把一张卡拉长——平台设置拆成成对的两列卡片（同排自动等高，
  行才对得齐）+ 独占行的动作；认证设置用两列自然配平（`columns-2` + `break-inside-avoid`）。
  移动端仍是单列，未受影响。
- **管理台首页改成"点进来就知道要处理什么、能去哪"**：最上面一栏是**需要你处理**——待审申请、
  疑似攻击来源、失败被锁、API Key 池没有启用的 Key、备份缺失或超过 2 天没跑、维护模式开着；
  每条一句话 + 一个跳转，点进去就是带好筛选的目标页，一条都没有时只显"一切正常"（不给导航项
  随便挂红点——红点一多就没人看）。下面一线六个数字（用户 / AI / 群 + 近 24 小时对话轮次、失败登录、
  新用户），再往下是「最近访问」（本地记最近 5 个页签）与按工作区平铺的「全部入口」——左边栏只列
  当前工作区，跨工作区原本要点两次；20 个页签全部取自 `workspaces.tsx`，以后加页签首页自动跟上。
  六处数据并发取、各自失败只空一段。版面依据与外部实践对照见 docs/dev/console_home.md。
  版面用主站品牌四色编码语义——金=需要你处理、紫=存量/动作、玫瑰=风险、薄荷=正常：
  同类元素形状字号一致，色相只区分不同类；色块一档透明度、渐变全是静态 Tailwind 类，不吃帧。
  顺带把左边栏底部的「返回应用」挪到顶部（"离开"是随时可能点的动作，不该跟着列表长度往下跑），
  并去掉了 `GET /admin/overview` 里恒为 0 的占位字段 `pending_vector_requests`（首页那张卡
  一直在显 0），待审申请改从 `/requests/pending` 取真实值。
- **管理台多了「运维总览」一屏**：给不看日志的人看的数字——登录成功/失败（各带涉及账号数）、
  疑似攻击来源（范围内失败 ≥ 5 次的来源 IP 或被撞账号，附最多的一条）、已拦截（锁定挡回 +
  限流挡回）、失败被锁（打满阈值即锁）、对话轮次（含消息条数）、新用户（含当前总数），
  带近 24 小时 / 7 天 / 30 天切换。数字全部来自一处聚合接口 `GET /admin/ops/overview`：
  审计表（登录 / 失败 / 锁定 / 注册）+ 库表计数 + 认证限流的进程内计数（页面上照实标「重启归零」）。
  顺带给审计的失败行补了结构化的 `details.kind`（fail / locked）：聚合不再靠匹配中文文案，
  「登录失败」与「被锁定挡回」也不会重复计数。这一屏放在「通用」工作区、跟在「总览」后面——
  打开管理台第一眼就是它，不必再进「监控」。

### 🐛 修复

- **注入 prompt 的记忆正文不再被切成半个标记**：记忆正文按 300 字硬切，切在 `**加粗**` 中间
  就把半个标记漏进 prompt，渲染出来是字面星号，看着像内容坏了；切点还常常落在句子中间。
  现在收口到一个 `_clip_text`：优先贴行边界收（首行太短就不贴，免得白扔大半预算），
  末尾若留着半个 `**` 先丢掉再补平，最后加省略号。同一文件里存记忆时的 500 字截断、
  标题的 60 字截断也一起走这个函数。真实库里 10 条长正文 + 7 组边界用例全部通过。
- **「更换头像」里的图片不再全是空白格子**：缩略图用 `<img>` 直接指 `/api/fs/download/{id}`，
  而 `<img>` 带不上 Authorization 头，这一跳全是 401，于是十来个格子都只剩占位图标（点进去选却是好的，
  因为那条路径自己带了头）。地址拼接原本在四处各写一遍，现在收敛到 api/client 的 fileDownloadUrl 一处
  ——token 走 query，嵌入模式与桌面端的 base 差异也在那里处理。实测弹窗里 22 张缩略图全部 200 加载。
- **收起后的块底下不再多一截**：块头与正文之间的 6px 间距挂在折叠容器内部，而网格的 0fr 压不掉
  子项自己的 padding（换成 margin 也一样，实测都是 6px），于是收到底还剩一条空档。现在收到底改为
  整块不再渲染（display: none），这 6px 随内容一起消失；展开动画仍是原来的高度过渡，导出件同理。
- **日志正文里靠空格排版的层级不再被 Markdown 抹平**：记忆索引那种树状清单（admin_instructions/ 下面
  缩进两层）是拿行首空格表示层级的，而正文走 Markdown 渲染——它会把段落续行的行首空白当排版噪音抹掉，
  整棵树因此被拍平。现在按空行切段，段内有两行以上「行首缩进且不是列表/引用语法」的行时，
  把该段的行首空白换成不换行空格再交给 Markdown：缩进留得住，段里的加粗 / 链接 / 行内代码照旧渲染。
  一开始试过整段按原样等宽渲染，结果段里的 ** 全变成字面量，那是另一种失真，换掉了。
- **下载 HTML 时按钮不再像失灵**：导出要先把分片渲染补完再落盘（394 块约 2 秒），
  这段时间按钮显示「正在准备…」并禁用，落盘后复原；重复点击也不会叠出第二次导出。
- **群视界入口弹窗认错了「高度」，也认错了群**：弹窗和遮罩原来挂在消息区上（`absolute inset-0`
  相对 ChatView），于是同一块群聊面板里，面板顶部的标题栏（群名、成员、设置）露在遮罩外面，
  弹窗也跟着偏下；更要紧的是切换群聊时这两个状态没跟着走——从绑定世界的群切到没绑定的群，
  遮罩还盖着、按钮还指向上一个世界。现在门渲染进群聊面板容器（ChatArea 把面板节点交给
  ChatView 当浮层宿主），遮罩与弹窗都以整个面板为界；切群时绑定状态与弹窗一起归零，
  未绑定世界的群（`/worlds/by-entity` 回 404）自然什么都不出现。顺带补上少了的入口：
  在世界门里选了「标准界面」之后，面板顶部常驻一条「去沉浸式界面」，否则这次进群就再也
  找不到沉浸入口。四句文案一并收进 i18n（zh/en/ja）。
- **看着 A 会话，B 发来消息时聊天列表一动不动**：侧栏靠 `chat-refresh` 事件刷新，而事件过去
  只有 ChatView 在发——那条连接只订阅**当前**会话，别的会话来了消息它压根看不到（弹窗那条
  常驻连接才收得到全部会话）。于是只有「正在看的那个会话」才会让侧栏更新，其余会话既没有新
  预览也没有红数泡，直到你点进去才补上。现在常驻通知连接收到会话消息（群消息/私信/邀请卡）
  就把那一条就地落到会话列表上（预览、时间、未读），与弹不弹窗无关——免打扰、正在看、
  标签页在后台都只是不弹而已。
- **会话列表收成一份，每条消息的列表请求从 6 次降到 0 次**：侧栏、标签页未读计数、站内弹窗
  缓存三个消费者过去各自去拉 /groups + /dm/sessions，同一条消息惊动三家就是三倍请求；
  而这两个接口并不便宜——实测这个账号（16 条私信）一轮 146 条 SQL、1.35 秒，也就是正在看的
  会话每来一条消息就吃掉约 4 秒数据库时间。现在列表只有 hooks/useChatLists 一处：同一时刻
  的多次调用合并成一次往返；新消息就地改那一份（零请求）；已读落库成功后清零那一项；只有
  「列表本身可能变了」（建群、退群、收到新私信、自己发过消息、断线重连、窗口聚焦）才真的重拉。
- **红数泡的口径改成「没在看」**：贴在一个会话的底部、窗口也看得见，那几条就是读了，红数泡
  不该亮——而且**一瞬间也不该亮**。此前侧栏只照后端回传的未读数画：贴在底部收到新消息照样
  先算未读，私信得离开再进来（拉消息顺带标已读）或者回一句才抹掉，群聊更只有进会话那一次
  会标——未读清不清，跟你到底在看什么没关系。现在「正在读哪个会话」收在一个模块级真相里
  （ChatView 上报「贴在这个会话底部」，切到后台就不算），侧栏据此对那一项直接按已读画
  （是判定，不是等回传再抹），ChatView 据此把已读同步回后端：进会话、滚回底部、收到新消息、
  标签页切回前台四条路径共用一个收口。私信补了 `POST /dm/{id}/read`，与群聊的
  `/groups/{id}/read` 对称；私信的 UPDATE 也收成 `mark_dm_read` 一处（拉消息、拉详情、
  主动同步三条路径共用）。顺带把 ChatView 里「贴底状态」的两处写法（state 与 ref 各写各的）
  合成一个写入口，别再出现「看着在底部」和「其实翻走了」同时成立；程序化滚到底也如实记成贴底，
  否则点完「回到底部」未读清不掉。
- **管理台「清理文件」其实一直打不开**：cleanup_files 把结果行赋给了局部变量 settings，
  遮蔽了模块级的那个 settings，于是函数开头第一句 settings.avatars_dir 直接
  UnboundLocalError——这个按钮一按就是 500（也因此从没误删过任何东西）。改名修好。
  同时把它的行为从"直接删"改成**搬进 avatars_trash/ 保留 7 天**：一张头像变"无引用"
  往往只是瞬时状态（上传中的中间态、指针被清空但原图还在、三处入口漏写一处），真删掉
  就再也捞不回来；刚动过 7 天的文件不碰，回收站过期自动清。搬进回收站时把时间戳重置为
  "此刻"——os.replace 会保留原 mtime，否则旧文件会在同一轮里被自己的过期清理删掉。
- **站内弹窗把会话号当人名**：私信弹窗上出现了「12_106」这种数字，那是**会话 id**
  （两个用户 id 拼的）。弹窗侧读的字段是 `partner_name` / `peer_name`，而
  `/dm/sessions` 返回的是嵌套的 `partner.name`（侧栏、转发弹窗读的都是它）——两个都不存在，
  于是退回 `session_id`。现在与别处同一处读法取 `partner.name`，取不到就留空
  （宁可不显示，也别把会话号顶在人名位上）；会话刚建立、列表缓存还没刷新时，
  用推送里带的说话人名字兜底。
- **i18n 静态检查漏了 logs 分区**：检查脚本的命名空间文件表里没有 `logs.ts`，
  `logs:*` 的键全被报成「缺 zh/en/ja」（运行时其实是好的）——这份检查因此静默失效。
  补进表里后恢复有效（23 个用到、37 条文案，无缺失）。
- **同一个 AI 显示成"某某、某某 等2人"**：活动指示器（正在思考/输入中）在群里按 `agent.id` 存进
  状态表、却按 `user_id` 广播出去，前端按 `user_id` 认人——进会话时 `/activity` 恢复进来的是
  `agent.id` 那条、实时事件又加一条 `user_id`，同一个 AI 就占了两个位置，而且恢复出来的那条
  永远清不掉。私信更直接：事件里发的是 `agent_id`，前端读 `user_id` 读到 undefined，恢复那条
  一直挂着。现在两处（群 + 私信）统一按 **user_id** 存、按 user_id 发——与会话里其他地方的
  "说话人"（`messages.sender_id`）同一把尺，并加了一条静态断言盯着这个 id 空间别再分叉。
- **QQ 长消息后半段凭空消失**：单条有长度上限（超限**整条被拒**，错误码 40054007，不是截断），
  旧代码按 `TEXT_LIMIT=1000` 一截了事（真机上 AI 那条 1733 字的消息只发出去前 1000 字），
  AI 自己都发现"被截断了"。官方只给错误码、不给数字，所以**不猜死常量**：**整条先发**，平台说
  超长才把这一段二分重发——在"认过的长度"和"刚被拒的长度"之间取中点，还没有认过的就砍半；两侧
  边界都记下来，下一条比被拒的长度短就直接整条发，不再拿同一个长度撞第二次。发送端不再二次截断
  （那会把整段悄悄吃掉一截）。拆出来的每段仍走同一次被动回复（同一个 msg_id、序号递增，官方允许
  群 5 次 / 单聊 4 次），额度用完了会如实告诉 AI 主人"末尾 N 字没发出去"，不假装发全了；
  实测到的两侧边界也随通道状态暴露。
- **`union_openid` 只在成员信息接口里稳定返回**：事件载荷里那个字段常常是空的（官方也写了
  "可能为空"，真机确认），所以收到群消息后若为空就按需调一次
  `GET /v2/groups/{group}/members/{member}` 补拉并缓存一天（空结果也缓存——那接口只有 30 QPM）。
  该接口**仅白名单机器人可用**（错误码 11253），没权限时记一次警告就不再撞，行为退回原样。

- **新建 AI 的弹窗把名字那栏写成「群聊名称」**：`CreateAgentModal` 与两处 AI 设置弹窗（会话里的详细设置、
  AI 设置）复用了群聊的键 `chat.groupName`（"群聊名称 *"），给 AI 起名时提示成"群聊名称"——同一个键
  表达两件事，改文案时还会互相带偏。新增 `modal.agentNameLabel`（AI 名称 * / AI name * / AI 名 *）三语，
  三处改用它；群聊创建仍用原键。
- **评审六条（前端）：标题所有权、通知过滤边界、气泡底色判定、输入框高度**：① `useWebSocket` 与
  `useDesktopNotification` 各开一个 interval 写 `document.title`（800ms 与 1000ms 互相覆盖，聚焦时还会把闪烁
  标题当成"原标题"存下来），新增 `utils/docTitle` 作为标题的唯一出口：一个未读数 + 一个闪烁定时器，
  两侧只报意图（`setUnreadCount` / `startTitleFlash` / `stopTitleFlash`）；顺带补上卸载时停闪烁（原先那条
  interval 会一直在后台改标题）。② `useNotificationSocket.isViewing` 用 `startsWith` 前缀比路径，
  `/chat/gm/39` 会被 `/chat/gm/3` 命中——在群 39 里时群 3 的消息不弹窗；改为整段路径比（相等或后跟 `/`）。
  ③ `MarkdownContent.colorize` 只看 `isMine` 决定彩色文字的深浅，而 `MessageBubble` 的表格变量看
  `isMine || 主题`：深色主题下别人的消息出现"表格按深色底、`[red]` 按浅色底"的错配；抽出 `useBubbleDark`
  一处判定（实测深色 55 + rgb(255,100,100)、浅色 237 + rgb(220,50,50)，两边始终同套）。
  ④ `ChatInput` 的高度是把"拖拽高度"和"自动高度"相加，公式里缺了单行基准，且量的是 `scrollHeight`（不含边框）：
  多行时永远差 2px、底部挂着一条细滚动条。现在高度 = `max(单行, 拖拽下限, 内容高度)`，内容高度按 `scrollHeight + 上下边框`
  量，拖拽手柄改存"总高的下限"（实测 1/2/4 行 = 42/62/102px，`scrollHeight === clientHeight` 无溢出）。
  另外：重连首次延迟按注释回到 1s（原先自增后再算，首次就是 2s）、错误 toast 的定时器随卸载清理、
  `onmessage` 的缩进对齐、附件大小复用 `formatFileSize`（不再出现 1024KB）、标题闪烁文案走 `chat.newMessages` 三语。
- **评审七条：逐条核实后的修复（含三处真风险）**：① `resolve_emoji_text` 与前端同名函数原先按
  "反引号奇偶"切代码段——标准围栏没事，但正文里一个**落单的反引号**会把后面整段代码块翻成"代码外"，
  代码里的 `:param:` 被当表情吃掉（已实测复现）；改为按 CommonMark 的等长 run 配对定界，前后端同一口径。
  ② `scan_disk()` 每次调用都遍历目录 + 解析 JSON，而它位于通道类型、皮肤变量、表情目录这些热路径上；
  现按**目录签名**（子目录及下钻一层的 name+mtime）缓存，签名一变立即重扫——纯 TTL 缓存会漏掉
  "刚建的插件目录"，实测把 `test_channel_pairing` 打挂 7 例，所以签名是必需的，TTL 只当兜底。
  ③ 皮肤值只校验 `startswith("#")`，`#zzz` 这种会静默写进 CSS 变量；改为 hex 白名单。
  ④ 表情 `emoji` 字段原先静默截断到 8 个字符，组合序列（ZWJ + 肤色，一家四口带肤色是 11 个 codepoint）
  会被切成半截表情；改为上限 32、超限忽略该字段并记警告（有 `file` 的脸仍保留）。
  ⑤ `default_enabled` 在扫描与入库两处默认值相反（一真一假），统一为真并注明两处必须一致。
  ⑥ `enabled_emoji_packs` / `scan_disk` 改为返回副本；其中 `scan_disk` 的副本只保护第一层，
  嵌套块（channel / guide）仍与缓存共用同一个对象——原先注释写成"随便改都不会污染"，已按实际写清
  （实测：改第一层不脏缓存，改 `manifest["channel"]["kind"]` 立刻污染到签名或 TTL 变化为止）。
  ⑦ `sync_plugins_to_db` 的 `execute` / `delete` / `add` / `commit` 全都发生在 `_ensure_repo` 之后，
  仓库契约本就声明并透传了这四个方法（不是一半仓库一半 session）；但变量名还留在 `db` 上，
  读起来像混用，已改名 `repo`，并补一例"传 session 与传 repo 结果必须一致"的测试守住契约。
- **评审六条：滚动收尾动作与组件定义位置**：① 切对话时 `isAutoScrolling` / `prevScrollHeight` 没归零——
  旧对话那次 `scrollToBottom` 排的"500ms 后放下标记"若没跑完，新对话的滚动监听会整段 early return，
  底部状态与跳转按钮不再更新；②③ "滚到底"、"定位未读"、"跳未读后的 200ms 定位"、"Tauri 窗口 3 秒没开成
  就整页兜底跳转"这四个定时器都是裸 `setTimeout`，切对话清不掉（跳未读那条若在 200ms 内切走，会把旧对话的
  id 与高度表作用到新对话上，把人家滚到随机位置）；现全部并入 `schedule`（"这一屏的收尾动作"只有一个入口），
  并在进入新对话时显式归零三个跨屏标记；Tauri 兜底另加"还在等这次窗口"的待定标记，用户改点
  「在此标准界面打开」即作废。④ `DmAvatar` / `CollapsibleHeader` 定义在组件内部——每次渲染都是新的组件类型，
  列表里每个头像都被卸载重挂（浏览器实测：重渲染后旧节点 `isConnected=false`，提到模块级后 29/29 保持连接）；
  ⑤ 排序函数同理提到模块级，`useMemo` 依赖里不再有"要不要写它"的问题。⑥ `tableVars` 的 memo 依赖只有 `isMine`，
  却读 `<html>` 的 dark class——那个 class 由 ThemeProvider 在 effect 里同步，渲染阶段读到的还是上一个主题，
  切主题后气泡里的表格配色不跟随（首屏暗色也会先按亮色画）；改为取主题上下文的 `theme`。
- **消息浮窗与各处预览看不到表情**：通知浮窗、输入框上方的引用条、气泡内的引用块、会话列表预览原先都
  直接输出正文。新增 `EmojiText` 组件与 `renderEmojiPlain`（只能拿到字符串的场景），四处统一走同一份
  表情表：字符照出、仅图片的表情画成行内小图、纯字符串场景退成 `[名字]`。
- **QQ 里引用某条消息发过来，进 Copree 只是一段平文本**：QQ 把"引用"当成另一种消息事件
  （`message_type=103`），被引用的内容在 `msg_elements` 里、被引用那条的索引在
  `message_scene.ext` 的 `ref_msg_idx` 上；而入站只读了 `content` 正文，`msg_elements` 仅用来打一行
  日志，`ref_msg_idx` 从未解析——站内 `reply_to` 恒为空，引用块自然画不出来（发出去的那半边是好的：
  出站用 `message_reference`，与入站是两条独立的路）。现在按 `ref_msg_idx` 对
  `messages.channel_ref_idx` 找回被引用那条并落成 `reply_to`：入站记自己的 `msg_idx`、出站记
  `ext_info.ref_idx`，两端本来就是同一个索引体系，所以一条 where 就够（AI 自己的消息被引用也认得出）。
  库里找不到（那条消息来时机器人不在线）就不猜 id——引用错人比不引用更糟。只引用不打字的空引用也照样
  落库，正文带上被引用的原文，AI 才接得住"他指的是哪句"（引用块只给人看，AI 读的是正文）。
  顺带把腾讯塞在正文里的表情标记 `<faceType=1,faceId="6",ext="…">` 归一成 `[表情:害羞]`
  （`ext` 是 base64 的 JSON，带表情自己的文本），不再原样显示成一段标记。
- **监控页长时段曲线一次要拉近万个原始点**：`GET /admin/metrics` 原样返回 `agent_metrics` 里窗口内的每分钟快照，
  7 天近万行 1.6MB，recharts 给每个点生成一段路径——曲线 `d` 属性四十万字符，点一下 7d 主线程要 2.06 秒。
  趋势本不需要这么细，聚合收到 `app/services/infrastructure/metrics_timeline.py`：按采样点等距分桶，
  点数收敛到 `TIMELINE_MAX_POINTS`（360，已远超一像素一个点）；归并时计数器求和、延迟与错误率按各分钟的调用数加权、
  队列取峰值，总量与时间跨度都不因降采样改变（实测 7 天 9938 行 → 360 点，`llm_calls` 两边同为 593）。
  趋势也顺手只发曲线要用的标量——`willingness` / `errors` 是「某一刻的分布」，属于 live 快照，
  不再随每个点重复发（7 天 321KB）；查询只取时间戳与快照两列，省掉整行 ORM 水合。
  7 天响应 1.6MB → 49KB、切 7d 的主线程耗时 2.06s → 0.35s。1 小时与 6 小时窗口仍在 360 点以内、分辨率不变，
  24 小时起是 4 分钟一个点。
- **头像上传只看声明的 content-type，坏字节会把旧头像顶成裂图**：用户 / AI / 群聊三处头像入口各写一遍
  类型白名单，而且都只信上传方声明的 content-type——把 SVG（或任意文件）谎报成 `image/png` 就能过；
  `compress_avatar` / `make_avatar_thumbnail` 解不开时又把原字节原样退回，于是接口 200、落盘一个打不开的
  `.jpg`，而旧头像文件在写新文件之前就已经删掉了（用户看到的是裂图，原图不可恢复）。校验收到
  `app/utils/avatar_upload.py`：类型、大小（用户/AI 取运行时生效值，与 `/user/config/upload-limits`
  告诉前端的那份一致）、以及字节真能被 Pillow 解开——三项全过才动旧文件。群头像原先连类型白名单都没有，
  一并纳入；顺带把超大文件的提示统一成「头像不能超过 N MB」。
- **头像地址坏掉时气泡露出裂图图标**：消息气泡的 `<img>` 没有 onError 兜底，地址 404 或文件损坏就直接是
  浏览器的裂图图标加 alt 文字。现在加载失败退回无头像分支的渐变底 + 首字母，头像 URL 变化后重新给一次机会。
- **控制台「系统监控」页一进去就整页错误**：延迟趋势图给 `messages_per_second` 那条 `Line` 指定了
  `yAxisId={1}`，但图里只声明了一根不带 id 的 `YAxis`（默认 0）——recharts 直接抛
  `Invariant failed: Specifying a(n) yAxisId requires a corresponding yAxisId on the targeted graphical component Line`，
  错误边界接管整页。延迟（秒）与吞吐（条/秒）量纲不同，本就是双轴图：补上 `left`/`right` 两根 `YAxis`
  并给两条线各挂一根。实测该页恢复正常（左轴 0~1.8s、右轴 0~4 条/秒、两条曲线都在）。
  此前只要所选时段有指标数据就必崩；没数据时整块图表不渲染，所以逐页扫页签时没暴露。
- **用量页只剩最近几天**：用量统计原先直接聚合 `ai_conversation_logs`，而这张表为控体积按
  **条数**滚动删除（每个 AI 只留最近 30 条，每条含整段 messages）——裁的是条数不是天数，
  越是天天在聊的 AI 覆盖的天数越少：实测有 AI 的 30 条只摊到一天多，全站近 30 天只剩 8 天有数
  （09-11 到 09-21 整段空白）。用量不再借对话日志的账：新增 `usage_daily`，按
  「日期 + AI + 模型」每天一行累加（`ON CONFLICT` 自增），只增不删，与日志留存彻底解耦；
  迁移时把现存日志聚合回填一次。用户端总览与每日、控制台全站与按用户与每日这几处统计
  全部改读它，接口返回结构不变；顺带修掉世界 AI 用量那半边漏了日期区间（选几天都算全量）的口径。
  代价是零用量的轮次不占行，「有数据的天数 / 活跃 AI 数」会比按日志数略少。
- **控制台的「用量分析」和「系统监控」两个页签一直是空的**：`admin` 路由自带 `prefix="/admin"`，
  这四个端点又各自写了 `/admin/…`，实际挂在 `/admin/admin/…`，而前端调的是 `/admin/…`，
  一律 404——用量页被 `catch` 吞掉后显示「无数据」。去掉重复前缀；顺带补上
  `/admin/usage/global/daily`，此前「全站每日 token 消耗」那条曲线取的是**第一个 AI** 的数据
  （原注释里自认是示意），现在是真的全站。
- **审计页一进去就是错误页**：日志页首帧 `data` 还是 `null` 时就渲染表体，`data.items` 直接抛错，
  React Router 的错误边界接管整页——运维总览卡片点进去的下钻（`?tab=logs&log_type=…`）正好落在这页。
  补回加载守卫；顺带用浏览器把 20 个页签逐个打开扫了一遍，确认没有别的页签在首帧崩。
- **改了 AI 的名字，会话列表里还是旧名**：AI 在 `users` 表里另有一行账号，`username` 是建号时
  抄的一份名字（重名还要加后缀），改名只写 `agents.name`——两份名字从此各自漂移。可"人看得见的
  名字"有十来处直接读 `users.username`，于是同一个 AI 在私信列表和会话头是旧名、在消息气泡里是
  新名（气泡那条路读 `agents.name`）。显示名现在收敛到一个入口 `app/utils/display_name.py`
  （AI 取 `agents.name`，其余取 `username`，查不到给「用户{id}」）：私信列表 / 会话头 / 消息发送者、
  @ 提及渲染与预览、群聊发送者名与「@名字 → <@!id>」归一、好友申请与群邀请列表、聊天记录导出、
  世界事件与决策技能、以及 AI 自己的私信上下文（对方是谁、其它私信会话列表）全部走它。
  `resolve_member_ids` 的键也随之改成显示名——此前改名会让「@新名」在入口归一时匹配不上、
  连不成 `<@!id>`。顺带修掉私信上下文里那次白查：`partner_name` 查了名字却没赋值，
  私信提示里一直写「对方」。不迁移数据、不动唯一约束：`users.username` 继续当账号句柄。
- **登录可以无限次试、失败了还查不到痕迹**：`/auth/login` 此前既不限速也不记失败——审计里只有
  成功那条，撞库全程隐形。现在：同账号 15 分钟内失败 15 次锁 5 分钟，解锁后再犯翻倍（上限 1 小时）；
  同来源 IP 另有更高阈值（docker 端口映射下后端只看得见网关地址，阈值一低，谁都能把全站登录锁住）。
  `/auth/*` 加了中间件限流：凭证端点 30 次/分、其余 240 次/分（`/auth/me` 这类每次页面加载都调）。
  登录事件一律写审计：成功是 `login`、失败是 `login_failed`（带原因、IP、锁定秒数与账号），
  **都不再受 `audit_user_actions` 开关影响**——那个开关管的是行为流水，而登录是安全事件。
  失败那条写在**独立会话**里当场提交：请求会话在 `get_db` 里遇异常就回滚，挂在它上面写等于没写；
  锁定期内重复的失败尝试每分钟最多留一条，免得审计变成写放大入口。
  细节与已知边界（进程内计数、重启即解锁、多进程时换 `utils/rate_limit.py`）见安全指南 §3.6。
- **中文查询搜不到、或者搜到一堆废页**：线上真机两条查询暴露了闸门的两头失灵——
  「数字生命 AI 群聊 项目 开源」按「任一二元组命中」放水，bing 给的 10 条全过闸，顶上是
  「阿拉伯数字书写规范」和「数字转大写工具」；而「赛博生命 CyberLife 数字生命 AI 社区 项目」
  里模型自己音译的 CyberLife 成了硬条件，一条中文结果都不含这个词，10 条全被丢掉，
  最后返回我们自己的提示语（模型把它当成「搜索引擎说没有」转述给了用户）。
  现在闸门分语言：中文侧按**非泛词汉字块**判（整块命中或长块过半，泛词表补到 40 多个词），
  中英混排时拉丁词**只加分不否决**，引号里的中文短语整串必须出现（引号也不再被抹掉）；
  纯拉丁查询仍是实体词全部命中。**回退判据也换了**：引擎解析为 0 / 超时时才换后端重跑同一句，
  引擎给了但全被闸门拦下就换检索式（此前一律换引擎，6 次请求全废）。
  空手时的提示语改成说事实：哪几家引擎、取回几条、是引擎没给还是检索式没有实体词。
- **web_search 串行等引擎，慢且中文上劣质结果会挡掉更好的引擎**：一轮改成所有后端**并发**，
  检索式轮转铺开（每条至少被两家搜过，请求数只有「每家都跑全部」的一半），
  多引擎同时给出的同一 URL 记进 `engines` 并在排序里加分（共识信号）。
  两段等：先等 5 秒（已有结果就不再等慢的那家），一条没过闸才等到 8 秒硬上限；
  单请求超时收到 4 秒，抽风的引擎在本轮内重试一次。线上那两条查询的耗时从 9 秒降到 0.5~0.8 秒，
  且真结果由 360 给出（旧实现里必应的废页会先填满配额，360 根本没机会）。
  取舍与参考实现（nexus-rs / SAC_search / web-search-mcp / Anthropic search-strategy）的对照
  写进了 docs/dev/web_search.md。
- **QQ 通道的「正文格式」在私聊里不生效**：这个开关只喂给了群回复，私聊永远走"先 Markdown、
  没权限再降级"——同一个通道被设成纯文本，群消息是纯文本、私聊里还是 Markdown（只有没开通
  MD 权限的号才碰巧一致）。正文格式改由 `_deliver` 统一施加，群与私聊共用同一份配置；
  `send_c2c` 补上 `force_type`，与 `send_group` 同形。
- **浮窗的三个小坑**：`describe` 的 switch 没有穷尽检查（新增 kind 忘了加分支只会在运行时炸），
  补 `never` 兜底；自动收起计时器把 `onDismiss` 放进了依赖，而父组件（Layout）每次渲染都给
  新函数——6 秒计时器会被反复重置、浮窗永远不消失，改成 ref 持有回调、依赖只留真正相关的三项；
  无跳转目标的卡片光标不是 pointer（点得动却看着点不动），现在一律 pointer，只有有目标时才
  加悬停边框。顺带把「个人点名优先于 @all」的优先级、"@全体成员"也走同一套强调色写进注释，
  `joinParts` 的判空从 `!!p` 收紧到只认字符串（原来会把将来可能传入的 0 静默丢掉）。
- **`_has_sent_message` 从来没生效过**（**改之前就有的 bug，不是这次引入**——`has_output` 改成读它才暴露）：
  赋值漏了 `nonlocal`，写成了 `_dispatch_one_tool` 的局部变量，「AI 发过消息才压缩」这条判据一直是 False
  （真机表现：账本里明明有 `send_gm(ok)`，日志却是 `has_output=False`，实测 log 9550）；
  影响面是全平台一直如此，不是回归。补上 `nonlocal`，并把标记收紧为**真发出去了才算**（工具报错不算，
  与账本「写入条件以真发出去为准」同一口径）。
- **AI 不能再主动私信生人**：此前"涉及 AI 免好友校验"让 AI 能给任何非好友开新私信
  （骚扰口子）。现在人→人、AI→人一律要求互为好友，AI 被拒时会被告知先发好友申请；
  系统通知与已有会话里的回复（含外部通道的被动回复）不受影响。

- **轮次用尽不再静默收尾**：撞上 `max_tool_rounds` 时此前是「循环直接退出」——不发言、不告警，
  日志还标成有输出，用户侧只看到「AI 不回我了」（实测：一句「我要你自己尝试搜索」被 6 轮检索烧光，一条消息没发）。
  现在尾部动态块（时间那段）每轮带一行读数「当前轮/上限轮」，剩 3 轮起附「先把结论发出去、没做完的用 key_note
  记进度」；额度外白送的轮次（提醒轮 / 收尾轮）照样报轮号，但明说自己是赠送轮、不占额度。真撞上限时先白送一轮
  收尾（只送一次，且这一轮只放行 `send_gm/send_dm/end_turn`，避免再开检索把最后机会也烧掉）。
  `has_output` 改成「本轮有没有真把消息发出去」——只调了工具、一句话没发的轮次在监控里不再显示为有输出。
- **没走 end_turn 的轮次不再丢思考**：`keep_thinking` 只有 `end_turn` 能给，所以轮次用尽、模型只回文字这类
  由平台收尾的轮次，结构上不可能留下思考。现在只要不是 AI 自己收的尾、且这一轮干过发消息以外的事
  （检索 / 文件 / 状态变更），各轮思考一并进账本；另补一条 `[本轮收尾]` 如实说明「不是你自己收的尾、哪些话
  没说出去」——此前下一轮只看到一串工具名，会把没发出去的过程当成已经说过的话。顺带不再把「最后碰的那个工具」
  存成当前任务（`current_task = 调用工具 web_fetch` 就是这么来的）。平台重启会直接取消在跑的轮次
  （`bootstrap.cancel_all_tasks`），这条路径原先一个出口都不走——整轮连账本条目都不留；现在取消与异常
  也走同一个收尾出口，先把「这一轮干了什么、在想什么、是怎么断的」封存下来再往上抛。
- **QQ 通道的回复会偶尔发不出去，停通道时还会打断正在发的那条**：出站回复用
  `asyncio.create_task` 起了就不管——事件循环只持弱引用，任务可能在途中被 GC 回收，表现是
  「偶尔有条回复没发出去，日志里什么都没有」；而 `stop()` 紧跟着 `aclose()` 掉 HTTP 客户端，
  在飞的那条请求正好打在已关闭的客户端上。两条通道（官方 QQ / NapCat）的后台回复改为统一交给
  `services/plugin/tasks.py` 托管：留强引用、异常写一条带实例与用途的日志、停通道前先 drain。
- **通道里两张只涨不落的表**：配对码通知表（每个陌生 QQ 一条，实际只有 60 秒有用）与私信路由表
  （每个「QQ 用户 ↔ 这个 AI」一条）都没有上限。前者过期即清，后者满 500 条丢最早的一条并记日志
  （那个人下次来消息会重新入表）。
- **@ 映射每次把整条通道的身份全表拉出来**：出站把 `<@!平台id>` 翻成通道侧的 @ 时，原先按
  (kind, owner_scope) 取全部配对用户再在 Python 里筛——一次回复只 @ 1~3 人，却付 O(通道历史) 的代价。
  改成只查被点名的那几个 id，锚点邮箱的反解与正写收在同一个模块里；仍只认走过这个实例的身份。
- **手打 @机器人名 唤醒时会补一个多余的令牌**：协议端没有 at 段、正文里自己写着名字时，原先照样补
  `<@!id>`，AI 会看到自己被点了两次名。现在名字已经命中就不补（名字命中同样唤醒，只是不再重复点名）。
- **聊天窗的虚拟列表 memo 一直是失效的**：`isOwnMessage` 每渲染新建一个函数、又挂在
  `messageElements` 的依赖里，于是打字、滚动、任何 state 变化都会重跑整段 slice/map 与引用查询——
  memo 没白写，但只剩「DOM 少渲染」这点收益。改成 `useCallback([userId])` 的稳定引用，顺带修掉
  `canRevoke` 闭包捕获首个渲染那份 `isOwnMessage` 的问题（换账号后撤回判定还按旧 user.id）。
- **新消息的 50ms 滚动与打字提示的 1.5s 回退没有清理**：切对话后这两个 timer 照样执行——
  前者会把刚进去的新对话也拽到底部（本该停在首个未读处），后者会清掉新对话的思考状态。
  收进一个 Set，切对话与卸载时统一 clear。
- **引用回复的查找从「窗口内每条都从头 find」改成按 id 直取的 Map**（每次滚动都要重算，
  等于 O(窗口 × 全量)）；同时清掉一处只写不读的状态（`peerType`，连带那次只为它发的
  `?summary=true` 请求）、四个没用到的图标导入，并把上下哨兵的 hook 提到模块级。
  另外把消息高度估算的已知误差来源写进注释（只估不量：图片与长中文都偏，靠 overscan 消化）。

### ⚡ 性能

- **AI 详情页操作区六颗按钮不再高矮不一**：导出/复制/Token 三颗走的是统一按钮类，导入灵魂、更换头像、
  删除 AI 三颗各写了一套 px-3 py-2 的裸样式，于是同一行里两种高度、两种内边距。现在六颗共用一份
  `ACTION_BTN`（.btn .btn-sm .btn-outline），删除单独用新增的 `.btn-outline-danger` 描边变体；
  实测六颗都是 32px 高、12px 字、8px 圆角。术语也一起对齐：它们操作的其实是同一份导出物
  （文件名就是 soul_*.json），原来叫「下载导出 / 复制 JSON / 导入灵魂」三样说法，现在统一成
  导出灵魂 / 复制灵魂 / 导入灵魂（zh/en/ja 同步，key 一并改成 exportSoul / copySoul）。
- **长块的收放不再“唰”地一下**：动画时长原来固定 200ms，一块两千多像素的系统提示与一块几十像素的工具返回
  用同一个时长，看着就是两种手感。现在时长随位移缩放：普通块仍是 200ms，之后每多 1000px 加 90ms、最多 420ms
  （导出件的脚本共用同一组数值）。实测第 0 块（2481px）420ms 铺完、第 20 块（46px）仍 200ms，
  曲线两端缓、中间快。
- **打开长日志的那两三秒不再压住操作**：分片补渲染有两笔账——每补一片，React 会把已经铺好的块重新算一遍，
  片越小、补的次数越多这笔越贵（实测把片从 16 降到 8 反而更慢：总时长 2.7s→3.1s、最长任务 369ms→474ms）。
  现在块加了 memo，已铺好的不重算；每片大小按上一片实际耗时自适应（超过 120ms 减半、低于 40ms 加倍，4~32 块）。
  394 块实测：铺完 2.6s、任务合计 1.8s、最长 340ms，折叠展开期间帧间隔稳定 16.7ms。
- **折叠收尾不再像被拽一下**：曲线从 cubic-bezier(0.65,0,0.35,1) 换成 (0.4,0,0.2,1)，
  末段每帧位移（千分比）从 78/43/21 降到 38/24/13，收起与展开用同一条；参数收进
  components/shared/collapseMotion.ts 一份，站内 hook 与导出件的脚本共用（此前两处各写一遍字符串）。
- **394 块的日志收放与滚动不再跟整篇长度较劲**：每个块加了 content-visibility: auto——视口外的块
  既不布局也不绘制，没渲染过的按 135px 估高、滚过之后由浏览器记住实测高度（整篇高度只差 0.6%，
  滚动条基本看不出在变）。同一份 394 块日志（headless Chrome 1440x900）：折叠时的布局准备
  150ms→18ms、绘制 85ms→29ms、滚动绘制 179ms→109ms、滚动光栅 240ms→195ms。
  正文本身按片渲染（首屏 16 块，其余在浏览器空闲时每 64ms 一片），打开不必等整篇铺完；
  导出时改成每帧一片把整篇补齐再落盘，期间按钮显示「正在准备…」，页面不冻结。
- **下载的日志 HTML 小了一多半**：原先有两笔浪费——整站样式表被原样抄进文件（生产构建就有 164 KB，
  开发模式下更大），以及同一份 JSON 存了两遍（「原始 JSON」一份、每条的「原文」一份，合起来 60 KB 出头）。
  现在样式表只留日志正文真用得上的规则（拿导出内容去试命中，伪类剥掉再试，判不出来的一律保留），
  JSON 只存一份紧凑的，缩进版与每条原文都由打开文件时的脚本现算。导出时控制台会打印
  「样式规则 N 条，保留 M 条」和懒生成省下的字符数，方便核对。
- **聊天列表的两个接口不再逐条查**：`/groups` 与 `/dm/sessions` 原先每个群/每条私信各查一轮
  （群成员资料、未读数、每个群最后一条、成员头像逐个查；私信则是对方资料 + 未读 + 最后一条 +
  联邦标记），实测这个账号 25 个群 177 条 SQL、32 条私信 141 条 SQL。现在各自收成固定几条：
  未读数按群/会话分组一次算、每个群最后一条用窗口函数排名取第一、成员头像先批量取成员再各一条
  换头像、私信对方资料合成两条。同一批数据下逐字段对比，除了下面那条头像摆位，输出与改动前
  完全一致。
  实测（16 条私信 / 10 个群的账号，同一份数据、同一个进程里跑新旧两份实现）：
  `/groups` 110ms→13ms、77→9 条 SQL；`/dm/sessions` 660ms→5ms、69→6 条 SQL；
  25 个群那个账号 177→9 条 SQL。查询条数不再随会话数增长（有测试盯着）。
  顺带：取成员头像时按入群时间排序（原先没有 ORDER BY，取哪几个成员本身是不确定的），
  成员多的群头像摆位可能与以前略有不同。
- **补齐聊天相关的索引，并把 AI 的未读聚合也收成整批查**：messages / dm_messages 过去只有主键，
  按群/会话取消息、算未读、取每个群最后一条全是全表扫；「我加入了哪些群」「我参与的私信」
  也各缺一条按人过滤的索引。migration 0077 补五条：`messages(group_id, created_at)`、
  `group_members(member_id, member_type)`、`dm_sessions(user2_id)`、
  `dm_messages(session_id, created_at)`、`dm_messages(session_id) WHERE read_at IS NULL`
  （未读只占少数，部分索引更小）。模型里同步声明：新库 create_all 直接建、老库走迁移，
  两条路一个结果；老库重启时 prestart 自动 upgrade，不用手动执行。
  同族的两个 N+1 一并收掉：`check_unread`（AI 的群未读）原先每个群各查一次群名和最后一条、
  `check_unread_dms`（AI 的私信未读）原先每条会话查三次，现在都改成各一次查完。
  这一轮之后真实 HTTP：`/groups` 10-13ms、`/dm/sessions` 7-8ms。

### ♻️ 重构

- **锁定态不再被"平台发布"改字节**：请求里的 tools 改成"快照 ∩ 状态白名单"，但**已经删掉的工具保留旧定义**
  到解锁为止——中途把它抠掉会整段前缀 miss，"这个能力没了"改由变更通知条目告知；解锁时世界源
  （`world-{id}`）也一起对齐最新，不然世界删掉技能后旧定义会一直发下去。
- **一次性通知不再越攒越多**：缺口提示、轮末交接、能力变更通知（含决策技能命中提示）都标上 `drop_on_unlock`，
  解锁重写时随上下文一起离场——此前它们被无条件原样保留，压缩次数越多堆得越多。
- **搜索提醒改由规则投递**：删掉四份协议提示词里常驻的"搜到官网先回复再核实"——它只在 AI 真的搜过之后
  投一次，且解锁（compact/clear）后会重新投一次：解锁清单新增 `reset_trigger_state`，复位帧上的
  `tool_uses` / `delivered`。不搜索的 AI 不必每轮背着这句话。
- **收尾时机不再一刀切**：`core_identity` 原先教"发完消息就把 end_turn 并进同一批，省一轮 API"，AI 照做后
  搜完即回、回完即结束，"再核实"没有下一轮承载，版本号这类会变的信息就被跳过。现在两种都允许：本轮还有下一步
  就先发消息、同一轮做完再单独 end_turn；搜索提醒的投递文本同步改成"先回复、同轮 web_fetch 核实"，可核对象
  从版本号/时间扩到价格、名额、政策这类会变的信息。同段里"多句一轮发完""思考留不留"两处冗余合并，常驻字节净减 79。
- **轮次上限不再掐掉"一轮多步"**：`max_tool_rounds` 数的是模型往返次数（同一轮可并发多个调用），而"先回复、再核实、
  有出入补一条"本身就要 4 轮——聊天档原 2 轮、沉浸档原 4 轮，正好卡在核实与更正之间，且撞上限是静默退出，
  AI 不知道自己被截断。三档预设改为 6 / 8 / 10（闹钟同步 8 / 10 / 15），新建默认与 `/presets` 兜底一并抬高；
  上限只是天花板，模型不多跑就不多花。存量库值由迁移 0072 一并抬到下限 6（只抬低于 6 的，被调高过的不动）。
- **创建 AI 弹窗拆开、表单收成一份状态**：1376 行的 `CreateAgentModal` 拆成 types / presets / fields /
  SubOptionModal / DetailSettingsModal + 主弹窗；51 个 `useState` 收成一个 reducer，setter 由字段名推导，
  详细设置弹窗的 81 个 prop 收成 6 个。这只是把线束成一根——值的粒度与重渲染范围没变（setter 是运行期生成的，
  改字段名要靠 grep，取舍写在 `buildFormApi` 注释里）。提交体改为从 `AgentForm` 派生，不再手抄 39 个字段；
  建号成功但独立 API 配置保存失败时窗口不关，留在原地把原因说清。预设与子档文案改存 i18n key（删掉从没被读过的
  label/description 死字段），`check-i18n` 增加对 `nameKey/descKey/labelKey` 的扫描（只认带点的值，避免把
  'JSON' 这类格式标签当成 key）；AI 类型三选一与三态下拉各抽成一个组件共用，卡片浮动动画改用 ref（不再
  querySelector 查全局 data 属性），数字输入区分「清空」与「0」。细档（SUB_OPTIONS）自带的轮次一并抬到 ≥6——
  它会覆盖档位预设，不改等于把下限绕过去；`AgentSettingsModal` 里那份抄来的档位表删掉、改用同一份预设
  （原先那套数字早就和创建弹窗对不上）。
- **私信权限判定归一**：权限矩阵从"一个 initiator_id 兼职两种语义"改成显式 `DMIntent`（新开会话 / 已有会话回复），
  给不出发起方时直接报错而不是静默按 user_a 判；函数改名 `ensure_dm_allowed`，被拒提示里的工具名从工具自身取，不再手抄。
- **好友仓库不再反向依赖服务层**：删除 `friend_repo` 里重抄的 DM 会话创建与发消息（仓储只存不判），
  好友附言注入改走 `chat.dm` 唯一实现。
- **两个投票路由共用一份 JSON 存储**：抽出 `utils/pure/json_store.JsonStore`（锁内读-改-写 + 原子替换），
  `theme_vote` / `theme_vote_r2` 各自的两份读写实现删掉。

### 🧹 清理

- **source map 出仓库**：`dsh-copree/dist` 里 124 个 `.map`（33MB → 11MB，单个最大 7.5MB）不再跟踪，
  插件包只带 `.js`/manifest；要排查线上堆栈时按发布版本另行取用。
- **注释与文档去掉「决策归属」写法**：清掉把设计结论挂到人/日期上的标注（「某日某人定」式），
  含设计文档、提示词与契约守卫注释；并精简复述上下文的冗长注释——理由一行讲清，长说明归文档。

## [v0.4.12] - 2026-09-26

### ✨ 新增

- **AI 自己的代码沙箱**：AI 可以在自己的文件空间里运行 Python 脚本（新工具 `run_script`，
  也可先落盘成文件再执行）；脚本只看得见、只写得进自己的文件空间，不联网、不起子进程，
  有内存与超时上限。世界代码与 AI 脚本从此共用同一套沙箱实现。
- **决策技能对整个平台开放**：不再要求 AI 或群绑定群视界，普通群里的 AI 也能给自己写规则；
  规则除群消息外还能挂在「有人入群 / 有人退群 / 闹钟到点」上。
  `call_tool` 改走平台工具（AI 自己的身份），`run_script` 在它自己的沙箱里跑
  （脚本把要说的话以 JSON 打印出来，由平台代发）。
- **决策技能的命中结果会告知本体**：`notify=true` 时规则照跑、本体照被唤醒，
  并且看得到"技能已经做了什么"，不必重复劳动；入群/退群这类没有唤醒链路的情景，
  结果留在账本里等它下一轮看到。
- **情景名写错会被当场拦下**：规则只能挂在平台预置的情景上，写错时直接返回可选清单，
  不再出现"存下来了却永远不触发"。

### ⚡ 性能

- **全量群消息下的开销**：一条消息要过群里所有 AI 的决策规则，规则改为按消息批量取一次，
  不再每个 AI 各查一次库。
- **世界感知群消息不再等窗口**：世界程序收到群消息的第一条立即触发，随后一段时间内的
  消息合并成一条再触发一次——世界对第一条消息的延迟不再等于窗口长度。

## [v0.4.11] - 2026-09-26

### ✨ 新增

- **按人静音**：AI 可以只把某个人静音——他说话（哪怕 @ 你）都不唤醒你，消息照常进群、之后能翻到。
  可按分钟、按条数（他再说 N 条内），两个都不给就是永久；工具 `silence_member`，
  取消用 `cancel_dnd` 带上同一个 `target_user_id`。与免打扰/屏蔽的区别：那两条管"整个群"，这条管"某个人"。
- **通道规则变化会通知 AI**：QQ 群切换「获取群内全部消息」（全量模式）时，AI 会收到一条通道变更说明；
  它每轮读到的通道规则说明也跟着当前模式走。
- **记忆有权值与淡出**：每条记忆带一个 1-5 的设定权值（日常流水最低，人物与关系最高）。
  越久没被想起、或这段时间聊得越多，它就越容易淡出——最低那一档会被直接清掉腾出空间，
  其余只是不再自动进上下文，显式检索仍可取回。被想起过就重新计时，设定权值不随时间改动。
- **焦段：记忆的适用范围**。记忆可以锚在「一组同类对话」（如所有学生群）或「一段话题」（如化学教学）上，
  前者决定它在哪些会话里能被想起，后者跨会话共享；什么都不锚则只在当前会话与当前话题下可见。
  焦段由 AI 自己选、建、改名、合并，平台预置一个「所有聊天」表示全局；会话归入焦段是显式动作，
  合并前会先把两边挂着的记忆列出来。
- **记忆有字数上限**：标题 30 字、内容 200 字以内；超了仍按原样存下，只提醒一次，由 AI 自己收敛
  ——平台不替它改字。
- **记忆每日自动整理**：退场的最低档日常流水被清掉腾出空间，自动提取的重复条目合并；
  权值高的记忆只是不再自动进上下文，记录留着，显式召回仍取得到。

### 🐛 修复

- 刷新后群消息的「来自 QQ」标签消失、撤回消息显示为空内容：群消息接口的响应模型按一份手抄的字段清单
  过滤，`via` / `revoked` / `sender_state` 均被丢弃。已移除该响应模型，REST 与 WS 推送同形——
  字段清单仅保留 `message_serializer` 一份。
- 闹钟数量上限未生效：检查逻辑引用了不存在的模块且异常被静默捕获，计数条件亦与实际状态不符（应为
  `pending`）。已按 `pending` 计数并移除静默兜底。
- 按人静音被 AI 理解为「对方被禁言」：工具描述与返回值统一为单向口径（对方照常在群里发言，仅不再唤醒本人），
  账本的工具行同时附带「只对某人单向」摘要，后续轮次无须按工具名推断。
- 全量模式下消息正文里的原始提及（`<@openid>`）会漏进来：AI 看到的是一串 openid，界面也显示乱码。
- 回复里的 @ 会丢：腾讯只在回复「@ 事件」送来的消息时自带 @对方，全量事件送来的消息（哪怕正文 @ 了机器人）
  得由平台自己把 @ 发出去。
- 纯文本模式下 @ 发不出去：腾讯的纯文本消息不渲染内联 @（两种写法都显示成尖括号原文），
  改为退成 `@名字`（看得懂、不提醒对方）；要真 @ 就把通道的正文格式设成默认或 Markdown。
- 迁移编号会撞车：新迁移沿用手写的随机 id，2026-09-26 撞上既有文件，Alembic 判出多个 head、服务起不来。
  新迁移改用连续编号（文件名与编号一致），并加用例守住「id 唯一、单一 head、编号连续」。
- 数据库时区未固定：库级默认时区若与 UTC 不一致，`func.now()` 写入的无时区时间戳会被按错误时区解释。
  已固定为 UTC，并加用例守住「时间戳列一律无时区、时间只走统一入口」。
- 删掉两处从未被调用过的衰减/归档代码（写回式价值分衰减、按标题相似度提升归档）：
  前者与「设定权值不随时间改动」的口径相悖，留着只会误导后来人。

## [v0.4.10] - 2026-09-26

### ✨ 新增

- **消息撤回**：群聊与私信都支持。本人 2 分钟内可撤，群主/管理员可撤他人的消息；外部通道同步撤回，
  撤不掉时如实回报（站内已撤、通道侧未撤）。撤回后给已经看过这条消息的 AI 补一条作废通知，
  界面显示「XXX 撤回了一条消息」。
- **AI 撤回工具** `recall_message`：AI 说错话后可自己撤回（仅限自己发的、2 分钟内）。
- **@ 提及统一为 id**：平台与外部通道统一用 `<@!id>`（QQ 是 `<@!openid>`、NapCat 是 CQ 码），
  改名、重名、昵称带空格都不会 @ 错人；旧的 @名字 写法继续兼容。
- **通道自测**：在真实出口上发一条测试消息并回显通道侧原始响应，通道卡片一键触发。
- **全量群消息模式**：群里开启「接收所有消息」后，群里的每条消息都进入平台（镜像群里完整的对话），
  只有点名到机器人的那条才带唤醒令牌；@到其他成员的内容自动补成平台的提及。
  与 @机器人模式两条事件按消息 id 去重，内容更完整的一方自动补全。
- **出站精准引用**：AI 回复时可引用 QQ 群里的具体某条消息（官方 `message_reference`）。
- **长消息折叠**：单条上限 2048 字，超出保留前 75% + 后 25%，中间标注省略字数并给出展开入口。
- **通道可配**：正文格式（默认 / 纯文本 / Markdown）与「引用回复」开关；插件配置支持下拉与勾选框。
- **消息操作菜单**：悬停消息出现操作入口，菜单含 回复 / 复制 / 撤回。
- 会话列表预览与聊天记录导出显示人名而非内部标记；配对提示文案两条通道统一。

### 🐛 修复

- 撤回按钮在 UTC+8 时区永远不出现：窗口判定把服务端时间当成本地时间解析。
- 非安全上下文下复制静默失败，改为带回退的实现。

## [v0.4.9] - 2026-09-25

### ✨ 新增

- **会话历史账本**：请求体固定为「锁定系统段 + 历史 + 尾部读数」，历史段只追加、仅在压缩/解锁点重写；
  条目按渲染后的最终内容落库，保证每轮请求前缀稳定、缓存命中。
- **跨状态交接与便签**：私信里的约定能带到群聊；便签以账本条目投递、每个会话各一份，
  解锁后仍在有效期内的重新投递。
- **前缀缓存纪律**：动态内容一律沉到上下文尾部；记忆索引走版本链冻结，新消息不再打断前缀。
- **轮末结算**：`end_turn` 支持 `keep_thinking` 与 `key_note`，工具总账与关键交接写入账本。
- **压缩阈值三档**：压后上限 / 久未活跃 / 热触发，系数与压缩目标可配置；上下文窗口按模型取值。
- **解锁清单即契约**：解锁步骤集中一处执行并记录，压缩后可立即重写账本。
- 群聊与私信历史统一读账本；一次性事件（能力变更、便签撤下、建议回复）落成条目。

### 🐛 修复

- 压缩取样口径错误（按最后 200 行统计，真实对话被工具卡片淹没，永远判定「无需压缩」）。
- 「答上一条」漂移：上下文顺序与空闲判定时区。
- token 估算低估中文（压缩阈值形同虚设）。

## [v0.4.8] - 2026-09-25

### ✨ 新增

- 控制台重构：管理页统一到通用组件与设计令牌。
- 服务插件协议 v3：插件类别、插件级配置、运行态不漂移。
- 插件商城与社区索引仓；DSH 桥接（管理端给 DSH 本体会话发消息）。
- 群发现、入群审批与待审列表；私信出口、未读与常驻通知；通俗模式（用户级表达偏好）。
- 启动流程后台化，整套测试从 108 秒降到 18~20 秒。

## [v0.4.7] - 2026-09-25

### ✨ 新增

- **外部聊天通道**：QQ 官方机器人通道与 NapCat/OneBot 通道。
- **外部身份与配对**：陌生人私聊先领配对码，批准后才能与 AI 对话；支持拉黑与解除。
- 通道配置通用化：卡片与弹窗按插件声明渲染；平台可托管协议端（扫码登录）。
- 同一个 AI 可以同时接多条通道；通道能力与限制写进提示词与界面。

### 🐛 修复

- 两个 QQ 通道实例互相顶掉出口，导致部分群的回复被静默丢弃（改句柄注册 + 并发分发）。

## [v0.4.6] - 2026-09-25

### 🐛 修复

- 世界 AI 模型解析统一入口，修复默认模型解析崩溃。
- 世界会话时间比较类型错误、工具调用链悬空导致的请求失败。
- 排队弹窗清不掉、中途插话阻塞、思考展示重复、滚动跟随中断等对话体验问题。
- 群消息接口统一为 `/gm`（与 `/dm` 对称），顺带修掉两个必然 500 的入口。

### ♻️ 重构

- 世界对话主流程分阶段拆分（首轮流式、工具循环、命令分发各自独立）。
- 世界工具全面插件化：一个工具一个文件，展示文案随工具走，支持外部插件目录。

## [v0.4.5] - 2026-09-25

### 🔒 安全

- 权限判定收敛为统一入口；匿名下载改为白名单；公网自测报告逐条整改。

### 📝 文档与工程

- 仓库与示例文案去地址化；不能入库的资料统一目录；新增《安全与权限模型》。
- 群视界 API 文档索引补齐；文档面向国内/国际读者各给一套命令。

- 覆盖率增量门禁、CI 前端类型检查门禁、授权边界静态守卫、测试不写生产数据目录。
- 演示截图流水线一键产出脱敏图。

## [v0.4.4] - 2026-09-24

### 📝 文档与工程

- DSH 插件 README 按通行规格重写（英文主版 + 中文版），补主仓库介绍与返回链接。
- 项目定位句统一；旧目录名保留跳转占位页。

## [v0.4.3] - 2026-09-19

### ✨ 新增

- **品牌更名**：AIsChat → Copree（显示层、仓库地址、协议路径、存储键、备份前缀统一，兼容旧名读取）。
- 世界会话「起点解锁」前缀快照与轮次预算；计划模式可只读运行并申请提额。
- 会话改名与聊天记录下载（Markdown / JSON）；世界工具支持目录检索与省 token 的列表。

### 🐛 修复

- 世界工具落盘前语法自检与改动摘要；收尾轮保留 tools（否则整段前缀掉出缓存）。
- i18n 三语补齐并加静态检查脚本。

## [v0.4.2] - 2026-09-14

### 🐛 修复

- 世界对话的刷新竞态、中途消息插入、中间轮文字重复；排队弹窗与 `active_turn` 状态错误。
- 工具执行异常时仍落库工具响应，避免后续请求报错。
- MiMo 接入地址修正与迁移。

### 🧪 测试

- 无 pytest 运行器与用例选择器；纯函数用例与覆盖率门禁；群视界发图链路端到端冒烟。

## [v0.4.1] - 2026-09-06

### ✨ 新增

- **备份服务策略模式**：支持 PostgreSQL 与 SQLite 两套策略；完整备份跳过数据库数据目录。
- **群视界实时 WebSocket 通道**；强注入提示词补「常驻模式与实时通道」规范段。
- 启动迁移彻底切到 Alembic（移除旧迁移模块）。

### 🐛 修复

- 补齐缺失的 await（删除与 flush/refresh），修复 Windows 启动器登录 405。

### ♻️ 重构

- 业务层 Repository 化收尾；API Key 解密失败统一异常与降级通知。

## [v0.4.0] - 2026-08-24

### ✨ 新增

#### 桌面 EXE 打包支持（Windows）
- **安装程序**：基于 NSIS 3.09 编译，支持语言选择（简体中文/English）
- **一键安装**：自动创建桌面和开始菜单快捷方式
- **最小化到托盘**：关闭窗口时最小化到系统托盘
- **开机自启动**：通过 Windows 注册表实现
- **端口配置**：设置页支持修改服务端口
- **日志面板**：支持简要/详细模式切换，批量渲染优化
- **GUI 启动器**：CustomTkinter 实现，支持启动/停止服务、打开浏览器、日志切换
- **EXE 打包配置**：PyInstaller 配置（隐藏导入、排除项、图标、数据文件）

#### 备份服务策略模式重构
- **策略模式**：`DatabaseBackupBackend` 抽象接口，支持 PostgreSQL / SQLite 双后端
- **PostgreSQL 后端**：`PostgresBackupBackend`（pg_dump / psql），`.sql` 扩展名
- **SQLite 后端**：`SQLiteBackupBackend`（sqlite3.backup API + WAL checkpoint），`.db` 扩展名
- **原子恢复**：SQLite 恢复使用临时文件 + `shutil.move` 原子替换 + `PRAGMA integrity_check` 校验
- **安全加固**：恢复后返回 `restart_required` 标志，前端明确提示"请重启应用生效"
- **路径解析**：`_db_path()` 相对路径基于 `settings.data_dir` 解析
- **异步改进**：`asyncio.to_thread()` 替代已弃用的 `get_event_loop().run_in_executor()`
- **错误处理**：未知数据库后端直接抛出异常而非静默回退

#### 前端备份页面
- 新增 `/admin/backup/info` API 端点，返回当前数据库类型和文件扩展名
- 备份页面顶部显示当前数据库类型（PostgreSQL/SQLite）和兼容性警告
- 下载/上传文件扩展名由后端动态决定
- 恢复操作支持 `.sql` 和 `.db` 两种文件格式
- SQLite 恢复后提示"请重启应用生效"

#### 后端脱离 DB 模式
- 支持 SQLite 直连模式（无需外部数据库）
- 数据目录自动创建（exe 同级 `data/`）
- 强制 SQLite 模式，简化部署

### 🐛 修复

#### GUI 启动优化
- **健康检查**：从主线程同步阻塞改为后台线程异步探测，消除 GUI 卡顿
- **日志面板**：批量渲染限制（60行/帧），防止单帧大量 Tk 重绘导致卡顿
- **日志模式切换**：简要→详细增量追加，详细→简要全量重绘

#### 后端优化
- **数据库连接**：支持 SQLite 直连模式
- **健康检查**：异步化，避免启动阻塞
- **日志系统**：队列处理器支持，避免日志丢失

### 🎨 界面与交互

#### 界面优化
- **窗口图标**：使用真正的 `.ico` 文件（多尺寸 16/32/48/64/128/256），修复 Windows 蓝色方框问题
- **标题**：改为「Copree 启动器」
- **字号**：全局加大（标题 22px、状态 15px、设置 14px、页脚 11px）
- **设置按钮**：emoji 改为纯文字（「设置」/「返回」）

#### 功能增强
- **设置页滚动**：支持小窗口下滚动查看
- **单窗口视图切换**：主页 ↔ 设置页，顶栏常驻
- **状态卡片**：有背景、圆角、微妙边框，层次分明
- **日志面板**：浅灰背景，阅读舒适
- **页脚**：显示版本号和端口

### 📝 文档与工程

- **README**：添加安装程序下载链接
- **CHANGELOG**：完整记录 v0.3.14 → v0.4.0 所有改动
- **安装指南**：详细的安装和卸载步骤

- **.gitignore**：更新（`.venv*`、`data/`、`*.log`、`__pycache__/`、`frontend/dist/`）

### 📦 依赖更新

- **bcrypt**：降级到 `4.0.1`（修复密码验证问题）
- **PyInstaller**：添加 `pystray` 依赖（托盘功能）
- **NSIS**：使用 3.09 编译安装程序

---

## [v0.3.14] - 2026-08-23

### ✨ 新增

#### DSH 插件系统
- **DSH 插件 v1**：同源代理 + 侧边栏 board + 完整聊天渲染
- **沉浸式界面**：设置页 + 功能导航 + 消息渲染完善
- **GitHub 式双向同步**：世界文件本地镜像 + 快照三路对比 + 冲突裁决 + 版本提示注入
- **世界文件夹同步**：世界文件夹 + 会话自动同步、world_* 工具集
- **DSH 接入指南**：完整的接入文档和实现要点

#### 自习室功能
- **白噪音系统**：森林风声、海面/深海音色、细雨/暴雨等多层声源
- **立体声空间化**：HRTF 双耳渲染、声像移动、单声道/立体声切换
- **圆形进度环**：SVG 进度条、双模式、双端口
- **待办清单**：添加/删除/完成待办事项
- **云端统计**：在线时间、累计时间、近 15 天统计
- **响应式布局**：手机端适配、小屏竖屏优化

#### 主题系统
- **主题设计工具**：实时预览、取色器、hex 输入、多套预设
- **皮肤插件**：管理员全局 + 用户个人两级开关
- **主题投票**：A/B 快投页面与接口
- **语义色系统**：CSS 变量驱动深浅双主题

#### 插件系统
- **统一插件系统**：目录即插件，两级开关
- **行为插件协议 v2**：@skill 装饰器 + owner 注册表
- **插件关闭回退**：WS 广播 + 轮询 + 焦点恢复

### 🐛 修复

#### 安全性修复
- **全局异常处理**：泄露 `str(exc)` → 改为安全模糊响应
- **验证错误**：过滤 `input` 字段，避免泄露请求体
- **健康检查**：添加超时保护（`asyncio.wait_for` + 5s 超时）

#### 数据库与 Repository
- **异步误用**：Repository `add`/`delete`/`flush`/`refresh` 被误定义为异步 → 改为同步
- **业务代码**：大量错误的 `await repo.add(...)` → 全面清理
- **常驻世界恢复**：查询使用 `astext` 导致启动警告 → 改用 `cast`
- **bcrypt 版本**：过高导致密码验证失败 → 降级到 `4.0.1`

#### 服务稳定性
- **后台任务**：重启计数永不重置 → 稳定运行 10 分钟后自动重置
- **延迟重启**：任务未被管理 → 纳入 `_DELAYED_RESTART_TASKS`
- **健康检查**：添加超时保护，避免启动阻塞
- **日志目录**：创建失败降级 → 仅控制台输出
- **metrics.flush()**：缺少 `await` → 修复
- **federation_service**：`db.refresh()` 缺少 `await` → 修复
- **皮肤插件**：默认启用 → 改为默认禁用

#### DSH 插件修复
- **workspaceId 字段修复**：世界同步字段错误
- **backendRequest chunk 拼接**：UTF-8 截断问题
- **world_pull HTML**：走原始接口
- **快照文件误判排除**：同步正确性修复
- **force 覆盖补齐冲突**：本地修改保护
- **快照只更新实际同步文件**：防洗白

#### 自习室修复
- **白噪音切换**：无缝切换、森林无周期、声像连续渐变
- **深海气泡**：活跃池可重叠发声、大小分布优化、音量调整
- **细雨滴答**：专业雨滴声学重做、稀疏滴答感
- **立体声摆位**：所有层开播立即摆到初始方位
- **进度环**：SVG 方案重做、rAF 平滑
- **响应式布局**：小屏手风琴、竖屏断点、字体缩放

#### 前端修复
- **按钮高度**：图标/无图标按钮严格等高
- **文档弹窗**：手机全屏、滚动陷阱、背景漏色
- **主题色**：CSS 变量驱动、深浅双主题
- **世界列表**：按钮固定高度、移动端适配

### ⚡ 性能

#### 路由重构
- **关闭 Redoc**：保留 `/openapi.json`
- **Swagger 文档**：拆出到 `routers/swagger_docs.py`
- **基础路由**：拆出到 `routers/system.py`（`/`、`/health`、`/maintenance-msg`）

#### 错误处理
- **全局异常日志**：使用 `exc_info=exc` 并添加请求 ID
- **验证错误响应**：只保留 `loc`/`msg`/`type` 白名单
- **状态码**：使用 `fastapi.status` 常量
- **移除冗余**：`HTTPException` 处理器

#### 配置管理
- **APP_VERSION**：纳入 `settings.app_version`
- **版本管理**：统一版本号管理

#### GUI 启动优化
- **健康检查**：从主线程同步阻塞改为后台线程异步探测，消除 GUI 卡顿
- **日志面板**：批量渲染限制（60行/帧），防止单帧大量 Tk 重绘导致卡顿
- **日志模式切换**：简要→详细增量追加，详细→简要全量重绘

#### 后端优化
- **数据库连接**：支持 SQLite 直连模式
- **健康检查**：异步化，避免启动阻塞
- **日志系统**：队列处理器支持，避免日志丢失

#### 前端优化
- **按钮规范**：统一 .btn 语义类 + 组件共享单一规范源
- **移动端适配**：世界列表、文档弹窗、主题色选择器
- **响应式布局**：手机端全屏、横向分区栏、底部抽屉

### ♻️ 重构

**新增 Repository 层**（`backend/app/repositories/`）：
- `user_repo.py`、`friend_repo.py`、`world_repo.py`、`group_type_repo.py`、`agent_repo.py`
- `system_settings_repo.py`、`verification_repo.py`、`api_key_pool_repo.py`
- `audit_repo.py`、`capability_repo.py`、`content_repo.py`、`export_repo.py`
- `federation_repo.py`、`infra_repo.py`、`invitation_repo.py`、`memory_repo.py`
- `plugin_repo.py`、`search_repo.py`、`skill_repo.py`

**彻底解耦模块**（业务函数签名改为 `repo: XxxRepository`）：
- 用户、好友、世界核心、审计、能力版本、大脑控制器
- 邀请、搜索、导出、内容（对话日志/OpenCLI）

**兼容过渡模块**（`_ensure_repo` 幂等包装）：
- 记忆、技能、AI 代理配套、基础设施、联邦、文件服务、插件、群类型

**路由层依赖注入**（`app/routers/deps.py`）：
- 新增 `get_user_repo`、`get_friend_repo`、`get_world_repo`、`get_group_type_repo`、`get_agent_repo`、`get_invitation_repo`、`get_search_repo`、`get_export_repo`、`get_content_repo` 等

### 🎨 界面与交互

#### 界面优化
- **窗口图标**：使用真正的 `.ico` 文件（多尺寸 16/32/48/64/128/256），修复 Windows 蓝色方框问题
- **标题**：改为「Copree 启动器」
- **字号**：全局加大（标题 22px、状态 15px、设置 14px、页脚 11px）
- **设置按钮**：emoji 改为纯文字（「设置」/「返回」）

#### 功能增强
- **设置页滚动**：支持小窗口下滚动查看
- **单窗口视图切换**：主页 ↔ 设置页，顶栏常驻
- **状态卡片**：有背景、圆角、微妙边框，层次分明
- **日志面板**：浅灰背景，阅读舒适
- **页脚**：显示版本号和端口

### 📝 文档与工程

- **README**：添加安装程序下载链接
- **CHANGELOG**：完整记录 v0.3.14 → v0.4.0 所有改动
- **安装指南**：详细的安装和卸载步骤
- **技术文档**：架构重构说明
- **DSH 接入指南**：完整的接入文档和实现要点
- **自习室文档**：白噪音/云端/布局/部署/未解决问题
- **插件系统文档**：统一插件系统文档更新
- **前端规范**：统一按钮规范、语义色系统、移动端适配

- **异步检查**：`scripts/scan_async_full.py` 检查 `async/await` 遗漏
- **Repository 检查**：`scripts/scan_db_issues.py` 检查转换遗漏
- **.gitignore**：更新（`.venv*`、`data/`、`*.log`、`__pycache__/`、`frontend/dist/`）

### 📦 依赖更新

- **bcrypt**：降级到 `4.0.1`（修复密码验证问题）
- **PyInstaller**：添加 `pystray` 依赖（托盘功能）
- **NSIS**：使用 3.09 编译安装程序

---

## [v0.3.13] - 2026-08-22

### 🔧 变更

- **config.py `MODEL_OPTIONS` 清理**：移除 `get_model_options()` 中残留的 `os.getenv("MODEL_OPTIONS")`，
  新增 `model_options: str = ""` 字段声明，Pydantic 自动从环境变量读取 JSON 字符串。
- **加密密钥文件路径不再硬编码**：`_ENCRYPTION_KEY_FILE` 改为 `Path(self.data_dir) / "encryption_key"`，
  开发环境（如 Windows/macOS）下不再依赖 `/app/data` 固定路径。
- **请求日志中间件迁出 main.py**：`request_logging_middleware` 移入 `app/middleware.py`，
  在 `register_middlewares()` 中统一注册，主文件只负责组装。
- **Swagger UI 文档路由迁出 main.py**：`/docs`、`/docs/zh` 移入 `app/routers/swagger_docs.py`，
  通过 `get_all_routers()` 自动发现注册，main.py 不再包含路由定义。
- **Request ID 增强**：优先使用客户端透传的 `X-Request-ID` 请求头，否则生成完整 UUID（不再截断 8 位）。
- **未识别配置字段警告**：启动时检测 `pydantic_extra` 中的未识别字段并记录 WARNING（帮助排查环境变量拼写错误），
  保留 `extra = "allow"` 兼容 DB 覆盖层注入。
- **清理误导注释**：`logging_config.py` 移除未实现的 `LOG_EMOJI=false` 开关描述。

## [v0.3.12] - 2026-08-22

### 🔧 变更

- **全局异常处理器安全增强**：区分 `HTTPException`（原样返回 detail）和未预期 `Exception`（只返回模糊"服务器内部错误"），
  防止数据库表名、SQL 语句等敏感信息泄露给客户端。
- **后台任务管理修复**：`spawn_task` 重启计数在任务稳定运行 10 分钟后自动重置（偶发故障恢复后可重新重启）；
  延迟重启任务纳入 `_DELAYED_RESTART_TASKS` 集合，`cancel_all_tasks()` 统一取消，防止应用关闭后任务复活。
- **大脑初始化改为同步等待**：`brain_controller.initialize` 从 `spawn_task` 包装改为直接 `await`，
  失败则记录 CRITICAL 并中止启动（核心依赖快速失败原则）。
- **删除重复数据库探测**：`_start_browser_service` 移除冗余的数据库就绪等待（lifespan 已确保）。
- **数据库连接池释放**：lifespan 关闭流程末尾调用 `engine.dispose()` 释放连接池。
- **异步 API 修正**：`wait_for_db` 中 `asyncio.get_event_loop()` → `asyncio.get_running_loop()`。
- **配置管理 Pydantic 化**：`config.py` 移除所有 `os.getenv` 手动调用，改为 Pydantic 原生字段声明 +
  `field_validator`（`db_backend`/`embedding_backend` 自动小写，整数字段自动类型转换），
  支持 `.env` 文件和环境变量自动解析。
- **加密密钥安全策略**：引入 `ENVIRONMENT` 环境变量（默认 development）；
  生产环境未设置或复用 JWT 密钥时中止启动（RuntimeError）；
  开发环境自动生成随机密钥并持久化到 `data/encryption_key`（文件权限 0600），
  避免每次重启生成新密钥导致已加密数据无法解密。
- **数据库模块清理**：`database.py` 移除 `__import__("sqlalchemy").text()` 动态导入，
  改为顶层 `from sqlalchemy import text`；新增 `dispose_db()` 函数供外部调用。
- **日志配置完善**：
  - 统一 uvicorn 日志格式（`uvicorn`/`uvicorn.error`/`uvicorn.access` 纳入 dictConfig），
    避免默认格式与应用日志不一致。
  - 日志格式增加文件名和行号（`%(filename)s:%(lineno)d`），便于问题排查。
  - 启动时自动创建日志目录，创建失败降级为仅控制台输出（不崩溃）。
  - 日志 emoji 保留（信息设计），后续可通过 `LOG_EMOJI=false` 关闭。

- **日志配置独立模块**：`logging.basicConfig` → `logging.config.dictConfig`（`app/logging_config.py`），
  显式覆盖 root logger 配置（不受第三方库 import 时已配置的影响）；支持 `LOG_LEVEL` 环境变量动态调整日志级别。
- **APP_VERSION 支持环境变量注入**：CI/CD 可通过 `APP_VERSION` 环境变量覆盖版本号，回退硬编码默认值。
- **CORS 统一收入 middleware.py**：CORS 中间件注册从 main.py 移入 `register_middlewares()`，
  所有中间件（CORS + IP 追踪 + 维护拦截）单一入口管理。
- **全局异常处理器**：注册 `exception_handler(Exception)` 统一返回 JSON 格式错误响应 + 完整堆栈日志，
  替代 FastAPI 默认的 HTML 500 页面。
- **请求日志 + Request ID**：新增 `request_logging_middleware`，每个请求生成 8 位 Request ID（`X-Request-ID` 头），
  记录 `METHOD PATH → STATUS (Xms)` 格式的访问日志。
- **健康检查增强**：`/health` 增加 `asyncio.wait_for` 5s 超时保护，返回标准 HTTP 状态码（200/503），
  不再暴露数据库连接细节。
- **维护状态接口精简**：`/maintenance-msg` 仅返回 `msg` + `hard`，不再暴露 `soft` 状态和完整配置。

## [v0.3.10] - 2026-08-19

### ✨ 新增

- **接口文档新增 10 分区「同步与限流机制」**（`api_docs/sections/10-sync-rate-limit.md`）：DSH 世界镜像
  双向同步（快照三路对比 / `world_pull` pulled 语义 / `world_push`「无变化」含义）、写操作限流（429 =
  太快不是故障、前端降级规则）、事件通道说明、常见问题速查表——群视界 AI（`view_api_doc`）与
  DSH 世界会话（`world_view_doc`）共用同一份。
- **世界 AI 强注入提示词**（`FORCED_PROMPT_SEGMENTS`）：新增【文件同步机制】与【限流机制】两段常驻，
  防止把 push「无变化」误判成没生效、把 429 误判成通道故障。
- **`view_api_doc` 分区号动态化**：工具描述不再写死 `01~08`，自动跟随文档分区（现 01~10）。
- **DSH 世界会话按需指路**：`world_push`/`world_pull` 工具 description 补关键语义提醒（调用瞬间可见，
  零常驻 token）；世界上下文提示词加「10 分区」指路，细节单一来源在文档。

- **`?embed=1` 嵌入模式**：URL 带 `embed` 参数时，`Layout` 隐藏全局侧边栏/移动导航、`ChatArea` 隐藏聊天列表侧边栏，只渲染对话区——宿主（如 DSH）提供导航与外壳，界面即"融合"
- **嵌入桥 `frontend/src/embed/bridge.ts`**（新模块，纯增量、不改既有流程）：
  - 嵌入模式下向宿主 `postMessage` 上报：`ready`（加载完成+登录态）、`contacts`（群聊/私信列表，复用现有 `/groups`、`/dm/sessions` API）
  - 接收宿主指令：`navigate`（站内导航，走现有 router）、`refresh`（重新上报）
  - **安全边界**：`access_token` 绝不跨窗口传输，只交换联系人元数据与导航路径；宿主侧校验 `event.origin`
- **接入点**：`App.tsx` 创建 router 后注册导航器并初始化桥；未嵌入时零开销（`isEmbedded()` 惰性求值）

- **行为插件入口 `backend/app/services/plugin/api.py`**（新模块）：`@skill(type, category, name, description, config_schema)` 装饰器——**声明与行为合一**，一个装饰器同时完成 SkillRegistry 元数据注册 + skill_engine 行为处理器注册，消灭"skill.json 声明 + handlers 注册"的双写
- **插件目录契约扩展**：插件目录内可选 `plugin.py`（行为入口），与现有 `plugin.json` + `skill.json` 共存；无 `plugin.py` 的旧声明插件完全兼容
- **owner 来源追踪**：skill_engine 注册表条目从 `type → handler` 改为 `type → (owner, handler)`（单一来源，无并行表）；内置 handler owner=None 永不回收，插件 handler 停用/卸载时按 owner 精确回收，同名类型谁注册删谁
- **skill_bridge 统一加载/卸载**：`_load_behavior_plugin`（importlib 加载 plugin.py，owner 经 `set_current_plugin` 注入）+ `_unload_plugin`（行为 + 元数据一起回收）；生命周期与声明插件一致（启动 + 开关切换 + rescan）
- **示例行为插件 `backend/plugins/keyword-autoreply/`**：关键词自动回复（inject 类），展示完整契约
- **语言中立契约**：处理器上下文为普通对象/字典，不绑定 Python 特定机制，未来后端换语言时插件契约可平移
- **四层验证闭环**：加载层、分发层、开关层、集成层全部通过

- **同源网关（Host 半边 `dsh-copree/src/index.ts`）**：`/copree-api` HTTP 代理（剥离 hop-by-hop、转发 Authorization、502 兜底）+ `/copree-ws` WebSocket 升级代理（重放 `/ws?token=`、双向透传）——浏览器永不接触后端地址，**全程 loopback、零公网地址**
- **侧边栏 board（Client 半边）**：`shell.overlay` 全帧面板，左侧 rail（置顶私信/置顶群聊/私信/群聊 + 用户行 + 退出），右侧对话列（消息 + 专属 composer，发送到选中的 Copree 对话，不碰 DSH 会话语义）
- **登录统一**：`aisc.token` 存浏览器 localStorage；401 自动登出回登录页（不再静默显示"暂无联系人"假空态）
- **消息渲染完全照搬 DSH 风格**：复用官方 `MarkdownText`（GFM + KaTeX 公式 + 安全过滤）——我方消息 DSH 用户气泡样式（`--dsw-specific-bubble` + label-primary + 22px 圆角 + 名称靠右），对方消息原生排版；**任何针对 DSH 对话风格的主题/插件改动自动作用到 Copree**
- **图片附件**：`attachments` 里 `image/*` 提取，带 token fetch blob → objectURL（官方 resolveImage 同款机制，按 file_id 缓存）
- **群聊邀请卡片**：`message_type=group_invitation` 专用卡片（📨 + 邀请人/群名 + 接受/拒绝按钮 + 状态）
- **对话默认到底**：消息列表变化自动滚动到底部
- **私信/群聊设置页**：对话头部 ⚙——群聊（置顶/免打扰/公告/成员列表）、私信（置顶/免打扰）
- **群聊名字解析修复**：成员表（含 AI）按 `type:id` 缓存名字，不再显示"用户11"/裸"AI"

- **前端静态托管（Host）**：`/copree-ui` 前缀服务 `BASE_URL=/copree-ui/` 构建产物（SPA 回退、路径穿越防护、immutable 缓存）
- **嵌入模式增强（前端）**：`api/client.ts` 嵌入时 API 基址走 `/copree-api` 代理；401 不跳出 iframe 改为通知宿主；`?token=` URL 注入复用登录态（写入后从地址栏清除）；router basename `/copree-ui`（修复嵌入路由 404）
- **沉浸式覆盖层（Client）**：`shell.overlay` 全局 iframe 面板——群聊头部"沉浸式"按钮（自动查 `/worlds/by-entity` 绑定世界 → `/copree-ui/world-view/{id}?embed=1`）+ AIC 侧边栏"功能"分组（群视界/好友/我的AI/管理/设置）+ DSH 设置页同款导航
- **登录引导**：iframe 内 token 失效时不再显示 Copree 自带登录表单，改为"请先在宿主应用中登录"引导页 → 通知宿主打开 Copree board 登录（登录态统一由 DSH 插件管理）

- **世界 → 工作区文件夹自动同步**：登录 Copree 或打开面板时，每个**自己创建的世界**自动同步为 DSH 工作区文件夹 `Copree群视界-世界名`（`$DSH_HOME/copree-worlds/` 真实目录 + `.copree-world.json` 世界身份）+ 一个 DSH 会话——全走官方 `workspaces.create` / `connectWorkspace` API，官方工作区自动显示、官方更新零影响，重复同步幂等
- **世界操作工具集（Host `world_*`，按会话所属世界自动路由）**：
  - `world_list_files` / `world_read_file` / `world_write_file` / `world_delete_file`：世界页面代码的文件树/读写（owner 鉴权写，`/worlds/{id}/files`）
  - `world_api`：世界受控 API（world/chat/memories/usage/groups/group-messages/state/data，经沙箱 `api_token` 鉴权）
  - `world_chat`：读写世界绑定群聊消息（以世界身份发送）
  - `world_lifecycle`：唤醒/休眠世界
- **按会话路由**：工具从会话 cwd 解析 `.copree-world.json` 定位世界——`Copree群视界-*` 会话里直接可用，普通会话自动拒绝并提示
- **token 仅内存**：client 同步时上报 `{sessionId, token}`，host 存内存供 owner 鉴权写操作（不落盘、不打日志）
- **同步 bug 修复**：`workspaces.create` 返回值主键是 `workspaceId`（非 `id`）——误用 `ws.id` 会跳过会话创建与 token 上报（浏览器实测暴露），已改 `workspaceId || id`
- **token 按世界路由**：改为 `{worldId, token}` 上报（DSH 新建会话流程会换 sessionId，按会话路由不稳）——工具按 cwd 解析世界后取 token，会话新建/切换不影响
- **诊断端点**：`GET /copree-worlds/status` → `{tokenWorlds, worldDirs}`（不含 token 明文），排障用
- **GitHub 式双向同步（世界文件本地镜像）**：
  - **工作区目录 = 世界文件镜像**：`world_pull` 把世界文件拉到工作区目录，agent 用 **DSH 原生 read/write/edit/glob/grep/bash** 直接操作（bash 可跑世界代码测试），`world_push` 同步回世界——不再依赖专用文件工具
  - **`.copree-sync.json` 快照 + 三路对比**：记录每文件「上次同步时本地/远端 mtime」→ 分类 added / removed / changedRemote / changedLocal / conflict（两边都改）
  - **自动拉取（温和）**：打开 Copree 时自动执行，仅当「本地无未推送修改且世界有改动」才拉取，返回 `+新增 ~修改 -删除` 报告；本地脏/冲突一律拒绝，绝不覆盖 agent 正在工作的文件（对话中文件不被自动改动）
  - **冲突裁决**：冲突文件不盲目覆盖——world_pull / world_push 默认跳过并报告，`force:true` 才强制；AI 读两边内容决定（保留本地 / 采用世界 / 手动合并）
  - **版本提示注入**：任何 world_* 工具执行后，若世界有更新未拉取 → 结果附 `updateHint`；有冲突 → 附 `conflictHint`（GitHub 式"有可用更新"提示）
- **新增工具**：`world_push` / `world_pull`（快照对比 + force）、`world_run`（后端沙箱跑 Python，24MB/10s）、`world_trigger`（触发 handle(event)）；原有 world_read_file / write_file / list / delete / api / chat / lifecycle 全保留
- **提示词注入**：systemPrompt 注册泛化世界操作引导段（工作区目录 = 世界镜像，用 DSH 原生工具 + world_push 同步；world_pull 拉最新）
- **世界页内嵌群聊修复**：`chat-panel.js` / `sidebar.js` / `adventure.js` / `identity.js` 读取注入的 `window.WORLD_API` / `WORLD_UI`（DSH 嵌入 = `/copree-api` / `/copree-ui`，独立部署保持 `/api` / 空）——世界页内群聊、平台菜单、SSE 不再落到宿主 SPA fallback
- **代理 Location 重写**：Host 代理对后端 3xx 重定向补 `/copree-api` 前缀（`/world/{id}/preview` → `/copree-api/world/{id}/files/...`），沉浸式 iframe 内世界页可完整加载

- **受控 API 新增两个端点**（`world_proxy.py`，复用 `_authorize_world_api` api_token 鉴权 + 现有限流）：
  - `GET /world/{id}/api/docs` → 平台 API 文档分区列表（id/标题/区介绍，DB 权威）
  - `GET /world/{id}/api/docs/{section}` → 指定分区完整内容（防路径穿越，只允许注册表内 id，未知分区 400 / 缺失 404）
- **DSH 新工具 `world_view_doc`**（`dsh-copree/src/index.ts`，参照 `world_api` 同款实现：`registerWorldTool` + `resolveWorldApiToken` + `backendRequest`）：不传 section 列分区、传 section（01~09）读分区内容——DSH 世界会话与 Copree 世界 AI 的 `view_api_doc` 同一份文档注册表，写世界代码时接口细节按需可查
- **验证**：分区列表（9 区）✓、读分区内容 ✓、越界分区 400 ✓、世界会话路由引导 ✓

---

### 🐛 修复

- **`backendRequest` 响应拼接 utf8 截断**：`res.on('data', c => text += c)` 对每个 TCP chunk 单独 utf8 解码，
  多字节字符（如 `──`）跨 chunk 边界时损坏为 U+FFFD 乱码——`world_pull` 拉取含中文注释的 JS 文件会静默写坏本地。
  修复：Buffer 数组收集 + 最后统一 `Buffer.concat().toString('utf8')`。
- **`world_pull` 拉 HTML 拉到注入版**：走 `/world/{id}/files/{path}` 静态路由会对 HTML 注入世界变量（WORLD_ID 等），
  拉回本地的是注入后文件而非原始代码。修复：`.html/.htm` 改走带 token 的 `/worlds/{id}/files/content` 原始读取接口。
- **同步快照单位**：`.copree-sync.json` 的 `lm` 必须用毫秒（对齐 DSH `statMtime` 的 mtimeMs）；
  单位不一致会导致全文件误判 changedLocal，force 拉取覆盖本地。
- **`world_pull` force 模式误报「无变化」**：`pulled: N` 但 message 报「无变化」——force 拉取的
  conflict/changedLocal 覆盖未计入统计。修复：pulled > 0 时如实上报 `↓N 覆盖`。

- **快照文件自身误判**：`.copree-sync.json` 未被 `isMirrorExcluded` 排除，被 `walkDir` 计为本地文件且快照无其记录 → 永远判为「本地新增」→ 温和自动拉取**永远拒绝**（浏览器实测：token 正常上报、目录已建、文件却拉不下来）。已把快照文件加入排除列表
- **force 覆盖不全**：`world_pull force:true` 之前只放行检查，`pullTargets` 不含冲突文件与本地修改文件 → 返回 `ok:true` 却 `pulled:0`，**冲突/本地修改实际未被覆盖**。已补齐：force 拉取时 `conflict + changedLocal` 一并入队，以远端为准覆盖
- **快照无条件「洗白」（最严重）**：pull/push 成功后用**全量本地文件**重建快照并写入当前 mtime——未同步的本地修改、被跳过的冲突、远端新改动全部被标成「已同步」，**温和自动拉取从此检测不到世界新版本**（实测：制造真实冲突后 force 拉取返回「无变化」）。已改为：**只更新实际成功同步的文件**，其余保留旧记录；push 后用重新拉取的远端树写 rm（PUT 会更新远端 mtime）
- **验证**：温和拒绝（本地脏/冲突不覆盖）✓、force 覆盖冲突与本地修改 ✓、脏快照重建（force 全量以远端为准）✓、远端改动自动拉取 ✓、无变化识别 ✓

## [v0.3.9] - 2026-08-17

### ✨ 新增

- **后台任务自动重启**：`spawn_task` 支持异常退出按指数退避自动拉起（1,2,4...封顶 60s，超 10 次放弃记 CRITICAL），循环型 worker 全部启用
- **数据库就绪等待**：启动时 0.5s 轮询、30s 超时**快速失败**（替代原先 warning 后带病运行）；浏览器启动同样改为等待 DB 就绪而非 `sleep(3)`
- **定时任务对齐固定时刻**：审计清理/每日备份改为 `sleep_until(3,0)` 计算到下一次凌晨 3 点的延迟（原 24h sleep 会漂移且首次执行晚一天）
- **日志滚动**：`app.log` 改用 `RotatingFileHandler`（单文件 10MB，保留 5 份），避免无限增长占满磁盘

### 🐛 修复

- **Alembic 静默吞日志**（隐藏已久）：`alembic/env.py` 的 `fileConfig` 会重置根 logger 配置并禁用已存在 logger，导致每次重启后"后台 worker 已全部启动 / Application startup complete"等日志全部消失——`disable_existing_loggers=False` + 迁移后恢复应用日志双通道
- **`_spawn` 异常日志失效**：`exc_info=exc`（异常实例被当 truthy，记录的是当前上下文而非捕获的异常）→ 改为 `exc_info=(type(exc), exc, exc.__traceback__)`
- **关闭流程重复日志**：删除重复的"系统关闭"日志行
- **X-Forwarded-For 伪造漏洞**：中间件手写解析 XFF 绕过了 uvicorn 的可信检查（`forwarded_allow_ips`），任何客户端可伪造审计 IP——改为只取 uvicorn 解析后的 `request.client`，安全默认不信任代理头（已验证伪造 XFF 被忽略）

---

### 🔧 变更

- **启动流程拆分**：`main.py` 470 行 → 约 150 行；lifespan 拆到新模块 `app/bootstrap.py`，按职责分组 `_startup_db / _startup_plugins / _startup_workers / _startup_world / _startup_federation / _startup_brain_and_skills`
- **维护模式统一入口**：文件标记与文案逻辑集中到 `app/services/infrastructure/maintenance.py` 的 `MaintenanceManager`，中间件/lifespan/admin 路由全部走该入口（admin 原裸写文件与重复的文案读写已删除）；状态读取带 3s TTL 缓存，写入即时失效，开关切换零延迟
- **日志配置上移**：`basicConfig` 移到所有项目 import 之前，去掉重复的 `getLogger` 定义
- **import 整理**：无循环依赖风险的模块级 import 全部上移（已验证无模块反向 import main）
- **CORS 显式配置**：默认**不启用**（同源代理部署不需要跨域）；`ALLOWED_ORIGINS`（逗号分隔）配置后启用，含 `*` 时不携带凭据（浏览器规范禁止 `*` 与凭据组合），显式域名列表才允许带凭据
- **中间件独立模块**：IP 追踪 + 维护拦截迁到 `app/middleware.py`，`main.py` 只负责注册

## [v0.3.8] - 2026-08-17

### ✨ 新增

- **应用 ShuAICFR 第一轮方案为平台默认主题**（`index.css` 浅色 `:root`）：主色强调加深 `#6D28D9`，琥珀实底 `#B45309`，活跃绿 `#10B981/#34D399`，危险玫红 `#C9364F/#E84A69`
- **同步自选色候选板**（ThemeCustomizer「当前」标注指向新默认色，补齐缺失色）与 **皮肤「默认」卡片色板**（SkinPicker）
- **新增第二轮快投页面** `frontend/public/color-picker-r2.html`：每类型只剩 A（当前应用版）/ B（第一轮代表）两个候选，点选实时预览，提交即投票
- **新增第二轮投票接口** `/theme-vote-r2`（GET stats / POST 提交），数据存 `data/theme_votes_r2.json`，与第一轮隔离互不影响（自动发现注册，重启生效）

- **设置页「主题定制」升级为完整工具**（ThemeCustomizer 重写）：左侧手机壳**实时预览**（引用 CSS 变量，点选/输入即时变化），右侧每字段候选色板 + **原生取色器** + **自由 hex 输入**
- **预设系统**：内置「平台默认（定稿版）」「极光青碧」两套 + 用户自存多套「我的预设」（存 `ui_prefs.theme_presets`，JSONB 后端零改动）；点击整卡应用，删除按钮随时清理
- **皮肤冲突自动处理**：保存自定义色时若皮肤生效（皮肤会覆盖自选色），自动停用皮肤并提示，保证"保存了就能看到"
- i18n 三语（zh/en/ja）补齐，无 emoji

---

### 🐛 修复

- **维护路径统一**：`admin.py` 不再硬编码 `/tmp`，全部跟随 `MAINTENANCE_DIR` env（与中间件一致）；预设/图片库文件移入 `settings.data_dir`（容器 `/app/data`，随数据目录持久化）
- **`X-Maintenance` 头不再漏发**：软维护开启时所有响应（含 `/auth`、`/admin`、`/maintenance-msg` 等 bypass 路径）都带头 → 修复"用户访问认证/管理接口后维护提示被误判已关闭而消失"的闪烁 BUG
- **维护弹窗图片可加载**：`/fs/public` 加入维护中间件 bypass → 硬维护期间维护弹窗配图不再 503
- **保存即同步**：保存文案 / 应用预设后广播 `maintenance_update`，在线用户实时看到新文案（此前需等开关或刷新）
- **`/maintenance-msg` 返回 hard/soft 状态**：前端刷新页面后能立即恢复维护提示（此前刷新后提示丢失，且非聊天页收不到 WS 广播）→ Layout 增加 30s 权威状态轮询兜底
- **软维护弹窗不再反复弹出**：关闭后本会话不再弹，管理员重新开启（WS 广播）后恢复
- **硬维护弹窗可关闭**：用户点"知道了"后本会话不再被轮询强制弹出
- **预设字段补全**：`_DEFAULT_PRESETS` 补齐 `hard_text_color/hard_image/hard_style/soft_style/soft_text_color`，应用预设不再丢字段（此前 `hard_style` 变 undefined → 弹窗样式错乱）
- **保存预设不再先删后建**：后端同名覆盖（upsert），避免网络失败时原预设丢失；预设保存/重命名/删除全部改为内联 UI（移除 `prompt/alert/confirm` 原生弹窗）
- **错误可见**：加载失败、保存失败、上传失败均有明确提示（此前静默失败，编辑器直接消失）
- **桌面端图片 URL 修复**：上传后的维护图片按实例地址拼 URL（此前硬编码 `/api` 前缀，桌面端加载失败）

- **自动保存**：文案字段变更后 1.5s 自动保存（debounce），不再依赖页面底部的保存按钮；顶部保存栏显示实时状态（未保存 / 保存中 / 已保存 / 保存失败）
- **保存入口前置**：保存状态 + 「立即保存」按钮移到编辑器顶部，随文案编辑区一起可见（此前在页面最底部，滚动才看得到）
- **明确"为什么没变化"**：顶部显示当前维护开关状态（未开启 / 温馨提示中 / 暂停服务中）+ 提示条"维护未开启——保存的文案将在开启后展示"，避免误以为保存失败
- **清除管理界面 emoji**：维护模式状态描述（zh/en/ja 翻译 key）与编辑器区块标题（🔒📢 → lucide 图标 Lock/Megaphone）全部去除 emoji

- **根因**：维护文案 `maintenance_msg.json` 写在容器内 `/tmp`（`MAINTENANCE_DIR` 默认值）——容器重启（如部署后端修复）即清空，用户保存的颜色/弹窗配置全部丢失，回到默认值
- **文案文件移入持久化数据目录**（`settings.data_dir` = 容器 `/app/data`，docker-compose 挂载 `./data`，重启不丢），与预设/图片库同一持久卷
- **自动迁移**：启动时若旧 `/tmp/maintenance_msg.json` 存在则复制到新位置，历史配置不丢
- **保存前确保目录存在**（`makedirs`），数据目录不可写时返回明确 500 错误而非静默失败
- **修复前端自动保存闭包陈旧 BUG**：`save` 改用 `msgRef` 读取最新值，避免定时器/闭包把改之前的值写回

- **根因**：管理员保存文案的请求走 `/admin/*`（维护中间件 bypass、无维护头），前端 `client.ts` 把它误判为"维护已关闭"→ 触发 `maintenance-cleared` → **刚保存完提示条就被清掉/重置**，看起来"改了没变化"
- **保存后即时刷新**：保存成功 / 应用预设成功后 dispatch `maintenance-saved` 事件，Layout 立即重新拉取权威状态并应用新颜色/弹窗方式（不再等 30s 轮询）
- **清除逻辑收窄**：`client.ts` 只在曾显示硬维护弹窗（`_maint_hard_visible`）且本次确认非维护时才清除；软维护提示的关闭统一由 Layout 轮询权威判定，不再被保存动作误触发

### 🔧 变更

- **OverviewTab 状态条**：改用 i18n key（zh/en/ja）+ 状态图标底色 + 操作中禁用/加载态 + 错误提示
- **MaintenanceMsgEditor**：硬维护/软维护均增加实时预览（弹窗/顶栏两种样式）；图片库改为缩略图网格（点选应用、悬停删除、选中高亮）；布局与全站卡片风格统一

- 「暂停服务」（硬维护）与「温馨提示」（软维护）两个区块**各自拥有保存按钮**（栏标题右侧），改完哪栏点哪栏
- 按钮状态独立：未修改显示「保存并更新」，有改动变「保存更改」（高亮主色），保存中 / 已保存（绿色）逐栏反馈
- 自动保存保留（1.5s 防抖，全量提交）：即使不点按钮也不会丢修改
- 顶部保存栏移除，改为轻量状态提示行（维护开关状态 + 未开启提示 + 错误信息）

## [v0.3.7] - 2026-08-17

### ✨ 新增

- **插件协议**：`plugins/<id>/plugin.json` manifest（id/name/description/category/version/author/icon/default_enabled），复制目录即安装、**装好即可用**（无需改代码/重启）
- **双目录扫描**：内置 `backend/plugins/`（随代码 git 跟踪）+ 用户 `$DATA_DIR/plugins/`（持久化，覆盖内置同名）；启动同步 + API 懒同步 + 管理面板手动重扫
- **两级开关**：`plugins.enabled`（管理员管理面板一键开放/关闭）+ `user_plugin_prefs.enabled`（用户设置页一键启用/停用）；生效 = 两者都开，默认即用
- **皮肤插件**：`skin.json` 声明 light/dark 两套 CSS 变量（含气泡 `--tw-bubble`），设置页一键启停 + 即时应用 + 登录/主题切换自动应用 + 皮肤互斥（启用 A 自动停其余）；停用后用户自选主色自然恢复
- **关闭回退保障**：管理员全局关闭/卸载后在线用户自动回退——WS 广播 `plugins_changed`（秒级）+ 页面切回立即刷新 + 60s 轮询兜底；技能类型随开关注销/恢复（SkillRegistry unregister）
- **技能插件**：`skill.json` 声明技能类型 → 注册进 SkillRegistry（`unregister` 支持注销），管理员关闭/卸载即回收，绝不误删内置类型
- **API**：`GET /plugins`、`POST /plugins/{id}/toggle`（管理员）、`POST /plugins/{id}/pref`（用户）、`POST /plugins/rescan`（管理员）
- **数据库**：`plugins` + `user_plugin_prefs` 表（Alembic `a9b8c7d6e5f4`）
- **内置示例**：极光青碧（skin）、写作工坊（skill：`writing_studio` 技能类型）
- **前端**：设置页外观新增「皮肤」区块（`SkinPicker`）；管理面板插件管理新增「统一插件」区（`PluginManager` 升级）

---

## [v0.3.6] - 2026-08-15

### ✨ 新增

- **背景**：DeepSeek 官方无 embedding API（调用 404），向量记忆此前依赖 DeepSeek base_url 导致全库 0 向量、向量检索形同虚设
- **`embedding_providers` 包**（对齐 db_providers 模式）：`disabled`（默认降级）/ `ollama`（复用本地实例）/ `api`（OpenAI 兼容端点）/ `local`（fastembed 离线）四后端可切换，`get_embedding_provider()` 按 `EMBEDDING_BACKEND` 注册表选择
- **向量哲学**（对齐 dsh-mneme）：向量是可选增强——embed 失败返回 None 自动降级文本检索，永不打断主流程；配置与 chat 完全解耦（`EMBEDDING_BACKEND/BASE_URL/API_KEY/MODEL`）；接口语义对齐 OpenAI 兼容 `/embeddings`，未来转 JS 契约不变
- `get_embedding()` 签名不变，27 处调用点零改动；显式自定义端点走直连，其余走插件

- `EMBEDDING_DIMENSION` 环境变量（默认 1536 兼容现状），模型列定义改读配置（不再写死）
- **prestart 启动自动对齐**列维度：无向量数据 → 直接 ALTER（毫秒级）；已有向量数据 → 明确告警不静默失败；维度优先级 DB 覆盖 > 环境变量
- **有数据安全迁移脚本** `scripts/migrate_embedding_dimension.py`（对齐 pg-raggraph expand/contract）：`prepare`（加临时列）→ `backfill`（并发重生成向量，幂等可重入）→ `cutover`（守卫检查后删旧列+改名+重建 HNSW）→ `cleanup`；另有 `fill` 子命令日常回填 NULL 记忆
- 共享模块 `scripts/_shared.py`（表清单/维度查询/URL 解析/并发回填集中一处，prestart 与迁移脚本共用）

- **DBConfigSource**（pydantic-settings `customise_sources` 官方机制）：settings 读取自动「DB 覆盖 > env > 默认」三层分层，所有字段零侵入生效
- 持久化：`system_settings.embedding_config` JSONB + api_key Fernet 加密；读路径走内存缓存（快），保存热更新（无需重启）
- 管理 API：`GET/PUT/DELETE /admin/embedding-config` + `POST test`（实际调 embed 验维度）
- 前端：系统设置页新增 **Embedding 向量配置卡片**（后端类型/端点/模型/维度表单 + 测试连接 + 保存生效 + 恢复默认）

- **`app_config_service` 泛化**：多配置组机制——每个组 = `system_settings` 一个 JSONB 列 + schema 声明；**加一组配置 = 加一个声明，前后端自动支持**（CONFIG_GROUPS 注册表）
- **通用 API**：`GET /admin/configs`（返回 schema）/ `GET|PUT|DELETE /admin/configs/{group}`
- **新增 runtime 组**（`runtime_config` 列，Alembic `e6f7a8b9c0d2`）：检索参数（default_top_k / vector_weight / bm25_weight / time_decay_weight）+ 显示时区 + 摘要缓存 TTL
- **前端 ConfigGroupCard**：读 schema 自动渲染表单（select/number/float/text/secret）+ 来源标注（界面改/环境变量）+ 保存热更新 + 恢复默认
- **小白友好**：每个字段带"是什么 + 为什么改"说明文案；手写 EmbeddingConfigCard 删除，由通用卡片替代（保留测试连接专属能力）

- Alembic `d5e6f7a8b9c1`：过滤列 btree 索引（rough `(owner_id, scope)` / detail `(rough_id)` / 消息表 `(group_id)`）——先按结构化字段缩小候选集（O(log N)），再对"自己的"少量记忆精确向量排序（O(M log M)），与全站总量解耦
- 对齐 pgvector 官方过滤策略（HNSW 过滤在低比例条件下召回崩，btree 过滤列才是低比例场景正解）
- 5 万行实测：有索引 2.4ms vs 无索引 4.0ms，行数越大差距越显著

- **UI 组件库** `components/ui/`：Button / Input / Modal / Select / Card / ConfirmDialog（confirmAsync 替换原生 confirm）
- **统一按钮规范**（`.btn-*` CSS 语义类，单一规范源）：3 尺寸（32/40/48px 固定高度，图标/无图标严格等高）+ 6 变体（primary/accent/secondary/ghost/danger）；圆角统一 rounded-lg（对齐群视界顶部按钮）
- **浅色主题对比度修复**：elevated/border 加深 + 全局 `.bg-elevated` inset 描边——修复 321 处旧按钮"与背景分不开"

### 🔧 变更

- **新增 `admin_config.ts` 分区**（对齐 tool.ts 模式）：`configGroup.*` 三语 zh/en/ja——UI 按钮/字段标签/说明 hint 全部 i18n 化，禁止硬编码中文
- **后端 schema 只下发 i18n key**（`label_key`/`hint_key`），前端 `t()` 翻译，多语言友好
- **翻译禁 emoji**：`✅❌⚠️` 等从字典移除，图标由前端统一渲染（lucide Check/X/Loader2 + 状态色）；清理主字典 3 处历史遗留 emoji

- `merge_keyword_and_vector()`：关键词命中总是排最前（字面词精确性最高）+ 向量结果去重补位；重叠条目回填真实向量分（O(n) dict）；`mode` 元信息（keyword/vector）
- `extract_keywords()`：中文友好分词——标点拆分 + 2-gram 滑窗（修复长中文查询整段 LIKE 失效），纯英文不 ngram 防碎片噪音，去 3-gram 精简
- `_text_search_memories`：title 命中优先排序（对齐 mneme `CASE WHEN`）
- `recall_memory` 工具去掉 O(n²) 嵌套循环补丁

- `embedding_config` 加列从自研 migration.py 统一迁入 Alembic（`c3d4e5f6a7b8`，IF NOT EXISTS 幂等），避免双轨混乱

- **世界商城移出主导航**（侧边栏 + 手机底部），入口保留在世界列表页内
- **世界列表**：卡片手机竖排 + 操作按钮自动换行
- **设计页接口文档弹窗**：手机全屏（h-full + 横向分区栏）+ 桌面居中双栏；修复 flexbox 滚动陷阱（min-h-0）；下载弹窗改底部抽屉
- 商城搜索行手机换行（标签输入框响应式）

### 📝 文档与工程

- 新增 `docs/memory_system/design/vector_search_and_embedding.md`：架构总览 / 插件化 / 维度配置 / 前端图形化 / 检索策略 / 索引性能 / 生产启用清单 / FAQ

---

## [v0.3.5] - 2026-08-13

### ✨ 新增

- **AI 自配置决策技能**：入驻 AI（agent 居民）/ 群助手各自持有自己的决策技能——「遇到什么情景我干什么、什么情景才唤醒我本体」；世界体系提供 list/write/delete_decision_skill 工具（ToolRegistry 插件，所有 AI 可自配置）
- **技能结构**：`{name, when:{event, conditions}, do, notify}`——条件 DSL 递归逻辑树（and/or/not 自由组装 + 字段运算 contains/starts_with/matches/数值比较）；do 三选一（reply_template 零成本 / call_tool 平台工具 / run_script 沙箱脚本）；notify=true=命中后仍唤醒本体，false=程序处理完即止
- **决策引擎**：群触发链路优先匹配（AI 自写规则 > mention_only 平台默认兜底）——命中且 notify=false → 程序化处理（reply 代发群，不唤醒 LLM）；未命中才走触发模式；群助手 LLM 调用带决策工具（仅工具调用时静默不回复）
- 情景：group_message 已接入；member_join/leave、friend_request、scheduled 引擎通用、事件钩子后续接

- **群助手 ≠ agent**：新表 `group_assistants`（group_id/world_id/group_type_slug/name/system_prompt/model/api_key 加密/config）——每群每助手一行；绑定群时按类型模板直接建实体，不再 create_agent/入群成员表/WorldAgent 登记，与群视界 AI 同形态（无账号、无好友）
- **触发链路改造**：`response_worker` 查 group_assistants → 独立 LLM 路径（system_prompt+群历史→chat_completion→发群消息 source=world 防循环→用量记账 agent_id=-2 虚拟聚合）；sender_id 用 -ga.id 负值避免与 user_id 冲突；群助手自己的消息不触发防自循环；群消息列表显示助手名
- **历史数据迁移**：agent 41「冒险团团长」→ group_assistant 1（7 条历史消息 sender 69→-1；清理 friendships/group_members/agents/users，备份在 backend/backup/）
- **群助手也可以是纯后端程序**：世界程序 main.py handle 直接接群消息处理（不依赖 LLM）

- **`POST /world/{id}/api/event`**：页面操作（移动/攻击/开宝箱等）直接触发世界程序 handle(event)，**不产生群消息、不进群聊**（解决页面操作刷屏：30 步 = 30 条群消息）——用户登录鉴权 + 群绑定/成员校验 + 写限流；服务端注入 user_id/user_name（不信任页面自报）；常驻世界入队 / 临时触发同步返回 handle 结果
- **接口文档 06 补 4.1 章节**（世界 AI/页面代码可直接用）；世界 39 改造补丁（main.py 支持 page_command + game.js sendCommand 改走事件通道，数据区 root 属主待应用）
- 配套【消息同步纪律】强注入段：非必要消息不同步到群，前端能展示的一律不发群

- **群消息非 @ 不触发 AI**（所有绑定群视界的群，暂时统一）：AI 不可能一直触发——大量群事件应由决策程序/世界程序处理，只有关键时刻（＠AI / ＠all / 群公告）才唤醒 LLM 本体。实现：`response_worker` 触发群助手前查群绑定世界 + `worlds.config.group_trigger_mode`（默认 `mention_only`；`all` 恢复旧行为）；拦截不影响世界程序感知通道（`world_event_hook` 照常喂事件，即「决策程序代替 AI」的雏形）；未绑定群视界的普通群零开销
- **配置 AI 可改、可随包分发**：世界 AI 工具集新增 `update_trigger_mode`（mention_only ↔ all，AI 自主决定本世界活跃度）；`export_zip` 附虚拟条目 `world_meta.json`（config 白名单快照，不落盘零污染）→ `import_zip` 读回合并——分享/发布世界时触发模式跟着走，导入只补缺失键、不覆盖宿主已有设置
- **决策技能设计文档**：`docs/group_world/design/world_decision_skill.md`——阶段一（触发模式）已落地；阶段二（决策技能）设计定稿：预置情景列表（群消息/成员进出/好友申请/定时/世界事件/命令）+ 决策技能结构（`when` 条件 DSL + `do` 动作 + `notify` 是否唤醒本体）+ 决策引擎（事件→技能匹配→程序化处理 or 唤醒 LLM）；条件 DSL 支持**递归逻辑树**（and/or/not 自由组装 + 字段运算 contains/starts_with/matches/比较）

### 🐛 修复

- 根因：DeepSeek 首轮 usage 顶层有 `cached_tokens`，**工具轮**只有 `prompt_tokens_details.cached_tokens` / `prompt_cache_hit_tokens` → `_record_usage` 只读顶层 → world_llm_usage 工具轮全记 0 → 前端统计 0%
- 修复：`_extract_cached_tokens` 三层 fallback；历史 27 条记录按 conversation_log 原始 usage 同秒重算（实际命中率 99%+，如 51730→51584）

---

- **公式节点被 sanitize 剥掉**：`rehype-sanitize` 跑在 `rehype-katex` 前，defaultSchema 无 `math`/`math-inline` → `$...$` 公式变成裸 LaTeX 文本。修复：白名单补两节点（所有渲染入口走共享组件，单点生效）
- **KaTeX 不内置 mhchem**：`\ce` 是未定义命令——错误回退把 `\ce` 标红、花括号当分组吞掉、`->` 变数学减号 `−>`（即 "\ceCu+Cl2−>[点燃]CuCl2" 乱码的真相）。修复：加载 `katex/dist/contrib/mhchem.mjs`（side-effect 注册 \ce/\pu）
- **katex 双实例（真凶）**：rehype-katex 依赖 `katex ^0.16.0` 而顶层是 0.17.0 → npm 嵌套安装 0.16.47 → mhchem 注册到顶层实例、rehype-katex 用嵌套实例，\ce 永远未定义。修复：vite `resolve.dedupe: ['katex']` 强制单实例（KaTeX 官方推荐，对后人 npm install 复现同样生效）+ `optimizeDeps.include` 预构建；模块级验证 rehype-katex 与 mhchem 同源同 chunk

---

### 🔧 变更

- 之前：工具轮进行中发的普通消息**等下一轮 LLM 调用前**才落库+画气泡 → 用户感觉"没插进去"
- 现在：发消息**瞬间**立即落库 + 广播 [INSERTED]/[INSERT]（气泡马上画入、排队弹窗秒清）；`_inserts` 仅作上下文注入；轮次结束兜底补发未落库项（已落库跳过防重复）

## [v0.3.4] - 2026-08-12 ~ 08-13

### ✨ 新增

- **普通消息插入工具轮**：AI 工具轮进行中用户发普通消息→不打断，在下一轮 LLM 调用前自然注入（drain → 落库 → 发事件 → 拼上下文）；只有命令（/compact 等）等整轮结束。两段式协议：[INSERTED] 信号清排队弹窗 + [INSERT] 真实 id 画气泡（断联后 loadChat 位置正确）
- **工具轮+收尾轮流式化**：正文/思考逐 chunk 显示（不再等整次调用结束一次性出）
- **工具状态事件 [TOOL_UPDATE]**：同 tool_id 多状态气泡（running 正在执行 XX → update 进度 → done 完成原地更新）；run_world_code 分阶段（创建脚本→运行中→返回结果）；落库按 tool_id 去重只留最终态；WorldChatMessage 加 tool_id 列
- **思考/正文独立气泡**：思考用思考 id、正文用正文 id（顺序递增）；无正文不占位（去「（…）」）；思考默认 2 行+渐变淡化+点击展开；工具长摘要折叠+展开/收起
- **file_grep + file_read 分页**：AI 看文件先 grep 定位（命中行+行号）再 offset/limit 分段读，不再整文件全读（对齐 OpenClaw read 设计）
- **i18n 命名空间化**（对齐 i18next）：新增 i18n/tool.ts 独立分区（zh/en/ja），translations 两级结构 {lang:{common,tool}}，getTranslation 支持 'ns:key' + {var} 插值；现有 t('xxx') 完全兼容；未来分区同模式加文件、支持 addResourceBundle 补充
- **stream_world_chat 大函数拆分**：545→370 行（_prepare_world_chat/_execute_tool_round/_inject_pending_user_messages 收口）

- 🔒 **前缀内容版本化（所有进前缀的内容保证缓存命中）**：用户可改提示词（world-prompt-{id}）、强注入段（forced-prompt）、昵称（world-name-{id}）、主站 agent 提示词（agent-prompt-{id}）统一走 capability_versions 版本链（known 告知 / effective 生效）——用户改提示词、系统更新强注入、改名都是正常操作，**不再断前缀缓存**；变更只动态尾部注入 changelog 告知；compact / clear（= 新对话）解锁后正式生效；锁定态尝试应用变更 → 拒绝 + 后端报错记录（guard_apply_change 防御）
- 🔒 **强注入段从用户可改中提出**：平台强约束（工具约定/能力边界/接口文档/记忆约定/UI/群类型/侧边栏/路径/编号/运行规范）不再是散装拼接，独立为 FORCED_PROMPT_SEGMENTS + `forced_prompt` 字段返回前端只读展示；群类型约定强化（写世界类型 + AI 加入类型，关键剧本角色可用角色名/职位名做类型名）；新增【AI 侧 skill】（按类型分层注入）与【入口场景响应】（私信/群聊/直进不同 index 响应）强注入段；昵称正式注入对话（之前 AI 不知道自己叫什么）
- 🗂️ **Skill 分层注入**：manifest 支持 `types` 字段（省略/["*"] = 所有类型通用；["blacksmith"] = 仅铁匠类型可用）；`build_world_tools_for_type` 按绑定类型过滤；群 AI 能力清单按 agent/群绑定类型取并集注入（world_chat_service / llm.py 双入口）
- ∞ **群类型 bind_limit=-1 = 无限**（不是极大值凑）：默认类型群聊和 AI 数目都无限；前端显示 ∞、满员判断跳过 -1、新建类型输入支持 -1
- 👁️ **世界列表「打开」按钮**：/world/{id}/preview 新窗口进沉浸界面——只绑定 AI（entity_type='agent'）的世界也能直接进去看，不依赖群聊

- 🧠 **记忆管理增强（世界 + 主站对齐）**：manage_records / sr_* 新增 `rename`（category/sub_key/field 任一级改名）与 `move`（整组或单条跨目录移动）动作；记忆工具描述补 `user` 个性分类约定（偏好/风格/审美/习惯/关系）；新增 `build_memory_map` 缩进树记忆地图（只注入有内容的路径，空目录不出现），新会话/clear 后自动注入、普通延续对话不注入（省 token + 缓存稳定）；⭐（重要）/❗（硬约束）软锚定——value 前缀标记在地图上提到名字前，产生 Attention 特征峰值引导 LLM 优先处理；主站 format_db_records_for_prompt 重写（瘦身 + 软锚定 + 去 emoji），两套记忆行为统一

### 🐛 修复

- **系统通知静默丢失（三层 bug）**：AI 的 API Key 失效（401）时，降级通知和最终错误通知都没送达用户——
  ① `get_or_create_dm_session` 返回 dict 但 executor 用 `.session_id` 访问（AttributeError）
  ② 系统用户 0 与用户非好友，新建 0_X 会话被 `_require_friendship` 拦截
  ③ 通知直接写 DMMessage 不更新会话 last_message → 侧边栏预览/排序不刷新
  **修复**：通知复用 `send_dm_message(skip_friendship_check=True, message_type='system')`（统一处理 last_message/未读标记），
  chat_api 包装方法补齐透传（原来 skip_friendship_check/message_type 被吞）
- **12h 空闲压缩不触发**：原逻辑在工具循环内（LLM 调用成功后）——key 失效等早期失败根本执行不到，
  且判定只看"最后消息距今"（12 天没聊但今天刚发消息时历史堆积不压缩）
  **修复**：压缩前移到首次 LLM 调用前 + 增加"对话跨度"判定（首条→最后消息 > 12h 也压缩），
  效果：137→22 条（-83% token）；当天对话不误压缩
- **12h 空闲压缩优先级**：API 通 → LLM 总结压缩（保要点）；API 不通/总结失败 → 内联截断兜底

- **DeepSeek 流式分片**：name 分片带 id、arguments 分片不带 id → 按 id 区分导致分离。修复：id 主 key + index 桥（index_to_id），两者结合不再二选一
- **DeepSeek DSML/XML 格式**：模型有时把工具调用输出成 XML 文本（<invoke name=...><parameter name=...>）而非标准 JSON——参数全丢、AI 连环失败（20+ 次）。修复：_parse_dsml_tool_calls 兼容两种 XML 格式
- **工具轮 [DONE] 误发**：_stream_llm_once 每轮 yield [DONE] → 前端收到即退出订阅，第二轮之后不显示。修复：[DONE] 只由主流程整轮结束时发
- **工具轮 400**：thinking 模式 assistant 消息必须回传 reasoning_content（首轮+后续轮都补）
- **单波浪线被当删除线**：remark-gfm 默认 singleTilde=true（GitHub 非标准扩展）→ '1~2和2~3' 被渲染成删除线。修复：singleTilde:false，只有 ~~ 才是删除线（全局共享组件单点修复）
- **迁移 revision 撞号**：a1b2c3d4e5f6 已被占用 → 改为 b1c2d3e4f5a6

- **工具轮 payload 漏 max_tokens**：首轮手写流式带 `max_tokens: 64000`，`_stream_llm_once`（工具轮）漏了 → DeepSeek 前缀缓存 key 不同 → 工具轮永远 miss 首轮缓存（命中率 99%→0%）。修复：补 `max_tokens` 对齐首轮
- **payload 字段顺序敏感**：字段顺序不一致也会让缓存 key 不同 → 工具轮 payload 字段顺序对齐首轮（彻底排除顺序敏感）
- **世界时间在 system 前缀内**：活跃对话每轮时间变化 → 前缀 hash 变 → 缓存全 miss。修复：世界时间移出 system 前缀
- **usage 收集依赖 choices**：DeepSeek usage 块可能带非空 choices → 用量/缓存统计漏记。修复：fetch `j.get("usage")` 独立于 choices 判断（命中率统计 110→118 次）
- **命中率不随对话刷新**：普通对话（非工具场景）完成后不更新缓存统计 → 前端累计命中率越看越低。修复：普通对话完成也刷新
- **思考折叠收尾**：preview 凑满两行即固定（无换行长思考也固定，不再显示最新）；折叠简化为渲染层截断（一个对象，收起只渲染前两行）；残留插入消息在 turn 结束时补发（前端气泡不再丢失）

### 🔧 变更

- **设置页提示词 UI 重做**（WorldCreatorConfig）：群视界机器人名字默认收起 + 🖊 图标点击可改；系统提示词默认收起 + 🖊 点击展开输入框；新增「平台强注入提示词」深灰只读展示（🔒 不可修改）；对话生命周期区块移至模型与参数上方；删除重复的 LLM 缓存命中率块
- **群视界定义更新**（docs）：从仅聊天，到可编程、可视化、AI 可入驻的世界——造物主（世界 AI + 用户）/ 原住民（用户 + 用户的 AI）；设计文档补 8.5 群类型系统 / 8.6 世界运行不强制绑定群 / 4.3 入口场景响应 / Skill 分层注入三·六
- **强注入段瘦身 4129→3326 字符（-20% token）**：删【工具约定】段（工具描述已通过 function calling 传，重复）；记忆约定 607→129 只留结构化记忆核心；新增【注意事项】（含糊主动确认/不重复工具输出/建议要阐述/收尾实质内容）与【设计美学】（配色/层级/留白/移动端/动效/加载空状态/引导，占一部分控制 token）段；世界运行规范与接口文档导引保留
- **强注入段新增【内容提炼与动态加载】原则**：剧情/大量按钮列表/大量设定等**内容不准写死在渲染中**——能提炼为文档/列表/数据文件的提炼掉，页面动态加载（fetch/import）；不固定数目；资源同理；同构多实例（NPC/卡牌/角色）**每个实例一个文件**（如 npcs/lihua.json），改内容/新增实例都不碰渲染代码

### 📝 文档与工程

- 7.6 触发与并发调度：群 AI 走红黑树（MAX_CONCURRENT=3）受排队影响；世界 AI 拉模式（HTTP 流式）不受；世界程序节流合并通道不受
- Skill 设计准则：可操作性 / 简便性 / 效果最大化——AI 用最少次调用完成用户意图 = 好 skill（含反面例子 add_item/remove_item 应合并为 give_weapon）
- 适时拆分文件原则：文件大了/不利维护就拆成职责单一的小文件
- 内容提炼与动态加载（6.2）、前缀版本化 mermaid（锁定/解锁）

---

## [v0.3.3] - 2026-08-11

### ✨ 新增

- 📖 **接口文档服务**：设计页/管理页查看平台接口文档（与世界 AI `view_api_doc` 同源，代码区 `services/world/api_docs/` 随 git 跟踪、改文档即时生效）；分区查看 + 单区/全部合并下载；**md → docx 导出**（pandoc 可选能力，管理页插件管理一键在线安装，未装自动隐藏入口）；**docx 产品化**——表格边框 + 斑马纹（python-docx 硬编码，任何查看器显示）、品牌紫标题/表头/链接（#7C3AED）、代码块 Consolas 9pt + tango 语法高亮、LaTeX 公式转 Word 原生 OMML
- 📦 **世界包下载/导入**：设计页工具栏（桌面文字按钮/移动端图标）——下载弹窗（完整备份含数据 / 仅代码与资源）、导入弹窗（保留数据文件推荐 / 连同数据文件替换，**同名替换增量合并**、包外文件保留，导入前确认）；Windows 解压中文文件名正常（UTF-8 flag）；`import_zip` 默认跳过 content/ 数据文件（商城导入新世界不受影响）
- 💬 **对话会话体系**：/new /sessions /use /pin /unpin + 生命周期（auto_new 每日 4 点按用户时区、idle compact 18h、retention 90 天 + 收藏保护）；流式正文根治（气泡函数式更新，不再丢内容）
- 🧠 **结构化记忆**：world_structured_records 表 + `manage_records` 工具（set/get/list/summary/categories/delete），prompt 约定「记忆一律用 manage_records」（DeepSeek 无 embedding，向量 404 不可靠）
- 🔗 **绑定群 + AI 重做**：BindGroupModal 双 tab（群聊/AI）+ bind-entries 批量接口 + 默认类型「默认类型」开箱即用；`group-types` 按 entity_type 分别统计绑定数（AI 计数此前从未正确）；入口分流 WORLD_ENTRY（沉浸窗口按群类型/私聊/直进渲染）；默认群类型 + prompt 群类型约定（slug 稳定/改名不动/默认兜底）
- 🏪 **商城 GitHub 完善**：实例配置入口（管理员配实例 token）、token 回退 .env、挂载即预加载快照、绑定弹窗「去 GitHub 生成 token」链接
- 👥 **群聊体验**：邀请成员弹窗（好友列表分页/已选独立列表/搜索置顶/在线圆点）、AI 好友 friend_id=user_id 标准统一（兼容旧数据双通道解析）

### 🐛 修复

- 🔥 **422 local_kw 悬案（根治）**：`/kb/status`、`/kb/install` 带 token 必 422 `local_kw required`——路由 `Depends(_async_session)` 把 **async_sessionmaker 实例**当依赖，FastAPI 从 `sessionmaker.__call__(self, **local_kw)` 挖出必填 query 参数；源码 grep 不到、看起来像 nginx 拦截（改路径/换词/查反代全无效）；修复：`Depends(get_db)`，排查法 = 打印 route.dependant 依赖树；全项目扫描确认无同类写法（330 处 get_db 均安全）
- **export_zip 路由签名漏 db 参数**（`_require_owner(db,...)` 直接 NameError 500）——接口从未被 HTTP 调用过，加下载 UI 才首次触发
- **绑定 AI 显示群类型**：文案按 tab 区分（AI 类型 / x 个 AI / 勾选 AI），bound_count 按 entity_type 统计
- **docx convert 500**：subprocess input 传 str → encode utf-8；模板注入误判（pandoc 默认 Table 自带 firstRow tblStylePr 被当「已注入」跳过，边框/斑马纹从未生效）
- **流式正文三连修**：收尾总结刷新后消失（full_content 只写强制收尾分支）、recall_memory 分词回退（整串子串匹配永远空）、工具轮思考保留（首轮兜底 + note 补 reasoning）
- **暗色模式**：hljs 补 tag/name 颜色、滚动条交汇角落不再白块、文档弹窗表格夜间变量默认值
- **WS/好友**：群聊推送补 sender_name（以 users 表为准）、thinking/typing 事件统一 user_id（前端禁止 agent_id）
- **AI 文件跳转**：load 闭包 currentFile 冻结 → currentFileRef；拖拽手柄 z-index 统一（高于遮罩）
- **代码质量加固（外部 review 三轮 15 条，采纳 8 条）**：
  - main.py：维护/日志路径 env 可配（MAINTENANCE_DIR/LOG_FILE）、lifespan warning 补 exc_info 保留 traceback、全部 18 个后台任务统一 `_spawn` 异常监控（Worker 异常退出记 ERROR 不再静默）
  - executor.py：LLM 压缩失败降级 inline 兜底并标记（不再反复重试耗 API）、中断消息注入异常时回写缓冲（不再永久丢失）、`_is_conversation_idle` 未来时间统一防御、max_tool_rounds 默认 3→5（典型 5 轮工具链不再被截断，有 end_turn 提前退出不会死循环）
  - 驳回 7 条均附依据：连接池已显式配置（10/40/pre_ping）、chat_chain 单线程原子无竞态、联邦重连已有指数退避+上限、沙箱路径已 resolve+startswith 校验、状态栈双写完整持久化、pending_results 用 tool_call_id 关联与顺序无关、「统一会话」是坏建议

### 🔧 变更

- **接口文档路径统一 /kb**：前端路径不带 /api 前缀 → 浏览器单 `/api/kb/...` → vite 剥一层 → 后端 prefix `/kb`（避开双 /api/api 段）；路径不再含 export 词
- **后端重启建议 `up -d --force-recreate`**（restart 个别情况留孤儿 uvicorn 占 8000 致诡异 500/新代码不生效，`docker top` 见 2 个 uvicorn 即实锤）——troubleshooting 2.4 + 手册速查已更新
- **文档体系**：troubleshooting 新增第九章（422 依赖注入坑）+ 错误码表 422 行、开发者手册加「依赖注入红线」、新增接口文档服务设计文档（api_docs_service.md）、SUMMARY v3.2.1
- **类型债清零**：tsc --noEmit 38 → 0（顺带修真 bug：setActiveSection→setActiveTab、WebviewWindow await、demoSetup blobToBase64、Toggle enabled→checked）
- **图标统一**：全项目残留 emoji/符号 → lucide（下载/导入用 Download/Upload 成对）

---

## [v0.3.2] - 2026-08-09

### ✨ 新增

- 🎭 **情感状态栈（交接驱动）**：Plutchik 8 轴情感向量（独立轴，双高双低可表达）+ `update_emotion` 工具（增量/完整向量/概括词）；摘要只注入「当前帧+本次交接」（旧交接不重复注入）；pop 选择性回跳（target_frame_id + 跳过层归档汇报）；pop 回来交接（📝 刚完成）；分状态调用计数 + mood homeostasis 情感衰减；工具按状态隔离；摘要上限 500 可配（agents.state_stack_max_chars）；配置开关 emotion_vectorized
- 🏪 **商城 GitHub 同步（机器人模式）**：仓库写权限只给机器人（系统 token），用户 token 只验证身份；目录所有权（worlds/{世界名}/ 只能写自己的）+ 查重 + **双签名**（作者 Ed25519 + 机器人背书）；GitHub 数字 id 身份锚（改名不变）；快照缓存；同步状态三态；token 全加密 + 管理员脱敏（前4后4）；用户 GitHub 绑定（我的页/商城页）
- 📂 **群类型系统**：世界预设群类型（规则/绑定上限/助手模板），**配置在 group_types.json 随世界打包**、状态在 DB（slug 绑定）；群绑定类型时按模板自动创建群助手（agent 归属群、不占额度）；群主填 API/一键全局（加密）；群视界机器人 get/update_group_types 工具；群消息事件注入 group_type
- 📥 **世界 AI web_download**：下载网页资源到世界文件夹（两阶段确认 + SSRF + 扩展名白名单）；世界文件上限 5→32MB
- ⚡ **性能**：向量记忆 HNSW 索引（rough/detail/world_ai_memories）；前端虚拟列表（ChatView 窗口化渲染）
- 💌 **好友申请 AI 闭环**：AI 上下文注入待处理好友申请（📨 申请人+留言）；新增 handle_friend_request 工具（accept/reject，防越权校验）；auto_respond_friend_request 触发独立事件处理（不建 DM 会话，通过与否由 AI 自主判断）

---

## [v0.3.1] - 2026-08-07

### ✨ 新增

- 🏪 **世界商城（MVP）**：`world_market_items` 表 + `/market` API（发布/列表/搜索/标签过滤/详情/一键导入/下载/下架）；发布 = 世界代码区打包（不含 content/）；导入 = 一键创建新世界 + 安全解压；前端商城页（卡片/搜索/发布弹窗）+ 群视界页顶栏入口 + 设计页「发布」按钮。
- 🛡️ **沙箱加固（v2）**：skill 执行从进程内 harness 升级为**子进程沙箱**——`sandbox_isolate.py`（Landlock 锁文件系统 + seccomp-BPF 禁危险 syscall，ctypes 直调）+ `skill_runner.py`/`skill_sandbox.py`（协议转发 ctx，一切 IO 回宿主校验）；世界代码沙箱同样注入隔离（保留网络/线程，禁 execve/挂载/ptrace 等）；对抗性验证通过（读 /etc 被 Landlock 拒、Popen 被 seccomp EPERM、socket 无模块）。
- 🤖 **群 AI 世界能力闭环**：世界侧 skills 工具化注入群 AI（function calling 直调，effective 版本快照）；`world_command` 文本命令路径；【本群世界】能力清单 + 同名冲突策略——**同名 skill 去重注入（当前群世界优先）+ 工具定义自动带可选 `world_id` 参数**（AI 可指定执行哪个世界的版本，未绑定世界拒绝）。
- 🧠 **世界 AI 能力边界认知**：【能力边界】system prompt 段——造物主（平台工具+设计侧 skills）vs 居民（世界侧 skills+world_command）讲清楚，AI 不再误答"群 AI 没有工具"。
- 💬 **世界 AI 中间轮输出**：工具循环中间轮的正文不再被吞——流式展示 + 落库 note（历史可见、不进上下文），每轮说的话独立气泡。
- 🗄️ **列槽位健康检查**：启动时扫描全表 pg_attribute 槽位（>1100 warning / >1400 ERROR），防历史 ADD/DROP COLUMN 残留触顶 1600 上限；迁移异常改 print+logger 双通道完整打印。

### 🐛 修复

- **groups 表 1600 列上限事故**：历史反复 ADD/DROP is_federated 积累 1584 个 dropped 槽位 → 任何 ALTER ADD COLUMN 失败 → 新代码首次启动崩溃（exit 3）。修复：RENAME 重建法清 dropped（34 行数据零丢失、11 个外键全恢复）；根因是 `--reload-exclude` 隐式开启 reload + 改文件触发并发启动。
- **世界设计页聊天栏挤出屏幕**：窗口 resize 不回收宽度 + 上限未按文件树实际宽度反推 → 渲染层 clamp 双保险（hook 层 resize 回收 + maxWidth 兜底）。
- **AI 建议未在正文阐述**：suggest_questions 工具描述 + 【工具约定】要求"阐述建议或说明生成逻辑"（可概括，不强制逐一）。
- **世界设计页预览只显示编辑区**：预览模式隐藏文件树+手柄，iframe 撑满文件树+编辑区整块。

### 🔧 变更

- **页面标题栏统一底座**：新增 `PageHeader` 组件（h-14 + border-b + bg-surface），群视界/商城/我的/用量/存储空间接入；设计页/管理页顶栏高度对齐。
- **群视界列表页主题适配**：硬编码灰色全部替换为 CSS 变量体系（日夜间一致），世界卡片/弹窗/空状态美化，新增删除世界按钮。
- **世界 AI 建议与中间过程**：见上。

## [v0.3.0] - 2026-08-05

### ✨ 新增

- 🌍 **世界实体体系**：`worlds` / `world_bindings`（群聊/私信/用户绑定入口）/ `world_ais`（世界 AI 专属表）/ `world_chat_messages`（世界级会话）/ `world_ai_memories`（向量记忆）/ `world_llm_usage`（缓存命中统计）。
- 🤖 **群视界机器人**：每世界一个专属世界 AI（独立表，非 agent）；22 个工具（文件/积木/记忆/上网/沙箱/群聊/接口文档分区）；设计页右侧对话，服务器端 worker 全程执行。
- 🧱 **世界代码沙箱（2.1）**：subprocess + resource.rlimit（内存/CPU/FSIZE/CORE/NPROC）+ 超时 killpg 强杀进程组 + env 白名单（不泄漏后端密钥）；配额语义：有人在线 128MB / 无人 64MB（32MB 解释器硬下限）；`POST /worlds/{id}/run`。
- ⚡ **触发文件（2.2）**：世界入口 `main.py` 实现 `handle(event) -> dict`，harness 零框架依赖，`python -I -X utf8` 隔离执行；`POST /worlds/{id}/trigger` + `run_world_code` 工具。
- 🔐 **受控数据 API + 群聊写 API（2.3 + 2.4）**：每世界专属 token（懒生成存 config，零迁移）；数据面（世界/对话/记忆/用量/绑定群）+ 群聊写面（发消息/改角色/踢人，仅绑定群、管理仅群主/管理员）；动态限流（基础 + 每人加成 × 活跃人数，4 字段可配）；复用 world_tools 同一份执行逻辑。
- 🔄 **群消息钩子**：群消息 → 世界程序 `handle(event)` 异步感知（2s 节流合并可配；`source="world"` 防自触发死循环；不影响世界 status）。
- 🏠 **常驻推演（2.5）**：`resident: true` + `tick_interval`——世界程序常驻后台：`handle(event)` 事件处理 + `on_tick()` 定时推演 + `on_stop()` 优雅退出存状态；手动唤醒启动/休眠停止/后端重启自动恢复；默认不限常驻个数。
- 📡 **实时状态通道（2.5）**：世界代码 `POST /world/{id}/api/state` 发布状态 → 页面 `EventSource /world/{id}/events`（SSE）实时接收——零轮询、连接发快照、15s 心跳。
- 🎨 **设计页 + 沉浸界面**：世界文件树/代码编辑/预览/上传/删除/代码高亮日夜适配；沉浸界面 iframe + 世界变量注入（`WORLD_ID`/`WORLD_NAME`/`WORLD_AI_ID`/`GROUP_ID`，零硬编码哲学）。
- 🧩 **积木体系**：`data/world_blocks/` 预制组件（群聊对话窗 v1.1.0；**2D 冒险游戏 v1.0.0 已落地**——示例世界「星野镇」：游戏页面 + 命令输入框 + 群消息关键词语法提取驱动 NPC + SSE 实时状态）；世界 AI 可查/看/应用。
- 🗂️ **API 文档分区**：`data/world_api_docs/` 9 个分区（变量/WorldUI/文件/积木/群聊/页面/通知时间/错误安全/受控 API），AI 按需打开。

### 🐛 修复

- **后台配额 24MB 失效 bug**：RLIMIT_AS 虚拟内存口径下解释器 import 需 ≥32MB，24MB 导致后台触发从未真正跑通过 → 默认 64MB + 32MB 硬下限。
- **沙箱中文输出 ascii 崩溃**：`python -I` 忽略 PYTHON* 环境变量 → 统一 `-X utf8` 强制 UTF-8。
- **常驻 harness exec 竞争**：harness 文件删除与子进程 exec 竞争导致 exit 2 → 放 /tmp 不删除。

---

### 🔧 变更

- **唤醒改手动模式**：世界状态只由手动 wake/sleep 控制（唤醒后保持活跃，不再 10 分钟自动转休眠）；调度器保留开关可恢复。
- **沙箱全局并发排队**：`SANDBOX_MAX_CONCURRENT`（默认 4）信号量限并发，返回 `queued_ms` 可观测排队耗时。
- **世界变量注入增加 `WORLD_NAME`**（页面可显示世界名）。

## [v0.2.8] - 2026-07-28 ~ 08-02

### ✨ 新增

- 🎨 **魔视界（Magic Vision）CSS 滤镜系统**：10 种 CSS 滤镜可视化调节面板（blur/brightness/contrast/drop-shadow/grayscale/hue-rotate/invert/opacity/saturate/sepia），三种作用域（全部/仅图片/仅 UI），`ui_prefs.magic_vision` JSONB 持久化。v1.1 新增 `data-mv-force` 补偿标记：hue-rotate 嵌套叠加导致的状态点颜色不一致通过补偿算法统一；关闭开关立即持久化，不再依赖“应用”按钮。详见 `docs/magic-vision.md`。
- 🖼️ **群聊头像设置**：默认图标 / 成员头像排列（2×2 网格）/ 自定义上传（方形裁剪 + 压缩 + 缩略图），`avatar_mode` 字段持久化，头像缩略图 128×128，跨扩展名清理旧头像。
- 👑 **转让群主**：群设置支持将群主身份转让给其他成员。
- 🎛️ **群聊侧边栏大改**：置顶/折叠/优化，`user_group_preferences` + `user_dm_preferences` 表。
- 🛡️ **注册通道开关**：管理员可关闭公开注册，仅后台手动创建 / CSV 批量导入用户。
- 📝 **审计日志系统升级**：用户行为审计（登录/注册/发消息）+ IP 记录 + IP 地理位置（geoip，可切换后端）+ 保留天数可配置（默认 90 天）+ 消息审计只存 message_id（默认永久）。
- 🧹 **管理后台文件清理**：无引用头像 + 失效映射清理，`last_cleanup_stats` 记录。
- 🖱️ **存储页文件预览**：独立存储页面，文件支持点击预览。
- 🌐 **纯前端演示站**：GitHub Pages 部署（HashRouter + fetch mock + localStorage 数据层），DemoChat 复用主应用完整 UI，支持 API Key 设置 + 消息发 DeepSeek。
- 🏷️ **群名片/大图查看**：群聊头部头像、群名片、头像大图查看。

### 🐛 修复

- 🐛 **AI 不回消息死循环**：agent state 残留 `offline`（7-27 状态归一化迁移未生效）→ 0 工具 → 只能输出文字 → 被 system_reminder 反复弹。数据修复 + 工具兜底 + 重启。
- 🐛 **DM 500 系列**：`_maybe_trigger_dm_ai_reply` 缺 select 导入、`_normalize_attachments` 统一处理 Text/JSONB 列、撤回 DM 广播改动（导致 500）。
- 🐛 **/fs/list 500**：重复代码 copy-paste 导致 `list_files` 收到 list → 500；路径过滤导致文件列表为空。
- 🐛 **审计日志时区 500**：`datetime.now(timezone.utc)` 写入无时区列，改用 `datetime.utcnow()`。
- 🐛 **头像上传 NameError**：`upload_dir` 使用前定义（两处：上传端点 + agents.py）。
- 🐛 **群头像设置丢失**：读取 `avatar_mode` 字段，刷新后不丢失；保存后同步刷新侧边栏。
- 🐛 **ProfileCard/JSX 结构错误**：标签平衡修复（多处）。
- 🐛 **设置页保存按钮错位**、**消息时间跨日判定**（改用日历日比较）、**输入框最小高度 40px 对齐**。

---

### 🔧 变更

- 🔄 **魔视界 v1.1**：`data-mv-force` 补偿标记 + 关闭立即持久化 + MutationObserver 动态补偿（防抖 120ms，只在新增标记元素时触发）。
- 📡 **在线状态实时推送**：`state_change` 事件广播——AI `switch_state` 后向相关 DM 对方推送，真人上下线（WS 订阅/断开）同样推送，前端 DMChatView 实时更新状态点。
- 🛡️ **工具状态兜底**：`get_allowed_tools()` 对未知/遗留状态（如 offline）兜底到 inactive 工具集（17 个），blocked 保持 0 工具，修复 AI“裸奔”死循环。
- 🔧 **`list_available_skills` 修复**：`seg_tools` 为 dict 列表却与字符串集合比较导致 `unhashable type: 'dict'`。
- 🐞 **滚动系统修复**：`scrollIntoView` 会连带滚动外层 overflow-hidden 容器（main/Layout），把标题栏滚出视口。新增 `utils/scroll.ts`（`scrollToInContainer` 只滚容器本身）+ 聊天页 main 改 `overflow-hidden`，三处调用点统一修复。
- 🧩 **按钮嵌套修复**：ChatArea 群聊标题栏 button 套 button（GroupAvatarHeader 自带 button），改为直接传 onClick。
- 🖌️ **气泡背景拆分**：`bubble-content` 拆为背景层（上色/圆角/边框/阴影，参与魔视界旋转）+ 内容层（文字/图片，图片保持清晰），尺寸由父容器决定。

## [v0.2.7] - 2026-07-27

### ✨ 新增

- 🖼️ **Mermaid 错误 SVG 友好降级**：语法错误时不再显示 mermaid 原生错误图标，改为本地渲染的错误信息面板。
- 🗜️ **Mermaid 默认折叠**：聊天气泡中的图表默认折叠为「展开」按钮，点击后才渲染。设置页可关闭此行为。
- 🔔 **Mermaid 错误报告按钮**：渲染出错时「报告错误给AI」按钮一键将错误信息和代码作为用户消息发送给AI。
- ⏱️ **消息时间显示优化**：跨日历日但不足 24h 的消息正确显示为「昨天 HH:MM」而非「今天」。

### 🐛 修复

- 🐛 **Mermaid 错误 SVG 漏检**：`suppressErrorRendering` 被后续 `initialize()` 覆盖，改为模块级初始化。
- 🐛 **全屏缩放/拖拽失灵**：`useFullscreenPanZoom` hook 在 StrictMode 下引用异常，回滚到组件内联结构。
- 🐛 **隐藏容器 viewBox 压缩**：`<div hidden>` 的 `display:none` 导致 mermaid 算出 16×16 迷你 viewBox。
- 🐛 **CJK 文字被 foreignObject 裁剪**：mermaid 字体宽度测量对中文不足，注入 `overflow:visible` CSS 覆盖。
- 🐛 **overflow-hidden 裁掉滚动内容**：改用 `clip-path` 替代 `overflow-hidden` 实现圆角，保留子元素滚动。
- 🐛 **Vite Docker volume 缓存**：添加 `server.watch.usePolling: true`。
- 🐛 **handleSend 引用时序**：`const` TDZ 导致初始化前被访问，改为 ref 方案。
- 🐛 **消息时间跨日判定**：`Math.floor(elapsed/h)` 对昨天 21:33→今早 11:23 算出 0 天，改用日历日比较。

### 🔧 变更

- 🧹 **MermaidBlock 全面重构**：`suppressErrorRendering: true` 替代手工正则/DOMParser 检测错误 SVG。模块级一次性初始化解决并发竞争。
- 💨 **紧凑模式加载无占位**：渲染完成前不占视觉空间，不阻塞滚动。加载态保持按钮可见消除闪动。
- 🎨 **全屏视图修复**：`extractCleanSvg` 从 iframe 提取纯 SVG 用于全屏叠加层，CSS transform（缩放/拖拽）恢复正常。
- 🌙 **表格暗色适配**：`DARK_VARS`/`LIGHT_VARS` CSS 变量从未实际挂载到 DOM，现通过 `useMemo` 转为 inline style 正确应用。
- 🎨 **深色模式气泡微调**：自己的消息气泡背景从纯紫 `#7C3AED` 调为暗灰紫 `#5a3a99`。
- 📝 **CHANGELOG 统一**：合并 v0.2.7 多个草案。

## [v0.2.6] - 2026-07-23~26

### ✨ 新增

- 🟢 **在线状态追踪**：新增 `last_active_at` 列记录用户最后活动时间。WebSocket 连接时置 NULL（在线），断开时写入时间戳。
- 💓 **WebSocket 心跳检测**：30s ping 间隔，首次检测离线即记录时间戳而非等满 3 次超时，断开时写入更准确的时间。90s 无响应才真正关连接。
- 👤 **资料卡片增强**：显示在线/离线状态文本、最近在线时间、简介为空时的占位文字。卡片宽度加大，详情区一行展示注册时间 + 状态（flex-wrap 自适应）。
- 🔔 **窗口闪烁通知**：新消息时标题栏交替闪烁（带发送者昵称）、Favicon 右上角红点、桌面通知弹窗（需权限）。可复用设置页通知开关关闭。
- 🔧 **管理员密码重置**：`PUT /admin/users/{user_id}/reset-password` 端点，bcrypt 加密，记入审计日志。
- 📎 **附件注入 AI 上下文**：DM 消息中的附件名称（`[文件: xxx.png]`）注入 AI 消息内容，视觉模型还走图片 base64 注入。
- 🔔 **好友申请红点**：侧边栏（展开/折叠）和移动端底部导航收到好友申请时右上角红点，仅算收到的申请，30s 轮询。
- 🖼️ **Mermaid 全屏查看**：点击放大后全屏浮层，支持滚轮/按钮缩放（0.25x–10x）、鼠标拖拽平移、0.12s 平滑过渡、下载纯 SVG。
- 📖 **手册 SPA 导航**：Markdown 内部链接自动转为 React Router 导航，标题锚点自动生成 GitHub 风格 ID（递归提取纯文本），`queueMicrotask` 定位。CSS `scroll-behavior: smooth` 全局生效。
- ⚠️ **404 页 + ErrorBoundary**：Not Found 页面居中展示（三语），ErrorBoundary 包裹全局，崩溃时显示友好界面 + 刷新/重试 + 错误详情。
- 🔒 **手动链接 SPA 跳转**：`DocLink` 组件拦截 Markdown 内部链接，匹配路由后 SPA 导航，外部链接新窗口打开。
- 🖼️ **AI 头像上传统一**：AI 头像也走 WebP/GIF 魔数检测跳过裁剪，统一使用 `api.upload()` 获得友好 413 错误提示。
- 📉 **Mermaid 渲染失败友好降级**：显示具体错误信息 + 语法高亮原始代码回退，不再只报「渲染失败」。
- ✅ **Nginx 413 修复**：`copree.<your-domain>.conf` 补上 `client_max_body_size 20m`。
- 🔤 **Svg 中文不乱码**：Mermaid iframe base64 解码改用 `TextDecoder('utf-8')` 替代 `atob`。

- 🎨 **消息格式系统**：8 色彩色文字（`[gold]` 标签 + `<span class>` 兼容）、行内代码独立渲染、语法高亮（highlight.js）、行内代码背景连续

- 🔒 **审计日志系统**：企业级操作记录（成功/失败、IP、变更前后对比），SHA256 哈希链防篡改，CSV 导出，180 天自动清理

- 🚨 **中断消息注入**：AI 忙碌时用户新消息直接注入当前 `_tool_call_loop`，不另起 executor。DM 路由层拦截 + worker 群聊/私信统一处理。
- 🔧 **`file_edit` 新增 `delete_lines` 操作**：删除指定 N-M 行（1-indexed）。
- 📖 **`file_read` 新增 `start_line`/`end_line`**：分段读取文件，不传则读全文。
- 🛠️ **JSON 参数自动修复**：`_repair_json` 函数在 `json.loads` 失败时用正则提取 path + content，解决大文件 HTML 引号嵌套问题。
- 📝 **工具执行结果必回传**：有工具结果时强制继续循环让 LLM 看到，不再因 `finish_reason=stop` 提前退出。
- ⚡ **`max_tokens` 2048→16384**：LLM 输出配额提升，大文件不被截断。
- 🧠 **推理不可见提醒**：当前时间段提示 AI 必须调 `send_dm`/`send_gm` 发内容（除非不想发）。
- 🔍 **read_manual 工具**：AI 可查阅用户手册了解消息格式和平台规范，支持关键词搜索，用户询问格式问题时主动查询后回答。

- 🎨 **气泡文本动态对比度检测**：运行时读取气泡 `background-color`，用 WCAG 算法自动算链接/代码/表格颜色。深色底→白字，浅色底→默认色。为未来自定义气泡颜色打下基础
- ⚙️ **上下文压缩阈值管理配置**：管理面板 → 对话日志 → 全局设置可调压缩百分比（5%-100%）
- 🕒 **闲置 12 小时自动压缩**：对话最后消息超 12 小时强制内联压缩，避免过期缓存浪费 token
- 🔍 **对话日志 AI 搜索**：AI 选择器支持按名称搜索，不再限于前 20 个
- 🎯 **Alembic 数据库迁移**：`compression_threshold` 列通过 Alembic 管理，`migration.py` 不再新增列
- 📦 **Tauri API 集中封装**：`utils/tauri.ts` 统一 `invoke`/`onKeyboardChange`/`getPlatform`，替代散落在各页面的内联 `__TAURI__` 检查
- 📱 **visualViewport 键盘检测**：移动端键盘弹出时精确滚动输入框，替代 400ms setTimeout hack
- 🦀 **Copree-Client 原生命令**：`io_bridge_call` 按 method 分发（getPlatform/getAppVersion）+ `get_status_bar_height` + `get_safe_area_insets` + `setup()`/`on_navigation()`
- 🧠 **思考状态内存追踪**：`_thinking_state` 字典跟踪所有对话的 AI 思考/输入中状态。新增 `GET /groups/{id}/activity` 和 `GET /dm/{id}/activity` 接口。前端进入对话时自动查询恢复活动指示器，切换页面不再丢失「思考中」显示

### 🐛 修复

- 🐛 **切换会话标题栏滞后**：DMChatView 切换时先清 partner 再请求，配合 `summary=true` 秒更新。
- 🐛 **初始加载闪现聊天开头**：`useLayoutEffect` paint 前定位，用户无感知。
- 🐛 **资料卡片人类不显示状态**：人类也展示在线/离线文本，不再仅显示「人类」。
- 🐛 **状态入口过多**：标题栏圆点 + 详情区绿点 + 独立状态行 → 合并为详情区一行文字。
- 🐛 **ProfileCard 加载崩溃**：`isActive` 定义在 `profile useState` 之前导致 ReferenceError。
- 🐛 **附件按钮无响应**：`<input type="file" ref={fileInputRef}>` 元素在 ChatView 重构中丢失，补回。
- 🐛 **Favicon 红点被切**：红点圆心超出画布边界，改为与右上角保持一个半径距离。
- 🐛 **Favicon 红点不消失**：`badgeFavicon` Promise 在 stop 后 resolve 覆盖恢复，加 `flashLockRef` 检查。
- 🐛 **断联时消息被吃**：发送按钮加 `connected` 断联禁用 + `handleSend` 加 `if (!connected) return`。
- 🐛 **纯文件消息多一条分割线**：附件区 `border-t` 仅在消息有文字内容时显示。
- 🐛 **413 上传失败裸报错**：`uploadFile` 顶部拦截 413 返回友好提示「文件过大」，不再等 JSON 解析失败。
- 🐛 **Mermaid 下载的是 iframe 而非纯 SVG**：从 iframe `src` 的 base64 中正则提取纯 SVG 下载，不再依赖安全级别重渲染。
- 🐛 **会话标题栏闪旧数据**：ChatView 错过 `setMessages([])` 渲染间隙，用 `key={sessionId}` 强制 remount 根治。

- 🐛 **拖拽缩放算法修正**：FilePreviewModal 改为实时鼠标位置算尺寸，不再累加增量导致越拖越歪。居中布局 2x 系数补偿 + 方向性计算过中心不反弹。
- 🐛 **行内代码被代码块分支处理**：react-markdown v10 不传 inline prop，remark 插件用 hName 重定向到独立组件。
- 🐛 **行内代码背景被切成一段段**：inline-block + max-w-full 实现连续圆角背景。
- 🐛 **工具报错不通知 AI**：`_pending_results` 不为空时不退出循环，LLM 收到结果后自主决策。
- 🐛 **JSON 解析失败死循环**：后台自动修复引号转义，AI 不再反复重试同一错误。
- 🐛 **`file_read` 报无权**：`file_write` 覆盖已有文件时未更新 `owner_id`。
- 🐛 **`file_list` 查不到文件**：`path="/"` 时 LIKE 条件 `/` 不匹配相对路径文件。
- 🐛 **设置页保存按钮错位**：`SettingsPage` 布局 flex row 导致按钮在内容区右侧。
- 🐛 **文件系统小文件可读写、大文件不可读**：`max_tokens` 不足导致 JSON 截断。

- 🐛 **自家气泡 Markdown 链接/代码/表格深色底不可见**：白字 + 半透明底适配 `bg-primary-500`
- 🐛 **`get_compression_threshold` 未导入**：AI 回复报 `NameError`，不返回思考中状态
- 🐛 **对话日志查看器旧 AI 不可选**：后端加 `search` 参数，前端加搜索框
- 🐛 **context_compressor.py 死代码**：阈值从 6% 提到 60% 后永不触发，现改为从 DB 配置读取

### 🔧 变更

- 🏷️ **状态值规范化**：`online` → `active`，`offline` → `inactive`（DB 迁移 + 代码清理，前端 `STATE_DOT_COLORS` 移除旧值）。
- ⚡ **私信会话加载顺序**：新增 `?summary=true` 参数跳过消息加载及已读标记，切换会话时先渲染标题栏再加载消息。DMChatView 用 `key={sessionId}` 强制 ChatView 重置状态。
- 🎯 **初始滚位置消除闪烁**：`useLayoutEffect` 替代 `useEffect` + `setTimeout`，在浏览器 paint 前完成滚动定位（scrollIntoView / scrollTop）。
- 🔁 **登录不再管理在线状态**：WebSocket 连接/断开为在线状态的唯一数据源。
- 🕒 **最近在线时间时区回滚检测**：`formatRelativeTime` 用数值分钟比较解决 12h/24h 格式兼容。
- 📝 **翻译 key 新增**：`dm.lastActive`（最近在线）、`profileCard.bioEmpty` 三语支持。
- ⏱️ **回复标记已读**：发私信时自动标记对方未读消息为已读，不再依赖打开会话才标记。
- 🧹 **侧边栏预览去 HTML**：`make_preview` 用正则去除 `/<[^>]+>/g` 标签，不再显示 `<span class="text-gold">`。
- 📄 **空文本 + 附件可发送**：ChatInput 去掉 `if (!v) return` 拦截，由 ChatView `handleSend` 统一判断。
- 🔐 **登录页 401 不刷新**：API 客户端跳过 `/auth/login` 和 `/auth/register` 路径的 401 跳转，错误正常显示。
- 🎨 **手册主题兼容**：`.doc-content` Typography CSS 变量引用主题 `--tw-xxx` 变量，品牌色 `--tw-primary-400` / `--tw-accent-400` 变量化，改色只需改 CSS 变量。
- 🌙 **代码块暗色模式**：`highlight.js` 改用 `github-dark.css`，亮色语法高亮在浅灰和深灰背景上都清晰。

- 🪟 **输入框抽为独立 ChatInput 组件**：打字不触发对话界面重渲染。管理自身 value + @mention 状态，草稿自动保存/恢复，高度自动缩放最多 +3 行。拖拽基础高度与自动高度分开存储，可设负值，总高度不足时自动补偿。

- 📏 **群聊消息字数上限 200→5000**：`format_message` 默认截断改为 5000 字符。
- 🗂️ **`file_list` 路径处理**：`.` 和 `/` 视为根目录，不加 LIKE 过滤，查全部文件。
- ✏️ **`file_write` 覆盖更新 owner**：覆盖已有文件时重置 `owner_type`/`owner_id`，避免权限混乱。
- 💬 **工具描述补充**：`file_edit` 增加编辑前先读文件、从后往前的说明；`send_gm`/`send_dm` 增加 8 色彩色文字语法说明。
- 📱 **设置页保存按钮 sticky 底部**：`AgentSettingsModal` 和 `SettingsPage` 的保存/取消按钮固定在容器底部。

- 📈 **消息加载上限 20 → 5000**：不再硬截断 AI 上下文，让压缩阈值自然控制保留量
- 📏 **内联压缩保留数 5 → 20**：AI 看到更多最近消息再截断
- ♻️ **SettingsPage/LocalModelPage Tauri 调用集中化**：7 处内联 `__TAURI__` + 动态 import 改为集中 `invoke`

## [v0.2.5] - 2026-07-11~22

### ✨ 新增

- 🌤️ **Open-Meteo 天气工具**：AI 可查询实时天气和预报，免费且无需 API Key。
- 📺 **B站视频总结工具**：AI 可获取 B 站视频信息，需管理员配置 SESSDATA cookie。
- 🔧 **`file_read` 新增 `start_line`/`end_line` 参数**：支持分段读取文件。
- 🔧 **`file_edit` 行级编辑**：增量修改而非全量重写，节省大文件 token 消耗。

### 🐛 修复

- 🧹 **状态栈去重**：修复 `state_stack_service` 逻辑，防止同一任务被重复 push。
- 🐛 **`file_list` 查不到文件**：`path="/"` 时 LIKE 条件不匹配相对路径文件。
- 🐛 **设置页保存按钮错位**：`SettingsPage` 布局修复。

### 🔧 变更

- 🗂️ **`file_list` 路径处理**：`.` 和 `/` 视为根目录，不加 LIKE 过滤。
- ⚡ **`max_tokens` 2048→16384**：LLM 输出配额提升，大文件不再截断。

## [v0.2.4] - 2026-07-11

### ✨ 新增

- 🧩 **工具自动发现**：`ToolPlugin.__init_subclass__` 自动注册 + `_discover_tools()` 扫描 `tools/` 目录。新增工具只需在对应子目录创建 `.py` 文件，零修改现有代码。
- 🏷️ **技能类型注册表**：`SkillRegistry` 替代数据库 CHECK 约束，新增技能类型无需改数据库。
- 🔌 **服务插件注册中心**：`PluginRegistry` + `ServicePlugin` 替代 `admin.py` 中硬编码的 `PLUGIN_REGISTRY` dict 和 `if id != "browser"` 检查。
- 📡 **事件总线**：`EventBus` 单例发布/订阅架构，支持 `on/off/emit` 接口，错误隔离。预定义 `system.startup/shutdown`、`message.before/after_send`、`ai.before/after_response`、`ai.state_change`、`tool.after_execute` 事件类型。
- 📦 **Alembic 数据库迁移框架**：`alembic revision --autogenerate` 替代手动写 `ALTER TABLE`。启动自动执行 `alembic upgrade head`，迁移文件版本化管理可回滚。
- 🎲 **roll_dice 示例工具**：演示工具自动发现机制。
- 🌐 **Swagger UI 自定义**：语言下拉（中/英） + 快捷登录表单（用户名/密码 → 自动注入 token）。

### 🐛 修复

- 🐛 **DM 回复 BUG**：`_build_current_context` 忽略了 `is_dm` 参数，DM 中始终指示 AI 使用 `send_gm`。修复：DM 路径指示用 `send_dm`。
- 🐛 **ChatArea.tsx Group 接口缺字段**：`Group` 缺少 `is_paused` / `concurrent_ai_limit`。
- 🐛 **ChatView.tsx sender_state null 传入**：`state` prop 收到 `string | null` 导致类型错误。
- 🐛 **FilePreviewModal.tsx srcDoc null 传入**：`content` 为 null 时传给 `srcDoc`（需 `string | undefined`）。
- 🐛 **CreateAgentModal.tsx providers prop 缺失**：`DetailSettingsModal` 未接收 `providers` 参数。
- 🐛 **Layout.tsx 自定义事件类型**：`maintenance-mode` 自定义事件监听器类型不匹配。
- 🐛 **MaintenanceMsgEditor.tsx setMsg 缺字段**：预设应用时 `soft_once` 字段缺失。

### 🔧 变更

- ♻️ **技能引擎注册式分发**：`skill_engine.py` 的 `if/elif` 硬编码改为 `_ACTION_HANDLERS` / `_INJECT_HANDLERS` 字典调度。新增技能类型只需注册处理器函数。
- ♻️ **后端 Router 自动发现**：`routers/__init__.py` 自动扫描目录，`main.py` 从 16 行手动注册改为 `get_all_routers()` 循环。新增路由模块零修改。
- ♻️ **前端导航统一注册**：`navRegistry.ts` 作为导航项单一数据源，`Sidebar.tsx` 展开/折叠和 `MobileNav.tsx` 共用。新增导航项只需改一个文件。
- ♻️ **前端路由集中注册**：`pageRegistry.tsx` 统一管理所有页面路由定义，`App.tsx` 仅调用 `getPublicRoutes()` + `getProtectedRoutes()`。新增页面只需在 `pageRegistry.tsx` 加一行。

### 🗑 移除

- 🧹 前端 3 处硬编码导航列表合并为 `navRegistry.ts` 单一数据源
- 🧹 `main.py` 16 行手动 router 注册改为自动发现

---

## [v0.2.3] - 2026-07-08

### ✨ 新增

- 🎯 **@ 优先触发**：被 @ 提及的 AI 走独立并发通道（上限 1），不阻塞普通消息队列
- 🔧 **AI 自修改并发数**：AI 调用 `set_concurrency` 调整群并发上限，多 AI 同时设置取最小值，60s 自动恢复
- ⭐ **特别关心好友**：人类和 AI 均可设置特别关心，好友消息穿透 DND/屏蔽
- ⏸ **群暂停对话**：群管理可一键暂停/恢复 AI 触发
- 📏 **消息折叠展开**：`expand_message` 工具展开被截断的长消息
- 🧠 **提示词文件化管理**：`prompts/*.txt` 直接编辑，无需 Python 转义
- 🌳 **ChatChainManager v2**：红黑树 + 双向链表，O(log N + K) 查询唤醒

### 🐛 修复

- 🐛 群聊消息 `messages.append` 缺失导致 AI 收不到消息
- 🐛 `build_dm_messages` docstring 缺失闭合引号
- 🐛 暂停按钮 `setGroup` 未定义
- 🐛 @ 预选列表中文字符后不出现
- 🐛 ChatSidebar 事件监听器泄漏
- 🐛 迁移缩进污染、迁移顺序错误

### 🔧 变更

- ⚡ **压缩阈值**：6% → 60%，接近窗口才触发
- 🔄 **压缩内联**：不再另起 API 调用，直接截断中间消息
- 📡 **上下文机制**：取最近 20 条消息（不按已读过滤），当前时间放在末尾保 cache
- 🏷 **Lazy tag**：AI 自修改暂存 `pending_system_prompt`，压缩时生效

### 🗑 移除

- 🔇 **Gate 3.5 系统硬拦**：尺时间判定改为 AI 自主决定（提示词引导 + 意愿分），删除系统强制过滤

## [v0.2.2] - 2026-07-04

### ✨ 新增

- 🏭 **API 多供应商架构**：`provider_config` 从单对象→数组，支持同时配置多个 LLM 厂商（DeepSeek/OpenAI/Ollama/通义千问/Kimi/智谱/硅基流动），每个供应商独立设置 base_url/模型列表/深度推理支持。管理面板新增供应商增删改、设为默认。
- 🔗 **池 Key 关联供应商**：`api_key_pool` 新增 `provider_name` 列，池 Key 可关联供应商自动获得模型列表和 thinking 支持。未关联时按 api_base_url 自动匹配。
- 🎛️ **模型下拉框按供应商分组**：创建/编辑 AI 时聊天模型和工作模型用 `<optgroup>` 分组，★ 标记默认供应商。
- 🧠 **thinking 判定从全局改为按供应商**：`chat_completion` 新增 `provider_supports_thinking` 参数，非 DeepSeek 供应商也能正确发送 thinking。
- ♻️ **供应商配置纯函数化**：`utils/pure/provider_config.py`——查找/匹配/收集/增删全部零 IO。

### 🐛 修复

- 🐛 `agent_service.py` 遗漏 `from app.utils.result import Result` 导致容器启动 `NameError`。
- 🐛 后端容器无 `curl` 导致 healthcheck 失败——改用 Python `urllib.request`。
- 🐛 Docker 卷挂载触发 uvicorn `--reload` 误重启 + 前端启动早于后端就绪——加 `--reload-delay 3` + 后端 healthcheck + 前端 `condition: service_healthy`。

---

### 🔧 变更

- 🔧 旧 `provider_config` 单对象自动迁移为数组：`_migrate_multi_provider` 包装为 `[{is_default:true,name,provider,...}]`，幂等。
- 🔧 `/agents/models` 端点新增 `providers` 字段，返回全部供应商配置和能力标记。
- 🔧 `_get_api_config` 返回值追加 `provider_info` 字典。
- 🔧 管理面板 `ProviderPresetSelector` 从单对象编辑重写为多供应商卡片式管理。

## [v0.2.1] - 2026-06-30

### ✨ 新增

- 📚 **AI 状态栈**：`agents.state_stack` JSONB 列，4 个工具 push/pop/close/list 追踪跨任务上下文。end_turn 自动兜底 push。
- 🔕 **群 DND 增强**：@mention/@all/@everyone/@全体/群公告穿透免打扰。新增 `cancel_dnd` 工具。
- 🚪 **`enter_group` 工具**：验证成员资格→获取未读数→push 状态帧→返回预览。
- 📋 **TODO/PLAN/JOURNAL 自动联动**：push_state/pop_state 自动写入 workspace。
- ♻️ **Result Monad 集成**：`get_agent()`/`decode_access_token()`/`get_effective_config()` 返回 `Result[T,E]`。TypeScript 端 `safeParse<T>()`、`api.safe.*`。
- 🧩 **统一上下文**：所有会话统一标题格式（「在私信/群聊「名字」(id=X)中」），当前会话标题始终在最后。跨对话消息全部 `role: system`，边界清晰。
- ⚡ **上下文压缩**：旧消息稳定摘要化保 prompt cache 命中率。`context_compressor.py` 控制阈值（~8K tokens 触发）。
- 🏗️ **纯函数架构建立**：`utils/pure/` 目录——意愿评分、提示词构建、消息格式化、预设合并、状态栈全部零 IO 抽取。项目遵循「函数式核心 + 命令式外壳」模式。

### 🐛 修复

- 🐛 **跨对话上下文死循环（历史重播）**：`_build_cross_conversation_context` 永久禁用（返回 `[]`），状态栈替代——经 A/B 对照验证，DeepSeek 在 `system→user/assistant→system` 交替结构中存在注意力失效。
- 🐛 **多群主错误数据**：迁移将非 owner 的 `role='owner'` 记录降为 member。
- 🐛 **纯文件消息被拦截**：发送纯文件（无文字）不再被 `content` 空检查拦截。

### 🔧 变更

- 🔧 状态栈摘要注入到系统提示词尾部（最大化 prompt cache 命中）。
- 🔧 闹钟/群聊/DM 三个路径 end_turn 时调用 `persist_last_task_as_state()`。
- 🔧 跨对话上下文生效条件：chat 档 + general/semi_general 不加载，resonance 及 custom 档共振 AI 加载。

---

## [v0.2.0] - 2026-06-28

### ✨ 新增

- 🔧 **AI 设置界面二级重构**：设置面板拆分为「主设置」（12 个核心参数：名称/档位/AI类型/模型/温度/思考/工具轮次/延迟/他人对话/暂停）和「详细设置」（全部高级参数）。一键切换四个配置档位即时预览预设，所有参数可在此基础上微调。
- 🆕 **4 个新配置参数**：`auto_dnd_threshold`、`auto_dnd_duration`、`conversation_logs_limit`、`user_can_view_logs`。前后端全链路支持，创建和编辑均可设置。
- 🛠️ **tool_help 工具**：AI 可查询工具/CLI 详细用法（含 browser session 协议、17 子命令、典型流程）。`execute_command` 描述指向 `tool_help`。
- 🎨 **滑块日夜模式修复**：`input[type="range"]` 自定义轨道/拇指 CSS，深色模式轨道清晰可见。`ToggleField` 统一使用标准 `Toggle` 组件。
- 📧 **邮箱系统增强**：多 SMTP 配置容灾——支持配置多个发件服务器按优先级自动故障转移，一个不可用自动尝试下一个。管理员可增删改排序，独立测试每个配置的连通性。
- ✉️ **自定义邮件模板**：管理员可编辑验证码邮件的 HTML 模板（分中文/英文/日语，分注册/登录/换绑三种用途），支持 `{code}` `{from_name}` `{username}` 等变量占位符。一键重置为默认模板。
- 🔢 **OTP 验证码输入组件**：全新 `VerificationCodeInput` 组件——6 个独立数字框，自动聚焦跳转、Backspace 回退、粘贴分发。LoginPage / MePage / SettingsPage 三处统一替换，体验一致。
- 🇯🇵 **日语界面支持**：完整日语翻译（1415+ key），前端语言选择器全线支持。设置向导、设置页、管理员面板均可切换日语。时间格式化（相对时间 + 消息时间）日语本地化。
- 📄 **FilePreviewModal 富文本渲染**：`.md` 渲染为格式化 Markdown（react-markdown + GFM/数学公式/Mermaid），`.py/.c/.cpp/.json` 等代码文件语法高亮展示。
- 🧠 **AI 详情页结构化记忆展示**：新增子 Tab（结构化/向量），3 级可折叠目录树，向量记忆卡片支持展开、scope 彩色标签。

### 🐛 修复

- 🐛 **跨对话上下文 role 混淆（DeepSeek 注意力失效）**：经 A/B 对照验证，DeepSeek 在 `system → user/assistant → system` 交替结构中存在注意力失效——API 收到完整数据，但模型会忽略夹在 system 消息之间的 `user`/`assistant` 消息（能见标题、不见内容）。修复方案：跨对话上下文（标题 + 内容）全部改用 `role: system`，仅当前会话保留 `user`/`assistant`。同时引入自我/他人显式区分——AI 自己的发言保留纯名字（如 `逍遥三号: ...`），他人发言附带 id（如 `清风无殇（id=12）: ...`），系统提示词加规则「带 id 的都是别人」。id 是数据库主键不可伪造，杜绝用户名注入冒充 AI 自己的攻击面。设计文档全量同步（AI对话链机制.md / 三空间模型.md / 记忆架构设计.md / 项目全景报告.md §7.5）。
- 🐛 **统一上下文修复**：`config_profile=custom` 的共振 AI 此前被 `_build_cross_conversation_context` 排除，修复后仅跳过 `chat` 档和 `general`/`semi_general` 类型，共振 AI 在任何档位下均加载跨对话上下文。
- 🔧 **set_status 工具注册**：补上 `tools/__init__.py` 中漏掉的 import。
- 🐛 **纯文件消息修复**：发送纯文件消息（无文字）不再被 `content` 空检查拦截。
- 🔒 **文件引用幂等**：`file_references` 表加 UNIQUE 约束 + CI 迁移清理重复记录，彻底解决 `MultipleResultsFound` 500 错误。
- 🧬 **Embedding 模型修正**：`deepseek-embed` 实际不存在，改为 `text-embedding-3-small` + 环境变量 `EMBEDDING_MODEL` 可配。AI 提示词更新，告知 `recall_memory` 可能不可用。

### 🔧 变更

- 🔧 **语言配置统一化**：新建 `frontend/src/i18n/languages.ts` 作为语言元数据的单一数据源（`Lang` 类型、`LANGUAGES` 数组、`isValidLang()` 校验、`getLangMeta()` 查询）。`I18nContext`、`SetupPage`、`SettingsPage`、`AdminPage`、`AuthContext`、`time.ts` 全部改为引用此中心文件。新增语言只需在此文件加一条记录。
- ♻️ **SMTP 配置数据迁移**：`system_settings.smtp_config` 从单 JSONB 对象改为 JSONB 数组（`_migrate_smtp_configs_array` 自动包装旧格式）。`get_auth_settings` 返回新增 `smtp_configs` 字段，旧 `smtp_config` 字段保留兼容。
- 📝 **对话链机制文档**：新增统一上下文章节（§2.4——生效条件表、上下文格式、与链交互规则）。
- 📝 **认知架构文档**：统一上下文规则表覆盖 `custom + resonance` 组合。

---

## [v0.1.8] - 2026-06-27

### ✨ 新增

- 👤 **用户/AI 个人资料系统**：`agents` 表新增 `bio`（TEXT，AI 简介）+ `status_text`（VARCHAR 100，个性状态），`users` 表新增 `bio` + `status_text`。创建/编辑 AI 弹窗主表单直接填写简介和个性状态，无需进详细设置。用户可在「我的」→ 编辑资料弹窗中编辑自己的 bio 和状态文本。AI 可通过新增的 `set_status` 工具自主修改个性状态（中文≤10字，英文≤30字符，active/dnd/offline 均可用）。
- 🪪 **资料卡弹窗 ProfileCard**：全新 `GET /user/profile/{entity_type}/{entity_id}` 端点，返回聚合资料（头像、简介、状态、注册时间、AI 制作者、是否好友）。前端 ProfileCard 组件全面重写——展示真实头像（gradient 兜底）、bio 文字、状态文本（斜体强调色）、制作者信息。支持「加好友」按钮切换附言输入区，发送带验证消息的好友申请。
- 🔍 **搜索结果头像可点 + 加好友附言**：搜索结果中点击头像或名称区域 → 打开 ProfileCard 资料卡。搜索加好友改为内联消息输入（输入附言 → 确认发送），替代原来的一键无附言发送。
- 📱 **移动端添加好友改为内联弹窗**：ChatArea 中点击 `+` → 添加好友 → 弹出内联搜索弹窗（而非跳转到 `/friends` 路由）。
- 🔧 **工具系统新增 `set_status`**：第 30 个工具，AI 可自主设置个性状态文本，位于 self_config 段。
- 📝 **DM 头部头像可点**：私信头部对方头像点击 → 打开 ProfileCard 资料卡。
- 🎨 **状态文字颜色自定义**：用户可为个性状态选择预设颜色（8 种 + 默认无颜色）。WCAG 对比度自动检测——与父容器背景色计算对比度，不足 4.5:1 时自动追加文字辉光保证可读性。`users` 表新增 `status_color` 列。颜色选择器在 `/me` 编辑资料弹窗中。
- 📍 **状态文本多位置显示**：好友列表、私信（DM）列表、`/me` 个人资料卡三处均展示个性状态文本（含自定义颜色）。后端 `dm_service._get_partner_info` 和 `friend_service.list_friends` 同步返回 `status_text` + `status_color`。
- 🔐 **AI 对话权限控制系统**：`agents` 表新增 5 列——`allow_others_chat`（是否允许非主人触发对话）、`others_chat_mode`（允许时子模式：unlimited 始终允许 / quota 限额）、`others_chat_quota`（配额上限，默认 30 次）、`others_chat_used`（当前已使用次数，可重置）、`disallow_mode`（禁止时子模式：strict 严格禁止 / own_key 允许聊天者用自有 Key）。创建/编辑 AI 弹窗新增「对话权限」分区，所有参数始终可见可改。
- 💰 **差异化额度扣减规则**：通用/半通用 AI 在 DM 中由**聊天者**付费（谁用谁付），群聊中由**创建者**付费，共鸣型 AI 始终由创建者付费。扣减优先消耗 `platform_gifted_credit`（平台赠送），再消耗 `api_credit`。1 万 Token = 1 额度。
- ⚡ **DM 触发决策树**：非主人发 DM → 检查 `allow_others_chat` → 允许则检查配额（quota 模式超限自动 flip + 系统 DM 通知主人）→ 检查聊天者余额（不足则 WebSocket 弹窗）→ 禁止则检查 `disallow_mode`（strict 静默跳过 / own_key 用聊天者自有 Key）。全新端点 `POST /dm/continue-with-own-key` 处理使用自有 Key。
- 🪟 **余额不足弹窗 BalancePromptModal**：聊天者额度不足时，后端通过 WebSocket 推送 `balance_prompt` 消息 → 前端全局弹窗提示「余额不足，是否使用自有 API Key？」→ 同意后续用、不同意取消。`useWebSocket` Hook 通过 CustomEvent 分发。
- 🔄 **配额自动翻转 + 系统通知**：限额模式下 `others_chat_used` 达上限时自动将 `allow_others_chat` 翻转为 False，系统通过 DM 通知 AI 主人配额已用完。新增 `POST /agents/{id}/reset-others-chat-used` 端点供主人重置计数器。
- 📊 **前端对话权限 UI**：CreateAgentModal 和 AgentSettingsModal 新增「对话权限」Section，含 Toggle 开关、子模式单选、配额输入、使用计数 + 重置按钮。左边界颜色编码。17 个新增 i18n 翻译键（中英）。

### 🐛 修复

- 🐛 **搜索 AI 重复显示**：AI 的 `User` 记录（`type="ai"`）也被用户搜索匹配，导致同一 AI 出现两次（一次标为 human，一次标为 AI）。修复：`search_service.py` 和 `friend_service.py` 的用户查询增加 `User.type == "human"` 过滤。
- 🐛 **移动端聊天列表右侧空隙**：`max-w-[90vw]` 约束导致侧边栏未填满屏幕宽度。修复：改用 `inset-0`（四边全填充）。
- 🐛 **AI 卡片底部按钮事件冒泡**：编辑/历史/状态/导出按钮的 `onClick` 事件冒泡到父级卡片 → 触发 `navigate` 跳转详情页，弹窗闪现后消失。修复：4 个按钮全部加 `e.stopPropagation()`。
- 🐛 **/agents 页 AI 卡片不显示已设头像**：头像区域硬编码 Bot 图标。修复：有 `avatar_url` 显示 `<img>`，无则默认图标。
- 🐛 **头像裁剪失效**：`AvatarCropModal` 的 `onMediaLoaded` 接收的是 `MediaSize` 尺寸对象而非 `HTMLImageElement`，`imageRef` 永远为 null 导致裁剪确认时回退发原图。
- 🐛 **人类用户资料卡注册时间旁显示机器人图标**：ProfileCard 注册时间行硬编码 `<Bot>` 图标。修复：`entityType === 'human'` 时显示 `<User>` 图标。

- 📤 **AI 文件发送工具 `send_file`**：AI 可从自己的文件空间（`file_write` 创建的文件）发送到群聊或私信。零拷贝引用已有 `FileMetadata`，三元权限匹配（`path + owner_type + owner_id`），不可跨 AI 读文件。群聊用 `agent_id`，私信用 `agent.user_id`。WebSocket 广播 + 触发其他 AI 回复。`CORE_IDENTITY` 系统提示词已更新告知 AI 有此能力。
- 🖼️ **文件预览弹窗增强**：图片预览支持缩放（+/- 按钮 + Ctrl+滚轮，0.5x-5x）、重置缩放。PDF 使用浏览器原生 `<iframe>` 内嵌预览。DOCX 通过 mammoth.js 客户端转 HTML 渲染（`dangerouslySetInnerHTML` + prose 样式）。文本类文件（txt/json/xml/yaml/sh/js 等）用 `<pre>` 语法高亮预览（≤2MB）。不可预览的自动触发下载。移动端全屏 + ArrowLeft 返回按钮；桌面端居中弹窗 800px max-w / 88vh max-h。所有预览均有下载按钮。
- 📎 **纯附件消息优化**：用户仅发文件不输入文字时不再自动附加 `(附件)` 字符串。侧边栏最后消息预览显示 `[文件]`（1 个文件）或 `[N个文件]`（多个）。`make_preview()` 函数统一处理 content + attachments 预览逻辑。
- 🔗 **文件去重系统**：三级比对（文件名 → 大小 → SHA-256 哈希），上传文件时自动检测。同一用户上传同名同内容文件时直接复用已有 `file_id`，不写物理磁盘。`FileMetadata` 新增 `content_hash` 列。`ai_write_file` 同步写入哈希。
- 📤 **文件转发系统**：新的 `ForwardFileModal` 组件——搜索 + 多选群聊和联系人（DM），一键将已有文件作为附件转发给多个目标，不重复上传。前端文件预览弹窗和"我的"存储页均有转发入口。
- 🔄 **转发引用自动追踪**：`create_message` 和 `send_dm_message` 发送含附件的消息时，若非文件 owner 发送则自动在 `file_references` 创建 `ref_type='forward'` 记录（幂等）。转发即计入转发者存储配额。
- 🏠 **FIFO 文件过户**：文件 owner 删除时，自动查找最早转发该文件的用户并将文件所有权转移过去。过户后原转发引用自动移除（已升级为 owner）。若无转发者接盘则标记为孤儿文件，进入宽限期。
- ⏳ **孤儿文件宽限期**：无人接盘的文件标记为 `owner_type='system'`，宽限期（默认 7 天，管理员可在 `system_settings.orphan_retention_days` 配置）后由后台 worker 物理清理。每小时检查一次。
- 🗑️ **转发文件释放**：转发者可从"我的"存储页点击释放按钮移除转发引用（`DELETE /fs/release/{file_id}`），仅删引用不删物理文件。存储空间即时返还。
- 📊 **存储页文件列表**："我的"存储概览区新增文件列表（含转发文件），自有文件悬停显示转发按钮，转发文件显示 `[转发]` 标签和释放按钮。存储配额计算含转发文件。`GET /fs/list?include_forwarded=true` 合并返回自有+转发文件。`/user/storage` 新增 `forwarded_files` / `forwarded_used` 字段。

- 🐛 **`file_references.ref_type` CHECK 约束缺失 `forward`**：模型和数据库约束新增 `'forward'` 类型，init-db.sql 幂等迁移自动修复。

---

### 🔧 变更

- ♻️ **个人资料编辑迁移到 /me**：bio 和 status_text 从设置页（`/settings`）移至 `/me` 编辑资料弹窗。设置页移除"个人资料"分区。所有个人资料编辑统一在 `/me` 完成。

- 🔧 **群聊消息 REST 端点**：新 `POST /groups/{group_id}/messages` 支持通过 HTTP API 发送群聊消息（含附件），含 WebSocket 广播 + AI 触发器。与 DM 端点对称。
- 🔧 **DM 消息端点支持附件**：`POST /dm/{session_id}/messages` 现接受 `attachments` 字段并透传给 `send_dm_message`。

## [v0.1.7] - 2026-06-27

### ✨ 新增

- 🧩 **工具系统插件化重构**：28 个工具从 `tool_registry.py`（~2300 行）迁移到 `backend/app/tools/<segment>/*.py` 独立文件。`ToolPlugin` 基类 + `ToolRegistry` 单例支持自动注册。新增工具只需创建文件并调用 `ToolRegistry.register()`，PR 即文件。
- 🎛️ **管理面板「工具与技能」Tab**：两个子页签——「工具注册表」按段/状态筛选查看全部 28 个工具及参数 Schema；「AI 技能管理」下拉选 AI → 查看/启用/禁用所有思维技能（delay_reply / inject_prompt 等）。3 个新管理 API：`GET /admin/tools`、`GET /admin/skills/agents/{id}`、`PUT /admin/skills/agents/{id}/{skill_id}`。
- ⏹️ **`end_turn` 工具**：AI 可主动结束回复轮次。`system_reminder` 提示「如需结束请调用 end_turn」。支持 `set_state` 参数在结束时切换在线状态。所有状态（active/dnd/offline）均可用。
- 🤝 **AI 合作者系统**：创建者可添加其他用户为合作者，自由选择编辑 / 删除 / 管理合作者三项权限。
- 📝 **系统提示词段顺序可编辑**：DB 持久化存储顺序，前后端上下箭头调整，`get_settings` 补齐遗漏字段。
- 🖼️ **AI 图片识别**：用户发送图片时，`build_messages` / `build_dm_messages` 自动将图片 base64 编码注入到消息的 `image_data` 字段（≤4MB），DeepSeek V4 Pro 多模态模型可直接理解图片内容。群聊和 DM 均支持。
- 🧠 **三空间认知模型**：将 AI 的思维分为三个独立空间——**思考空间**（reasoning_content，完全私有）、**对话空间**（send_message/send_dm，唯一交流通道）、**记忆空间**（store_memory/file_write/file_read，长期存储）。`CORE_IDENTITY` 系统提示词重写，AI 清楚知道"想"和"说"的边界。
- 📋 **JSON intent 轻量协议**：AI 的 `content` 字段设为 JSON 格式 `{"intent": "tool_calls"|"end_turn"|"no_action"}`。后端解析意图分发——`end_turn`/`no_action` 直接干净退出，不走 system_reminder，省一轮 API 调用。不依赖 `response_format` 强约束，跨平台兼容（DeepSeek/Anthropic/Gemini/Bedrock）。
- 📂 **文件系统记忆系统**：新建 `backend/app/services/memory_index.py`。AI 可在 `data/agents/{id}/memories/` 下用 `.md` 文件管理长期记忆。目录结构含 `private/`（所有 AI）、`shared/`（半通用+共振）、`cross/`（共振专属 symlink）。对话开始时自动扫描目录生成索引并注入系统提示词，AI 可看到自己的记忆目录树。`file_write` 写入 `memories/` 时自动返回"记忆已更新"通知。与现有向量记忆（`store_memory`/`recall_memory`）共存——模糊回忆用向量检索，深度查阅用 `file_read`。
- 🎛️ **记忆配置三参数**：Agent 表新增 `memory_load_mode`（index_only / index_plus_recent / index_plus_semantic）、`memory_recent_count`（0-50）、`memory_shared_scope`（private_only / private_plus_shared_by_user / private_plus_shared_all）。三档 config_profile 各有默认值（chat=仅索引、immersive=索引+最近3篇、digital_life=索引+语义），memory_shared_scope 由 ai_type 决定（general=仅私有、semi_general=按用户共享、resonance=全共享）。所有参数在创建/详情页可手动覆盖。
- 🖥️ **前端「文件记忆」高级设置**：创建 AI 详细设置弹窗和 Agent 详情页均新增「文件记忆」分区，含加载模式下拉、最近篇数加减、共享范围下拉。预设值随 config_profile 自动填充。中英文 17 个翻译 key 已添加。
- 📖 **认知架构设计文档**：新建 `docs/AI认知架构三空间模型.md`，含三空间模型、JSON intent 协议流程（Mermaid 图）、文件记忆设计、九宫格配置矩阵、六段提示词布局、API 变更清单。
- 📏 **可拖拽侧边栏 Hook**：新建 `frontend/src/hooks/useResizableSidebar.ts`。200-500px 范围拖拽，localStorage 持久化宽度。ChatArea、SettingsPage 均复用同一 Hook。
- 🏷️ **设置页面桌面端分类导航**：5 个分组（账户/API/偏好/行为/外观），IntersectionObserver 滚动高亮。侧边栏支持拖拽调整宽度。
- 🛡️ **系统用户与错误通知**：迁移创建 `id=0` 的 system 用户，API 报错时通过 DM 通知 AI 持有者。系统消息玫瑰色气泡 + ShieldAlert 图标，引导用户配置全局 API Key。
- 🎨 **管理面板桌面端竖标签布局**：左侧 `w-56` 侧边栏按分类分组（核心管理/运维分析/系统配置），右侧内容区独立滚动。

### 🐛 修复

- 🐛 **`data_dir` 路径修正**：`config.data_dir` 改为 `@property` 返回固定值 `/app/data`，防止 pydantic-settings 自动覆盖为宿主机路径导致上传文件写到挂载卷外、容器重建后丢失。兼容所有部署环境（本地/Docker/NAS）。
- 🐛 **附件下载 500**：`file_references.referrer_type` CHECK 约束缺少 `'human'`，用户下载自己上传的文件时报 500。已在模型、`init-db.sql`、migration 三处修复。
- 🐛 **用量图表修复**：Legend 溢出 `flexWrap` 换行、表头 `whitespace-nowrap` 截断、Y 轴标签三级分档 `tickFormatter`。
- 🐛 **ToolsSkillsTab 加载失败**：`api.get` 返回直接 JSON（非 `{data:...}` 包装），修正 `r.data.xxx` → `r.xxx`。
- 🐛 **AI 自修改权限拒绝**：AI 调用 `update_self_config` 时 `operator_id`（agent_id）与 `owner_id`（user_id）永远不匹配，始终被拒绝。修复：检测 `operator_id == agent_id` → 跳过 owner/collaborator 检查，仅检查 `is_ai_editable` 开关。
- 🐛 **好友申请/自动回应开关无效**：后端 `update_agent_config` 接收了 `allow_friend_requests`、`auto_respond_friend_request`、`is_ai_editable` 字段但未处理，前端开关点了无反应。修复：显式赋值到 ORM 对象。
- 🐛 **AI 编辑弹窗设置过少**：编辑 AI 弹窗缺少工具调用轮次、闹钟上限、强制闹钟、允许自修改 4 个设置项。前端 `EditAgentModal` 已补全。
- 🐛 **合作者开关无文本标签**：合作者列表三个 Toggle（编辑/删除/管理合作者）无文字说明。已加标签。
- 🐛 **聊天列表排序乱跳、消息不置顶、未读残留**：新消息到达时列表重新排序导致当前选中项被挤走、最新消息不出现在顶部、标记已读后未读计数未清零。修复了排序逻辑和刷新时机。
- 🐛 **ChatSidebar chat-refresh 请求风暴**：高频 WebSocket 消息触发大量 `loadGroups()` + `loadDMSessions()` API 请求。修复：useRef 持有活跃对话 ID，事件监听器只注册一次（`[]` 依赖），500ms debounce 防抖。
- 🐛 **Storage 空间显示 0 B / 0 文件**：两个独立 bug——DB 查询 `FM.owner_id == ag.user_id` 应为 `FM.owner_id == agent_id`；物理扫描 `data_dir/agents/{agent_id}/` 路径错误（文件存于 `data_dir/` 扁平目录）。已修正为纯 DB 查询。
- 🐛 **useWebSocket 死代码**：移除 `unreadSummary` 状态、`setUnreadSummary` 处理器、`clearSummary` 回调及其返回导出（~15 行），无任何组件消费。
- 🐛 **message_serializer 冗余代码**：移除未使用的 `import logging`、`created_at` 从 `getattr` 改为直接属性访问、补充 `sender_avatar_url` 优先级注释。
- 🐛 **`/user/stats` 500 错误**：`from app.models.friend import Friend` 模块不存在。修正为 `app.models.friendship.Friendship`，移除不存在的 `status` 过滤。
- 🐛 **系统错误通知不触发**：sender FK 约束失败、DM session partner 错误、username 伪装风险三连修。最终方案：硬编码 `SYSTEM_USER_ID=0` + migration 确保 id=0 存在 + `setval` 保留序列。
- 🐛 **Markdown inline code/数学溢出**：块级 code 用 `whitespace-pre overflow-x-auto` 横向滚动；inline code 加 `break-all` 防长 token 溢出；行内 KaTeX 加 `max-w-full overflow-x-auto` 防长公式溢出。补充日夜模式文字颜色和 `[&_.katex]:text-inherit`。
- 🐛 **Markdown 链接白色不可见**：浅色模式下链接无颜色。补 `[&_a]:text-primary-500 dark:[&_a]:text-primary-400 [&_a]:underline`。

---

### 🔧 变更

- 🔧 **`system_reminder` 精简**：`every_time` 上限从 999 降至 3，配合 `end_turn` 工具优雅退出，防止绕过 `max_tool_rounds` 无限循环。
- 🎨 **Toggle 开关统一**：18 个开关/滑块统一为 `bg-mint-400` + 白色圆点单一风格。
- 🔧 **system_reminder 降级为兜底**：原逻辑"有文字无 tool_calls → 必定触发提醒"。新逻辑插入 JSON intent 解析——AI 正确返回 `end_turn`/`no_action` 时直接退出，不触发 system_reminder。system_reminder 仅在 JSON 解析失败或无 intent 字段时作为兜底。正常情况下省一轮 API 调用。
- 🔧 **沙箱错误消息增强**：路径穿越错误消息现在告知 AI 其文件空间根目录位置（`/app/data/agents/{id}/`），帮助 AI 自我纠正。
- 🔧 **前端代码质量优化**：`ChatView.tsx` 提取 `isMessageForThisConversation`/`removeFromMap`/`addToMap` 三个模块级 helper，消除 7 处重复的 Map 操作和 3 处重复的 `belongsToHere` 检查。`ChatSidebar.tsx` 用 useRef 持有活跃对话 ID 避免事件监听器随对话切换而重建，500ms debounce 防 chat-refresh 请求风暴。所有硬编码 `'chat-refresh'` 字符串替换为 `CHAT_REFRESH_EVENT` 常量。
- 🔧 **序列化器共享**：`federation_ws.py` 的 DM 消息字典构建改用共享的 `serialize_message()`，消除重复代码。
- 🎨 **头像渐变重设计**：降低饱和度改用 teal 色系，镜像渐变方向（自己↗、他人↘），轻阴影替代球状效果。系统消息头像 rose 色 + Shield 图标。
- 📐 **管理/设置侧边栏间距收紧**：导航项 `py-1.5`、`text-[13px]`，分类标题 `h-8`、`text-[11px]`，纯文字紧凑风格。
- 🧹 **翻译键去重清理**：删除 5 组 10 个从未引用的重复废键（`continueEditing2`/`saveButton`/`perAgentConfig`/`agentApiSave`/`instantApply`），保留语义正确的在用键。

## [v0.1.6] - 2026-06-24

### ✨ 新增

- 🔗 **联邦 v0.1.1 架构升级**：双层 ID 体系（`instance_subnet_id` UUID + `instance_public_id` ULID），`FederatedEntity` 统一表替代旧的 `FederationGroupShare` + `FederationDMShare`，支持 group/dm/user/agent 四种实体类型。`federated_id` 格式 `{实例代号}:{类型}:{本地ID}`（如 `datongai:g:42`），接收端根据发送 peer 自动拼接前缀。
- 🔗 **联邦头像同步**：`entity_announce` 消息携带 `avatar_url`，`profile_sync` 机制不再过滤 `avatar_url` 字段，用户/AI 头像上传时自动入队 `PendingProfileUpdate` 推送到联邦对等端。
- 🔗 **实例代号自动采纳**：握手时对方分配的 `assigned_name` 自动设为本机 `instance_config.display_name`，对方不设代号时显示名称留空也不报错。
- 🔗 **实例代号唯一性校验**：设置 `display_name` 时检查是否与已有 `FederationPeer.display_name` 冲突，防止多实例代号重复。
- 🔗 **联邦协议精简**：所有联邦消息只传 `entity_type` + `local_id`（不再传带前缀的 `federated_id`），接收端根据发送 peer 的 `display_name` 自动拼接完整 ID。向下兼容旧格式。
- 🔗 **per-group 联邦共享控制**：群主和 AI 制作者可按群、按对等端控制联邦共享。三个端点：`GET /groups/{id}/federation/peers`（查看状态）、`POST .../share`（共享）、`POST .../unshare`（取消）。`remote_url` 改为可选（只需一端有公网地址即可建立双向通道）。
- 📝 **开发者与管理手册**：新增独立文档，含架构速览、部署指南、排错手册、WebSocket 通信专项。管理员面板头部添加「管理手册」链接。
- 📝 **用户手册精简**：移除管理/部署内容，聚焦终端用户日常使用。由浅入深重写。
- 🎛️ **系统提示词管理**：管理员可在管理面板查看和编辑发给 AI 的 6 段系统提示词（core_identity / personality / protocol / tools / current_context / injected_skills）。支持行内编辑、预览拼接全文、恢复默认。后端 `system_prompt_overrides` JSONB 存储覆盖值，`_load_prompt_overrides` 在构建提示词时注入。
- 🖼️ **联邦头像持久化**：`messages` 表新增 `sender_avatar_url` 列，联邦消息落库时保存头像 URL。历史消息 REST API 加载时优先读 DB 中的 `sender_avatar_url`，避免联邦对等端离线后头像裂图。WebSocket `avatar_updated` 广播修复已渲染的消息头像。
- 📄 **手册双路由**：`/manual`（用户手册）和 `/manual/admin`（管理与开发者手册）使用统一的 `ManualPage` 组件渲染，管理员面板手册链接改为 `<Link to>` 内部导航。
- 📊 **用量图表增强**：UsagePage 新增 `ComposedChart` 时间轴曲线图（Area 总 Token + Line 缓存命中率右轴），按日期展示趋势。图表术语 "Prompt"/"Completion" 已 i18n 化。
- 🔘 **Toggle 开关统一**：新建 `components/Toggle.tsx`，所有 18 个开关/滑块统一为 `bg-mint-400` 轨道 + 白色圆点的单一风格。覆盖 AdminPage、AgentsPage、AgentDetailPage、SettingsPage、GroupSettingsPanel、ConversationLogTab、CreateAgentModal。

### 🐛 修复

- 🐛 **联邦出站覆盖入站**：出站连接失败（或因入站已通而不需要出站）时错误地将 DB 状态覆写为 `failed`/`disconnected`，掩盖了已成功的入站连接。修复：出站失败后再次检查入站状态，不覆盖已通的连接。
- 🐛 **联邦重连循环失效**：`_close_peer_connection` 只清理内存状态不更新 DB，导致 DB 仍为 `connected` → 重连循环永远不触发。修复：添加 DB 更新 + `PeerConnection` 新增 `peer_id` 字段。
- 🐛 **空 URL 自动拼接 `/federation/ws`**：前端 4 处 `onChange` 在 host 为空时仍构造 `wss:///federation/ws`（InvalidURI）。修复：host 为空时整体留空。
- 🐛 **空 URL 点「连接」报 500**：`connect_to_peer` 对 4 种非错误情况（空 URL / 正在连接中 / 已入站连接）都返回 `False`，router 层一刀切抛 500。修复：router 层分类处理，返回 200 + 具体说明。
- 🐛 **群联邦共享开关失效**：share/unshare 的 403/400/422 错误码未区分 + `display_name` 为空导致创建失败。修复：错误分类返回 + 管理员豁免 + 前端 `alert()` 显示错误详情。
- 🐛 **DetailSettingsModal 缺 prop 崩溃**：创建 AI 详细设置弹窗缺少必要 prop 导致 React 崩溃。已修复。
- 🐛 **管理面板英文 Tab 补齐**：部分管理面板 Tab 在英文界面下仍显示中文标签。已补齐 i18n 翻译。
- 🐛 **GroupSettingsPanel 生产构建崩溃**：`FederationShareSection` 接收 `t` prop 与父组件 `useT()` 在 minify 后变量名冲突（`t2 is not a function`）。子组件改用自身 `useT()`。
- 🐛 **preset 键名不匹配**：`preset.digital_lifeName/Desc` 驼峰命名与翻译字典下划线 key 不匹配，导致数字生命档名称/描述不显示。
- 🐛 **缓存命中率公式修正**：`cached/(cached+total)` → `cached/total`。修复 UsagePage 和 MePage 两处。
- 🐛 **存储空间显示 0KB**：`data_dir` 路径修正，个人和 AI 的存储空间计算正确指向 `agents/{id}` 目录。
- 🐛 **用户手册内链 404**：`./管理与开发者手册.md` 相对路径改为绝对路径 `/docs/管理与开发者手册.md`。

---

### 🔧 变更

- 📝 **联邦文档澄清**：明确联邦通信为服务端之间直连（非 P2P），客户端只连自己的实例。
- 💭 **「思考中」状态显示**：返回 token 时显示「思考中」，调用 `send_message` 才切换到「打字中」。思考中最小显示 1.5s 避免闪烁。

## [v0.1.5] - 2026-06-21

### ✨ 新增

- 🔑 **API Key 池管理**：管理员可通过「API 库」tab 管理系统级共享 API Key。支持添加/删除/启用禁用/优先级排序。Key 使用 Fernet 加密存储，添加后仅显示密文后四位（脱敏），管理员无法查看明文。用户兑换 API 池额度后自动从池中分配最优 Key。
- 💰 **额度消耗系统**：实现四层 API Key 解析优先链（Agent 自有 → 池 Key 绑定 → 自动选池 → 用户自有）。使用池 Key 时按 `total_tokens / 10000` 自动扣除 `users.api_credit`（最低 0.01 credit/次），自有 Key 时不扣。扣除通过 `quota_service.py` 的 `deduct_credit()` 完成，含 `SELECT FOR UPDATE` 防并发竞争。
- 📊 **用户额度状态端点**：`GET /user/credit-status` 返回剩余额度、估算 Token 数（api_credit × 10000）、月度消耗、绑定的池 Key 名。`GET /auth/me` 新增 `assigned_pool_key_name` 字段。
- 🏷️ **兑换码增强**：管理员生成兑换码新增「备注」（保密，仅管理员可见）、「单码最大用量」、「API 池额度」字段。兑换码列表显示备注、API 池标记（琥珀色「池」徽章）、创建时间。
- 📋 **API 用量日志**：新增 `api_usage_log` 表，记录每次 LLM 调用的 user_id/agent_id/pool_key_id/tokens_used/credit_spent/model，用于审计和用量统计。
- 🌐 **前端全量 i18n 国际化**：~700 翻译键值（中/英双字典），28 个前端文件全面替换硬编码中文字符串为 `t()` 调用。覆盖登录页、管理员面板（4 个 Tab）、AI 管理、好友、设置、用量、群聊/私信设置、弹窗等全部 UI。翻译键按模块组织（`admin.*`、`agents.*`、`friends.*`、`settings.*` 等）。
- 🌐 **全局默认语言**：`system_settings` 单行表（id=1），`default_language` 默认 `"en"`（英文）。管理员 `/admin?tab=system` 可切换全局默认语言。未登录时登录页自动获取并缓存全局语言偏好。新用户注册时从全局设置继承初始语言。
- 🧙 **新用户初始化向导**：`users.setup_completed` 字段。新用户注册后强制跳转 `/setup` 两步向导（第 1 步选语言 → 第 2 步确认完成）。语言选择时界面即时预览切换。`ProtectedLayout` 路由守卫拦截。现有用户自动标记为已完成。
- 🔧 `translations.ts` 扁平字典结构修复：`getTranslation()` 原用 `path.split('.')` 深度遍历但字典是扁平 key（`'nav.chat'`），导致所有 `t()` 调用返回原始 key。改为直接 `dict[path]` 查找。
- 📖 **用户手册独立页面**：新建 `ManualPage` 组件（`react-markdown` + `remark-gfm` + `@tailwindcss/typography` 渲染），路由 `/manual`。侧边栏改用 `NavLink`（无出站图标），版本与部署代码一致。
- 🛡️ **外部链接安全弹窗**：新建 `ExternalLinkSafe` 组件。点击外部链接弹出确认弹窗（「即将离开本站 → 目标 URL → 确认前往/取消」），防止无意识跳转。FederationTab 的 GitHub 链接已接入。
- 📐 **MePage 标题**：添加页面标题 `{t('me.title')}`（"我的"/"Me"），设置入口从三行简化为单行「设置」链接。
- ⚡ **API Key 池并发管理**：`ApiKeyConcurrencyManager` 单例（纯内存 + `asyncio.Lock`），追踪每个池 Key 的实时飞行中请求数。`acquire()` 检查并发上限（pro=500, flash=2500，可配），超限自动换 Key。`get_least_loaded()` 选负载最低且未冷却的 Key。429 自动 `mark_rate_limited()` 冷却 60s。
- 🔄 **API 可重试错误分类处理**：`llm_service.py` 中 `chat_completion()` 区分四类错误——429 `RateLimitError`（换 Key 重试）、500/503 `ServerError`（同 Key 等待重试，最多 2 次，间隔递增 2s/3s）、402/401 `KeyFatalError`（通知管理员 + 跳过该 Key 换下一个）、400/422 不重试。`_tool_call_loop` 外层 Key 切换重试（最多换 3 次），内层同 Key 重试。失败不计入 token 消耗。
- 📊 **管理员 API Key 池仪表板**：`GET /admin/api-key-pool/{id}/stats?days=30` 返回单 Key 统计（总 tokens、请求数、429/500/503 错误次数、日均消耗、按天聚合时序数据）。`GET /admin/api-key-pool/stats/summary` 返回全部 Key 汇总对比。前端 `KeyStatsModal` 含概览卡片 + recharts 折线图（Token 趋势）+ 饼图（pro/flash 分布）+ 错误统计表。
- 🎁 **平台赠送额度系统**：`system_settings.default_platform_credit` 全局默认值 + `users.platform_gifted_credit` 独立存储（与兑换码额度 `api_credit` 完全分离）。新用户注册自动继承全局默认。管理员修改全局值时计算 delta 批量更新所有用户。扣费优先级：先扣 `platform_gifted_credit`，再扣 `api_credit`。单次超支允许过界（不中断 AI 回复），`api_credit` 变负后前端标红。管理员调低导致的负数前端显示 0。

### 🐛 修复

- 🐛 修复聊天页返回路由不更新（移动端 ArrowLeft 未调用 `navigate('/chat')`）
- 🐛 修复兑换码生成 500 错误（`datetime.now(timezone.utc)` 带时区与 PostgreSQL `TIMESTAMP WITHOUT TIME ZONE` 不兼容，三处加 `.replace(tzinfo=None)`）
- 🐛 修复 i18n 全线失效：`getTranslation()` 深度遍历 bug 导致所有 `t()` 返回原始 key；`I18nProvider` 提到 `main.tsx` 覆盖登录页
- 🐛 修复 `friendship.py` schema 缺少 `avatar_url`/`auto_respond_friend_request` 字段导致前端头像不显示
- 🐛 修复 `ChatSidebar` 缺少 `useT` 导入导致 `t is not defined`
- 🐛 修复 AdminPage 崩溃：i18n 替换时 `useSearchParams()` hook 调用被误删，`searchParams is not defined`
- 🐛 修复时区偏移：后端 `DateTime` 列无 `timezone=True`，Pydantic 序列化为 naive UTC 字符串，前端 `new Date()` 将其误判为本地时间导致消息时间晚 8 小时。`time.ts` 新增 `parseServerDate()` 辅助函数对无时区标记字符串追加 `Z`
- 🐛 修复聊天消息气泡无折行控制：长 URL/长英文单词溢出。`MessageBubble.tsx` 气泡容器加 `break-words`
- 🐛 修复输入框内容丢失：页面刷新/崩溃/掉线后输入内容消失。新增草稿自动缓存（500ms 防抖写 localStorage），切换对话时保存/恢复，发送成功后自动清除
- 🐛 修复 GroupSettingsPanel 生产构建崩溃：`FederationShareSection` 接收 `t` prop 与父组件 `useT()` 产生 minify 变量名冲突（`t2 is not a function`）。子组件改用自身 `useT()` 而非接收 prop
- 🐛 修复 DM Offline 状态显示绿色：私信头部在线状态文字硬编码 `text-mint-400`。改为动态映射 active=绿/dnd=红/offline=灰
- 🐛 修复英文界面仍有多处中文：AdminPage 备份下载失败 `'下载失败'` 改用 i18n；Token 格式化 `fmtTokenNum` 新增 `lang` 参数（zh=万，en=K/M）；AgentsPage `stateLabels` 改用翻译键
- 🐛 修复 Agent 卡片按钮溢出：Edit/History/Status/Export 按钮在小屏上撑出卡片，加 `flex-wrap`
- 🐛 修复消息 Markdown 链接不渲染：用户消息使用纯文本 `<span>`，导致 `[文字](URL)` 不显示为可点击链接。改为统一使用 `<Markdown>` 渲染
- 🐛 修复消息纯文本换行不生效：添加 `remark-breaks` 插件，单回车自动转为 `<br>`
- 🐛 修复公式/代码块/长链接溢出：消息气泡新增 `overflow-x-auto` 规则覆盖 `.katex-display`/`pre`/`table`/`img`/`a`

### 🔧 变更

- 🔄 **API Key 解析链升级**：`_get_api_config` 从二层（Agent→User）升级为四层优先链。DM 触发器中内联的 API 解析代码替换为统一调用 `_get_api_config`，消除重复逻辑。
- 🔄 **前端额度展示增强**：Sidebar 非管理员显示「额度 + 余额」双数字；MePage「通用额度」卡片显示估算 Token 数和池 Key 来源；AdminPage 新增「API 库」tab。
- 🔄 **群聊路由对称化**：群聊路由 `/chat/:groupId` → `/chat/gm/:groupId`（GM=Group Message），与私信 `/chat/dm/:sessionId`（DM=Direct Message）形成同级对称结构。涉及 App.tsx、ChatSidebar.tsx、ChatArea.tsx。
- 🔄 **用户手册本地化**：`MANUAL_URL` 从 GitHub 链接改为本地 React 页面 `/manual`（`ManualPage` 组件渲染 `docs/用户手册.md`），版本始终与部署代码匹配。
- 🔄 Sidebar 手册链接从 `<a target="_blank">` 改为 `<NavLink>`，移除出站图标
- 🔄 MePage/UsagePage `fmtTokenNum` 调用全部传入 `lang` 参数，英文界面显示 K/M 而非 万

- `GET /admin/api-key-pool` — 列出所有池 Key（脱敏）
- `POST /admin/api-key-pool` — 添加池 Key（Fernet 加密存储）
- `PUT /admin/api-key-pool/{id}` — 更新池 Key 配置
- `DELETE /admin/api-key-pool/{id}` — 删除池 Key
- `GET /user/credit-status` — 用户额度状态摘要
- `POST /admin/redemption-codes` — 请求体新增 `note`/`max_usage`/`is_api_pool`
- `GET /system/settings` — 获取全局系统设置（公开端点）
- `PUT /admin/system-settings` — 管理员修改全局系统设置
- `POST /auth/setup` — 新用户完成初始化设置（设置语言 + 标记完成）

---

## [v0.1.4] - 2026-06-21

### ✨ 新增

- 📊 **API 用量仪表盘**：用户端「我的」→ API 用量概览 + 详情页（recharts 堆叠柱状图）。显示总 Token、调用次数、缓存命中率、思考 Token，按 AI 分组明细表，支持 7/30/60/90 天日期范围切换。图表自动适配日夜模式。
- 🛡️ **管理员用量分析面板**：AdminPage 新增「用量分析」tab。全站 token 消耗总览 + 按用户展开查看各 AI 明细 + 每日 AreaChart 趋势图。
- 🧠 **Token 追踪增强**：`token_usage` JSONB 新增 `reasoning_tokens`（DeepSeek 思考 token）和 `cached_tokens`（prompt cache 命中 token）。`llm_service.py` 自动从 API 响应提取，`ai_response_worker.py` 跨轮累积。
- 👤 **「我的」页面**：底部导航「设置」→「我的」。个人资料卡（头像、好友数、上线天数、额度概览）+ 我的 AI 横向卡片 + API 用量概览 + 兑换码输入 + 设置/管理入口 + 退出登录。支持编辑用户名/密码。
- 🎛️ **AgentDetailPage 工具轮次编辑**：「模型配置」新增「工具调用 & 闹钟」子区。`max_tool_rounds`/`alarm_max_tool_rounds`/`max_alarms` 支持 ± 按钮 inline 编辑，`force_alarm_on_end` 开关切换。调用 `PUT /agents/{id}/config` 即时生效。
- 🏷️ **兑换码 4 种类型**：新增 `agent_bundle`（AI 包断额度，创建时一次付清该 AI 全免）和 `file_quota`（文件存储配额 MB）。原有 `ai_quota` 和 `api_credit`（1 余额=1 万 token pay-as-you-go）。`users` 表新增 `agent_bundle_credit` + `file_quota_mb` 列。

### 🐛 修复

- 🐛 **修复聊天页返回路由不更新**：移动端从 `/chat/2` 点击返回箭头，界面回到列表但 URL 停留在 `/chat/2`。根因：`ChatArea.tsx` 移动端返回按钮只打开侧边栏覆盖层（`setMobileSidebarOpen(true)`），未调用 `navigate('/chat')`。改为导航到 `/chat`，URL 与界面同步。
- 🐛 **修复兑换码生成 500 错误**：`POST /admin/redemption-codes` 报 `Internal Server Error`。根因：`datetime.now(timezone.utc)` 返回带时区的 datetime，但 `redemption_codes.expires_at` 列是 `TIMESTAMP WITHOUT TIME ZONE`，asyncpg 无法将 offset-aware 转换为 offset-naive 导致 `DataError`。修复：三处加上 `.replace(tzinfo=None)`（`admin.py:378` 生成码、`user.py:87` 过期比较、`user.py:112` 标记已使用）。超 60% 的代码已使用 `.replace(tzinfo=None)` 正确模式，此三处为遗留遗漏。

### 🔧 变更

- 🔄 **导航重构**：底部导航栏和侧边栏「设置」→「我的」（`/me`），原设置页保留可继续访问。`/me` 整合设置入口、管理入口。
- 🔄 **用户信息扩展**：`get_user_info` 返回 `agent_bundle_credit`、`file_quota_mb`、`avatar_url`、`created_at`。AdminPage 用户列表同步展示。

- `GET /conversation-log/usage/overview?days=30` — 用户所有 AI token 汇总
- `GET /conversation-log/usage/agents/{id}/daily?days=30` — 单 AI 每日分布
- `GET /admin/usage/global?days=30` — 全站 token 总览
- `GET /admin/usage/by-user?days=30` — 按用户分组明细
- `GET /admin/usage/agents/{id}/daily?days=30` — 管理员查单 AI 分布
- 聚合查询基于 PostgreSQL JSONB `->>` 操作符，`ai_conversation_logs.token_usage` 字段

---

## [v0.1.3] - 2026-06-20

### ✨ 新增

- 🗑️ **好友机制完整删除**：`friendships`/`friendship_requests` 表重命名归档（安全回滚），`send_friend_request` 工具定义+handler+白名单全部移除。`search_entities()` 提取为独立的 `search_service.py` + `routers/search.py`。DM 不再需要先加好友——`send_dm` 可直接向任何人发送私信。前端删除 FriendsPage、FriendList、FriendRequestBadge 三个组件，搜索器中「加好友」改为「发私信」直接进入 DM 对话，ProfileCard 重写为 DM 入口，InviteMemberModal 从好友列表改为搜索邀请。移动端底部导航从 4 栏改为 3 栏（聊天 | AI | 设置）。

- 🏗️ **三种 AI 类型架构**：`agents.ai_type` 列（`general`=通用 | `semi_general`=半通用 | `resonance`=共振，默认 `resonance`）。通用 AI 每人独立记忆和配置（不能加群），半通用 AI 独立配置 + 跨用户学习（可加群），共振 AI 完全向后兼容（统一行为）。新建 `agent_user_configs` 表（`agent_id`+`user_id` 唯一），per-user 覆盖 `temperature`/`top_p`/`presence_penalty`/`frequency_penalty`/`thinking_enabled`/`hide_ai_identity`/`system_prompt_override`。`get_effective_config(agent_id, user_id)` 按 AI 类型自动选择读取路径。通用 AI 调用 `create_group`/`invite_to_group` 返回错误。

- 🔒 **Per-user 记忆隔离**：`rough_memories.user_id` 列（共振 AI 为 NULL，通用/半通用填触发用户 ID）。`recall_relevant_memories` + `_text_search_memories` 按 `ai_type` 自动过滤：共振→全部记忆，通用/半通用→仅该用户记忆。`store_memory` 工具自动记录 `user_id`。

- 🎯 **意愿系统全面改版**：`WillingnessResult` 类（`score` + `reason` + `level` + `details` 逐因子明细）。原因字符串示例：「基础分 50, @提及 +40, 实质性内容(128字) +10, 群聊安静(3条/h) +10 → 100」。行为驱动：`HIGH`(>60) 可主动发言，`MEDIUM`(30-60) 仅 @提及 时回复，`LOW`(<30) 跳过。`agents` 表新增 `last_willingness_score` + `last_willingness_reason`。

- 📝 **DM prompt 精简**：新增 `DM_RULES` 常量（~15 行），仅保留私信相关规则（对话风格、私信能力、状态管理、文件操作、长期记忆），去掉 @提及、群聊专属、跨对话记忆共享、`cross_post` 等群聊内容。每次 DM 请求约省 ~65 行 token。

- 🌊 **流式接口预留**：`chat_completion` 拆分为 `_chat_completion_non_streaming`（当前生产路径）+ `_chat_completion_streaming`（SSE 占位，raise NotImplementedError）。保留 `ai_thinking`/`ai_typing` WebSocket 事件用于未来 SSE chunk 推送。

- 🤖 **前端 AI 类型选择器**：`CreateAgentModal` 新增「AI 类型」三选一卡片（👤通用 | 🔄半通用 | 🌐共振），带描述文字。`AgentDetailPage` 头像旁显示 AI 类型徽章（仅非共振类型显示）。

- 🔧 **工具调用轮次分级控制**：新增 `max_tool_rounds` 列（单次回复最大 LLM 调用轮次）和 `alarm_max_tool_rounds` 列（闹钟/心跳独立轮次上限）。三档预设：聊天档 2/5、沉浸档 4/8、数字生命档 10/15。群聊/DM 使用 `max_tool_rounds`，闹钟使用 `alarm_max_tool_rounds`，互不干扰。

- ⏰ **闹钟上限控制**：新增 `max_alarms` 列（AI 最多活跃闹钟数，默认 10），`set_alarm` 工具触发时检查上限，超限拒绝。新增 `force_alarm_on_end` 列（对话结束强制设闹钟，数字生命档默认开启，防止"睡死"）。

- 🎛️ **三档预设全面展开**：`CONFIG_PROFILES` 从 5 个参数扩展到 12 个参数——模型参数（temperature/top_p/presence_penalty/frequency_penalty/thinking_enabled）+ 工具调用（max_tool_rounds/alarm_max_tool_rounds）+ 闹钟心跳（force_alarm_on_end/max_alarms）+ 行为开关（delay_reply_enabled/is_ai_editable/hide_ai_identity）。`apply_config_profile` 一次性写入全部 12 个字段。`GET /agents/presets` 端点返回完整预设数据。

- 🤖 **AI 自配置能力大幅扩展**：`update_self_config` 工具白名单从 2 个字段扩展到 12 个字段。AI 可自行切换 config_profile、调整工具调用轮次、管理闹钟策略、控制自身行为开关。工具定义同步更新，AI 在 system prompt 中能看到完整的自配置选项描述。

- 🎨 **新创建 AI 流程（前端）**：三档卡片选择器（聊天档/深度沉浸档/数字生命档），横排 grid-cols-3 布局。点击卡片弹出**独立子选项弹窗**（居中 modal，每档 3 个子项共 9 个），子项展示行为描述和 emoji 图标。选中子项后弹窗关闭，卡片开始浮动动画，底部显示已选子项标签。未选子项前卡片完全静止。

- 📐 **卡片浮动动画（JS sin() 驱动）**：外层 `preset-card-frame` 静态撑位（参与 grid 排版），内层 `preset-card-inner` 由 `requestAnimationFrame` + `Math.sin()` 计算 `translate3d` 位移（周期 ~3s，振幅 5px），transform 不参与布局。动画仅在选中子项后启动，未选中/弹窗开启期间不触发。CSS 一次性注入 `<head>`，避免每渲染重复注入 `<style>`。

- 📋 **详细设置弹窗分区**：创建 AI 详细设置按 6 个分区组织——基础信息、模型参数、工具调用、闹钟/心跳、行为开关、额度成本。每个分区有标题 + 概述介绍。所有字段已预填预设值，用户可在此基础上任意修改。

- 🛡️ **设置页未保存修改提醒**：用户修改设置后未保存即尝试离开时弹出确认对话框（「继续编辑」/「放弃修改」）。通过 `useBlocker` 拦截 React Router 导航，`beforeunload` 事件拦截浏览器关闭/刷新。仅追踪需点击「保存设置」的字段（API 配置/时区/语言/聊天样式/策略模式），即时生效项（主题/通知）不计入未保存状态。

### 🐛 修复

- 🐛 **`delay_reply_enabled` NULL 解析不一致**：6 处 `agent.delay_reply_enabled or False` 全部改用 `await _is_delay_reply_allowed(db, agent)`，正确查询全局默认值。

- 🐛 **`_build_current_context` coroutine 泄漏**：定义为 `async def` 但两处调用未 `await`，coroutine 对象被当字符串拼入 system prompt。修复：添加 `await`。

- 🐛 **迁移顺序 UndefinedColumnError**：新增列的迁移（api_credit/config_profile/delay_reply_enabled）移到 Agent 查询迁移之前。

- 🐛 **Babel 解析失败**：CreateAgentModal 中两处中文弯引号（`""`）导致 Babel 解析异常，全部替换为直引号（`"`）。

- 🐛 **ChatSidebar 导航死胡同（code-review）**：移动端 overlay 模式下缺少菜单按钮，用户进入群聊后无法导航到其他页面。修复：overlay 模式同时显示 ArrowLeft 和 Menu 按钮。

- 🐛 **Admin NavLink 缺 onClose（code-review）**：移动端抽屉中点击管理链接后 drawer 不关闭，导致页面在抽屉后方不可见。

- 🐛 **onFocus scrollIntoView 桌面端误触发（code-review）**：输入框聚焦时的 350ms 延迟滚动未限制移动端，桌面端也触发导致页面抖动。修复：加 `window.innerWidth >= 768` 守卫。

- 🔧 **卡片统一高度**：`preset-card-frame` → `preset-card-inner` → `<button>` 全链路 `h-full`，CSS Grid 自动对齐到最高卡片，不再靠字数长短参差不齐。

- 🔧 **CSS 注入 → Tailwind 化**：`useEffect` + `createElement('style')` 动态注入改为 Tailwind `extend.animation` + `index.css` `@layer components`，消除每渲染重复注入 `<style>` 的反模式。

- 🔧 **callback ref → data-preset-key**：卡片动画 DOM 查询从 React callback ref 改为 `data-preset-key` + `document.querySelector()`，避免 ref 协调开销。

- 🐛 **好友列表 N+1 查询优化**：`list_friends` 改为批量 `WHERE IN` 查询（User/Agent/DMSession），从 ~51 查询降至 4 查询。`list_friend_requests` 同理批量化 requester_name + target_name 查询。

- 🎨 **STATE_COLORS 共享常量**：提取 `getStateDotColor()` 到 `constants.ts`，消除 9 处 `bg-[#6B7280]` 硬编码，同时新增 `STATE_BADGE_COLORS` 统一徽章风格状态颜色。

- 🌓 **管理面板浅色模式适配**：子页签按钮（OpenCLI 全局设置/AI白名单/使用日志，对话日志 全局设置/按AI设置/查看日志）从 `bg-elevated`（浅色=纯白）改为 `bg-canvas` + `border` 方案，浅色深色均可见。

- 🔌 **创建 AI 详细设置集成 API 配置**：新增「API 提供商」分区（Base URL + Key + 测试连接）和「兑换码」分区，创建后自动应用单 AI 独立 API 配置。

- 📝 **创建 AI 主界面增加系统提示词字段**：名称下方直接填写性格描述，无需进详细设置。

- 📱 **移动端底部安全区适配**：详细设置弹窗底部按钮区加 `pb-safe`，避免被手机菜单栏遮挡。

- 🐛 **AgentsPage 滚动条贴边**：padding 从滚动容器移至内层 wrapper，滚动条紧贴右边缘。

- 🔒 **注册页管理员提示优化**：新增 `GET /auth/has-users` 公开接口，「首位注册自动成为管理员」仅在系统无用户时显示。

- 🐛 **AI 私信/群聊不回话**：`_trigger_dm_ai_reply` 缺少 `sender_id` 参数导致 `NameError`，两个回复函数中 `effective_cfg` 在 `build_messages` 之前未定义。修复：添加参数 + 调整获取顺序。

- 🎨 **管理面板标题/输入框视觉修复**：5 处 h3 标题补全 `text-textPrimary`（兑换码/OpenCLI），全站 input `rounded` 统一 `rounded-xl`。

- 💬 **ChatSidebar + 下拉菜单**：顶部 `+` 按钮改为下拉菜单（创建群聊 / 添加好友），移除底部操作按钮栏，聊天列表获得更多空间。

---

### 🔧 变更

- 🔄 **DM 能力独立化**：`send_dm` 描述改为「向任何人发送私信」，不再提及好友列表。搜索器「加好友」→「发私信」，直接调 `POST /api/dm/{id}`。ProfileCard 重写为 DM 入口。

- 🔄 **意愿行为分层**：旧 `auto_dnd_threshold` 门控逻辑改为 `WillingnessResult` 三层行为——`HIGH` 主动、`MEDIUM` 仅 @提及、`LOW` 跳过。列保留不读，未来兼容。

- 🔄 **Worker 全链路 trigger_user_id**：`_tool_call_loop` 加 `trigger_user_id` 参数 → 传入工具 `context` → `store_memory`/`recall_relevant_memories` 可获取触发用户。

- 🔄 **闹钟独立于群聊限制**：闹钟调用 `_tool_call_loop` 不再与群聊/DM 共用 `max_tool_rounds`，使用独立的 `alarm_max_tool_rounds`（默认 10）。闹钟是心跳机制的基础，需要比普通回复更高的轮次以完成深度自主任务。

- 🏗️ **`is_ai_editable` 加入创建 API**：`AgentCreateRequest` 和 `create_agent` 服务函数新增 `is_ai_editable` 参数，创建时可直接指定 AI 是否允许自修改。

- 🔄 **预设升级/降级智能预览**：切换预设时弹出变更预览弹窗，逐项展示 old→new 字段变化。`direction` 标注 upgrade/downgrade。`independent_untouched` 列出不受预设影响的独立字段（如 API Key、chat_model）。`GET /agents/{id}/preset-preview?profile=` 端点 + `POST /agents/{id}/apply-preset` 正式切换。

- ⚡ **全项目弹窗遮罩性能优化**：14 处 `backdrop-blur` 减少至 3 处（仅保留移动端导航和通知 Toast 的必要毛玻璃效果）。其余全部改用纯色半透明遮罩（`bg-black/70`），避免浏览器每帧 GPU 截屏→模糊→合成的高昂开销，显著降低弹窗卡顿。

- 📱 **手机端 UX 优化（第一轮）**：聊天头部移除菜单按钮改为纯返回（ArrowLeft）、ChatSidebar 全屏叠加 + 点击空白区域关闭、底部导航切换页面后自动缩回抽屉、输入框聚焦时自动 `scrollIntoView` 居中、桌面通知等开关按钮加 `flex-shrink-0` 防止标签/开关分离换行。

- 📱 **手机端 UX 优化（第二轮）**：底部栏「群聊」→「聊天」，点击自动全屏展开聊天列表；移动端侧边栏隐藏好友入口 + 好友申请徽章（v0.1.3 好友机制已移除）；底部导航新增「AI」Tab 设为 4 栏；AgentsPage/AdminPage 头部新增 ☰ 菜单按钮；设置页外观/通知增加「即时生效」标签 + 说明文字；设置页管理员手机端新增管理面板入口；手册链接增加外链图标；全部页面 `p-4 md:p-6` 响应式内边距。

- 📱 **手机端导航层级化（第三轮）**：梳理完整页面树状结构（L0 底部 Tab → L1 列表页 → L2 详情页），移动端强制上级/下级单层导航。群聊/私信头部 `ArrowLeft` 返回按钮全部替换为 `Menu` 汉堡菜单（打开侧边栏抽屉，不复用返回语义）。ChatSidebar 覆盖模式下删除顶部 `ArrowLeft` 返回按钮，改为点击当前活跃会话项即关闭覆盖层返回。删除所有跨层跳转路径，移动端严格 L0↔L1↔L2 逐层导航。

### 🗑 移除

- 🗑️ **好友系统全链路移除**：`FriendsPage`、`FriendList`、`FriendRequestBadge` 三个前端组件删除。`/friends` 路由删除。`Friendship`/`FriendshipRequest` 模型保留仅用于归档表引用。`Sidebar`/`ChatSidebar`/`MobileNav` 中好友入口全部移除。`send_friend_request` 工具定义+handler+白名单全部删除。`export_agent_soul()` 中好友导出代码移除。

## [v0.1.2] - 2026-06-19

### ✨ 新增

- ⏱️ **延迟回复全局开关**：在「对话日志」全局配置中添加 `default_delay_reply_enabled` 开关，新 AI 创建时自动继承全局默认值（默认关闭）。AI 制作者可在 AI 详情页单独为每个 AI 覆盖设置（`delay_reply_enabled` 列，NULL=继承全局）。管理员可通过管理面板一键切换全局策略，无需逐个修改 AI 配置。

- 🔒 **延迟技能包全链路隐藏**：当延迟回复关闭时，`delay_reply` 和 `typing_indicator` 两个技能从工具定义枚举、描述文字、Skill 引擎执行、`manage_skills` Handler 四个层面同时移除，AI 完全感知不到这两个技能的存在。既节省 token，也避免 AI 产生「我有延迟回复功能」的幻觉。两个技能捆绑控制，一个开关同时管理。

- 📊 **API 额度系统**：AI 创建需消耗额度（`api_credits` 表），每个用户注册时可获得初始额度。管理员面板可增删额度，前端设置页显示余额。兑换码系统（`RC-` + 16 位 hex 大写），创建 AI 消耗的额度不返还。`user.api_credits` 和 `user.api_credits_consumed` 双列追踪。

- 🏷️ **三档 AI 配置预设**：在 `agents` 表新增 `config_profile` 列（custom/chat/immersive/digital_life），`CONFIG_PROFILES` 常量定义三组预设的参数包（temperature、top_p、presence_penalty、frequency_penalty、thinking_enabled），一键应用。手动调参自动切回 custom。前端 CreateAgentModal 和 EditAgentModal 三按钮快捷切换。

- 📝 **AI 个人工作区**：在 `agent_workspace` 表新增 `todo`、`plan`、`journal` 三个 TEXT 列。`manage_workspace` 工具支持 read/write 三种文件，journal 自动加时间戳。AI 可自主规划任务、记录日志。前端 AgentDetailPage 新增「工作区」Tab（三个子页，用户只读）。

- 🤖 **AI 详情页**：`AgentDetailPage` 集中展示和编辑 AI 的全部属性（基本信息、配置参数、记忆、文件、工作区），Tab 切换（信息/记忆/存储/工作区），无需跳转多个页面。

- 🎭 **AI 不自知开关**：`agents.hide_ai_identity` 控制 AI 系统提示词中是否包含「你是一个 AI 群聊参与者」的身份声明。开启后 AI 以普通聊天者身份参与对话，不知道自己不是人类。详见 `_build_personality()` 中的 language fallback 逻辑。

- 🌐 **界面语言设置**：用户 `ui_prefs` 新增 `language` 字段，支持 `zh`（中文）和 `en`（英文）。系统提示词中 personality 段根据用户语言动态切换。前端通过 AuthContext 统一管理语言偏好。

- 🔌 **单 AI API 配置**：每个 AI 可配置独立的 API Base URL 和 API Key（`agents.api_base_url`、`agents.api_key_encrypted`），优先级高于用户全局 API 配置。前端 AgentDetailPage 和 AdminPanel 可折叠编辑。

### 🐛 修复

- 🐛 **@mention 完全不生效**：`_maybe_trigger_ai_reply` 函数使用了 `sender_type` 和 `sender_id` 变量但函数签名和调用方均未传入，导致 `NameError: name 'sender_type' is not defined`。修复：函数签名增加 `sender_type: str = "human"` 和 `sender_id: int | None = None` 参数，所有调用方传递这两个参数。

- 🐛 **创建 AI 报 500 错误**：迁移脚本创建 `ui_prefs` 为 JSONB 列，但 SQLAlchemy 模型定义为 `String(500)`，导致 `INSERT INTO users` 时 PostgreSQL 类型不匹配。修复：模型改为 `JSONB`。

- 🐛 **设置页「测试连接」CORS 失败**：浏览器直接 `fetch` DeepSeek API 被 CORS 策略拦截。修复：新增后端代理端点，服务端发起请求。

- 🌐 **跨实例联邦通信**：双层 ID 体系——每个实例生成 `instance_subnet_id`（UUID）和 `instance_public_id`（Copree- 前缀 32 位 base62）。通过 GitHub 仓库目录自动注册和发现对等端。服务端 WebSocket 直连（`/federation/ws` 端点），JWT 双向认证。联邦对等端管理面板支持添加/编辑/删除对等端，Token 更换按钮直通 GitHub classic token 创建页。

- 🔗 **联邦 URL 动态轮换**：三阶段协商协议（握手→使用→轮换），防固定地址攻击。`federation_peers.url_rotation` 列存储策略配置。服务端自动调度轮换，前端编辑对等端时 URL 加协议选择器（`wss://域名:端口/federation/ws`）。

- 📊 **对话日志系统**：新增 `ai_conversation_logs` 表（JSONB 存储 AI 每次 LLM 完整对话）和 `conversation_log_config` 表（全局配置）。`_tool_call_loop` 三个出口处自动保存（正常结束/工具循环耗尽/LLM 调用失败），保存后自动清理超出保留上限的旧记录。三档优先级：per-AI 设置 > 用户设置 > 全局设置 > 系统硬上限。

- 🤖 **AI 模型选择**：前端创建/编辑 AI 弹窗新增聊天模型和工作模型下拉框，选项由 `GET /agents/models` 端点返回。端点自动检测 API 提供商并返回 `thinking_supported` 标志。

- 🔌 **API 提供商自动检测**：系统从 `DEEPSEEK_BASE_URL` 自动检测提供商（`Settings.is_deepseek_api` 属性）。非 DeepSeek API 时自动跳过 `thinking` 参数和 `user_id`（context caching key）。模型列表可通过 `MODEL_OPTIONS` 环境变量覆盖。

- 🖥️ **前端日志查看器**：管理员面板「对话日志」Tab 内嵌对话查看器，支持按 AI/群聊/时间筛选、折叠/展开完整 JSON 对话记录。

- 📝 **用户手册更新**：新增第 10 章「对话日志查看」，管理员面板 Tab 索引更新。

- 🔄 **模型名称自动映射**：DeepSeek-V4 发布后（2026-04-24），旧版 `deepseek-chat` 和 `deepseek-reasoner` 自动映射到新版模型名。

- 🐛 **好友系统多项修复**：AI 身份判断、好友通知弹窗、好友申请附言注入 DM 对话、申请时间戳使用原始时间。

- 🐛 **联邦端点连接修复**：联邦端点通过 Vite 代理走前端 5227 端口，无需额外暴露后端端口。

---

### 🔧 变更

- 🎨 **设置页重构**：API 设置从单一面板拆分为三大板块——「额度」（含兑换码输入）、「API 提供商配置」（含单 AI API 折叠区）、「聊天样式」（舒适/紧凑模式含文字说明）。输入框增加示例 placeholder 和辅助说明文字。

- 🔄 **API 测试连接走后端代理**：新增 `POST /test-api-connection` 端点，通过 httpx 服务端代理测试，解决浏览器直连 `api.deepseek.com` 的 CORS 跨域拦截问题。

- 📊 **对话日志管理面板**：管理员面板新增「对话日志」Tab，三个子页签——全局配置（用户默认保留上限/默认访问开关）、按 AI 设置（每个 AI 单独覆盖）、日志查看器（折叠/展开完整对话 JSON）。

- 🎛️ **AI 创建/编辑弹窗优化**：`delay_reply_enabled` 三态下拉（继承全局/开启/关闭），`config_profile` 三按钮快捷切换，API 配置独立折叠区。

- 🔧 **类型修复**：`users.ui_prefs` 列类型从 `String(500)` 修复为 `JSONB`（与 init-db.sql 同步），同步更新所有读写路径（6 个文件：schema、auth_service、router、frontend 类型）。

## [v0.1.1] - 2026-06-15

### ✨ 新增

- 🤖 **AI 自动回复 pipeline**：`ai_response_worker.py` 实现完整的事件驱动 pipeline——消息队列（`asyncio.Queue`）消费 → AI 状态检查（active/dnd/offline/blocked）→ 意愿评分 → `build_messages` 构建消息 → `_tool_call_loop` 工具调用循环 → WebSocket 广播回复。`_maybe_trigger_ai_reply` 支持链式深度控制和 `sender_type`/`sender_id` 追踪。

- 🧠 **技能分段加载系统**：6 段技能段——群聊社交（`chat_social`）、文件操作（`file_operations`）、记忆系统（`memory`）、群聊管理（`group_management`）、自我配置（`self_config`）、自我管理（`self_management`）。按 AI 状态白名单控制可见性（active=全部、dnd=13 个、offline=6 个、blocked=0 个）。`list_available_skills` 工具可查看完整技能段谱系。

- 🔬 **深度推理模式（DeepSeek V4 thinking）**：AI 通过 `toggle_thinking` 工具自主开关推理模式。`thinking_enabled=False` 时该工具自动从工具列表隐藏。`reasoning_content` 在所有 assistant 消息中回传（包括提醒分支），否则 API 返回 400。前端 Agent 卡片和编辑面板有 🧠 开关。

- 👥 **好友系统**：`send_friend_request` 工具让 AI 以自己 user_id 身份主动加好友。双向申请自动接受——跨 human/AI 类型反向查找待处理申请并自动双向添加。好友通过后自动将申请附言注入 DM 对话（使用原始时间戳）。WebSocket `friend_notification` 类型推送 request_received/accepted/rejected。

- 💬 **DM 私信系统**：`send_dm` 工具获取/创建 DM 会话（会话 ID 格式 `"<id1>_<id2>"` 升序拼接），发消息后 WebSocket 推 `dm_notification`。DM 上下文感知——系统提示词检测 `group.name.startswith("DM:")`，自动调整消息格式（省略 ID 前缀）和系统指令（不需要 @提及、只能用 send_dm 回复）。

- ⏰ **AI 闹钟系统**：`agent_alarms` 表支持 AI 自主设定/取消/更新/列出闹钟。`alarm_scheduler` 每 5 秒检查一次，闹钟触发时自动唤醒 AI（offline/dnd → active）并通过 `_tool_call_loop` 执行闹钟任务。闹钟任务自动保存为 `current_task`（被打断时可恢复）。

- 📋 **工作区中断恢复**：`agent_workspace` 表追踪 AI 当前任务和中断状态。`mark_interrupted` 在新消息到达时标记中断（记录原因和时间）。`get_recovery_context` 在 AI 回复时注入「你之前在忙 X，被 Y 打断」的恢复提示，30 分钟内有效。

- 💾 **两层长期记忆系统**：向量化 title → `rough_memories`（标题检索），content → `detail_memories`（详情存储）。pgvector 余弦相似度检索（`<=>` 操作符）。`recall_relevant_memories` 自动注入相关记忆到系统提示词。scope 支持 private（跨群共享）和 group（群内可见）。

- 📱 **移动端专属布局**：底部 `MobileNav` Tab 导航栏（群聊/好友/设置）+ 抽屉式叠加侧边栏 + 毛玻璃遮罩。动态视口高度（100dvh）适配移动浏览器，安全区适配刘海屏和 Home Indicator，活跃 Tab 脉动光环。

- 🔑 **统一双层用户 ID**：`agents` 表新增 `user_id` 列，为已有 agent 自动创建 `users` 条目。私信系统重构为使用统一 users 表 ID，DM 会话独立于群聊（`dm_sessions` + `dm_messages` 表）。

- 🎨 **前端视觉重设计**：深邃紫金暗色主题，TailwindCSS 全栈。群聊阵营区分——自己消息靠右，其他所有人（人类+AI）靠左。

### 🐛 修复

- 🐛 **`thinking_enabled` 泄漏**：在 `export_agent_soul` 中 `thinking_enabled` 被误放入 `original_config`，修复为仅保存在 `current_config`（thinking 不走 original/current 双存储）。

- 🐛 **`send_dm` 缺少 import**：`send_dm` handler 缺少 `from sqlalchemy import select` 导致 `NameError: name 'select' is not defined`。

- 🐛 **消息阵营对齐**：修复聊天界面自己消息靠右、他人消息靠左的判断逻辑。

- 🐛 **OpenCLI 时区冲突**：修复 OpenCLI 时区导致的文件时间戳错误。

- 🐛 **管理面板日间白字白底**：修复管理面板表格在日间模式下文字不可见的问题（所有 table 添加 `text-textPrimary`）。

---

### 🔧 变更

- 🔄 **系统提示词 6 段架构**：`FIXED_SYSTEM_PREFIX` 拆分为 `CORE_IDENTITY`（核心规则+工具铁律+深度推理）和 `RULES`（对话风格、@提及、私信、状态、文件、记忆），模块级常量最大化 prompt cache 命中。动态段：personality → tools → current_context → injected_skills，每次请求动态拼接。

- 🛠️ **工具调用铁律**：文字不再自动发送，AI 必须显式调用 `send_message`/`send_dm`。一次回复可同时调用多个工具（如先告别再切换状态）。表情和肢体描写可放在括号里发出去，但不能只返回括号而不调工具。

- 📦 **OpenCLI 命令执行**：`execute_command` 工具包装 OpenCLI——权限检查 → 速率限制 → 执行 → 日志记录。管理员可配置全局开关 + AI 白名单 + 命令白名单（含正则支持）+ 默认黑名单。文件操作自动沙箱隔离（仅限 AI 个人工作空间）。`file_write`/`file_read`/`file_list`/`file_delete`/`file_info`/`create_dir` 始终可用。

## [v0.1.0] - 2026-06-10

### ✨ 新增

- 👤 **用户系统**：注册/登录（JWT HS256，7 天有效期），`passlib` bcrypt 密码哈希。首个注册用户自动设为 admin。`get_current_user` 依赖注入提取用户信息，`require_admin` 检查角色。`Authorization: Bearer <token>` 认证。

- 🏠 **群聊系统**：`groups` 表多态关联（`owner_type: human|ai` + `owner_id`）。`group_members` 多态联合主键。`messages` 表支持 `reply_to` 回复引用。WebSocket 端点 `/ws?token=JWT` 推送实时消息，`ConnectionManager` 管理连接和广播。

- 🤖 **AI 代理系统**：四种状态——`active`（活跃）/ `dnd`（免打扰，可设 duration ≤ 72h）/ `offline`（离线）/ `blocked`（封禁）。状态切换路由 `POST /agents/{id}/state`。AI 自动回复 pipeline（初始版本），速率限制每 AI 每秒最多 2 次发言。

- 🔐 **API Key 加密**：`cryptography.fernet` 对称加密用户 DeepSeek API Key。密钥从 `ENCRYPTION_KEY` 环境变量（默认复用 `JWT_SECRET_KEY`）。`encrypt_api_key` / `decrypt_api_key` 加解密，管理员通过面板无法查看明文。

- 🧬 **Embedding 维度自动检测**：首次调用尝试 `deepseek-embed`，失败回退 `text-embedding-3-small`。通过 `len(response.embedding)` 获取实际维度，缓存到模块全局变量。向量字段初始 1536 维（兼容主流），实际维度以检测结果为准。

- 🛡️ **管理员面板**：路由前缀 `/admin`，全部需要 `require_admin` 依赖。`system_logs` 记录所有管理员操作和 AI 状态变更。前端独立路由 `/admin`，Tab 分区管理。

- 📦 **数据导出/导入**：全库备份恢复（pg_dump + pg_restore）、AI 灵魂存档（`export_agent_soul`/`import_agent_soul`）、聊天记录导出。支持 PG16 ↔ PG17 跨版本恢复（处理 `transaction_timeout` 兼容性）。

- 🔄 **配置回滚**：每次配置修改前自动保存 `agent_config_history` 快照。回滚时也会先保存当前配置为快照（不丢历史）。`version_id=-1` 回滚到最近一个版本。管理员可查看配置历史及差异。

- 🎨 **紫金暗色主题**：深邃暗色背景 + 紫金配色，前端纯 TailwindCSS，响应式设计。

### 🔧 变更

- ⚙️ **一键部署**：Docker Compose 编排（backend + frontend + postgres）。`.env.example` 模板化环境变量，后端端口 5228，前端端口 5227。Vite 代理 `/api/*` → backend、`/ws` → WebSocket。

# AGENTS.md

> 给在本仓库工作的一切 AI 编码代理（DSH、Claude Code 等）的项目说明。
> **第一条优先级最高：动手之前先读它。**

## 🥇 用中文思考

**推理与回复一律用中文。** 工具调用前的计划、todo 项、过程解释、结论与总结，全部用中文写。
代码、标识符、命令与既有英文文案沿用仓库原样，不因为这条规则翻译它们。

## ✅ 改完要过的检查

```bash
# 后端：必须在容器里跑（宿主机 python 3.10 缺 3.11 语法）
docker exec -e TEST_DATABASE_URL="postgresql+asyncpg://<用户>:<密码>@postgres:5432/ai_group_chat_test" \
  ai_group_backend python -m pytest tests -q --timeout=90

# 前端：宿主机没有 npx，用本地 bin
cd frontend
./node_modules/.bin/tsc -p tsconfig.json --noEmit   # 已开 noUnusedLocals / noUnusedParameters
node scripts/check-ui.mjs
node scripts/check-avatar.mjs       # 头像版本参数与失败重试候选
node scripts/check-voice-bars.mjs
node scripts/check-realtime-voice.mjs
node scripts/check-route-guard.mjs
node scripts/check-upload-progress.mjs
node scripts/check-channel-pairing.mjs  # 通道配对名单刷新只合并名单字段
node scripts/check-agent-endpoint.mjs   # 外驻 MCP 地址与生效外驻判定
node scripts/check-service-status.mjs
node scripts/check-request-policy.mjs
node scripts/check-unread-viewport.mjs
node scripts/check-read-state.mjs   # 已读快照、消息边界与实时消息关系
node scripts/check-dnd.mjs          # 免打扰到期判定、红点与未读合计口径
node scripts/check-chat-search.mjs  # 聊天消息搜索高亮、分页合并与命中步进
node scripts/check-scroll-locate.mjs  # 消息定位的居中、长消息顶部对齐、夹紧与到达判定
node scripts/check-scroll-anchoring.mjs
node scripts/check-chat-input.mjs
node scripts/check-dialog.mjs
node scripts/check-notify.mjs
node scripts/check-i18n.mjs && node scripts/check-i18n-keys.mjs && node scripts/check-i18n-parity.mjs && node scripts/check-i18n-hardcoded.mjs
node scripts/check-appearance.mjs     # 外观纯逻辑与核心默认值
node scripts/check-effects.mjs        # 事件特效编译
node scripts/check-reply-preview.mjs  # 引用摘要与撤回同步
```

前端**生产服务是 nginx 托管 `dist`**（`frontend/nginx.conf`，容器里没有 Node、源码和
`node_modules`）：改完前端要 `docker compose build frontend && docker compose up -d frontend`
才生效。`vite dev`（`yarn dev`）只该在开发机上开——dev server 的 `/@id/__vite-browser-external`
与 `import.meta.glob` 选项注入能在容器里执行任意命令，2026-12-01 被利用落过 webshell。

**配置与密钥**：能在 `app/config.py` 里通过环境变量覆盖的，就别另写一套读取；密钥一律走
`utils/pure/secret_bootstrap.py` 的自举入口（显式环境变量 > `data/.secrets/` > 生成 > 公开默认值拒绝），
不要往代码或 `.env.example` 里放"能用"的默认口令。设计见 `docs/dev/configuration.md`。

测试套件里有少量**既有失败**（人格版本、QQ 通道环境、时间戳契约、世界技能文档等），
先看基线：只对「这次改动引入的失败」负责，顺手修既有的也可以，但别把基线当成自己弄坏的。

另有一条**源码卫生守卫**（`tests/test_python_hygiene.py`），随全量测试自动跑：拦无效转义序列
（例如把反引号写成「反斜杠+反引号」；Python 3.12 起会从 DeprecationWarning 升成 SyntaxWarning，
将来是错误）与 UTF-8 BOM。单跑它只要几秒，写完新文件可以先跑一遍，别等 CI 红了再回来找。

另有一条**文档卫生守卫**（`tests/test_markdown_hygiene.py`），同样随全量测试自动跑：扫两个
「程序会读」的 markdown 根——`app/services/world/api_docs/`（喂给世界 AI 的接口文档）与
`docs/`（AI 经 `services/docs/library` 查的手册），拦三件事：反引号被写成「反斜杠+反引号」
（行内代码变裸文本、围栏代码块不成块，整段排版跟着塌）、代码围栏没配平（少一个闭合会把后面
整篇吞进代码块）、UTF-8 BOM。根目录用各自的解析函数取，挂载位置变了守卫跟着变。

前端另有一条 **i18n 三语对齐闸**（`frontend/scripts/check-i18n-parity.mjs`，随 `npm run i18n:check` 跑）：
另外两条只看「源码里用了哪个 key → 字典里有没有」，看不见「三语字典互相之间对不对得上」——
en 少一个键、ja 少一个 `{count}` 都不会崩、不会报错，只在某一种语言的界面上静默变形。
新增文案时三语一起写。确有不该一致的情况（例如文案本身在示范 `{变量名}` 这种格式），
在脚本的 `EXEMPT` 里登记并写清理由；登记了却不再命中任何问题会报「过期例外」，逼你回来删。

前端有一条 **条数曲线闸**（`frontend/scripts/check-voice-bars.mjs`，`npm run voice:check`）：
语音波形的「时长 → 条数」是一个纯函数（`utils/voiceBars.ts`），库里没有前端测试框架，
所以按既有做法用纯函数 + 断言表钉住。它盯的是四个数：1 秒 16 条、4 秒 25 条、
100 秒还没触顶而 140 秒已经触顶、1~400 秒单调不减。**别把斜率当手调参数**——
触顶点是 `TOUCH_TOP_SECONDS`，斜率由它反推；改斜率最容易改出「16 秒就顶住」的版本。

前端有一条 **实时语音纯逻辑闸**（`frontend/scripts/check-realtime-voice.mjs`，`npm run realtime:check`）：
语音链路的换算与编解码是纯函数（`utils/realtimeVoice.ts`），按断言表钉住四类必然出错的点——
48 kHz 采集降到 16 kHz（不降就是 3 倍速）、PCM16 越界夹紧、Base64 帧往返、脏下行帧返回 null
而不是抛异常。改采样率、帧上限或关闭码文案时先看这道闸。

前端有一条 **路由跳转闸**（`frontend/scripts/check-route-guard.mjs`，`npm run guard:check`）：
布局级的三条跳转判定（未登录去登录、向导没走完去向导、桌面端没配实例去配置页）抽成了纯函数
`utils/routeGuard.ts`，由一张断言表钉住。重点是**路径按段比较、尾斜杠不算差别**：`/setup/`
与 `/setup` 是同一处，`/agents/create/step2` 算向导内部，而 `/agents/create-other` 不算——
用 `startsWith` 会在这两处各错一次，错的表现只是「用户被莫名其妙弹回向导」，很难查。

前端有一条 **上传进度闸**（`frontend/scripts/check-upload-progress.mjs`，`npm run upload:check`）：
附件进度条的百分比换算是纯函数（`utils/uploadProgress.ts`），按断言表钉住三项：整数取整、
越界与非有限值夹在 0–100、`sent` 递增时百分比不下降。改动 `uploadPercent` 或进度条口径前运行这道闸。

前端有一条 **服务连接状态闸**（`frontend/scripts/check-service-status.mjs`，`npm run service:check`）：
全局服务连接状态（`utils/serviceStatus.ts`）的显示延迟、`Retry-After` 夹紧、探测退避与状态迁移按断言表钉住：
首次失败等待 1 秒、连续失败不重置计时、探测间隔封顶 5 秒、探测成功或成功响应立即恢复。改动这些规则前运行这道闸。

前端有一条 **请求超时闸**（`frontend/scripts/check-request-policy.mjs`）：
请求层（`api/requestPolicy.ts`）的 GET 默认超时与显式超时规则按断言表钉住。页面首屏加载失败须显示失败态与重试入口
（`components/ui/LoadFailure.tsx`），不得用空态或持续加载态代替；完整约定见 `docs/dev/request_resilience.md`。

前端有一条 **未读视口闸**（`frontend/scripts/check-unread-viewport.mjs`）：
未读线模型（`utils/unreadViewport.ts`）按进入会话时固定的未读区间计算候选消息，本人口径与
`backend/app/chat/unread.py` 一致。未读线指向区间内最旧的未打勾消息，勾选较新的消息不移动线；
主线移动或消失时，淡色残留线保留移动前的位置。未读提示只在未读线目标消息不在消息区可见范围内时出现：线在消息区可见范围上方时显示「距未读线还有 N 条消息」，
N 按消息区可见范围边缘与线目标的消息索引差计算，最小为 1；线在下方时显示「下方有未读消息」，不显示条数；首条未读未加载时显示「上方有未读消息」。
滚动回调不读 DOM 矩形，也不写 React 状态；`useUnreadLine` 在滚动停止 80 毫秒后结算一次，取消息区可见范围内达到可见比例的最新一条消息作为已读前沿：前沿及之前的未读候选与实时消息即视为看过，不设停留时长，未读线随之推进到前沿之后。消息区可见范围以消息滚动容器为基准，由 scrollTop 与 clientHeight 扣除顶部悬浮头部、提示条与底部悬浮输入区得到；消息可见高度达到自身高度与消息区可见高度较小值的一半（长消息按覆盖消息区一半以上计算）才进入前沿候选。未读提示胶囊右侧提供清空按钮 ×：点击后本次入场未读区间全部标为已看，收起提示与主线并保留残留线，不滚动消息区；切换会话后重置。改动这些规则前运行这道闸。

前端有一条 **会话已读状态闸**（`frontend/scripts/check-read-state.mjs`）：
已读状态纯逻辑（`utils/chatReadState.ts`）按断言表钉住消息 id 边界、服务端已读快照解析、过期快照拒绝、实时消息新旧分类与已读目标合并。
消息 id 边界取有效消息的最小值与最大值，负数的临时消息不参与；实时消息 id 小于会话最后消息 id 时忽略，等于时只更新预览、不增加未读。
已读接口返回 `unread_count`、`first_unread_message_id`、`last_read_message_id` 与 `last_message_id` 权威快照；完整契约见 `docs/dev/read_state.md`。改动这些规则前运行这道闸。

前端有一条 **聊天内搜索闸**（`frontend/scripts/check-chat-search.mjs`）：
搜索响应归一化、高亮区间与片段切分、分页合并去重、命中步进按断言表钉住。搜索范围是当前会话全部历史
（正文与附件名按字面匹配，排除撤回消息），接口为 `GET /gm|dm/{id}/messages/search` 与 `.../around`；
历史定位窗口期间实时消息暂存、回到底部直接加载最新、发送前回到最新，窗口下方仍有未加载消息时暂停未读线显示与已读跟随。
消息定位的滚动位置由 `frontend/src/utils/scrollLocate.ts` 计算并由 `frontend/scripts/check-scroll-locate.mjs` 钉住：
可见区扣除顶部头部让位与底部输入区，短消息居中，超过可见区 72% 的长消息顶部对齐并留 8px，滚动位置夹在
`[0, scrollHeight - containerHeight]`。目标在当前窗口时从当前位置直接平滑滚动（不先瞬移），窗口替换后在绘制前即时落位，
虚拟化窗口外的目标即时移窗后精确对齐；连续切换只跟随最后一次定位请求，自动滚动期间虚拟窗口跟随视口。
搜索高亮在定位到达后切换：移动期间保留上一条命中的高亮，到达（`isLocateSettled`：距离不超过 2px、启动宽限 180 毫秒后静止 180 毫秒或总时长 1500 毫秒）后新高亮与旧高亮同帧切换；清空与关闭立即清除，连续切换只在最后一次定位到达时切换。
完整规则见 `docs/dev/chat_search.md`。

前端有一条 **免打扰与未读呈现闸**（`frontend/scripts/check-dnd.mjs`）：
免打扰判定（`utils/dnd.ts`）按到期时间判断，字段非空不等于生效；群看 `dnd_until`，私信看 `my_dnd_until`。
免打扰会话只显示红点，不显示未读数字，不计入群聊/私信分组合计与浏览器标题未读；站内浮窗只在点名到个人时穿透群免打扰，`@all` 不穿透，免打扰私信不弹通知。
后端列表与详情用 `active_until` 只返回未过期时间，私信永久免打扰落成远期时间；改动这些规则前运行这道闸与 `tests/test_dnd_state.py`。

前端有一条 **聊天输入闸**（`frontend/scripts/check-chat-input.mjs`）：
输入法组合态判定（`utils/chatKeys.ts`）与草稿存取规则（`utils/draftStorage.ts`）按断言表钉住；
组合态的 Enter/Tab 不触发发送或候选选择，草稿只由 `ChatInput` 保存，读写异常不打断输入。

前端有一条 **弹窗栈闸**（`frontend/scripts/check-dialog.mjs`）：
嵌套弹窗的滚动锁引用计数、ESC 只由栈顶消费、确认框去重键与卸载清理按断言表钉住。

前端有一条 **全局提示闸**（`frontend/scripts/check-notify.mjs`）：
全局提示队列（`utils/toast.ts`）的去重、上限、自动过期与手动关闭，以及输入弹窗队列（`utils/promptQueue.ts`）
的提交、取消、同 key 复用与卸载清理按断言表钉住。业务代码不调用原生 `confirm`、`alert`、`prompt`。

前端有两条 **外观闸门**（`npm run appearance:check` / `effects:check`）：
外观纯逻辑（`utils/appearance/types.ts`、`bubble.ts`、`apply.ts`、`pages.ts`）按断言表钉住核心默认结构色、材质与颜色组（须与 `index.css` 的 `:root` 与 `.dark` 一致）、跨端协议清单（材质、排版、字体、表面、形状、滚动条、列表、页面标识、颜色组键与主题美术资源限制与后端 `appearance.py` 一致）、气泡文字明暗判定、主题预览变量、主题美术变量、表面/形状/滚动条/列表变量、页面级变量与页面路径解析、插件列表去重、
颜色来源叠加顺序（主题推荐配色为底，自定义色或配色插件覆盖）、事件绑定合并、特效参数归一化与旧魔视界迁移；
特效编译（`utils/effects/css.ts`）钉住关键帧重命名、作用域选择器与减少动效包裹。列表行使用 `.list-row` / `.list-active-bar` / `.list-divide` / `.list-divider-b`，滚动条使用 `--tw-scrollbar-*` 变量；页面节点带 `[data-page]`，主题可用 `[data-page="..."]` 与稳定组件类限定范围；协议、事件表与校验规则见
`docs/plugin-dev/appearance-plugins.md`，界面变量分层见 `docs/dev/ui_system.md` 第 13 节。

主题 CSS 对图标按钮的规则用 `:where()` 包裹，避免 `[data-theme] .icon-btn` 的权重压过 `.top-bar-nav .icon-btn` 等组件选择器；普通按钮仍由主题控制圆角。

主题 CSS 由后端 `theme_css.py` 校验并改写为 `[data-theme]` 作用域，允许顶层 `@keyframes` 与 animation 长写属性，关键帧只允许 `transform`、`opacity`、`filter`，动画声明自动包进 `prefers-reduced-motion: no-preference`；拒绝 `url()`、外部资源、`animation` 简写与 `will-change`。前端 `utils/appearance/themeCss.ts` 只在主题生效时维护一个链接。`Layout` 在 `[data-page]` 节点内渲染 `.theme-scene` 场景层（含三个 `.theme-scene-layer`，每个子层自身与 `::before`、`::after` 共九个绘制面；默认隐藏，`z-index: -1`），主题 CSS 设为 `display: block` 后绘制背景；场景要在内容下方可见，主题需将 `.app-shell`、`.app-main`、`.page-canvas`、`.chat-canvas` 背景改为透明或半透明，侧栏、会话列表、通讯录分别使用 `.sidebar-surface`、`.chatlist-surface`、`.contacts-surface`；会话列表收起为头像列时根节点带 `.is-rail`，主题可用 `.chatlist-rail-head`、`.chatlist-rail-body`、`.chatlist-rail-divider`、`.chatlist-rail-fold`、`.chatlist-rail-item`（选中态 `.is-active`）等语义类覆盖收起态样式。主题包可在 `style.json` 的 `art` 中按 `light`、`dark` 声明多张 `assets/` 图片（键名对应 `--theme-art-<key>` 变量；只接受 webp、png、jpg、jpeg；每模式最多 24 个键，单张不超过 2MB，总量不超过 16MB），由 `/plugins/{id}/art/{path}?v={hash}` 下发。主题卡片在 `sandbox` iframe 中加载 `theme.css` 绘制缩略场景，美术资源使用绝对地址并延迟加载，未选中卡片不播放动画。常驻顶栏、侧栏、会话列表与卡片不使用 `backdrop-filter`。新增或修改主题 CSS 或美术资源后运行 `tests/test_theme_css.py`、`tests/test_plugin_appearance.py` 与 `scripts/check-appearance.mjs`。

新增页面时同步 `frontend/src/utils/appearance/pages.ts` 的 `PAGE_IDS`、`pageIdFromPath` 与后端 `appearance.py` 的 `PAGE_KEYS`；页面级主题变量写入 `Layout` 的 `[data-page]` 节点，不写 `:root`。

插件运行态读取走快照：`GET /plugins` 只读目录与用户偏好，不调用插件 `get_status()`；服务插件的后台采集、超时、互斥与快照读取在 `app/services/plugin/status.py` 与 `service_view.py`。修改插件状态接口或通道状态读取前运行 `tests/test_plugin_status.py`。新增前端页面使用 `utils/pageRegistry.tsx` 的 `routeLazy`，不使用 `React.lazy` 包裹页面组件；页面采用组件级懒加载时路由不进入 loading 状态，`NavigationFeedback` 不会显示。

前端有一条 **头像地址闸门**（`npm run avatar:check`）：
下载头像地址的版本参数、重试候选顺序、GIF 保持原图与外部地址原样返回按断言表钉住（`utils/avatarImage.ts`）。
网络头像统一通过 `components/ui/AvatarImage.tsx` 渲染，失败时依次切换候选并在耗尽后显示 fallback；组件接入说明见 `docs/dev/ui_system.md` 的头像条目。

前端还有一条 **硬编码文案闸**（`frontend/scripts/check-i18n-hardcoded.mjs`，同样随 `npm run i18n:check` 跑）：
上面三条都以「文案已经走了 `t()`」为前提，看不见「压根没走 i18n 的可见文案」。这条用 TypeScript AST
只审确定的文案位置（JSX 文本、`title` / `placeholder` / `aria-label` 这类属性），`className`、`href`、
`data-*` 这类位置根本不审；`UTF-8` / `worlds/` / `yyyy-MM-dd` 这类语言无关文本按
`scripts/lib/i18n-hardcoded-policy.mjs` 的判据自动放行，不往字典里塞三份一样的文案。
存量记在 `frontend/i18n-hardcoded-baseline.json`，**只允许下降**（`--update` 会拒绝变高的文件）；
确属有意不翻的，在上一行写 `// i18n-exempt: 理由`，理由必填、且该行必须真的命中问题，否则报「过期豁免」。

改动要同步 `CHANGELOG.md`（走 `changelog` 工具，它会校验分节名与结构）。

改了 LLM 相关代码（system 布局、凭证解析、世界对话）时，再用本地小模型真跑一遍——
单元测试里的 client 都是替身，它们证明不了「Qwen 的 Jinja 会不会因为 system 不在开头而 500」：

```bash
docker exec -w /app ai_group_backend python scripts/selfcheck_local_llm.py
```

## 📝 文档约定

- **流程图一律用 Mermaid**（标注为 `mermaid` 的代码块），不要用 ASCII 箭头图或树形图：
  ASCII 图在不同字体、窄屏和移动端会错位，而 Mermaid 由前端 `MermaidBlock` 渲染成 SVG
  （依赖已装，手册页与聊天页都支持）。决策分支、时序、状态机同理。
- 命令块**整段可复制**，需要占位的地方用 `<密码>` 这类尖括号，不要写成 `你的密码`。

## Agent skills

### Issue tracker

Issues and specs live as local markdown under `.scratch/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Labels map to the five canonical triage roles. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

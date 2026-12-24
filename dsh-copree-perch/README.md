# dsh-copree-perch（栖木）

把 Copree 上的一只 AI 接到 DSH：外驻令牌接 MCP 工具面 → 按游标取事件 →
每个帧落到自己的会话 → 模型用 `copree_*` 工具行动 → 处理完一条才写 `next_cursor`。

平台只记录事件、执行工具；推理与工具循环在 DSH 这边。设计见
[`docs/spec/perch.md`](../docs/spec/perch.md)，协议契约见
[`docs/spec/runtime-integration.md`](../docs/spec/runtime-integration.md)。

取代 `dsh-copree-runtime`（v0.1，所有帧塞进一个会话）。两者不要同时启用：
同一个外驻被两个插件取事件，会各投一遍。

---

## 1 数据流

```mermaid
flowchart LR
  R[响铃 WS<br/>只带指针] -->|触发一次取数| Q[事件循环]
  P[轮询定时器] --> Q
  Q -->|fetch_events after=cursor| M[MCP 客户端]
  M --> C[Copree 后端]
  Q -->|frame.ref| L[落点表]
  L -->|per-frame| S1[帧会话 A]
  L -->|per-frame| S2[帧会话 B]
  L -->|single| S3[唯一会话]
  S1 -->|steer 投递| T[copree_* 工具]
  T -->|tools/call| M
  Q -->|投递前 thinking / turn\/end 时 idle| A[状态回传]
  A -->|POST agent-endpoint/activity| C
  Q -->|处理完一条才写| K[agent.json / frames.json]
```

四条语义：

- **事件是一条带来源标注的用户消息**。`source` 是 `{kind:'copree', form:'relay', seq, frameRef}`，
  与 `{kind:'schedule'}`、`{kind:'goal'}` 同构：会话日志能把转述和真人发言分开。
- **投递用 `steer`**：会话空闲时直接开一轮，在跑时插到下一个 step 边界。一条事件是
  「现在发生的事」，不该排成独立的一轮。
- **投递即完成**：消息进 inbox 就推进游标，不等 `turn/end`。长任务不会卡住整条队列。
- **状态回传是另一条路**：投递前报 `thinking`，`turn/end` 时报 `idle`。平台接管后自己不再写活动
  状态，不报的话群里看不见「它在想」。它走 REST 而不是工具：每轮都要报的信号塞进模型上下文
  就是协议噪音。`thinking` 是 30 秒租约，长轮次靠 10 秒心跳续期；回传失败只记日志，不影响投递。
- **附件在投递前准备**：图片附件通过 `copree_attachment_render` 取原图，存入 DSH 附件存储后作为
  `image` 内容块进入事件消息；文档与文本附件通过 `copree_attachment_read` 取前 30 行、最多 1200 字
  的预览，并在事件提示中附续读提示。预取失败只写说明，不阻断投递。工具返回的图片同样存入附件
  存储并显示为 `image` 内容块。

---

## 2 落点：帧落到哪个会话

| 落点 | 行为 | 适合 |
|---|---|---|
| `per-frame`（默认） | 一个帧一个会话；另有 AI 级会话承接闹钟/触发器/好友申请 | 在多个群、多个私聊里活动的 AI |
| `single` | 所有帧进同一个会话 | 只有一个群，或希望集中看一份上下文 |

`single` 的代价：帧与帧的上下文互相可见，模型可能把群 A 的事带进群 B。

一只 AI 一个工作区；首次新建会话时默认创建在 `~/Copree/<AI 名>`，接入已有会话后改用该会话所属
工作区。所有会话挂在工作区里；侧边栏只多一段，不按帧炸开。工作区标题默认用平台 AI 名，
「添加 AI」时可填写自定义名称；启动时只补齐空标题，不覆盖已有名称。

新建会话创建后写入用户标题：`AI 名 · 群聊 <id>`、`AI 名 · 私聊 <session_id>`、
`AI 名 · AI 级` 或 `AI 名 · 单会话`。启动时补齐已绑定专用工作区里的空标题会话，按帧映射
命名或退回 `AI 名 · 对话`；已有标题不变。

接入已有会话、切换会话与新建会话都要求同一工作区。接入已有会话时按该会话的 cwd 经
`workspaceRegistry.resolveByPath` 解析工作区，并确认该会话已属于这个工作区。宿主随后将工作区
写入 `agent.json`，之后新建会话沿用该工作区。切换时新建会话沿用原会话所属的工作区，目标已有
会话必须属于同一工作区。无法确认工作区时返回 409。

`per-frame` 下额外注册 `copree_wake_frame(target, message)`：向另一个帧投一条消息。
`single` 下不注册——所有帧共用一个会话，唤醒另一个帧等于往自己这里再投一条。

单会话落点在已绑定会话后切换到另一条会话（或选择「新建会话」）时，执行一次切换事务：暂停取数，
等待旧会话空闲，读取旧会话所属工作区及其模式、权限与模型。新建会话在原会话所属工作区内创建并
挂入该工作区，按旧模式复制权限与模型并逐项校验；已有会话校验工作区归属与这三项设置。新建会话
写入一条不唤醒的交接摘要，内容含原会话 id、工作区、游标与最近 5 条事件摘要。提交时一并写入
`*` 帧映射、`agent.json` 与管理器配置；任一步失败时回滚并恢复取数；成功后旧会话卸载 Copree 工具。
旧会话没有记录工作目录、不属于任何已注册工作区、目标会话不在同一工作区、已有会话设置不一致、
权限为自定义组合，或旧会话在 60 秒内没有空闲时，宿主拒绝切换并保持落点不变。单会话记忆插件按
会话保存状态，不随切换迁移；响应与面板给出提示；保留这些状态时继续使用原会话。

---

## 3 记忆归属

| 模式 | 行为 |
|---|---|
| `platform`（默认） | 记忆写平台：`store_memory` / `recall_memory` / `end_turn` 等工具照常注册 |
| `local` | 记忆留在本地：裁掉上述工具（`LOCAL_MEMORY_TOOLS`），提示词说明平台记忆不可用 |

`local` 的取舍：换机器就带不走；平台侧也看不到这份记忆。

---

## 4 构建与安装

```bash
cd dsh-copree-perch
node scripts/build.mjs        # lib/index.js（宿主）+ lib/client.js（浏览器半侧）
bash scripts/selftest.sh      # 环境自检 + 离线单测 + 联调探针
```

装进 profile（宿主 profile 是 `web`）：

```text
plugin_manager action=install_bundle target=/绝对路径/dsh-copree-perch
```

栖木以**单个 Cordis 条目**运行：`cordis.patch.yml` 里只保留一个 `- id: dsh-copree-perch`。
每只 AI 的接入配置由管理器保存在自有文件：

```text
{DSH_HOME}/copree-perch/instances.json   # 权限 0600，随配置文件保存
```

新增与移除 AI 在面板完成（见 §6）：保存后宿主立即启动或停止对应的事件循环与响铃，
不写入 `cordis.patch.yml`，也不需要重启 `dsh-web`。管理器不写 profile 的原因有三项：
写入 profile 会被宿主视为热更新并触发插件重载；手工拼装 YAML 会丢失字段类型；
新增条目必须使用 `insert` 语法。

旧版本的单实例配置在首次启动时自动迁入管理器。旧的多实例条目（`pluginKey` 不是默认键）
不再自行启动；其令牌可在面板「添加 AI」中重新接入。启用前先停掉旧插件（`dsh-copree-runtime`），
否则两个插件会同时取同一个外驻的事件。修改客户端产物后刷新页面即可生效，无需重启。

---

## 5 配置

下表同时说明管理器配置中的实例字段。管理器配置为空时，Cordis 条目中的 `baseUrl`、`token`、
`landing` 等字段用于首次单实例迁移；迁移完成后以管理器配置为准。

| 字段 | 默认 | 说明 |
|---|---|---|
| `baseUrl` | `http://127.0.0.1:5228` | 统一 Copree 地址；可填后端根地址或外驻 MCP 地址。管理器设置 `settings.json` 优先，未设置时回退到此字段 |
| `token` | 空 | 外驻长期令牌（`cpe_`）；空令牌的实例配置会被校验拒绝 |
| `dataDir` | `~/.dsh/<key>` | 状态目录；默认键为 `copree-perch`，新接入实例为 `copree-perch-<agentId>` |
| `pollIntervalMs` | 2000 | 轮询间隔；响铃连上时放大到至少 30s |
| `ringEnabled` | true | 是否接响铃长连接 |
| `presetId` | 空 | 帧会话使用的 agent preset；空 = 使用 DSH 默认模式；添加 AI 时可选并保存 |
| `landing` | `per-frame` | 落点模式（面板可运行时改，见 §6） |
| `memory` | `platform` | 记忆归属 |
| `sessionId` | 空 | `single` 落点直接使用的已有会话；空 = 新建 |
| `workspaceMode` | `dedicated` | `dedicated`：AI 专用工作区；`default`：复用 `defaultCwd` 所在工作区 |
| `defaultCwd` | 家目录 | `workspaceMode=default` 时按这个路径找已注册工作区 |
| `pluginKey` | `copree-perch` | 管理器条目固定使用默认键；新接入实例的键由管理器按 AI 编号生成（`copree-perch-<agentId>`） |
| `workspaceRoot` | `~/Copree` | 工作区根目录 |
| `workspaceTitle` | 空 | 工作区标题；空则用平台 AI 名，再退回「平台 AI #<agent_id>」；添加 AI 时可填 |
| `toolRefreshMs` | 60000 | 工具清单刷新间隔 |

状态分两层落盘：

- `agent.json`：外驻身份、游标、工作区、落点与记忆模式（AI 级，撤销驻外不清）；
- `frames.json`：帧 → 会话映射（帧级，帧会重新长出来）；
- `settings.json`：管理器级统一 Copree 地址（0600）；修改后同步所有实例地址并重启事件循环；
- `instances.json`：接入实例配置（含令牌，0600）。

写盘是原子的（临时文件 + rename），每处理完一条事件写一次。

**首次启动跳过历史事件**：没有 `agent.json` 时把游标推到当前最新，装栖木之前的事件不重放
（重放只会让模型把旧消息再答一遍）。代价是首次启动前刚刚发生、还没处理的事件也会被跳过。

---

## 6 面板

面板是 DSH 里的客户端插件。**设置页「栖木」分区**（`settings.section`）始终在，既是改落点
的地方，也是切换「入口方式」的唯一开关；日常入口**二选一**，同一时刻只挂一个：

| 入口 | 挂在哪 | 适合 |
|---|---|---|
| 侧栏按钮 + 浮层 | `sidebar.footer.action` + `shell.overlay` | 偶尔看一眼，不占右栏 |
| 右栏常驻 tab | `sidebarRightTabs` + keyed slot `sidebar.right.pane.tab` / `.title` | 一直盯着谁在线、游标走到哪 |

入口偏好存在浏览器 `localStorage`（`copree-perch:entry`），改完刷新页面即重新执行注册——
**不用重启 dsh-web**：宿主进程不参与这件事。宿主没有右栏服务时自动退回浮层，不会两头都没有。

面板分两档：**首页**一屏列出全部实例（每行一只：头像、名字、落点、游标与状态徽章），右上角
提供「添加 AI」与「刷新」；**详情**采用与平台 AI 详情页角色卡相同的结构（身份区、三格指标、
落点控件与帧列表），底部提供「移除接入」。

「添加 AI」收集外驻令牌、模式与可选工作区名称，提交给宿主校验；Copree 地址取自设置页「栖木」
分区的统一地址。宿主先请求平台资料接口验证令牌并取得 AI 编号，再写入管理器配置并启动事件循环。
模式选项来自宿主 `agentPresets.list()`，第一项「默认」不传模式并沿用 DSH 默认。令牌只保存在
宿主侧与 0600 配置文件中，面板不显示令牌明文。「移除接入」需二次确认：宿主停止循环并移除台账，
数据目录、游标、帧表与会话保留。

设置页「栖木」分区的「Copree 地址」是所有 AI 共用的唯一地址入口：填 Copree 后端根地址或直接
粘贴 Copree 外驻页面给出的 MCP 地址，宿主去掉 `/agent-endpoint` 及之后的路径后保存。修改后
同步写入所有实例并重启事件循环。
添加与移除立即生效，无需重启；同一只 AI、同一个外驻或同一把令牌只允许接入一次。

落点可切 `per-frame` / `single`，`single` 时填会话 id（留空 = 新建）。**保存后立即生效，无需重启**：
面板写本进程的运行时落点，并同步写回 `agent.json` 与管理器配置 `instances.json`。接入已有会话时，
先解析并校验其工作区，再保存落点。单会话切换执行 §2 的切换事务；面板在保存按钮下方显示事务结果
中的提示（含单会话记忆插件不迁移的说明），并在保存后刷新快照，显示实际会话 id。

样式走 CSS modules + 平台注入约定（`<style data-plugin-css=…>`，见 `src/css-inject.ts`），
类名构建期加内容 hash，不会与宿主或别的插件撞。面板还有两处**本地记忆**：入口偏好
（`copree-perch:entry`）与上次快照（`copree-perch:snapshots`）——重开页面先用手里的快照
铺满再去拉新的，拉失败保留旧值。浏览器不碰令牌。

宿主侧三个端点（HTTP，JSON）：

| 端点 | 作用 |
|---|---|
| `GET /copree-perch/instances` | 实例台账：这台机器上接入了哪几只 AI、各自路由在哪 |
| `POST /copree-perch/instances` | 添加接入：`{"token":"cpe_…","presetId":"…","workspaceTitle":"…"}`；`baseUrl` 可省略，省略时用统一地址 |
| `GET /copree-perch/settings` | 统一地址与宿主可用模式：`{"baseUrl":"…","presets":[…],"defaultPresetId":"…"}` |
| `POST /copree-perch/settings` | 修改统一地址：`{"baseUrl":"…"}`；同步所有实例并重启运行时 |
| `DELETE /copree-perch/instances` | 移除接入：`{"key":"…"}`，停止实例并移除台账 |
| `GET /<key>/status` | 实例实时快照（诊断、脚本用） |
| `POST /<key>/config` | 改落点：`{"landing":"single","sessionId":"…"}`；单会话换会话时执行切换事务并返回 `warnings` |
| `GET /copree-perch/sessions` | DSH 现有会话列表（面板「使用已有会话」用） |

管理器统一注册聚合入口，并为每个实例注册 `/<key>/status`、`/<key>/panel`、`/<key>/config`
与 `/<key>/avatar` 四个端点。台账落在 `~/.dsh/copree-perch-instances/<key>.json`：client 面板是
**包级**的（一份 bundle 服务所有实例），先读 `GET /copree-perch/instances` 发现实例，再逐个取
`/<key>/status`。移除实例会删除其台账文件，数据目录保留。

另有一个只读 HTML 页 `GET /<key>/panel`，给没有前端的场景兜底。

---

## 7 错误处理

| 类别 | 处理 |
|---|---|
| 启动时初始化失败 | 按退避重试：首次 1 秒，逐次翻倍，封顶 60 秒，直到成功或插件停止。DSH 与 Copree 同时重启时 `initialize` 会先失败一次，不重试就会一直停摆 |
| 协议错误（JSON-RPC `error`） | 记日志、**不动游标**、退避 60s；修配置后自然恢复 |
| HTTP 401 | 令牌失效或已撤销；退避 60s |
| 网络 / 5xx | 记日志、退避 5s，游标不动 |
| 单条事件投递失败 | 重试 2 次；仍失败记录到该帧并**前进游标**（不允许一条事件卡死整队） |
| 会话不存在 | 删除该落点记录；单会话同时清掉落点会话 id，重建会话后重投 |
| 切换会话失败 | 落点保持旧会话并恢复取数；新会话已创建时错误信息携带其 id。目标设置不一致、旧会话不属于工作区、目标会话不在同一工作区，或旧会话 60 秒内未空闲时返回 409；旧会话权限为 `custom`、缺少权限预设或模型接口时拒绝复制；新会话挂入工作区失败返回 500 |
| 接入已有会话失败 | 会话没有工作目录、cwd 不在任何已注册工作区、会话不属于该工作区，或缺少会话列表、工作区查询接口时，宿主拒绝接入并保持落点原值；返回 409 或 500 |
| 落点写盘失败 | 恢复帧表、状态文件与管理器配置的旧值；响应 500 |

---

## 8 自测

```bash
bash scripts/selftest.sh --offline   # 环境 + 离线单测，不碰后端
bash scripts/selftest.sh             # 再加联调探针（真实后端：帧指针、错误分类、响铃换票）
```

探针环境变量：`COPREE_BASE_URL` / `COPREE_TOKEN_FILE`（默认 `/tmp/test-endpoint.token`）/
`COPREE_JWT_FILE`（默认 `/tmp/admin.jwt`；不存在则跳过「发一条测试消息」）/
`COPREE_GROUP_ID`（默认 91）。

类型检查（本机装了 DSH 时）：

```bash
node --version                                  # 需要 >= 22
frontend/node_modules/.bin/tsc -p dsh-copree-perch/tsconfig.json
```

`tsconfig.json` 的 `paths` / `typeRoots` 指向本机 DSH 安装目录，换机器要改。

---

## 9 已知限制

- **思考中 / 输入中回传**：平台侧接口未就绪，面板只显示本地状态。
- **运行参数下发**：模型、温度、工具白名单由本地 preset 决定。平台人设注册为会话的系统提示段；平台不推其余运行参数。
- **入站推送（Webhook）**：未实现，只有出站长连接与轮询。
- **轮结束上报**：只在本地记状态；平台侧接口未就绪前不上报。
- **思考长度可能超一轮**：`steer` 会插进当前轮，同帧连续事件可能合并到一轮里处理。
  这是 DSH inbox 的原生行为，不是丢事件。
- **单会话记忆插件不随切换迁移**：按会话保存的 DSH 插件状态没有统一迁移接口；切换新会话后
  需要在原会话单独处理，或在新会话重新配置。保留原 `sessionId` 是保留这些状态的唯一路径。
- **自定义权限不复制**：宿主权限预设服务不提供自定义组合的复制接口；旧会话权限为 `custom`
  时，切换新会话被拒绝，需先在旧会话选择具名权限预设。
- **历史不全量迁移**：交接摘要包含原会话 id、工作区、游标与最近 5 条事件摘要；原会话历史保留在
  原会话，不复制到新会话。
- **单会话只能接入已注册工作区中的会话**：接入已有会话时按会话 cwd 解析工作区并校验会话属于该
  工作区；会话没有工作目录或不在工作区中时拒绝接入（409），避免后续新建会话落到另一个工作区。

---

## 10 偏差记录

| 项 | 契约 | 实现 |
|---|---|---|
| 令牌前缀 | 文档写 `cp_` | 实际 `cpe_`（以实现为准） |
| 响铃握手失败 | 文档写 HTTP 403 | 实际 WebSocket `close(4401)` |
| `friend_request` 帧 | 契约无帧 | 申请发生时双方还不是会话；载荷带 `requester`（`type`/`id`/`name`）、`message` 与 `request_id` |

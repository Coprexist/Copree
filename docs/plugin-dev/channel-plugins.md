# 写一个通道插件（把外部平台接到 Copree）

> 状态：外部身份层、出站出口、**通道自测**、**@ 提及出站翻译**、**撤回联动**均已实现（最近更新 v0.4.10，2026-09-26）；
> 消息 / 私信会话 / 群成员改为直接引用外部身份是下一阶段（见 §7）。
> 参考实现：`backend/plugins/qq-channel/`（官方 QQ 机器人，已在生产环境使用）。
> 代码位置：`app/models/external.py`、`app/services/channel/{identity,anchor}.py`（身份目录与锚点账号）、
> `app/services/plugin/channel.py`、`app/services/plugin/catalog.py`、
> `app/chat/{gm,dm,group_delivery,dm_delivery,sinks}.py`

## 目录

0. [职责划分](#0-职责划分)
1. [身份的两个范围](#1-身份的两个范围)
2. [声明：plugin.json 的 channel 块](#2-声明-plugin-json-的-channel-块)
3. [运行期：注册与放行](#3-运行期-注册与放行)
4. [消息进入 Copree 的路径（参考 QQ 插件实现）](#4-消息进入-copree-的路径-参考-qq-插件实现)
    - [4.1 出站出口：三条，按需注册](#4-1-出站出口-三条-按需注册)
    - [4.2 @ 提及：出站翻译与入站点名](#4-2-提及-出站翻译与入站点名)
    - [4.3 通道自测（可选，建议实现）](#4-3-通道自测-可选-建议实现)
    - [4.4 接入「接收所有消息」类全量事件（可选）](#4-4-接入-接收所有消息-类全量事件-可选)
    - [4.5 插件变更如何告知 AI（规范，待落地）](#4-5-插件变更如何告知-ai-规范-待落地)
    - [4.6 一个 Copree 群接入两台机器人（合并群规范）](#4-6-一个-copree-群接入两台机器人-合并群规范)
    - [4.7 协议端控制台：由协议端管理](#4-7-协议端控制台-由协议端管理)
    - [4.8 图片：入站落附件、出站发图片消息](#4-8-图片-入站落附件-出站发图片消息)
5. [信任边界](#5-信任边界)
6. [提交到社区市场](#6-提交到社区市场)
7. [下一阶段（尚未实现）](#7-下一阶段-尚未实现)

## 0. 职责划分

插件负责两件事：**与外部平台收发消息**、**上报凭据和状态**。
Copree 负责三件事：**外部用户的身份识别**、**是否放行**、**消息写入 AI 会话的路径**。

两者只通过一张表对接：`external_identities`（一行对应某个通道上的一个用户）。
该表归平台所有，由所有通道共用（QQ 官方、NapCat 及后续任何来源各对应一个 `kind`）。
每行关联平台侧的锚点账号、放行状态与跨应用认亲；插件卸载重装后，同一用户接回原账号依赖该表。
插件读写只经 `app/services/channel/{identity,anchor}.py`，不直接查表。

## 1. 身份的两个范围

| | 表 | 主体 | 判别式 |
| --- | --- | --- | --- |
| 本实例 | `users` | 真人（`human`）、AI（`ai`）、系统（`system`） | `sender_type` = human / ai / system |
| 非本实例 | `external_identities` | QQ 用户、联邦对端用户、后续接入平台的用户 | `sender_type` = external |

外部身份不建在 `users` 表中的原因如下（本层的设计前提）：

- `users.id` 不被外部身份消耗，用户序号不会因其他用户从 QQ 发消息而前移；
- 搜索用户、加好友、注册引导（`/auth/has-users` 与「首个注册用户即管理员」）与用户统计
  均无需逐个补充 `type` 判断；漏一处就会把外部用户当成真人；
- 新增来源只需新增一个 `kind`，无需改动 `users` 与统计。

`external_identities` 用三元组识别身份（唯一约束为这三列）：

| 列 | 含义 | QQ 示例 | 联邦示例 |
| --- | --- | --- | --- |
| `kind` | **来源类别**，插件在 manifest 中自行声明 | `qq` | `federation`（平台保留） |
| `owner_scope` | 该类别下的归属实例 | `agent-24` | 对端公网 ID |
| `origin` | 通道侧的稳定标识 | `openid` | 远端实体 ID |

另外两列：`display_name` / `avatar_url`（仅用于展示）、`bound_user_id`（外部用户在本实例
注册账号后绑定两边，未绑定时为 NULL）。

## 2. 声明：`plugin.json` 的 `channel` 块

```json
{
  "id": "qq-channel",
  "category": "service",
  "channel": {
    "kind": "qq",
    "label": "QQ",
    "label_en": "QQ",
    "label_ja": "QQ",
    "pairing": true,
    "supports_group": true,
    "supports_files": false
  }
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `kind` | 是 | 外部身份类别名。格式 `^[a-z][a-z0-9_-]{2,31}$`（小写，至少 3 位） |
| `label` | 是 | 界面展示名（中文）。**文案由插件自带**，不写入平台的 i18n 文件 |
| `label_en` / `label_ja` | 否 | 缺省回落到 `label` |
| `desc` / `desc_en` / `desc_ja` | 否 | 子项下方的说明；缺省回落到顶层 `description` |
| `pairing` | 否 | 是否使用配对制（陌生私聊先领取配对码）。通道卡片据此决定是否显示配对区 |
| `supports_group` | 否 | 是否支持群聊。卡片据此决定是否显示「消息落到哪个群」 |
| `supports_files` | 否 | **出站能否携带附件**（缺省 `true`，未声明视为支持）。声明为 `false` 的通道：给 AI 的通道规矩中增加「发不了文件」，`send_file` 的结果中明确说明「那边收不到」（附件仍落站内，避免 AI 误以为已发出）。该能力由插件实现，平台不设此限制；后续实现上传后将值改为 `true` |
| `guide` | 否 | 开通指引：`[{text, text_en?, text_ja?, url?}]`，仅在尚未配置时显示。申请页面链接属于插件自带内容，平台不代为记录 |
| `limits` | 否 | 能力与限制：`[{text, text_en?, text_ja?}]`，卡片上常驻显示（回复窗口、主动消息频控与群开关、封号风险等）。同样属于插件自带内容，平台不代为总结 |
| `icon`（顶层） | 否 | lucide 图标名，通道卡片与插件列表均使用该字段 |

卡片按 `config_schema` 渲染，插件遵守以下约定即无需修改平台代码：

1. 字段用 `title` / `description` 写中文文案；需要三语时补充 `title_en` / `title_ja`、
   `description_en` / `description_ja`。`secret: true` 渲染为密码框，且接口不回显。
2. `target_agent_id` 与 `target_agent` 由平台按路径上的 AI 自动填写（`managed: true`），插件不依赖用户手工填写。
   **识别身份只使用 `target_agent_id`**：`target_agent` 是名称，用户可随时修改（2026-11-02 线上事故：
   QQ 通道按名称在群中查找 AI，改名后 `start()` 失败，整条通道静默不启动），只能作为显示标签。
   插件未声明 `target_agent_id` 时平台不写入该字段（自带 schema 的第三方通道照旧），
   [target_agent.py](../../backend/app/services/plugin/target_agent.py) 是内置通道共用的解析入口。
   平台**托管**的字段统一用 `managed: true` + `default: <平台给的值>` 声明：卡片不显示，不计入「缺失项」，
   保存时由 `plugin/config.py` 的 `managed_values()` 覆盖写入（忽略客户端传入值）。
   NapCat 插件即为例：平台自带协议端（`NAPCAT_WS_URL` / `NAPCAT_TOKEN` 环境变量，见
   `docker-compose.yml` 的 `napcat` profile）时，地址与 token 不向用户展示；用户自带协议端时才显示这两个字段。
3. `copree_group_id`（消息落到哪个 Copree 群）与 `dm_policy`（私聊策略）是平台约定字段。
   使用这两个名称即自动获得「选群/新建群」与「四档策略」控件。
4. **枚举字段**：添加 `options: [{value, label, label_en?, label_ja?}]` 即渲染为下拉。
   配置中写**意图**（`plain` / `markdown`），不向用户暴露协议数字；QQ 通道即采用此方式。
5. **开关字段**：`type: "boolean"` 渲染为勾选框，值按字符串 `"true"`/`"false"` 存取
   （**独立维度**，与枚举字段互不影响，例如「正文格式」与「引用回复」）。

状态中可选上报两个键供卡片使用：`recent_groups`（`[{origin, last_at, count, allowed}]`，最近出现过的群）
与 `recent_field`（这些 `origin` 应写入的配置字段名）；`last_error` 在卡片上原样显示。

**托管运行期状态**（实例尚未创建时也需可查询）：`get_status()` 需要先有实例，而协议端的「扫码登录」
发生在实例配置之前。此类状态通过类方法 `ServicePlugin.hosted_status()` 上报，卡片从
`detail.hosted_endpoint` 读取，约定字段如下：

| 键 | 说明 |
| --- | --- |
| `held_by_platform` | 该服务由平台托管（卡片据此隐藏「自行部署协议端」的指引） |
| `logged_in` / `bot_name` | 登录状态与登录账号 |
| `qr_png` / `qr_at` | 未登录时的登录二维码（base64 PNG，几百字节）与生成时间 |

协议端的 **WebUI（6099）是管理员排障入口，不进入卡片**：它携带 token，等同于协议端的管理权限。
WebUI 默认只发布在宿主机上；远程访问需自行添加端口映射或使用 SSH 隧道。
AI 主人只需要卡片中的二维码，不需要任何网址。向用户提供带 token 的登录页既越权（协议端由全平台共用），
也常因未做端口映射而无法打开。

NapCat 插件即为此类实现：平台托管时从 `NAPCAT_CACHE` 读取 NapCat 写入的 `qrcode.png`，
卡片直接渲染二维码；用户无需了解 6099、WebUI 或 token。

规则：

1. **保留字**：`federation`（联邦为内置服务，不走插件）、`local`、`system`。
2. **唯一性由社区市场索引维护**：`community-market/index.json` 的条目需填写 `channel_kind`，
   CI（`tools/verify.py`）校验格式、保留字与全局重复，先到先得，命名冲突在 PR 阶段即失败。
   运行期仅作兜底：内置插件优先，第三方与已有类别冲突时**不静默覆盖**。
3. **`kind` 是稳定键**：插件改名、更换 label 或图标均不得修改 `kind`，否则历史外部身份将与当前 `kind` 不一致。
4. 插件**不自行传入 `kind`**：从 manifest 读取（见 §3），平台侧不另写常量。
5. 无需新增 `category`：`service` + `channel` 块即可，`channel` 是能力声明，不是插件分类。

## 3. 运行期：注册与放行

`app/services/channel/identity.py` 是这一层唯一的入口（键为上述三元组）。插件只调用该模块，
不直接查询 `external_identities`；表结构与放行状态机是平台契约，不属于某个插件的私有数据：

| 函数 | 用途 |
| --- | --- |
| `ensure(kind, owner_scope, origin, display_name, avatar_url)` | 读取该外部身份对应行，不存在则创建（状态 `pending`，暂不生成配对码）。每条消息调用一次，同时更新展示名与 `last_seen_at` |
| `status_of(...)` | 仅查询状态：`None`（陌生人）/ `pending` / `approved` / `blocked`。每条私聊都会调用，因此只查询一列 |
| `upsert_pending(...)` | 陌生人首次私聊：发放一个 6 位配对码；已有待审批记录复用同一配对码，不重复发送。`blocked` 用户不改变状态，也不发放配对码 |
| `approve(...)` / `set_status(...)` / `forget(...)` | 批准（按 id / origin / 配对码三种入口统一到同一处理）、拉黑与恢复、解除配对（删除行，恢复为陌生人身份） |

```python
from app.services.plugin import catalog

# 类别名来自本插件的 manifest，不写死在插件代码里
kind = catalog.channel_kind(self.id)      # QQ 插件里就写成 self.channel_kind（带缓存的属性）
await pairing.ensure(db, kind=kind, owner_scope=self.instance, origin=openid,
                     display_name=nickname, commit=False)
```

`owner_scope` 使用插件自身的实例标识（QQ 插件为 `agent-<agentId>`）：同一用户在其他
机器人实例下视为不同身份，配对互不影响。

## 4. 消息进入 Copree 的路径（参考 QQ 插件实现）

**群消息**（`backend/plugins/qq-channel/inbound.py` 的 `_handle_group_message` → `outbound.py` 的 `_deliver_to_group`）：

```python
message = await send_gm_message(db, group_id=落地群, sender_type="human",
                                sender_id=发消息的人, content=文本, via=kind)
await db.flush()
msg_data = await fanout_group_message(db, 落地群, message, 文本)
await db.commit()
wake_group_ai(落地群, message, 文本)      # 唤醒群里的 AI，和网页端完全同一条链路
await maybe_vectorize_group_message(db, 落地群, message)
```

- 必须使用**主站同一条投递链路**，不另写「给 AI 发消息」的实现；
- `via=kind` 使群内可识别消息来源通道（前端据此显示「来自 QQ」这类标识）；
- 出站：AI 的回复经 `app/chat/sinks.py` 的出口分发到插件（实现 sink）。

**私信**（`_deliver_to_dm`）：

```python
session = await get_or_create_dm_session(db, 发消息的人, AI 的用户 id)
payload = await send_dm_message(db, str(session["session_id"]), sender_id=发消息的人, content=文本)
await fanout_dm_message(session_id, payload, 发消息的人)
await db.commit()
wake_dm_ai(session_id, payload, sender_id=发消息的人, sender_type="human")
```

**计费**：外部通道会话统一记在 **AI 主人**名下（外部用户没有 Key 也没有额度，按「聊天者付费」必然解析为空 Key）。
落库时按现有判别（`users.origin_channel`）标注来源；外部身份层完全接入后改用外部身份本身判定。

**状态上报**：实现 `get_status()`，返回 `running` 与 `detail`（卡片渲染）；出错时写入 `self.last_error`，
该字段即用户看到的「最后一条错误」。

平台在后台采集或用户显式刷新时调用 `get_status()` 与 `hosted_status()`。`GET /me/agents/{id}/channels` 只读
`plugin_status_snapshots` 中的快照，不调用插件方法。通道卡片打开、切换与扫码等待期间调用
`POST /me/agents/{id}/channels/{plugin_id}/refresh-status` 采集当前通道；保存配置、启动与重新登录后平台在后台采集一次。
单次状态调用需要在超时上限（默认 3 秒）内返回；超时或异常时平台保留上一次成功的详情并记录错误。详见
[插件协议 v3](./plugin-protocol-v3.md) 第 15 节。

**落点规则只有一份**（`app/utils/pure/channel_landing.py`）：通道侧群落到哪个 Copree 群，
先查映射表（配置键 `group_map`，通道侧群标识 → Copree 群 id），不存在时落到实例默认落点
（`copree_group_id`）。插件决定落库目标与平台判断「该群是否接入通道」（`channel_rules`）均使用
`landing_group` / `serves_group`；两边各写一套会导致「消息落在这个群、平台却说这个群没接通道」。

**给 AI 的通道规矩分两段，插件作者需区分各自来源**：`channel_rules`（该群是否接入通道、各通道自己的
回复窗口与主动消息规则、撤回不同步、发不了文件等；具体规则由插件的 `channel.prompt_rules` 声明）只由
**插件声明与管理员在控制台的绑定**计算，进入**锁定前缀**；声明变化即前缀变化。
唯一随运行期变化、走**尾部读数**的是 `live_mention_rule`（「@其他成员会不会断在中间」，向存活实例的 `observed_full_mode` 查询）；
查询不到时说明两种情形，不猜测。

**通道侧的群名**（可选，但建议实现）：通道消息载荷通常只有群标识，没有群名。一个 AI 接入两个群时，
两个落点群默认同名，界面和 AI 只能通过 id 区分。提供查询接口的通道（QQ：`GET /v2/groups/{openid}/info`）
应**按天懒拉一次**（当天第一条群消息时查询，进程内缓存；群名是低频事实，每条消息都查会占用限流额度换取不变的结果），
然后：

- `get_status()["recent_groups"]` 携带 `name` / `member_num`，卡片据此显示真实群名；
- 提供 `facts_for_group(group_id)`，平台据此把群名与人数写入给 AI 的通道说明；
- 群名回写**仅在群设置中开启 `groups.name_from_channel` 的群上执行**：群名归用户所有，通道不能自行写入；
  平台在开关开启与 `create_landing_group`（未命名时）负责该字段。

### 4.1 出站出口：三条，按需注册

`app/chat/sinks.py` 是出口注册表。注册名使用 **`ServicePlugin.key`**（带实例），不使用插件 id；
两个实例同名会互相覆盖（2026-09 线上事故：第二个 QQ 通道覆盖第一个的出口，群内 AI 的回复被静默丢弃）。
`register_sink` 返回**句柄**，stop 时按句柄注销：

```python
self._sink_handle = register_sink(
    self.key, group=self._outbound_sink, dm=self._dm_outbound_sink, revoke=self._revoke_sink
)
```

| 出口 | 签名 | 调用时机 |
| --- | --- | --- |
| `group` | `async (db, group_id, message, source)` | 绑定群中产生一条消息 |
| `dm` | `async (db, session_id, msg)` | 该 AI 的私信中产生一条消息 |
| `revoke` | `async (db, group_id, message) -> dict \| None` | 有用户撤回消息，请求通道同步撤回 |

三条约定的行为差异如下：

- `group` / `dm` 是**即发即忘**：必须用 `asyncio.create_task` 发送，不等待 HTTP 往返
  （它们在 commit 之前调用，等待一次往返会拖慢「发消息」本身）；
- `revoke` 相反：注册表会 `await` 每个出口的返回值，调用方据此向用户如实告知通道侧是否撤回。
  返回 `{"channel": <通道名>, "ok": bool, "reason": str?}`；**返回 `None` 表示该消息不归此出口处理**（不进入结果）；
  抛出异常时记为 `ok: False`，并写明原因。

**一个 Copree 群被多个实例接入时的回复归属**：会话标识由**入站方**写入消息行
（`messages.channel_origin`，写法 `<通道>:<实例>:<通道侧会话>`，即「哪个实例的哪条会话」）；
出口先查消息自身行，再沿 `reply_to` 向上查找一层。

但「会话归属」只是**第二**判据，「发言者归属」才是第一判据：用户消息到达时仅先到的实例落库
（见 §4.6），另一个 AI 回复它时会话标识指向其他实例；若只按会话判断，B 机器人会用自己的
身份发出 A 的 AI 的发言。因此：

1. **作者有主**（该消息由某台实例绑定的 AI 发出）→ 只由该实例发送；判据只看该实例是否仍在运行，
   不看它是否接入该群、是否有被动凭据；
2. 作者不归属任何实例（群内其他 AI 发起的话题）→ 按「会话归属 → 有可用被动凭据 → 实例名」
   执行确定性选举，每台实例各自计算得到同一结果（实例都在同一进程内，无需跨进程账本）。

**一条消息只由一个出口发出**，因此两步都必须是确定性的：选出的实例没有被动凭据时不发送
（避免「B 群的消息回进 A 群」与「冒名发话」），改由该实例留痕提示，见 §4.6。
`channel_origin` 与 `channel_msg_id`/`channel_ref_idx` 属同一组字段：平台只存储不使用，由通道自行解释。

**但这些标识按实例隔离**：同一个群、同一条消息在每台机器人上的 `openid`、`msg_id`、
REFIDX 均不同。消息行上该列只能表达「先到的实例」；多实例共用一条站内消息时，
每台实例的标识需另存（QQ 通道存于 `message_channel_refs`，键为 `(message_id, instance, conversation)`）。
引用与撤回只取发送方自身那一份，取不到时不执行。
模型与不变量见 [通道标识与多实例身份](../dev/channel_identity.md)。

### 4.2 @ 提及：出站翻译与入站点名

平台内统一使用 `<@!users.id>`（见 [@ 提及统一用 id](../dev/mention_ids.md)）。插件需要完成两件事：

1. **出站翻译**：把 `<@!id>` 转换为通道侧写法（QQ 官方 `<@!openid>`、NapCat `[CQ:at,qq=…]`）。
   用 `app/services/channel/identity.py` 的 `contacts(db, kind=…, owner_scope=…)` 读取
   「该通道上已识别的本地账号 → 通道标识」映射；**无法识别的标识退化为 `@名字`**（令牌原样发出只会显示为乱码）。
   查库放在后台发送任务中，避免拖慢发消息。
   两条平台差异（QQ 官方实测）：**消息类型决定是否支持内联 @**（Markdown 支持、纯文本不支持，后者退化为名字）；
   **只有 @ 事件发来的消息，腾讯才自带 @对方**（此时需去掉正文开头对同一人的 @，避免重复 @）。
   细节见 [@ 提及统一用 id](../dev/mention_ids.md)。
2. **入站点名**：外部平台中 @机器人 等同于 Copree 中 @该 AI。在正文前拼接
   `text.mention_token(self._target_user_id)`（无法读取 user_id 时退回 `@名字`），
   使群自身的唤醒规则照常生效。

锚点邮箱的拼接只有一处：`app/services/channel/anchor.py` 的 `anchor_email(kind, origin)`（建号与反查均使用它）。

### 4.3 通道自测（可选，建议实现）

```python
class MyChannelPlugin(ServicePlugin):
    self_testable = True          # 卡片据此决定画不画「通道自测」按钮

    async def self_test(self) -> dict:
        # 在**真实出口**上发一条测试消息，把通道侧原始响应带回来
        ...
```

- 默认实现返回 `None`，表示该通道没有可自测出口，卡片不绘制按钮（NapCat 当前实现如此）；
- 必须复用**真实发送消息的路径**：另写一套「测试专用发送」等于测试一条假链路；
- 失败时不要向用户抛出堆栈：建议返回 `{"sent": False, "reason": "…"}`（卡片原样显示）；
- 该端点**在服务进程内**执行，可访问内存中的路由与会话凭据（被动回复窗口、协议端连接）；
  这也是它不能在插件配置接口中实现的原因。

### 4.4 接入「接收所有消息」类全量事件（可选）

部分平台支持「群里每条消息都推送」（QQ 官方为 `GROUP_MESSAGE_CREATE`，需群主在群设置中开启）。接入时需注意四条：

1. **每条消息都进 Copree，仅点名机器人的消息追加唤醒令牌**：全量事件中平台提供 `mentions`，
   每项带 `bot` / `is_you` 两个标记；**只有 `is_you` 表示「这条指向当前机器人」**，`bot` 只表示「被点的是某个机器人」
   （群内有两个机器人时，@ 另一个机器人同样带 `bot: true`；2026-10-05 真机载荷
   `{"bot": true, "is_you": false, "username": "某成员"}` 被旧判据误判为「当前机器人被 @」，导致 B 机器人替 A 回答）；
   优先用 `is_you` 判断消息是否点到机器人，无法读取时退回按名字判断（`@名字` 全字匹配）；
   正文中的原始提及为 `<@openid>`（没有 `!`），按 `mentions` 中的 origin 移除；
   三种身份分别处理（2026-10-31 真机定稿）：
   ① `is_you: true` 表示该消息点到**当前机器人**，直接用 `self._target_user_id` 补令牌（不依赖名字，也不能假定「唤醒令牌会自动补齐」；全量事件中没有该步骤，跳过即丢失「点到当前机器人」）；
   ② 另一台机器人按 **agent 名**匹配其真实账号；
   ③ 无法识别的身份按外部成员创建锚点。合并为一条消息时，本条事件点到的 AI 令牌需补回合并后的消息行，
   否则被 @ 的机器人看到的是其他实例渲染的正文（细节见 [通道标识与多实例身份](../dev/channel_identity.md) §4）；
2. **按消息 id 去重**：同一条消息在 @ 模式与全量模式下各到达一次，共用同一张去重表；
3. **正文更完整的一方保留**：后到的事件正文更长时，补全库中的正文
   （@ 模式的正文可能在 @ 其他成员处被截断；账本中已写入的条目不改，保持 append-only）；
4. **开关变化需告知 AI**：该开关没有通知，只能根据事件类型判断（`GROUP_MESSAGE_CREATE` = 输入全量消息、
   `GROUP_AT_MESSAGE_CREATE` = 仅输入点名消息）。需要完成两件事：① 平台注入的通道说明按当前模式选择文案
   （无法观测时两种都说明，不猜测）；② 模式**翻转**时向 AI 的账本追加一条 `notice`，幂等以账本为准
   （重启不丢失、不重复投递）。细节见 [@ 提及统一用 id](../dev/mention_ids.md)。

### 4.5 插件变更如何告知 AI（规范，待落地）

插件改动大多作用于 AI 的**环境**：该群是否接入通道、群名 / 群简介变化、插件提供的能力清单变化。
这些内容进入 AI 的前缀，因此**不能直接修改**；直接修改会使每轮请求的前缀缓存整体失效。

**现状**：这些改动尚无「通知 AI」步骤，平台按需实时读取，不主动告知 AI。

**目标规范**（与全平台一致）：按三步执行——锁定态只记录**一条通知**，解锁点（compact / clear）才更新前缀字节。
判断「是否需要通知」有三种方法，**三选一**，均只输出一个布尔值：

| 方法 | 布尔值来源 | 通知内容 | 代价 |
|---|---|---|---|
| 版本式 | `known < latest` | 变更前后内容（增量 changelog） | 需要版本链 |
| 快照比较式 | 现值 != 上次已告知值 | 现值 | 每个字段保留一份上次已告知值 |
| 脏位式 | 一个「是否待通知」的布尔 | 现值 | 必须唯一写入口，漏置即静默失真 |

选择方式：

- 值频繁抖动（接入后断开、断开后重新接入）→ **快照比较式**：中间变化被折叠，对 AI 而言视为「未变化」，不发送通知；
- 值不便比较，或改动处已知发生修改 → **脏位式**：置脏，投递后清除；
- 需要说明「从什么变成什么」，或旧版本需保留给锁定态会话继续读取 → **版本式**。

实现约束：

1. **唯一写入口**：环境只能由一个位置修改，修改时同时置脏或写入新版本。分散修改时漏一处即造成**静默失真**，
   即 AI 认知的环境与实际不符，后果比不通知更严重。
2. **快照 / 脏标记挂在会话帧上**，不挂在 agent 全局：A 群的变化不能通知到 B 群。
3. **通知写成账本条目**（紧跟历史，不进入静态前缀），投递与清脏在同一事务内完成。
4. **通知走公共接口，不自行拼接条目**：默认使用一步入口
   `await api.notify_agent(agent_id, text, context=ctx, ref=…, transient=…)`，由它创建会话、查询 agent、
   拼接会话键并提交，返回 `True` 表示已写入（插件据此决定是否推进游标）。
   已持有 `db` 且需与自身写入处于同一事务时，才退回 `api.report_notice(db, agent, context_ref, text, ref=…, transient=…)`（只写不提交）。
   插件只需说明「哪段会话、说了什么、是否只投递一次」。`transient=True` 表示「已读才能删」：平台在请求实际发出
   （LLM 响应返回）时标记 `seen`，解锁重写时仅保留已见条目，未投出的条目原样移入新账本（不会在 AI 看到之前被压掉）；
   `transient=False` 为原样保留（如 QQ 通道模式通知，幂等锚点写在 `ref` 上）。`flags` 为平台语义位，插件不操作；
   这也是 JS 插件唯一可行的路径（JS 插件在子进程内无法访问账本）。信任模型见[插件协议 v2 §11](./plugin-protocol-v2.md)。

作用域可填具体会话（帧）或会话焦段；**留空 = 仅当前会话**，全局必须显式指定「所有聊天」。

插件侧只需实现 `environment()`，且必须是**纯读内存的映射**（不新增网络往返）：远程拉取
发生在通道自身的时机（收到消息、用户手动同步），该接口只将已有事实交给平台。

**手动同步自动生效**：按 QQ 的 `refresh_group_facts` 方式更新插件缓存后，下一轮
`environment()` 读取新值，平台判定为一次环境变更并通知 AI；无需为「刷新后如何通知」另行接线。

机制细节见[能力懒加载](../dev/capability_lazy_loading.md)与[帧、锁与重建点](../dev/frame_lifecycle.md)。

### 4.6 一个 Copree 群接入两台机器人（合并群规范）

将两台机器人拉入同一个外部群并让它们接入同一个 Copree 群是常见用法。此时每台都会收到同一条外部消息，
也都能看到群内所有 AI 的发言，因此三件事必须固定规范，否则会出现**重复**（同一句话两条）、
**冒名**（A 的发言挂在 B 名下）、**多出成员**（影子账号）。

#### 一、入站只落一条

两台实例渲染出的字节**不同**：被 @ 的实例补齐自己的唤醒令牌，正文中被 @ 的成员各自解析为该通道下的 id。
因此匹配依据是「用户原话」：移除 `<@!id>` 令牌、归一空白后逐字比较，并需满足最小长度、时间窗与 union 冲突校验（`_twin_message` / `_same_channel_text`）。
匹配成功后第二台不创建新消息，只把**自身一侧的身份**绑定到已落库账号上（`_adopt_twin`），
同一用户在两台机器人下仍只有一个本地账号。

两条配套约束，缺任何一条都会导致匹配失效：

- **匹配结果优先于 openid 锚点**：`external_identities.user_id` 是「该地址 = 哪个本地账号」的唯一记录。
  `ensure_channel_user` 先读取该字段，未绑定时才按 `{openid}@{kind}.bridge` 建号；
  若先建号再查询身份，会在下一条消息把绑定覆盖回各自的锚点账号（2026-10-18 真机：群 #77 中
  同一个 AN 成为 #92 与 #161 两个成员）。
- **两边都已建号时并入较早的账号**：匹配只改绑定不并账号，后建的「空壳」会留在群中成为正主。
  `_adopt_twin` 因此取 `min(两边账号 id)` 作为正主，另一个交给 `merge_channel_accounts`
  （迁移消息、群成员、静音、私信会话与身份行，最后删除空壳；真人账号一律不合并）。
- **同一句串行入库**：匹配是「先查后写」，两台并行时无法看到对方尚未提交的记录。
  落库前按「移除令牌后的正文」取得事务级咨询锁（`_serialize_same_text`），后到的实例等待其提交后再查询，
  从而保证同一句只落一条。

#### 二、出站只由一台发送，且优先判断作者

会话标识（`channel_origin`）只决定「这条回复对应哪条会话」，不决定「这句话是谁说的」：用户消息只由先到的
实例落库，另一个 AI 回复它时会话标识指向**其他**实例。判据（`_carrier`）按以下优先级确定：

1. **作者有主**：该消息由某台实例绑定的 AI 发出 → 只由该实例发送。判据只看该实例是否仍在运行，
   不看它是否接入该群、是否有被动凭据；已停止的实例无法发送，不应阻塞后续实例；同一个 AI 被两台实例接入
   （配置允许）时按会话归属判定。
2. 作者不归属任何实例（群内其他 AI 发起的话题）→ 按「会话归属 → 有可用被动凭据 → 实例名」
   执行确定性选举，每台实例各自计算得到同一结果。

#### 三、@ 到另一个机器人：识别本群该 AI 的真实账号

外部平台按 appid 发放 openid（QQ 官方如此），A 侧事件中「被 @ 的机器人」与它在 Copree 中的
账号无法直接对应。若按「当外部成员创建锚点」处理，群内会多出一个影子账号，AI 看到的 @ 指向错误 id；
真机中被 @ 的实例自身也不识别该 id。因此匹配需**同时满足两个条件**：

- 昵称与成员名**完全一致**，名单来自同一入口（`chat.gm.resolve_member_ids`，与正文 `@名字` 归一化保持一致）；
- 且该同名成员**本身是 AI 账号**（`group_members.member_type = "ai"`）：重名情况常见，只看名字会把 @ 指向同名真人。

**无法识别时不否决**：回落到「当外部成员创建锚点账号」路径，真实小号接入的机器人与其他平台的机器人都仍能看到 @ 的对象；
`mentions` 未提供 `is_you`（平台未表态）时只移除不补令牌，宁可缺失点名也不凭空创建账号。

#### 四、发送失败需留痕且控制通知频率

会话可识别、但**无法确定目标 QQ 群**（刚重启且 `group_map` 没有唯一指向这个 Copree 群的 QQ 群，或
多个 QQ 群共用一个落点群）时，不静默丢弃，也不换实例顶替发送：写一行日志，并通过系统会话私信通知
AI 主人「在对应 QQ 群里发一条消息，或在通道配置里设置 `group_map`」（群消息表只接受 `human`/`ai`，
插入「系统」消息会被约束拒绝，冒充用户发言又会惊动群内 AI）。同一目标的提示按**指数回避**：
5 分钟起逐次翻倍，封顶 5 天一条；实际发送成功后清零，下次失败从 5 分钟重新起算
（`_report_unreachable`、`UNREACHABLE_NOTICE_BASE` / `UNREACHABLE_NOTICE_MAX`）。

### 4.7 协议端控制台：由协议端管理

部分通道自带运维控制台（NapCat 的 WebUI 可切换账号、修改 WS、安装插件）。**控制台归协议端所有**：端口、
域名、登录方式、是否暴露到公网均由协议端与部署方决定。平台只保留最小职责：**后端能够访问控制台**，
即设置中的「协议端 WebUI 地址」（`webui_url`，通常为容器内网地址 `http://napcat:6099`），
扫码登录、登录状态查询、一键拉起均经由此地址。

因此通道插件**不需要**任何 `panel_*` 钩子，平台也**不提供**「打开控制台」入口：

- **不反代**：将路由基路径硬编码在构建产物中的前端（NapCat 的 `basename="/webui/"`）挂载到子路径下会白屏。
  绕过该限制有两条路径，均不可取：修改上游 JS 常量为对上游产物打补丁（上游更换打包方式后静默失效）；
  每实例分配子域则要求部署方具备泛域名与泛证书，并将单入口拆分为多入口。
- **不代管凭据**：控制台 token 可修改协议端的全部配置，保存在协议端自身的 `webui.json` 中
  比由平台保管并代为打开更安全；平台前端暴露到公网时，该链路不应随之暴露。
- **不占用平台端口**：避免将「平台如何发布」与「协议端如何暴露」两件事耦合。

AI 主人打开控制台时，直接在浏览器访问该地址并使用协议端自身口令登录。暴露到公网属于**部署层**事项
（宿主反代按路径或子域分流 + HTTPS + 来源限制），仓库无需改动；完成后也无需修改通道设置。

> 历史：平台曾实现两代入口：通用反代 `/channels/<plugin>/panel/<instance>/…`（票据换 cookie、
> 文本改写、`panel_rewrite` 补前缀）与「直连地址」（`panel_login_url` 返回 `{对外地址}/webui/?token=…`）。
> 前者仅在「控制台前端能在子路径下工作」时成立，后者等于平台替协议端维护对外地址；两者均已下线，
> 前端的 `panel_*` 钩子与 `webui_public_url` 配置项同时移除。

### 4.8 图片：入站落附件、出站发图片消息

平台对附件的契约是：**附件格式为 `[{file_id, path, name, size, mime_type}]`**；入站传入
`send_gm_message / send_dm_message(attachments=…)`，出站从消息的 `attachments` 读取。
通道插件负责「通道侧如何接收与发送」，两段逻辑都不写入平台：

- **入站**：先下载事件中的图片，再调用 `file_service.upload_file`（落盘到 `attachments/<通道>/`），
  将 `file_id` 写入 attachments。只写正文中的 `[图片]` 占位会导致 AI 无法看到图片；
  多模态上下文仅读取 `messages.attachments`（见 `app/utils/multimodal.py`）。下载失败时降级处理：
  保留占位，消息照常落库。
- **出站**：从消息的 attachments 中取图片，先发文本、再发图片。平台不限定通道的发送方式。

QQ 官方通道的具体约定（可直接复用，见 `backend/plugins/qq-channel/media.py`）：

```
POST /v2/groups/{group_openid}/files   （私聊是 /v2/users/{openid}/files）
     {file_type: 1图片 2视频 3语音 4文件, srv_send_msg: false, file_data: base64, file_name?}
  →  {file_info, file_uuid, ttl}
POST /v2/groups/{group_openid}/messages
     {msg_type: 7, media: {file_info}, msg_id?, msg_seq?}     # 图片消息
```

两点说明：**不使用 Markdown 内嵌图（`![](url)`）代替图片消息**：它要求机器人具备 MD 权限且客户端能渲染 MD，
部分 QQ 客户端不显示；`msg_type=7` 是普通消息类型，纯文本模式同样可发送。**图片同样占用
被动回复额度**（群一条消息最多 5 次、群主或管理员 50 次；私聊 4 次），「两句文字 + 一张图」即占用
3 次；主动模式下每个附件各占一条主动消息（计入每群 24 小时 1000 条）。额度不足或发送失败时如实
记录未发送的图片，不将整条回复判定为失败。单次上传上限 20MB（base64 后 ×4/3，插件内按 15MB 限制）；
`file_info` 带 ttl，同一份内容在同一会话中可复用，不重复上传。

**发送失败需告知 AI 本身，而非仅通知主人**：AI 的上下文只包含账本（`app/services/history`），
写入主人私信的内容 AI 不可见。失败时调用 `history_service.append(db, agent_id, context_ref(...), [{"kind": "note",
"actor": "system", "content": …}])` 记录系统便签，AI 下一轮即可获知「该句或该图片未送达 QQ」，不会当作已发送。
整条未发出与「文字已到、图片未到」需分开表述：后者仅说明图片未到，避免 AI 误以为整句丢失。

**AI 需要「留住」该图片时使用平台工具 `file_fetch`**（`app/tools/file_operations/file_fetch.py`）：
通道无关，群聊与私信均可接收，支持任意文件类型；底层 `file_service.ai_fetch_attachment` 将同一份
物理文件**硬链接**到 `agents/{id}/inbox/`（不复制字节），原件仍归发送者。权限判定使用
`check_file_access` 中「附在可见消息上」的兜底规则；该规则需识别 AI 的两层身份：入参为
`agents.id`，群成员表与私信参与方记录的是其虚拟账号 `users.id`。

语音（需转 silk）、视频（需转码）、普通文件（需携带 `file_name`）三条尚未实现，通道侧正文仍为
`[语音]`/`[文件]` 占位；账本中另由「语音段 / 文件段」说明携带内容，两层互不替代。

## 5. 信任边界

- 插件与后端**同进程**：可执行任意 Python，能导入任意模块、取得 DB session。
  因此「`kind` 不得随意填写」这类校验**只用于防止误填与重名，不能防止恶意行为**；防止恶意行为需先实现插件沙箱，属于另一项工作。
- 凭据一律走 `config_schema` 中 `secret: true` 的字段：加密落库、接口只返回是否已填写、不写入日志。
- 外部身份**不记账、不挂记忆、不占用 `users.id`**。

## 6. 提交到社区市场

1. 打包 zip（`plugin.json` 位于包根或一层目录内），计算 sha256；
2. 在 `community-market/index.json` 添加条目，通道插件**必须**填写 `channel_kind`，且与包内
   `channel.kind` 一致（不一致时 CI 直接失败）；
3. 三层信任：**内置**（随产品发布）/ **已验证**（经审核，带 `reviewed_by`+`reviewed_at`）/
   **社区**（仅通过 CI）。

## 7. 下一阶段（尚未实现）

消息表、私信会话表、群成员表仍以 `users.id` 为锚点，因此外部身份**同时**对应一个
`type='external'` 的过渡锚点账号。后续按顺序完成以下事项：

1. `messages.sender_type` 增加 `external`，`group_members.member_type` 增加 `external`
   （两处均无外键约束，改动成本小）；
2. `dm_sessions` / `dm_messages` 增加判别列（存在真实外键，是唯一的结构性改动）；
3. 数据迁移完成后删除锚点账号，`users` 表仅保留本实例的真人 + AI。

联邦同样使用该表：联邦为内置服务，使用保留 `kind` `federation`，不走插件机制。

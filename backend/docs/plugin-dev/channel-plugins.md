# 写一个通道插件（把外部平台接到 Copree）

> 状态：外部身份层、出站出口、**通道自测**、**@ 提及出站翻译**、**撤回联动**均已实现（最近更新 v0.4.10，2026-09-26）；
> 消息 / 私信会话 / 群成员改为直接引用外部身份是下一阶段（见 §7）。
> 参考实现：`backend/plugins/qq-channel/`（官方 QQ 机器人，生产在用）。
> 相关代码：`app/models/external.py`、`app/services/channel/{identity,anchor}.py`（身份目录与锚点账号）、
> `app/services/plugin/channel.py`、`app/services/plugin/catalog.py`、
> `app/chat/{gm,dm,group_delivery,dm_delivery,sinks}.py`

## 0. 职责怎么分

插件只管两件事：**跟外部平台收发消息**、**把凭据和状态报上来**。
Copree 管三件事：**这个外部的人是谁**、**放不放行**、**消息怎么进 AI**。

两者对接的地方只有一张表：`external_identities`（一行 = 某个通道上的某个人）。
这张表归平台、且是所有通道共用的一张（QQ 官方 / NapCat / 以后任何来源各是一个 `kind`）：
一行还挂着平台侧的锚点账号、放行状态与跨应用认亲，插件卸载重装之后同一个人接回原账号
靠的就是它。插件读写只经 `app/services/channel/{identity,anchor}.py`，不直接查表。

## 1. 身份分两个世界

| | 表 | 谁 | 判别式 |
| --- | --- | --- | --- |
| 本实例 | `users` | 真人（`human`）、AI（`ai`）、系统（`system`） | `sender_type` = human / ai / system |
| 非本实例 | `external_identities` | QQ 上的人、联邦对端的人、以后任何平台的人 | `sender_type` = external |

为什么外部身份不建在 `users` 里（这是本层的设计前提，别绕开）：

- `users.id` 不被外部身份消耗，用户序号不会因为别人从 QQ 说了一句话就往前跳；
- 搜人、加好友、注册引导（`/auth/has-users` 与「首个注册用户即管理员」）、用户统计
  都不必逐个打 `type` 补丁 —— 漏一处就会把外部的人当成真人；
- 加一个新来源只是加一个 `kind`，不用动 users、不用动统计。

`external_identities` 用三元组认人（唯一约束就是这三列）：

| 列 | 含义 | QQ 的例子 | 联邦的例子 |
| --- | --- | --- | --- |
| `kind` | **来源类别**，插件自己在 manifest 里声明 | `qq` | `federation`（平台保留） |
| `owner_scope` | 该类别下的归属实例 | `agent-24` | 对端公网 ID |
| `origin` | 通道侧的稳定标识 | `openid` | 远端实体 ID |

另外两列：`display_name` / `avatar_url`（只用于展示）、`bound_user_id`（他后来在本实例
自己注册了账号时把两边绑起来，平时为 NULL）。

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
| `label` | 是 | 界面上的展示名（中文）。**插件自带文案**，不写进平台的 i18n 文件 |
| `label_en` / `label_ja` | 否 | 缺省回落 `label` |
| `desc` / `desc_en` / `desc_ja` | 否 | 子项下面那行说明；缺省回落顶层 `description` |
| `pairing` | 否 | 是否用配对制（陌生私聊先领码）。通道卡片据此决定出不出配对区 |
| `supports_group` | 否 | 是否有群聊。卡片据此决定出不出「消息落到哪个群」 |
| `supports_files` | 否 | **出站能不能带附件**（缺省 `true` = 没声明就当能带）。声明 `false` 的通道：给 AI 的通道规矩里多一句「发不了文件」，`send_file` 的结果里也直说「那边收不到」（附件仍落站内，别让 AI 以为发出去了）。这是**插件实现**的能力，不是平台的限制——将来实现了上传就翻成 true |
| `guide` | 否 | 开通指引：`[{text, text_en?, text_ja?, url?}]`，只在"还没配过"时显示。申请页面链接属于插件自己的知识，平台不替它记 |
| `limits` | 否 | 能力与限制：`[{text, text_en?, text_ja?}]`，卡片上常驻显示（腾讯的主动推送下线、私聊额度、封号风险…）。同样是插件自己的知识，平台不替它总结 |
| `icon`（顶层） | 否 | lucide 图标名，通道卡片与插件列表都用它 |

卡片是**按 `config_schema` 渲染**的，插件只要遵守三条约定就不用动平台代码：

1. 字段用 `title` / `description` 写文案（中文），要三语再加 `title_en` / `title_ja`、
   `description_en` / `description_ja`；`secret: true` 走密码框且接口不回显。
2. `target_agent_id` 与 `target_agent` 由平台按路径上的 AI 自动填（`managed: true`），插件不要指望用户手填。
   **认人只用 `target_agent_id`**：`target_agent` 是名字，用户随时能改（2026-11-02 线上：
   QQ 通道按名字在群里找 AI，改名后 `start()` 失败、整条通道静默不启动），只能当显示用的标签。
   插件没声明 `target_agent_id` 时平台不会写它（自带 schema 的三方通道照旧），
   [target_agent.py](../../backend/app/services/plugin/target_agent.py) 是内置通道共用的解析入口。
   平台**托管**的字段统一用 `managed: true` + `default: <平台给的值>` 声明：卡片不显示、不算"还缺什么"，
   保存时由 `plugin/config.py` 的 `managed_values()` 覆盖写入（客户端传什么都不算）。
   NapCat 插件就是例子：平台自带协议端（`NAPCAT_WS_URL` / `NAPCAT_TOKEN` 环境变量，见
   `docker-compose.yml` 的 `napcat` profile）时，地址与 token 直接不露给用户；用户自带协议端时才显示这两个字段。
3. `copree_group_id`（消息落到哪个 Copree 群）与 `dm_policy`（私聊策略）是平台约定字段，
   用这两个名字就自动获得"选群/新建群"和"四档策略"控件。
4. **枚举字段**：加 `options: [{value, label, label_en?, label_ja?}]` 就渲染成下拉。
   配置里写**意图**（`plain` / `markdown`），别把协议数字暴露给用户——QQ 通道就是这么做的。
5. **开关字段**：`type: "boolean"` 渲染成勾选框，值按字符串 `"true"`/`"false"` 存取
   （它是**独立维度**，与上面的枚举互不影响，例如"正文格式"与"引用回复"）。

状态里可选报两个键给卡片用：`recent_groups`（`[{origin, last_at, count, allowed}]`，最近见到过的群）
与 `recent_field`（这些 `origin` 该写进哪个配置字段名）；`last_error` 会在卡片上原样显示。

**托管运行时状态**（还没实例时也要能问）：`get_status()` 得先有实例，而后端协议端的"扫码登录"
发生在实例配置之前。这类状态用类方法 `ServicePlugin.hosted_status()` 报，卡片从
`detail.hosted_endpoint` 拿到，约定字段：

| 键 | 说明 |
| --- | --- |
| `held_by_platform` | 这份服务由平台托管（卡片据此隐掉"你自己去跑一个"的指引） |
| `logged_in` / `bot_name` | 登录到哪一步、登的是谁 |
| `qr_png` / `qr_at` | 未登录时的登录二维码（base64 PNG，几百字节）与生成时间 |

协议端的 **WebUI（6099）是管理员排障入口，不进卡片**：它带 token，等于协议端的管理权限。
它默认只发布在宿主机上；要远程用就自己把它加进端口映射或走 SSH 隧道。
AI 主人只需要卡片里那张二维码，不需要任何网址——把带 token 的登录页塞给用户
既越权（协议端是全平台共用的），也常常根本没做端口映射、点了也打不开。

NapCat 插件的实现就是例子：平台托管时从 `NAPCAT_CACHE` 读 NapCat 写下的 `qrcode.png`，
卡片直接把码画出来；用户不必知道 6099 / WebUI / token 这些东西。

规则：

1. **保留字**：`federation`（联邦是内置服务，不走插件）、`local`、`system`。
2. **唯一性由社区市场索引守**：`community-market/index.json` 的条目要写 `channel_kind`，
   CI（`tools/verify.py`）查格式、查保留字、查全局重复 —— 先到先得，撞名在 PR 阶段就红。
   运行期只留兜底：内置插件优先，第三方与已有类别撞名时**不静默覆盖**。
3. **`kind` 是稳定键**：插件改名、换 label、换图标都不许改 `kind`，否则历史外部身份会漂。
4. 插件**不要自己传 `kind`**：从 manifest 读（见 §3），平台侧不另写常量。
5. 不需要新增 `category`：`service` + `channel` 块就够 —— `channel` 是能力声明，不是插件分类。

## 3. 运行时：注册与放行

`app/services/channel/identity.py` 是这一层唯一的入口（键就是上面那个三元组）；插件只调它，
不直接查 `external_identities` —— 表结构与放行状态机是平台契约，不是某个插件的私有数据：

| 函数 | 用途 |
| --- | --- |
| `ensure(kind, owner_scope, origin, display_name, avatar_url)` | 拿到这个外部身份那一行，没有就建（pending、先不置码）。每条消息都调一次：顺手更新展示名与 `last_seen_at` |
| `status_of(...)` | 只查状态：`None`（陌生人）/ `pending` / `approved` / `blocked`。每条私聊都会调，所以只查一列 |
| `upsert_pending(...)` | 陌生人第一次私聊：发一个 6 位配对码；已有待批记录复用同一个码（不刷屏）。`blocked` 的人不改状态也不发码 |
| `approve(...)` / `set_status(...)` / `forget(...)` | 批准（按 id / origin / 码三种入口收敛到一处）、拉黑/恢复、解除配对（删行 = 重新变回陌生人） |

```python
from app.services.plugin import catalog

# 类别名来自本插件的 manifest，不写死在插件代码里
kind = catalog.channel_kind(self.id)      # QQ 插件里就写成 self.channel_kind（带缓存的属性）
await pairing.ensure(db, kind=kind, owner_scope=self.instance, origin=openid,
                     display_name=nickname, commit=False)
```

`owner_scope` 用你自己的实例标识（QQ 插件是 `agent-<agentId>`）：同一个人在你的另一个
机器人实例下是另一个人，配对互不影响。

## 4. 消息怎么进 Copree（照抄 QQ 插件的两段）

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

- 必须是**主站同一条投递链路**，不要自己另写一套「给 AI 发消息」；
- `via=kind` 让群里能看出这条来自哪个通道（前端据此显示「来自 QQ」这类标识）；
- 出站：AI 的回复走 `app/chat/sinks.py` 的出口分发到你的插件（实现 sink）。

**私信**（`_deliver_to_dm`）：

```python
session = await get_or_create_dm_session(db, 发消息的人, AI 的用户 id)
payload = await send_dm_message(db, str(session["session_id"]), sender_id=发消息的人, content=文本)
await fanout_dm_message(session_id, payload, 发消息的人)
await db.commit()
wake_dm_ai(session_id, payload, sender_id=发消息的人, sender_type="human")
```

**计费**：外部通道来的会话一律记在 **AI 主人**头上（外部的人没有 Key 也没有额度，
按「聊天者付费」必然解析成空 Key）。落地时按现有判别（`users.origin_channel`）标注来源；
外部身份层完全接上之后判定改用外部身份本身。

**状态上报**：实现 `get_status()`，返回 `running` 与 `detail`（卡片会渲染），
出错时写 `self.last_error` —— 用户看到的「最后一条错误」就是它。

**落点规则只有一份**（`app/utils/pure/channel_landing.py`）：一个通道侧群落到哪个 Copree 群 =
先查映射表（配置键 `group_map`，通道侧群标识 → Copree 群 id），没有就落到实例的默认落点
（`copree_group_id`）。插件决定落库去哪、平台判断「这个群接没接通道」（`channel_rules`）都用
`landing_group` / `serves_group`，两边各写一遍就会出现「消息落在这个群、平台却说这个群没接通道」。

**给 AI 的通道规矩分两段，作者要分清谁定**：`channel_rules`（这个群接没接通道、只能被动回复、接口窗口、
撤回不同步、发不了文件…）只由**你的声明 + 管理员在控制台的绑定**算出，进**锁定前缀**——声明变了就是
前缀变了。唯一随运行期变、走**尾部读数**的是 `live_mention_rule`（「@其他成员会不会断在中间」，问活着的
实例的 `observed_full_mode`）——问不到就把两种情形都讲清，不猜。

**通道侧的群名**（可选，但用户很需要）：通道消息载荷里通常只有群标识，没有群名——一个 AI 接两个群时，
两个落点群默认同名，界面和 AI 都只能靠 id 分辨。有查询接口的通道（QQ：`GET /v2/groups/{openid}/info`）
应当**按天懒拉一次**（今天第一条群消息时问，进程内缓存；群名是低频事实，每条都问等于拿限流换个不变的答案），
然后：

- `get_status()["recent_groups"]` 带上 `name` / `member_num`，让卡片能显示真名；
- 提供 `facts_for_group(group_id)`，平台据此把真名与人数写进给 AI 的通道说明；
- 群名回写**只在群设置里打开了 `groups.name_from_channel` 的群上做**——群名是用户的，通道不能自己往上写；
  平台在开关打开与 `create_landing_group`（没起名时）负责这个字段。

## 4.1 出站出口：三条，按需注册

`app/chat/sinks.py` 是出口注册表。注册名用 **`ServicePlugin.key`**（带实例），不要用插件 id ——
两个实例同名会互相顶掉（2026-09 线上事故：第二个 QQ 通道把第一个的出口覆盖，群里 AI 的回复被静默丢弃）。
`register_sink` 返回**句柄**，stop 时按句柄注销：

```python
self._sink_handle = register_sink(
    self.key, group=self._outbound_sink, dm=self._dm_outbound_sink, revoke=self._revoke_sink
)
```

| 出口 | 签名 | 什么时候被调 |
| --- | --- | --- |
| `group` | `async (db, group_id, message, source)` | 绑定群里产生了一条消息 |
| `dm` | `async (db, session_id, msg)` | 该 AI 的私信产生了一条消息 |
| `revoke` | `async (db, group_id, message) -> dict \| None` | 有人撤回了消息，请你一起撤 |

三条约定的差别很关键：

- `group` / `dm` 是**火并遗忘**：必须 `asyncio.create_task` 发出去，别等 HTTP 往返
  （它们在 commit 之前被调，等一次往返会把"发消息"本身拖慢）；
- `revoke` **相反**：注册表会 `await` 每个出口的回答——调用方要把"通道侧撤没撤掉"如实告诉用户。
  返回 `{"channel": <你的名字>, "ok": bool, "reason": str?}`；**返回 `None` = 这条不归它管**（不进结果）；
  抛异常会被记成 `ok: False`（写明原因）。

**一个 Copree 群被多个实例接着时，谁来回**：会话标识由**入站方**写在消息行上
（`messages.channel_origin`，写法 `<通道>:<实例>:<通道侧会话>`，即"哪个实例的哪条会话"）；
出口先看消息自己那一行、再沿 `reply_to` 往上找一层。

但"会话归我"只是**第二**判据，"这句话是谁说的"才是第一判据：人话来的时候只有先到的那台落库
（见 §4.6），另一个 AI 回它时，会话标识指着别人的实例——照会话判，就会让 B 机器人用自己的
身份把 A 的 AI 说的话发出去。所以：

1. **作者有主**（这条是某台实例绑的 AI 说的）→ 只让那台发；判据不看"它接不接这个群、有没有
   被动凭据"，只看它还在不在跑；
2. 作者不归任何实例（群里别的 AI 起的话头）→ 才按"会话归属 → 有可用被动凭据 → 实例名"
   确定性选举，每台各算一次都得到同一个答案（实例都在同一进程里，不需要跨进程账本）。

**一条消息只由一个出口发出**，所以两步都必须确定性：选出来的那台手上没有被动凭据时就不发
（"B 群的消息回进 A 群"和"冒名发话"都是抢着发出来的），改由它自己留痕提示，见 §4.6。
`channel_origin` 与 `channel_msg_id`/`channel_ref_idx` 同族：平台只存不用，通道自己解释。

**但这些标识是"按实例隔离"的**：同一个群/同一条消息，在每台机器人那里的 `openid`、`msg_id`、
REFIDX 都不同。所以消息行上那一列只能表达"先到的那台"，多实例共用一条站内消息时，
每台自己那一份要另存（QQ 通道落在 `message_channel_refs`，键 `(message_id, instance, conversation)`），
引用/撤回时只取发送方自己那一份，取不到就不做。
模型与不变量见 [通道标识与多实例身份](../dev/channel_identity.md)。

## 4.2 @ 提及：出站翻译 + 入站点名

平台内统一用 `<@!users.id>`（见 [@ 提及统一用 id](../dev/mention_ids.md)）。插件要做两件事：

1. **出站翻译**：把 `<@!id>` 换成通道侧的写法（QQ 官方 `<@!openid>`、NapCat `[CQ:at,qq=…]`）。
   用 `app/services/channel/identity.py` 的 `contacts(db, kind=…, owner_scope=…)` 拿
   "这条通道上认得的本地账号 → 通道标识"；**认不出的退成 `@名字`**（令牌原样发出去只会是乱码）。
   查库放在后台发送任务里，别拖慢发消息。
   两条平台差异（QQ 官方实测）：**消息类型决定内联 @ 认不认**（Markdown 认、纯文本不认，后者退名字）；
   **只有 @ 事件送来的消息，腾讯才自带 @对方**（那种情况要摘掉正文开头对同一人的 @，免得两个 @）——
   细节见 [@ 提及统一用 id](../dev/mention_ids.md)。
2. **入站点名**：外部平台里 @机器人 = Copree 里 @这个 AI。正文前拼上
   `text.mention_token(self._target_user_id)`（拿不到 user_id 才退回 `@名字`），
   让群自己的唤醒规则照常生效。

锚点邮箱的拼法只有一处：`app/services/channel/anchor.py` 的 `anchor_email(kind, origin)`（建号与反查都走它）。

## 4.3 通道自测（可选，但强烈建议）

```python
class MyChannelPlugin(ServicePlugin):
    self_testable = True          # 卡片据此决定画不画「通道自测」按钮

    async def self_test(self) -> dict:
        # 在**真实出口**上发一条测试消息，把通道侧原始响应带回来
        ...
```

- 默认实现返回 `None` = 这条通道没有可自测的出口，卡片不画按钮（NapCat 目前就是这样）；
- 必须复用**真正发消息那条路**：另写一条"测试专用发送"等于测试了一条假链路；
- 失败别把栈丢给用户：返回 `{"sent": False, "reason": "…"}` 更好（卡片会原样显示）；
- 这个端点**在服务进程内**执行，所以能拿到内存里的路由与会话凭据（被动回复窗口、协议端连接）——
  这也正是它不能在插件配置接口里实现的原因。

## 4.4 接入"接收所有消息"这类全量事件（可选）

有些平台支持"群里每条消息都推送"（QQ 官方是 `GROUP_MESSAGE_CREATE`，需群主在群设置里开启）。接它时注意四条：

1. **每条都进 Copree，只有点名到机器人的那条加唤醒令牌**：全量事件里官方给 `mentions`，
   每条带 `bot` / `is_you` 两个标记——**只有 `is_you` 是"这条是我"**，`bot` 只说明"被点的是个机器人"
   （群里有两个机器人时，@ 另一个机器人也带 `bot: true`；2026-10-05 真机载荷
   `{"bot": true, "is_you": false, "username": "某成员"}` 被旧判据当成"我被 @ 了"，于是 B 机器人替 A 答了话）；
   优先用它判"这条点到机器人没有"，拿不到再退回按名字判（`@名字` 全字匹配）；
   注意正文里的原始提及是 `<@openid>`（没有 `!`）——按 `mentions` 里的 origin 摘掉；
   三种身份分开处理（2026-10-31 真机定稿）：
   ① `is_you: true` = 这条点到了**我**，直接用 `self._target_user_id` 补令牌（不靠名字，也不许只说"唤醒
   令牌会补"——全量事件里没有那一步，跳过就等于丢掉"点到我"）；② 另一台机器人按 **agent 名**认回它的真账号；
   ③ 认不出的才当外部成员建锚点。合并成一条消息时，本条事件点到的 AI 令牌要补回合并后那一行，
   否则被 @ 的那台看到的是别台渲染的正文（细节见 [通道标识与多实例身份](../dev/channel_identity.md) §4）；
2. **按消息 id 去重**：同一条消息在 @模式与全量模式会各来一次，共用同一张去重表；
3. **更完整的一方胜出**：后到的事件正文更长时，把库里的正文补上
   （@模式的正文可能在 @其他成员处被截断；账本里已写下的条目不改——append-only）；
4. **开关变了要告诉 AI**：这个开关没有通知，只能从事件类型判（`GROUP_MESSAGE_CREATE` = 在喂全量、
   `GROUP_AT_MESSAGE_CREATE` = 只喂点名）。两件事都要做：① 平台注入的通道说明按当前模式选文案
   （观测不到就两句都讲，不猜）；② 模式**翻转**时往 AI 的账本补一条 `notice`，幂等以账本为准
   （重启不丢、不重复投）。细节见 [@ 提及统一用 id](../dev/mention_ids.md)。

## 4.5 改了东西怎么让 AI 知道（口径，待落地）

插件改动几乎都落在 AI 的**环境**上：这个群接没接你的渠道、群名 / 群简介变了、你带来的能力清单变了。
它们会进 AI 的前缀，所以**不能直接改**——直改等于每轮把它的前缀缓存整段打掉。

**现状**：这些改动目前没有「通知 AI」这一步，平台按需现读，AI 不会被主动告知。

**目标口径**（与全平台同一套）：三拍走完——锁定态只落**一条通知**，解锁点（compact / clear）才换前缀字节。
判断「要不要通知」有三种方法，**三选一**，三者都只输出一个布尔：

| 方法 | 这个布尔从哪来 | 通知里能说什么 | 代价 |
|---|---|---|---|
| 版本式 | `known < latest` | 从什么变成什么（增量 changelog） | 要版本链 |
| 快照比较式 | 现值 != 上次已告知值 | 现值 | 每个字段留一份上次告知值 |
| 脏位式 | 一个「是否待通知」的布尔 | 现值 | 必须唯一写入口，漏置即静默失真 |

怎么挑：

- 值会来回抖动（接了又断、断了又接）→ **快照比较式**：中间变多少次都被折叠掉，对 AI 来说「没变过」，一次通知都不发；
- 值不好比较、或改动处本来就知道「我改了」→ **脏位式**：置脏，投递后清；
- 需要说清「从什么变成什么」、或旧版本还得留给锁定态会话继续取用 → **版本式**。

三条纪律：

1. **唯一写入口**：环境只能由一个地方改，改的时候顺手置脏 / 写新版本。散着改，漏一处就是**静默失真**——AI 心里的环境和实际不符，比不通知更糟。
2. **快照 / 脏标记挂在会话帧上**，不挂 agent 全局：A 群的变化不能跑去通知 B 群。
3. **通知落成账本条目**（紧跟历史，不进静态前缀），投递与清脏同事务。
4. **通知走公共面，别自己拼条目**：默认用一步入口
   `await api.notify_agent(agent_id, text, context=ctx, ref=…, transient=…)`——开会话、查 agent、
   拼会话键、提交都由它做，返回 True 就是真写进去了（据此决定要不要推进自己的游标）。
   已经拿着 `db`、要跟自己那笔写同事务时，才退回 `api.report_notice(db, agent, context_ref, text,`
   `ref=…, transient=…)`（只写不提交）。插件只说「哪段会话、说了什么、是不是投一次就够」。`transient=True` 就是
   「已读才能删」：平台在请求真的发出去（LLM 响应回来）时打 `seen`，解锁重写时见过的才离场，
   没投出去的原样搬进新账本（不会在 AI 看见之前被压掉）；`transient=False` 是原样保留
   （如 QQ 通道模式通知，幂等锚点写在 `ref` 上）。`flags` 是平台语义位、插件不碰——这也是 JS
   插件唯一走得通的路（它在子进程里够不到账本）。信任模型见[插件协议 v2 §11](./plugin-protocol-v2.md)。

作用域可填具体会话（帧）或会话焦段；**空 = 只有当前会话**，全局必须显式锚「所有聊天」。

插件侧只需要实现 `environment()`，而且必须是**纯读内存的映射**（零新增网络往返）：真正的远程拉取
发生在通道自己的时机（收到消息、用户手动同步），这个接口只把已有事实交给平台。

**手动同步会自动被看见**：像 QQ 的 `refresh_group_facts` 那样更新插件自己的缓存之后，下一轮
`environment()` 读到的就是新值 → 平台判定为一次环境变更 → 通知 AI；不需要为「刷新后怎么通知」
再写一处接线。

机制细节见[能力懒加载](../dev/capability_lazy_loading.md)与[帧、锁与重建点](../dev/frame_lifecycle.md)。

## 4.6 一个 Copree 群被两台机器人接着（合并群口径）

把两台机器人拉进同一个外部群、并让它们接同一个 Copree 群，是很常见的用法。此时每台都会收到
同一条外部消息、也都看得见群里所有 AI 的发言，于是三件事必须写死口径，否则会出现**重**
（同一句话两条）、**冒名**（A 说的话挂着 B 的名）、**凭空多出一个成员**（影子账号）。

### 一、进来只落一条

两台各自渲染出来的字节**不一样**：被 @ 的那台补的是自己的唤醒令牌，正文里被 @ 的成员也各自
解析成自己那条通道下的 id。所以认亲比的是"人说的那句话"——摘掉 `<@!id>` 令牌、空白归一，再
逐字比，并且要有最小长度、时间窗、以及 union 冲突校验（`_twin_message` / `_same_channel_text`）。
认出亲之后第二台不建新消息，只把**自己这一侧的身份**接到那条已落库的账号上（`_adopt_twin`）——
同一个人在两台机器人下仍然只有一个本地账号。

两条配套纪律，少任何一条都会"认了又散"：

- **认亲结果比 openid 锚点硬**：`external_identities.user_id` 是"这个地址 = 哪个本地账号"的
  唯一记录。`ensure_channel_user` 先读它、只有没绑过才按 `{openid}@{kind}.bridge` 建号；
  先建号再问身份，就会在下一条消息把绑定覆盖回各自那个锚点账号（2026-10-18 真机：群 #77 里
  同一个 AN 成了 #92 与 #161 两个成员）。
- **两边都建过账号就并进早的那个**：认亲只改绑定不并账号，后建的"空壳"会留在群里当正主。
  `_adopt_twin` 因此取 `min(两边账号 id)` 当正主，另一个交给 `merge_channel_accounts`
  （消息、群成员、静音、私信会话、身份行一起搬，最后删空壳；真人账号一律不并）。
- **同一句排队进**：认亲是"先查后写"，两台并行时谁也看不见对方尚未提交的那条。落库前按
  "摘掉令牌后的正文"取一条事务级咨询锁（`_serialize_same_text`），后到的那台等它提交再扫，
  "同一句只落一条"才立得住。

### 二、出去只由一台发，而且先看作者

会话标识（`channel_origin`）只决定"这条回的是哪条会话"，不决定"这句话是谁说的"：人话只由先到
的那台落库，另一个 AI 回它时会话标识指着**别人**的实例。判据（`_carrier`）因此按优先级来：

1. **作者有主**：这条是某台实例绑的 AI 说的 → 只让那台发。判据不看"它接不接这个群、有没有
   被动凭据"，只看它还在不在跑——死掉的实例发不了，别让它把口子堵住；同一个 AI 被两台接着
   （配置允许）时按会话归属认。
2. 作者不归任何实例（群里别的 AI 起的话头）→ 再按"会话归属 → 有可用被动凭据 → 实例名"
   确定性选举，每台各算一次都得到同一个答案。

### 三、@ 到另一个机器人：认"本群那台 AI 的真账号"

外部平台按 appid 发 openid（QQ 官方如此），A 侧事件里"被 @ 的那个机器人"与它在 Copree 里的
账号对不上。照"当外部人建锚点"走，群里就会多出一个影子账号，AI 看到的 @ 指到假 id 上——真机里
被 @ 的那台自己都不认那个 id。所以认亲要**两个面合起来**：

- 昵称与成员**一字不差**，名单走入口同一份（`chat.gm.resolve_member_ids`，与正文 `@名字` 的归一
  不会两处漂移）；
- 且同名的这个成员**本身是 AI 账号**（`group_members.member_type = "ai"`）——重名很常见，
  只看名字会把 @ 喊到同名的真人身上。

**认不出来不否决**：回落"当外部人建锚点账号"那条路，真实小号接进来的机器人、别家的机器人都还
看得见 @ 了谁；`mentions` 里没给 `is_you`（平台没表态）时只摘不补，宁可不点名也不凭空造账号。

### 四、发不出去要留痕，而且别一直敲人

会话认得出、但本进程**没有可用被动回复凭据**（刚重启、群里还没人来过）时，既不静默丢、也不换
台顶发：写一行日志，并用系统会话私信通知 AI 主人"去群里 @ 一次就能恢复"（群消息表只认
`human`/`ai`，插一条"系统"会被约束拒掉，冒充人说话又会惊动群里的 AI）。同一个目标的提示按
**指数回避**：5 分钟起逐次翻倍，封顶 5 天一条；哪次真发出去了就清零，下次再失败从 5 分钟重新
起算（`_report_unreachable`、`UNREACHABLE_NOTICE_BASE` / `UNREACHABLE_NOTICE_MAX`）。

## 4.7 协议端控制台：平台不代管

有的通道自带一个运维控制台（NapCat 的 WebUI 能换号、改 WS、装插件）。**控制台归协议端自己**：端口、
域名、登录方式、要不要暴露到公网，都是协议端与部署方的事。平台只保留一件最小的事——**后端要能访问它**，
也就是设置里的「协议端 WebUI 地址」（`webui_url`，通常是容器内网名 `http://napcat:6099`）：扫码登录、
登录状态、一键拉起都走它。

所以通道插件**不需要**任何 `panel_*` 钩子，平台也**不提供**「打开控制台」入口：

- **不反代**：把路由基路径写死在构建产物里的前端（NapCat 的 `basename="/webui/"`）挂到子路径下只会白屏。
  绕过它有两条路，都不该走——改上游那份 JS 常量是给别人的产物打补丁（上游一换打包方式就静默失效）；
  每实例一个子域则要求部署方有泛域名与泛证书，还把「单入口」拆成多入口。
- **不代管凭据**：控制台的 token 能改协议端的一切，让它留在协议端自己的 `webui.json` 里，比让平台
  保管并代为打开更安全——平台前端一旦暴露到公网，这条链路也不该跟着一起露。
- **不占平台端口**：那会把「平台怎么发布」和「协议端怎么暴露」两件事缠在一起。

主人要打开控制台，就在浏览器里直接访问那个地址、用协议端自己的口令登录。要挂到公网，是**部署层**的
事（宿主反代按路径或子域分流 + HTTPS + 来源限制），仓库零改动；做好之后也不需要回通道设置里改什么。

> 历史：平台曾实现过两代入口——通用反代 `/channels/<plugin>/panel/<instance>/…`（票据换 cookie、
> 文本改写、`panel_rewrite` 补前缀）与「直连地址」（`panel_login_url` 返回 `{对外地址}/webui/?token=…`）。
> 前者只在「控制台前端能在子路径下工作」时成立，后者等于平台替协议端维护一个对外地址；两者都已下线，
> 连同前端的 `panel_*` 钩子与 `webui_public_url` 配置项。

## 4.8 图片：入站落附件、出站发图片消息

平台这一层的契约很简单：**附件就是 `[{file_id, path, name, size, mime_type}]`**，入站塞进
`send_gm_message / send_dm_message(attachments=…)`，出站从消息的 `attachments` 里读。
频道插件要做的是"通道侧怎么取、怎么发"，两段都不该写进平台：

- **入站**：事件里的图片先下载再 `file_service.upload_file`（落在 `attachments/<通道>/`），
  把 file_id 带进 attachments。只写正文里的 `[图片]` 占位等于 AI 永远看不到图——多模态上下文
  只认 `messages.attachments`（见 `app/utils/multimodal.py`）。下载失败要降级：占位还在，
  消息照落。
- **出站**：从消息的 attachments 里取图片，先文本、再图片。平台不关心通道怎么发。

QQ 官方通道的具体口径（照抄可用，见 `plugins/qq-channel/media.py`）：

```
POST /v2/groups/{group_openid}/files   （私聊是 /v2/users/{openid}/files）
     {file_type: 1图片 2视频 3语音 4文件, srv_send_msg: false, file_data: base64, file_name?}
  →  {file_info, file_uuid, ttl}
POST /v2/groups/{group_openid}/messages
     {msg_type: 7, media: {file_info}, msg_id?, msg_seq?}     # 图片消息
```

两条经验：**别用 Markdown 内嵌图（`![](url)`）代替它**——那要机器人有 MD 权限、客户端也得会
渲染 MD，有的 QQ 端根本不显示，而 `msg_type=7` 是普通消息类型，纯文本模式照样发；**图片同样占
被动回复额度**（群一条消息最多 5 次、私聊 4 次），"两句字 + 一张图"就是 3 次，额度不够就如实
记下没发的图，别把整条回复判失败。单次上传上限 20MB（base64 后 ×4/3，插件里按 15MB 卡）；
`file_info` 带 ttl，同一份内容在同一条会话里可以复用，别重复上传。

**发不出去要告诉 AI 自己，不只是告诉主人**：AI 的上下文只有账本（`app/services/history`），
往主人私信里写它读不到。失败时用 `history_service.append(db, agent_id, context_ref(...), [{"kind": "note",
"actor": "system", "content": …}])` 落一条系统便签，AI 下一轮就知道"这句/这张图没到 QQ"，不会当作已发。
整条没发出去和"文字到了图片没到"要分开措辞：后者只说图没到，别让它以为整句丢了。

**AI 要"留住"这张图，走平台工具 `file_fetch`**（`app/tools/file_operations/file_fetch.py`）：
频道无关，群聊/私信都能收，任何文件类型都收；底层 `file_service.ai_fetch_attachment` 把同一份
物理文件**硬链接**到 `agents/{id}/inbox/`（不复制字节），原件仍归发送者。权限判定用
`check_file_access` 里那条"附在可见消息上"的兜底——注意它要认 AI 的两层身份：入参是
`agents.id`，群成员表与私信参与方记的是它的虚拟账号 `users.id`。

语音（要转 silk）、视频（要转码）、普通文件（要带 `file_name`）这三条还没做，通道侧正文里仍是
`[语音]`/`[文件]` 占位（账本里另由「语音段 / 文件段」说明"带了什么"，两层互不替代）。

## 5. 信任边界（写清楚，别误会）

- 插件与后端**同进程**：任意 Python，能 import 任何模块、能拿 DB session。
  所以「kind 不许乱填」这类校验**只防手滑撞名，不防恶意**。真要防恶意得先做插件沙箱，另一件事。
- 凭据一律走 `config_schema` 里 `secret: true` 的字段：加密落库、接口只回「填没填」、不进日志。
- 外部身份**不记账、不挂记忆、不占 `users.id`**。

## 6. 提交到社区市场

1. 打 zip（`plugin.json` 在包根或一层目录内），算 sha256；
2. 在 `community-market/index.json` 加条目，通道插件**必须**写 `channel_kind`，且与包内
   `channel.kind` 一致（不一致 CI 直接红）；
3. 三层信任：**内置**（随产品发布）/ **已验证**（我们审过，带 `reviewed_by`+`reviewed_at`）/
   **社区**（只过 CI）。

## 7. 下一阶段（还没做的，先别假设它已经做了）

消息表、私信会话表、群成员表目前仍以 `users.id` 为锚点，所以外部身份会**同时**对应一个
`type='external'` 的过渡锚点账号。接下来按顺序收掉：

1. `messages.sender_type` 加 `external`，`group_members.member_type` 加 `external`
   （这两处本来就没有外键约束，代价小）；
2. `dm_sessions` / `dm_messages` 加判别列（这里有真外键，是唯一的结构手术）；
3. 搬完数据删掉锚点账号，`users` 表彻底只剩本实例的真人 + AI。

联邦同样吃这张表：它是内置服务，用保留 kind `federation`，不走插件机制。
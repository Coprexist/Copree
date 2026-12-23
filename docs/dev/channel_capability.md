# 通道能力快照

> **状态**：P1（能力快照 + 额度派生 + 文案）、P2（发文件）、P3（工具可见性 + 成员 badge + 前端）、P4 的移出成员链路已落地（2026-11-29）；P4 余项与 P5 见 §12
> **涉及**：`backend/plugins/qq-channel/**`、`backend/app/services/plugin/channel.py`、`backend/app/services/plugin/environment.py`、`backend/app/tools/base.py`、`backend/app/chat/gm.py`、`frontend/src/components/GroupSettingsPanel.tsx`
> **起因**：QQ 机器人 2026 年放开了三件事（发文件、群管理接口、被动回复窗口）；2026-12 官方文档确认群聊主动消息可用（受频控与群开关限制）。我们的声明与代码一度停在旧规矩上。

---

## 1 问题

### 1.1 腾讯这边变了

| 变化 | 官方依据 |
|---|---|
| 富媒体支持发**任意格式文件**（`file_type=4`，软限/硬限 200MB） | 富媒体消息概述 / 群聊富媒体上传 |
| 被动回复**有效期** 5 分钟 → **60 分钟**（无附加条件） | changelog 20261117 |
| 被动回复**次数** 5 → **50**，条件是「机器人开发者（机器人账号的管理员）为群主或管理员」；管理员身份不延长有效期 | changelog 20261117 |
| 群聊**主动消息**可用（不带 `msg_id` 发送）：Bot 维度认证 60/qpm、未认证 30/qpm；单群 20/qpm、每群每天最多 1000 条；群主或管理员可在 QQ 客户端开关「接收主动消息」（`allow_proactive_msg`，变更事件 `GROUP_BOT_PROACTIVE_MSG_CHANGE`） | 发送群聊消息（2026-12-14 更新）/ 消息收发概述 / 获取机器人群内状态 / 主动消息开关变更 |
| 新增**群聊管理**接口族（群信息、群内状态、入群审批、禁言、批量移除） | 群聊管理 |
| 撤回支持按错误码区分「已被其他成员撤回」「已被本机器人撤回」 | changelog 20261127 |

### 1.2 我们这边四处不一致

| 位置 | 现状 | 问题 |
|---|---|---|
| `plugins/qq-channel/plugin.json` | `"supports_files": false` | 平台据此告诉 AI「发不了文件」（`channel.py` 的 `channel_rules`），`send_file` 永远留在站内 |
| `plugins/qq-channel/outbound.py` | 只发语音与图片 | 任意文件没有出口；唯一 `file_type=4` 藏在语音兜底里 |
| `plugins/qq-channel/common.py` | 发送节流 `GROUP_PER_MINUTE = 20`、`BOT_PER_MINUTE = 30`；主动消息日额度 `GROUP_PROACTIVE_DAILY = 1000`；被动窗口与次数由 `ChannelCaps` 派生 | 2026-12 已统一：被动回复 60 分钟，群聊每条消息 5 次（群主或管理员 50 次）；主动消息受频控与群开关限制 |
| `plugins/qq-channel/media.py` | `MAX_UPLOAD_BYTES = 15MB`，注释写「单次上传 20MB」 | **真 bug**：二进制直传官方上限 **5MB**，6MB 的图今天就会被拒 |
| `docs/agent-channels.md` | 「普通文件仍是文字占位」「群 5 分钟 / 5 次」 | 用户可见文档与实现同时过期 |
| 管理能力 | 完全没有 | 群主给了管理员也用不上 |

### 1.3 两条无法绕开的约束

1. **腾讯不推身份/权限事件**。群事件只有 7 个（进群、退群、消息接收开/关、成员增减、入群申请），**没有「被设为管理员」**。全部走事件驱动不可行。
2. **群成员列表/成员信息是内邀白名单**。`GET /v2/groups/{openid}/members`、`/members/{openid}` 报 11253。「拉一份名单对账」这条路也走不通。

这决定了唯一可行的模型：**主动探测 + 缓存 + 派生**。

---

## 2 四条铁律

1. **单一事实来源**：通道事实只存在于两处——`plugin.json`（静态声明）+ 一次 `bot_state` 探测结果（动态观测）。别处一律引用。
2. **不镜像外部状态**：**不把 QQ 侧角色写进 `group_members.role`**。外部事实随时会变且变化不通知我们，写进本地表就没有回收依据。要的是能力，不是角色。
3. **派生，不复制**：工具可见性、出站额度、成员 badge、管理操作放行，全部是快照的函数。没有「同步任务」，因此没有「不一致」这一类故障。
4. **契约集中**：`5 / 50`、`5 分钟 / 60 分钟` 这类数字只有一处常量或一处声明，其余引用它。文档、注释、i18n 文案都算引用。

---

## 3 职责边界

| 谁 | 管什么 | 不管什么 |
|---|---|---|
| 插件 `qq-channel` | 怎么问腾讯（`bot_state`、上传、删除成员、禁言）、把 QQ 错误码翻译成语义错误、按快照决定自己的出站额度 | 站内成员表、站内角色、工具名单 |
| 平台 | 缓存快照、派生工具可见性、派生 badge、协调「先通道后站内」的删除顺序、把能力变化并入通道变化通知 | QQ 协议细节、腾讯错误码含义 |

与现有的 `files_supported` / `refresh_group_facts` / `observed_full_mode` 是同一条线：**插件声明与观测，平台判定与派生**。不新增第三种模式。

---

## 4 能力快照

### 4.1 结构

```python
ChannelCaps = {
    "instance": str,          # 通道实例
    "channel_group_id": str,  # 通道侧群 openid
    "member_role": str,       # owner | admin | member   ← 机器人自己
    "allow_proactive_msg": bool | None,  # True 允许主动消息 / False 群主或管理员已关闭 / None 未知
    "recv_msg_setting": str,  # all | only_mention | mention_and_context
    "observed_at": float,
    "source": str,            # "probe" | "unknown"
}
```

### 4.2 派生出的判定

| 判定 | 规则 |
|---|---|
| `can_manage` | `member_role in ("owner", "admin")` |
| `can_remove_members` | `can_manage`（是否真被群主授权，只能靠调用时错误码确认） |
| `reply_max` | `can_manage` → 50；否则 5 |
| `reply_window` | 恒 3600（官方无条件放宽；管理员身份不延长） |
| `allow_proactive_msg` | `True` 允许主动消息；`False` 群主或管理员已在 QQ 客户端关闭；`None` 未探测或探测失败（尝试主动发送，平台 40034105 转成明确提示） |
| `recv_full` | `recv_msg_setting == "all"`；未知时 `None`（不猜） |

### 4.3 失效与刷新

| 时机 | 动作 |
|---|---|
| 群设置「手动拉取信息」（`POST /groups/{id}/channel/refresh`） | 强制探测一次 |
| 收到 `GROUP_MSG_RECEIVE` / `GROUP_MSG_REJECT` | 作废缓存（官方会推的相关变化） |
| 收到 `GROUP_ADD_ROBOT` / `GROUP_DEL_ROBOT` | 作废缓存 |
| 收到群消息（`_note_route`） | 后台刷新一次（TTL 内不重复请求 `bot_state`，不阻塞入站与唤醒） |
| 收到 `GROUP_BOT_PROACTIVE_MSG_CHANGE` | 只更新 `allow_proactive_msg`，保留 `observed_at`；角色仍按原 TTL 重探；探测失败时保留该开关值 |
| TTL 10 分钟 | 过期后下次按需探测重探 |
| 出站需要时（`_send_on_route`） | 快照未知或被动次数达到下限时按需探测一次；失败缓存 120 秒 |
| 管理操作返回权限类错误码 | 作废缓存（下次重探看到真实身份） |

**不落库**：与 `_live_group_facts` 同一条理由——运行期观测，重启后重新探。落库就要处理「库里的身份比真实身份新」这类问题，收益为零。

### 4.4 多通道合并

与 `_brief_full_mode` 一致：**取最保守**——任一条通道说不能管理，就当不能管理。说错了 AI 会拿它当事实去跟人对话。

### 4.5 缓存命中纪律（硬约束）

工具集合的每一次变化都会让请求末尾那段重新计费（实测：末尾加第 11 个工具 → hit 11648 / miss 482）。所以：

- **一轮只取一次**快照，整轮共用；禁止每个工具各问一次。
- **禁止探测抖动**：读缓存不得触发探测（只有 `force` 与事件、TTL 才探测）。
- **能力变化并入既有通道变化通知**（`environment.py` 的 `_change_text`，「【通道变化】…以这条为准」，`drop_on_unlock`），不新造机制、不重写前缀。
- 可见性判定本身是**纯函数**：同样的快照必然产出同样的工具集合。

---

## 5 四个派生

### 5.1 工具可见性（不是管理员就不给工具）

`ToolPlugin` 新增声明：

```python
requires: frozenset[str] = frozenset()   # 例如 {"channel_manage"}
```

`ToolRegistry.get_allowed_tools()` 增加可选实参 `caps`（本轮已算好的能力集），过滤掉 `requires` 未满足的工具。

**为什么放在这个出口**：它已经是工具名单的唯一出口，且已有 `tool_scope` / `thinking_enabled` / `delay_reply_allowed` 三个同类运行期过滤器。加第四个不引入新模式。

**为什么不是「给了工具、执行时拒绝」**：模型看见工具就会规划它。给一个注定失败的工具有两个代价——白烧 schema token、诱导模型对用户许下做不到的承诺。**在列表里就消失**是唯一诚实的做法。

**能力未知（探测失败）时一律不给**。宁可少一个能力，不可多一个幻觉。实现上就是一行
`requires ⊆ caps`：`caps` 缺省空集，恰好等价于「只留不要求通道能力的工具」，所以「未知
按没有处理」不需要单独分支（`tools/base.py`）。

**技能目录刻意不传 `caps`**。目录锁在会话前缀里（每个群一份、compact 才换），而能力是
探测来的运行期观测。若按能力渲染目录，「刚授予/刚撤销」时目录与每轮现算的 tools 数组会打架：
授予时目录没有、工具已有（AI 不知道自己能管），撤销时目录还有、工具已没（照着目录去调不存在的工具）。
所以目录里永远不出现按能力出现的工具，它究竟可不可用由下一条**通知**补位。

**能力得失走【能力变化】账本条目**（`environment.py` 的 `_change_text`）。实现方式与
【通道变化】完全同构：能力写进环境快照的 `channel_caps` 内部键，**只参与 `canonical` 比较、
不参与渲染**，所以 prefix 一个字节都不动；变了就投一条通知，附上因此变得可用/不可用的工具名
（`ToolRegistry.names_requiring` 按声明反查，P4 加工具不用回来改文案）。

### 5.2 出站额度

实际取值按快照：

```python
window = caps.reply_window("group")   # 3600 秒；管理员身份不延长
limit  = caps.reply_max("group")      # 群主或管理员 50；其他 5
```

**被动回复不可用后改用主动消息**：窗口过期、次数用尽或没有可用 `msg_id` 时，群聊以
`msg_id=None` 调发送接口（不带 `msg_seq`，不带引用）。发送前按以下规则处理：
- 读能力快照的 `allow_proactive_msg`：`False` 时直接拒绝，提示群主或管理员可在 QQ 客户端打开
  「接收主动消息」；`None`（未探测成功）时尝试发送，平台返回 40034105 后转成同一条提示。
- 受 `_wait_for_slot` 发送节流（单会话 20/分钟、Bot 30/分钟）与 `SlidingWindowQuota` 日额度
  （每群 24 小时 1000 条）限制；平台 40034100 转成频控提示。
- 主动消息不占用被动回复的 `msg_seq`；发送成功后仍回写 `channel_origin`、`channel_msg_id` 与
  `message_channel_refs`，供撤回与线程延续使用。

**没有入站路由时的目标群**：`_route_for_outbound` 先看 `_routes`（该 QQ 群最近一条来消息的
被动凭据），再看 `group_map`；`group_map` 里恰好只有一个 QQ 群指向这个 Copree 群时返回不带
`msg_id` 的路由（按主动消息发送）；多个 QQ 群共用一个落点群时返回 `None`，不自行选择目标群。

⚠️ **`DM_MAX = 4` 不动**。那是单聊会话自身的上限（实测），官方 50 次那条只适用于「用群的 msg_id 回私聊」这一新场景。混用会把私聊额度放大 12 倍。

### 5.3 成员 badge

**两个正交维度，不是一个枚举**：

| 维度 | 来源 | 覆盖范围 |
|---|---|---|
| 站内角色 | `group_members.role` | 所有成员（群主 / 管理员） |
| 通道身份 | `bot_state.member_role` | **只有机器人自己** |

第二维的天花板是内邀白名单：拿不到「其他人在 QQ 群里是不是管理员」。所以「Q 群管理员」当前只能标在 AI 成员身上；白名单通过后只扩展数据来源，渲染层不动。

后端唯一派生（`services/member_badges.py`，纯函数、不碰库）：

```python
def member_badges(*, role, member_type, channel_manage=False) -> list[dict[str, str]]:
    """kind 列表：group_owner / group_admin / channel_admin，站内角色在前"""
```

「谁是通道管理员」由 `channel.managed_member_ids()` 定：把服务这个群的通道实例还原成
AI（instance 是 `agent-<id>`），取它们的成员 id。所以**只有那几个 AI 带这枚标签**，
人类成员即便在 QQ 群里是管理员也标不出来——那是白名单的问题，不是渲染层能绕的。
`list_members` 一次算好能力集与 AI 名单，逐成员只做纯函数调用，不做 N+1 查询。

前端 `<MemberBadges />` 只做映射：`kind → i18n key → 颜色`（`groupSettings:roleOwner /
roleAdmin / roleChannelAdmin`）。**前端不写任何 `role === 'admin'` 判断**；标签为空时
渲染「成员」，所以旧接口少字段也不会崩。

### 5.4 管理操作放行

| 动作 | 前置判定 | 失败反馈 |
|---|---|---|
| 撤回**别人的**消息 | `can_manage` | 不是管理员：本地拒绝 |
| 撤回**自己的**消息 | 恒允许（2 分钟内） | `40064004` 超时 / `40064009` 已被他人撤回 / `40064010` 已撤过 |
| 删除成员 | 目标是通道侧成员时需 `can_manage` | `40103012` 群主关了开关 / `40103011` 管理端关了开关 |
| 禁言 | `can_manage` | 不能禁言群主/管理员/机器人（官方限制） |

---

## 6 删除成员

### 6.1 判定与顺序

```mermaid
flowchart TD
    A[目标成员] --> B{有通道身份映射？}
    B -- 否：站内成员 --> C[remove_member<br/>只删站内]
    B -- 是：通道侧成员 --> D{本群 can_manage？}
    D -- 否 --> E[本地拒绝并提示<br/>不发请求]
    D -- 是 --> F[POST batch_remove_members<br/>QQ 侧移除]
    F -- 失败 --> G[整体失败<br/>站内一动不动]
    F -- 成功 --> H[删除站内成员]
```

**必须通道在前**：反过来一旦通道侧失败，站内已经删了，两边永久不一致，且没有补偿入口（成员列表接口是白名单，补不回来）。

### 6.2 结果确认

官方只给整体结果 `{"remove_members_result": "success"}`，没有逐人结果、没有部分成功表达。确认靠事件：

- `GROUP_MEMBER_REMOVE`：「群成员退出或被移出群聊时触发」（被移出也推）
- 事件体只有 `member_openid` / `user_openid` / `timestamp`，**没有 reason，也没有操作人**

对账规则：

1. 发出删除请求 → 记 `pending_remove(member_openid, at)`；
2. 收到 `GROUP_MEMBER_REMOVE` 且 openid 命中 → 清 pending，删站内成员；
3. 超时（60 秒）未收到 → 站内照删（接口已返回 success），只记日志，**不回滚**；
4. 事件先到（对方自己退了）→ 没有 pending 也照常删站内成员。

**不做轮询拉取**：`/members` 是白名单拉不到；即便能拉，为一次删除做全量对账也不成比例。

**本轮实现到哪一步**（2026-11-29）：`remove_member_from_channel`（通道先删）与「通道返回 success
后再删站内」已落地；`pending_remove` 与 `GROUP_MEMBER_REMOVE` 对账**尚未实现**——现在的行为是
「通道说 success 就删站内」，不等待事件。影响面有限：`batch_remove_members` 本身没有逐人结果，
事件只用来区分「我们移出的」和「对方自己退的」，缺它时日志里只看到一个成员消失。
补齐时在插件 `_on_event` 加一个分支即可（按 openid 反查 `external_identities` 删站内成员）。

### 6.3 AI 作为操作者

**已实现**（2026-11-29）：`chat/gm.remove_member` 增加关键字参数 `operator_type`（默认 `"human"`，
既有调用点无需改动），操作者按 `(operator_type, operator_id)` 查：

- 人类操作者：`("human", user_id)`
- AI 操作者：`("ai", agent.user_id)`（`ai_sender_id` 同一套换算）

工具 `remove_group_member`（`tools/chat_social/`）声明 `requires={CAP_CHANNEL_MANAGE}`，
所以它只在「本群通道侧确实能管」时出现；AI 不是站内管理员时照样拒绝——通道探测只决定
**QQ 侧做不做得到**，不改变站内权限。

授权判定不变：操作者必须是该群 owner/admin 之一。AI 的站内 admin 身份仍来自 `group_members.role`（人工授予），**不来自通道探测**；通道探测只决定「能不能在 QQ 侧执行」。

---

## 7 发文件

### 7.1 三种上传方式

| 方式 | 上限 | 用在哪 |
|---|---|---|
| 二进制直传 `file_data` | **5MB** | 小文件（现状唯一实现，卡的是 15MB ← bug） |
| URL 上传 `url` | 200MB | 文件已在公网 |
| 分片上传 `upload_prepare` → PUT → `part_finish` → 合并 | 200MB | 本地大文件（推荐） |

### 7.2 落点

`gateway.upload_media` 按大小分流：

```
size <= 5MB            → file_data 直传（改卡口）
5MB < size <= 200MB    → 分片上传
size > 200MB           → 本地拒绝，明说上限
```

`media.py` 常量按官方口径重写：`DIRECT_UPLOAD_MAX = 5MB`、`MEDIA_HARD_MAX = 200MB`，删掉「单次上传 20MB」那句错注释。

### 7.3 出站

`outbound.py` 的附件循环从「只发语音/图片」扩成三类：

| 附件类型 | file_type | 兜底 |
|---|---|---|
| 语音（mp3） | 3 | 失败退 4（现有逻辑保留） |
| 图片 | 1 | 无（超 20MB 官方自动降级成文件，我们不拦） |
| **其他任意文件** | **4** | 无 |

被动模式下每个附件各占一次被动回复额度；主动模式下每个附件各占一条主动消息（计入每群 24 小时 1000 条）。被动额度不足或发送失败时如实记 `media_skipped`。

### 7.4 声明翻转

`plugin.json` 的 `"supports_files": true`。平台侧 `channel_rules` 的「发不了文件」那句由 `files_supported` 驱动，会自动消失，不需要改文案。

---

## 8 插件工具与能力版本化（本轮补的缺口）

现状：`ensure_platform_version` 取 `ToolRegistry.get_all_definitions()`（**含插件工具**），但**只在启动时跑一次**（`bootstrap.py`，在 `_startup_plugins` 之后）。控制台启停插件走 `routers/plugins.py` 的 `apply_skill_plugins`，**这些路径都不重新版本化**。

后果：

1. 运行期启停插件 → 工具增删 → tools 数组现算能调，但「能力变更通知」不发、目录文字不更新 → **能调但 AI 不知道自己有**；
2. 下次重启一次性补发一批延迟通知，语义错乱。

修法：

- 插件加载/卸载后重新 `ensure_platform_version`（幂等，哈希没变就不写版本）；
- 插件自带工具必须 `register_segment` 声明技能段，否则目录里段名回落成 key；
- 本轮新增的管理工具遵守同一条：**工具变化走版本化通知，能力可见性走运行期闸门**，两者不混。

---

## 9 文案与契约清单

| 位置 | 改什么 |
|---|---|
| `plugin.json` → `channel.limits`（三语） | 群 5 分钟/5 次 → 群 60 分钟、次数按管理员身份（5/50），并补「能发文件」 |
| `plugin.json` → `channel.prompt_rules` | 「最多只能回 5 句（群 5 分钟）」→ 新口径 |
| `plugin.json` → `channel` | `supports_files: true`；新增管理能力声明 |
| `plugins/qq-channel/README.md` | 同上口径 |
| `docs/agent-channels.md` | §能力表（窗口/次数/撤回/发文件）；删掉「普通文件仍是文字占位」 |
| `common.py` / `gateway.py` / `outbound.py` 注释 | 改成「以快照为准 + 官方下限」 |
| 测试夹具 `test_channel_pairing.py` / `test_qq_channel_plugin.py` 注释 | 同上 |

---

## 10 降级

`bot_state` 若因白名单返回 11253（**待实测**）：

- `source = "unknown"`，`can_manage = False`；
- 管理工具**不出现**（宁缺勿假）；
- 回复额度按官方下限（60 分钟 / 5 次）；
- 群设置面板如实显示「无法确认本群管理权限」，并提供「重新检测」按钮；
- 某次管理操作成功后，可把该群标记为「已确认可管理」（`source = "observed"`），**只持续到重启**。

---

## 11 测试

| 用例 | 断言 |
|---|---|
| 探测成功 → 工具出现 | `requires={"channel_manage"}` 的工具在 `can_manage=True` 时出现，否则消失 |
| 探测失败 → 保守 | `source="unknown"` 时管理工具不出现、额度是下限 |
| 多通道取保守 | 一条 admin + 一条 unknown → 不能管理 |
| 事件失效 | `GROUP_MSG_RECEIVE` 到达后缓存作废，下次读取重探 |
| 额度派生 | admin → (3600, 50)；member → (3600, 5)；`DM_MAX` 恒 4 |
| 一请求一快照 | 同一轮多次取快照返回同一对象（禁止抖动） |
| 删成员顺序 | 通道成功才删站内；通道失败站内不动 |
| 删成员无权限 | 本地拒绝，**不发出任何 HTTP 请求** |
| 删成员对账 | pending 命中事件后清；超时只记日志不回滚 |
| 错误码映射 | 40103011/40103012/40062003 → 各自的用户可读提示 |
| 发文件分流 | ≤5MB 直传；>5MB 分片；>200MB 本地拒绝 |
| badge 派生 | 站内 admin + 通道 admin → 两个 badge；成员无 badge |
| 插件工具版本化 | 启停插件后平台能力版本前进；两次相同不重复写 |

---

## 12 分期

| 期 | 内容 | 状态 |
|---|---|---|
| P1 | 快照 + 额度派生 + 文案全量更新（先把「说错的事实」修掉） | ✅ 已落地：`caps.py` + `inbound._caps_of` + `gateway.bot_state` + `outbound` 按快照取额度 |
| P2 | 发文件（直传卡口修正 + 分片上传 + `supports_files`） | ✅ 已落地：`media.DIRECT_UPLOAD_MAX / MEDIA_HARD_MAX` + `gateway._upload_chunked` + `outbound` 三类分流 |
| P3 | 工具可见性 + badge 派生 + 前端渲染 | ✅ 已落地：`ToolPlugin.requires` + `get_allowed_tools(caps)` + `channel_caps` + 【能力变化】通知；`member_badges` + `managed_member_ids` + `<MemberBadges />`（三语） |
| P4 | 删成员协调（AI 操作者 + 顺序 + 对账）、禁言、入群审批 | 移出成员 ✅（`operator_type` + 通道先删 + `remove_group_member` 工具）；事件对账、禁言、入群审批待做 |
| P5 | 插件工具版本化缺口修复 + 文档收尾 | 待做 |

每期都要过：后端全量测试、`tsc`、四条前端闸、`changelog`。

# 通道能力快照

> **状态**：设计已定，实施中
> **涉及**：\`backend/plugins/qq-channel/**\`、\`backend/app/services/plugin/channel.py\`、\`backend/app/services/plugin/environment.py\`、\`backend/app/tools/base.py\`、\`backend/app/chat/gm.py\`、\`frontend/src/components/GroupSettingsPanel.tsx\`
> **起因**：QQ 机器人 2026 年放开了三件事（发文件、群管理接口、被动回复窗口），我们的声明与代码还停在旧规矩上

---

## 1 问题

### 1.1 腾讯这边变了

| 变化 | 官方依据 |
|---|---|
| 富媒体支持发**任意格式文件**（\`file_type=4\`，软限/硬限 200MB） | 富媒体消息概述 / 群聊富媒体上传 |
| 被动回复**有效期** 5 分钟 → **60 分钟**（无附加条件） | changelog 20261117 |
| 被动回复**次数** 5 → **50**，条件是「机器人开发者（机器人账号的管理员）为群主或管理员」 | changelog 20261117 |
| 新增**群聊管理**接口族（群信息、群内状态、入群审批、禁言、批量移除） | 群聊管理 |
| 撤回支持按错误码区分「已被其他成员撤回」「已被本机器人撤回」 | changelog 20261127 |

### 1.2 我们这边四处不一致

| 位置 | 现状 | 问题 |
|---|---|---|
| \`plugins/qq-channel/plugin.json\` | \`"supports_files": false\` | 平台据此告诉 AI「发不了文件」（\`channel.py\` 的 \`channel_rules\`），\`send_file\` 永远留在站内 |
| \`plugins/qq-channel/outbound.py\` | 只发语音与图片 | 任意文件没有出口；唯一 \`file_type=4\` 藏在语音兜底里 |
| \`plugins/qq-channel/common.py\` | \`GROUP_WINDOW, GROUP_MAX = 300, 5\` | 与官方新规不符，且 50 次是**有条件的** |
| \`plugins/qq-channel/media.py\` | \`MAX_UPLOAD_BYTES = 15MB\`，注释写「单次上传 20MB」 | **真 bug**：二进制直传官方上限 **5MB**，6MB 的图今天就会被拒 |
| \`docs/agent-channels.md\` | 「普通文件仍是文字占位」「群 5 分钟 / 5 次」 | 用户可见文档与实现同时过期 |
| 管理能力 | 完全没有 | 群主给了管理员也用不上 |

### 1.3 两条无法绕开的约束

1. **腾讯不推身份/权限事件**。群事件只有 7 个（进群、退群、消息接收开/关、成员增减、入群申请），**没有「被设为管理员」**。全部走事件驱动不可行。
2. **群成员列表/成员信息是内邀白名单**。\`GET /v2/groups/{openid}/members\`、\`/members/{openid}\` 报 11253。「拉一份名单对账」这条路也走不通。

这决定了唯一可行的模型：**主动探测 + 缓存 + 派生**。

---

## 2 四条铁律

1. **单一事实来源**：通道事实只存在于两处——\`plugin.json\`（静态声明）+ 一次 \`bot_state\` 探测结果（动态观测）。别处一律引用。
2. **不镜像外部状态**：**不把 QQ 侧角色写进 \`group_members.role\`**。外部事实随时会变且变化不通知我们，写进本地表就没有回收依据。要的是能力，不是角色。
3. **派生，不复制**：工具可见性、出站额度、成员 badge、管理操作放行，全部是快照的函数。没有「同步任务」，因此没有「不一致」这一类故障。
4. **契约集中**：\`5 / 50\`、\`5 分钟 / 60 分钟\` 这类数字只有一处常量或一处声明，其余引用它。文档、注释、i18n 文案都算引用。

---

## 3 职责边界

| 谁 | 管什么 | 不管什么 |
|---|---|---|
| 插件 \`qq-channel\` | 怎么问腾讯（\`bot_state\`、上传、删除成员、禁言）、把 QQ 错误码翻译成语义错误、按快照决定自己的出站额度 | 站内成员表、站内角色、工具名单 |
| 平台 | 缓存快照、派生工具可见性、派生 badge、协调「先通道后站内」的删除顺序、把能力变化并入通道变化通知 | QQ 协议细节、腾讯错误码含义 |

与现有的 \`files_supported\` / \`refresh_group_facts\` / \`observed_full_mode\` 是同一条线：**插件声明与观测，平台判定与派生**。不新增第三种模式。

---

## 4 能力快照

### 4.1 结构

\`\`\`python
ChannelCaps = {
    "instance": str,          # 通道实例
    "channel_group_id": str,  # 通道侧群 openid
    "member_role": str,       # owner | admin | member   ← 机器人自己
    "allow_proactive_msg": bool,
    "recv_msg_setting": str,  # all | only_mention | mention_and_context
    "observed_at": float,
    "source": str,            # "probe" | "observed" | "unknown"
}
\`\`\`

### 4.2 派生出的判定

| 判定 | 规则 |
|---|---|
| \`can_manage\` | \`member_role in ("owner", "admin")\` |
| \`can_remove_members\` | \`can_manage\`（是否真被群主授权，只能靠调用时错误码确认） |
| \`reply_max\` | \`can_manage\` → 50；否则 5 |
| \`reply_window\` | 恒 3600（官方无条件放宽） |
| \`recv_full\` | \`recv_msg_setting == "all"\`；未知时 \`None\`（不猜） |

### 4.3 失效与刷新

| 时机 | 动作 |
|---|---|
| 群设置「手动拉取信息」（\`POST /groups/{id}/channel/refresh\`） | 强制探测一次 |
| 收到 \`GROUP_MSG_RECEIVE\` / \`GROUP_MSG_REJECT\` | 作废缓存（官方唯一会推的相关变化） |
| 收到 \`GROUP_ADD_ROBOT\` / \`GROUP_DEL_ROBOT\` | 作废缓存 |
| TTL 10 分钟 | 过期后下次读取重探 |
| 管理操作返回权限类错误码 | 作废缓存（下次重探看到真实身份） |

**不落库**：与 \`_live_group_facts\` 同一条理由——运行期观测，重启后重新探。落库就要处理「库里的身份比真实身份新」这类问题，收益为零。

### 4.4 多通道合并

与 \`_brief_full_mode\` 一致：**取最保守**——任一条通道说不能管理，就当不能管理。说错了 AI 会拿它当事实去跟人对话。

### 4.5 缓存命中纪律（硬约束）

工具集合的每一次变化都会让请求末尾那段重新计费（实测：末尾加第 11 个工具 → hit 11648 / miss 482）。所以：

- **一轮只取一次**快照，整轮共用；禁止每个工具各问一次。
- **禁止探测抖动**：读缓存不得触发探测（只有 \`force\` 与事件、TTL 才探测）。
- **能力变化并入既有通道变化通知**（\`environment.py\` 的 \`_change_text\`，「【通道变化】…以这条为准」，\`drop_on_unlock\`），不新造机制、不重写前缀。
- 可见性判定本身是**纯函数**：同样的快照必然产出同样的工具集合。

---

## 5 四个派生

### 5.1 工具可见性（不是管理员就不给工具）

\`ToolPlugin\` 新增声明：

\`\`\`python
requires: frozenset[str] = frozenset()   # 例如 {"channel_manage"}
\`\`\`

\`ToolRegistry.get_allowed_tools()\` 增加可选实参 \`caps\`（本轮已算好的能力集），过滤掉 \`requires\` 未满足的工具。

**为什么放在这个出口**：它已经是工具名单的唯一出口，且已有 \`tool_scope\` / \`thinking_enabled\` / \`delay_reply_allowed\` 三个同类运行期过滤器。加第四个不引入新模式。

**为什么不是「给了工具、执行时拒绝」**：模型看见工具就会规划它。给一个注定失败的工具有两个代价——白烧 schema token、诱导模型对用户许下做不到的承诺。**在列表里就消失**是唯一诚实的做法。

**能力未知（探测失败）时一律不给**。宁可少一个能力，不可多一个幻觉。

### 5.2 出站额度

\`common.py\` 的常量降级为「官方下限」，实际取值按快照：

\`\`\`python
window = caps.reply_window or GROUP_WINDOW_MIN     # 3600
limit  = caps.reply_max    or GROUP_MAX_MIN        # 50 / 5
\`\`\`

⚠️ **\`DM_MAX = 4\` 不动**。那是单聊会话自身的上限（实测），官方 50 次那条只适用于「用群的 msg_id 回私聊」这一新场景。混用会把私聊额度放大 12 倍。

### 5.3 成员 badge

**两个正交维度，不是一个枚举**：

| 维度 | 来源 | 覆盖范围 |
|---|---|---|
| 站内角色 | \`group_members.role\` | 所有成员（群主 / 管理员） |
| 通道身份 | \`bot_state.member_role\` | **只有机器人自己** |

第二维的天花板是内邀白名单：拿不到「其他人在 QQ 群里是不是管理员」。所以「Q 群管理员」当前只能标在 AI 成员身上；白名单通过后只扩展数据来源，渲染层不动。

后端唯一派生函数：

\`\`\`python
def member_badges(member: dict, caps: ChannelCaps | None) -> list[dict]:
    """返回有序 badge：[{kind, label_key, tone}]，前端只渲染不判断"""
\`\`\`

前端 \`<MemberBadges />\` 只做映射：\`kind → i18n key → 颜色\`。**前端不写任何 \`role === 'admin'\` 判断**。

### 5.4 管理操作放行

| 动作 | 前置判定 | 失败反馈 |
|---|---|---|
| 撤回**别人的**消息 | \`can_manage\` | 不是管理员：本地拒绝 |
| 撤回**自己的**消息 | 恒允许（2 分钟内） | \`40064004\` 超时 / \`40064009\` 已被他人撤回 / \`40064010\` 已撤过 |
| 删除成员 | 目标是通道侧成员时需 \`can_manage\` | \`40103012\` 群主关了开关 / \`40103011\` 管理端关了开关 |
| 禁言 | \`can_manage\` | 不能禁言群主/管理员/机器人（官方限制） |

---

## 6 删除成员

### 6.1 判定与顺序

\`\`\`
目标成员
 ├─ 站内成员（无通道身份映射） → 走站内 remove_member
 └─ 通道侧成员
      ├─ 无 can_manage → 本地拒绝 + 提示（不发请求）
      └─ 有 can_manage → 先 QQ（batch_remove_members）→ 成功后再删站内 → 等事件对账
\`\`\`

**必须通道在前**：反过来一旦通道侧失败，站内已经删了，两边永久不一致，且没有补偿入口（成员列表接口是白名单，补不回来）。

### 6.2 结果确认

官方只给整体结果 \`{"remove_members_result": "success"}\`，没有逐人结果、没有部分成功表达。确认靠事件：

- \`GROUP_MEMBER_REMOVE\`：「群成员退出或被移出群聊时触发」（被移出也推）
- 事件体只有 \`member_openid\` / \`user_openid\` / \`timestamp\`，**没有 reason，也没有操作人**

对账规则：

1. 发出删除请求 → 记 \`pending_remove(member_openid, at)\`；
2. 收到 \`GROUP_MEMBER_REMOVE\` 且 openid 命中 → 清 pending，删站内成员；
3. 超时（60 秒）未收到 → 站内照删（接口已返回 success），只记日志，**不回滚**；
4. 事件先到（对方自己退了）→ 没有 pending 也照常删站内成员。

**不做轮询拉取**：\`/members\` 是白名单拉不到；即便能拉，为一次删除做全量对账也不成比例。

### 6.3 AI 作为操作者

现状 \`chat/gm.py: remove_member\` 硬编码 \`_get_member(db, group_id, "human", operator_id)\` —— **AI 根本当不了操作者**。改为按 \`(member_type, member_id)\` 取操作者：

- 人类操作者：\`("human", user_id)\`
- AI 操作者：\`("ai", agent.user_id)\`（\`ai_sender_id\` 同一套换算）

授权判定不变：操作者必须是该群 owner/admin 之一。AI 的站内 admin 身份仍来自 \`group_members.role\`（人工授予），**不来自通道探测**；通道探测只决定「能不能在 QQ 侧执行」。

---

## 7 发文件

### 7.1 三种上传方式

| 方式 | 上限 | 用在哪 |
|---|---|---|
| 二进制直传 \`file_data\` | **5MB** | 小文件（现状唯一实现，卡的是 15MB ← bug） |
| URL 上传 \`url\` | 200MB | 文件已在公网 |
| 分片上传 \`upload_prepare\` → PUT → \`part_finish\` → 合并 | 200MB | 本地大文件（推荐） |

### 7.2 落点

\`gateway.upload_media\` 按大小分流：

\`\`\`
size <= 5MB            → file_data 直传（改卡口）
5MB < size <= 200MB    → 分片上传
size > 200MB           → 本地拒绝，明说上限
\`\`\`

\`media.py\` 常量按官方口径重写：\`DIRECT_UPLOAD_MAX = 5MB\`、\`MEDIA_HARD_MAX = 200MB\`，删掉「单次上传 20MB」那句错注释。

### 7.3 出站

\`outbound.py\` 的附件循环从「只发语音/图片」扩成三类：

| 附件类型 | file_type | 兜底 |
|---|---|---|
| 语音（mp3） | 3 | 失败退 4（现有逻辑保留） |
| 图片 | 1 | 无（超 20MB 官方自动降级成文件，我们不拦） |
| **其他任意文件** | **4** | 无 |

每个附件各占一次被动回复额度；额度不够时如实记 \`media_skipped\`（现状已如此）。

### 7.4 声明翻转

\`plugin.json\` 的 \`"supports_files": true\`。平台侧 \`channel_rules\` 的「发不了文件」那句由 \`files_supported\` 驱动，会自动消失，不需要改文案。

---

## 8 插件工具与能力版本化（本轮补的缺口）

现状：\`ensure_platform_version\` 取 \`ToolRegistry.get_all_definitions()\`（**含插件工具**），但**只在启动时跑一次**（\`bootstrap.py\`，在 \`_startup_plugins\` 之后）。控制台启停插件走 \`routers/plugins.py\` 的 \`apply_skill_plugins\`，**这些路径都不重新版本化**。

后果：

1. 运行期启停插件 → 工具增删 → tools 数组现算能调，但「能力变更通知」不发、目录文字不更新 → **能调但 AI 不知道自己有**；
2. 下次重启一次性补发一批延迟通知，语义错乱。

修法：

- 插件加载/卸载后重新 \`ensure_platform_version\`（幂等，哈希没变就不写版本）；
- 插件自带工具必须 \`register_segment\` 声明技能段，否则目录里段名回落成 key；
- 本轮新增的管理工具遵守同一条：**工具变化走版本化通知，能力可见性走运行期闸门**，两者不混。

---

## 9 文案与契约清单

| 位置 | 改什么 |
|---|---|
| \`plugin.json\` → \`channel.limits\`（三语） | 群 5 分钟/5 次 → 群 60 分钟、次数按管理员身份（5/50），并补「能发文件」 |
| \`plugin.json\` → \`channel.prompt_rules\` | 「最多只能回 5 句（群 5 分钟）」→ 新口径 |
| \`plugin.json\` → \`channel\` | \`supports_files: true\`；新增管理能力声明 |
| \`plugins/qq-channel/README.md\` | 同上口径 |
| \`docs/agent-channels.md\` | §能力表（窗口/次数/撤回/发文件）；删掉「普通文件仍是文字占位」 |
| \`common.py\` / \`gateway.py\` / \`outbound.py\` 注释 | 改成「以快照为准 + 官方下限」 |
| 测试夹具 \`test_channel_pairing.py\` / \`test_qq_channel_plugin.py\` 注释 | 同上 |

---

## 10 降级

\`bot_state\` 若因白名单返回 11253（**待实测**）：

- \`source = "unknown"\`，\`can_manage = False\`；
- 管理工具**不出现**（宁缺勿假）；
- 回复额度按官方下限（60 分钟 / 5 次）；
- 群设置面板如实显示「无法确认本群管理权限」，并提供「重新检测」按钮；
- 某次管理操作成功后，可把该群标记为「已确认可管理」（\`source = "observed"\`），**只持续到重启**。

---

## 11 测试

| 用例 | 断言 |
|---|---|
| 探测成功 → 工具出现 | \`requires={"channel_manage"}\` 的工具在 \`can_manage=True\` 时出现，否则消失 |
| 探测失败 → 保守 | \`source="unknown"\` 时管理工具不出现、额度是下限 |
| 多通道取保守 | 一条 admin + 一条 unknown → 不能管理 |
| 事件失效 | \`GROUP_MSG_RECEIVE\` 到达后缓存作废，下次读取重探 |
| 额度派生 | admin → (3600, 50)；member → (3600, 5)；\`DM_MAX\` 恒 4 |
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

| 期 | 内容 |
|---|---|
| P1 | 快照 + 额度派生 + 文案全量更新（先把「说错的事实」修掉） |
| P2 | 发文件（直传卡口修正 + 分片上传 + \`supports_files\`） |
| P3 | 工具可见性 + badge 派生 + 前端渲染 |
| P4 | 删成员协调（AI 操作者 + 顺序 + 对账）、禁言、入群审批 |
| P5 | 插件工具版本化缺口修复 + 文档收尾 |

每期都要过：后端全量测试、\`tsc\`、四条前端闸、\`changelog\`。

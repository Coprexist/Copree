# 会话未读与已读状态

本文说明群聊与私信共用的未读计数口径、已读接口契约、前端状态更新规则与验证方式。未读计数的唯一来源是 `backend/app/chat/unread.py`。

## 1. 数据与口径

- 已读位存放在 `group_members.last_read_message_id`、`dm_sessions.user1_last_read_message_id` 与 `dm_sessions.user2_last_read_message_id`。已读位为 `NULL` 时按 0 计算。
- 未读消息满足两个条件：消息 id 大于当前用户的已读位，发送者不是当前用户。群聊排除 `sender_type = "human"` 且 `sender_id` 为当前用户的消息；私信排除 `sender_id` 为当前用户的消息。
- `first_unread_message_id` 取未读消息中 id 最小的一条；`last_message_id` 取会话当前最大消息 id。
- 已读位只前进不回退。发送私信时发送者的已读位推进到本条消息；回复即已读，发送动作同时把本条之前对方发来的消息标记 `read_at`。
- 同一 `created_at` 的消息以 id 作为第二排序键。群聊消息与游标分页按 id 排序；私信按 `created_at` 排序后以 id 兜底。首屏最新消息、分页游标与未读区间上界都取消息 id 的最大值。

## 2. 已读接口

`POST /dm/{session_id}/read` 与 `POST /groups/{group_id}/read` 使用同一套语义：

- 请求体省略，或 `last_read_message_id` 为 `null`：服务端把已读位推进到请求时的会话最大消息 id。
- 请求体指定 `last_read_message_id`：服务端先校验消息属于该会话，再推进已读位；已读位小于当前值时保持当前值。
- 消息不属于会话时返回 400。
- 响应保留原有字段：私信返回 `ok` 与 `read_count`，群聊返回 `ok` 与 `updated`。
- 响应同时返回服务端事务内计算的权威状态，字段名与会话列表接口一致：

| 字段 | 含义 |
| --- | --- |
| `unread_count` | 当前用户未读消息条数 |
| `first_unread_message_id` | 未读消息中 id 最小的一条，没有未读时为 `null` |
| `last_read_message_id` | 当前用户本次请求后的已读位 |
| `last_message_id` | 计算快照时会话最大消息 id |

两个路由先调用 `mark_dm_read` 或 `mark_group_read` 推进已读位，再调用 `app/chat/unread.py` 的 `dm_read_state` 或 `group_read_state` 组装快照。

## 3. 前端更新规则

### 3.1 已读上报

- `hooks/useReadCursor.ts` 合并同一会话的已读目标：两个具体消息 id 取较大值，`null` 表示推进到服务端最新消息并优先于具体消息 id。
- 同一时刻只有一个已读请求在途。400 毫秒内的多次触发合并为一次；切换会话或卸载时立即发出待发目标。
- 打开会话且页面可见时，首屏加载完成后的自动标读不携带 `last_read_message_id`，由服务端把已读位推进到请求时的最大消息 id。
- 贴底跟随且页面可见时，新消息到达或回到最新后按客户端已知最大消息 id 上报。滚离底部时不推进已读位。
- 入场后到达的实时消息被已读前沿覆盖（滚动停止 80 毫秒后，消息区可见范围内达到可见比例的最新一条消息为前沿）时，`ChatView` 按已看消息的最大 id 上报已读，不要求贴底；否则服务端未读位停留在入场时刻，离开会话或刷新后未读会重新出现。
- 请求成功后，`useReadCursor` 更新该会话已确认的最大已读位置，并把响应交给 `applyReadSnapshot`。
- 响应缺少合法快照（旧后端或异常响应）或请求失败时，重拉 `/groups` 与 `/dm/sessions`，用服务端列表覆盖本地未读。

### 3.2 权威快照覆盖本地未读

`utils/chatReadState.ts` 的 `normalizeReadSnapshot` 要求 `unread_count`、`first_unread_message_id`、`last_read_message_id` 与 `last_message_id` 四个字段齐全且类型合法；字段缺失或类型不符时返回 `null`。

`hooks/useChatLists.ts` 的 `applyReadSnapshot` 按以下顺序更新列表项：

1. 本地会话最后消息 id 大于快照的 `last_message_id` 时，快照已过期，直接丢弃。
2. 其余情况用快照的 `unread_count`、`first_unread_message_id` 与 `last_message_id` 覆盖列表项；`unread_count` 为 0 时同时清除首条未读与群聊点名标记。
3. 快照带来列表尚未知的更新消息，或群聊仍有未读时，重拉会话列表补齐预览与点名状态。

### 3.3 实时消息与服务端快照的先后顺序

实时消息到达时，`applyIncomingMessage` 先比较消息 id 与会话列表的最后消息 id：

- 消息 id 小于最后消息 id：忽略该消息，不覆盖预览与未读。
- 消息 id 等于最后消息 id：只更新预览与时间，不增加未读。该消息已由服务端快照计入或已读。
- 消息 id 大于最后消息 id，或消息没有 id：按原有规则更新预览、时间与未读。当前用户打开且页面可见的会话保持未读为 0，自己发出的消息不计未读。

这组判据保证服务端快照与两条 WebSocket 连接（会话连接、常驻通知连接）的推送以任意顺序到达时，未读计数不重复累计。

### 3.4 入场未读与离开会话

- 进入会话时，`openConversationUnread` 从会话列表取一次 `first_unread_message_id`、`last_message_id` 与 `unread_count` 作为未读线区间，并立即清除本地角标。
- 离开会话时，只恢复服务端尚未确认的未读：页面不可见导致未自动标读的入场未读，以及入场后未看到且未上报已读的实时消息。
- 已经上报的已读由服务端快照校正；上报失败或响应缺少快照时由 `useReadCursor` 重拉列表校正。

## 4. 纯逻辑与断言

- `frontend/src/utils/chatReadState.ts`：`messageIdBounds`、`normalizeReadSnapshot`、`shouldApplyReadSnapshot`、`incomingMessageRelation`、`mergeReadTarget`。
- `frontend/scripts/check-read-state.mjs`：钉住消息 id 边界、快照字段校验、过期快照拒绝、实时消息分类与已读目标合并。
- `ChatView` 使用 `messageIdBounds` 维护分页游标、断线补漏起点与首屏未读上界；负数的临时消息不参与边界计算。
- `useChatLists` 使用 `findConversation` 与 `patchConversation` 统一群聊与私信列表项的定位和就地更新。

## 5. 回归测试

- `backend/tests/test_unread_positions.py`：已读位单调前进、越权与跨会话消息校验、群聊与私信已读接口返回权威快照。
- `backend/tests/test_dm_mark_read.py`：只标记对方消息、重复调用幂等、好友申请通过流程中附言与通过通知共用 `created_at` 时，不传目标的标读请求清空发起方未读并返回零未读快照。
- `backend/tests/test_message_pagination.py`：群聊与私信在相同 `created_at` 下的首屏、`before_id` 与 `after_id` 分页顺序。

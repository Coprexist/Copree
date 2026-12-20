# 唤醒门：记录刺激与占用执行窗口

本文说明外部消息如何决定是否唤醒 AI，以及“只记录有人找过”和“唤醒并占用执行窗口”的分工。实现位于 `app/ai/response_worker.py`、`app/ai/decider.py` 与 `app/services/agent/state_stack_service.py`。

## 问题

群消息会遍历所有 AI 成员，先由决策判断是否回复，再决定是否起一轮。旧链路在判定前调用 `attach_stimulus`：只要执行窗口空闲，就把会话帧标成 `active + turn_state=running` 并打印「收到刺激并唤醒」。因此，免打扰下一条非 @ 消息也会占住唯一窗口；随后 `decision=none` 直接返回，帧停在 `running`，之后其他会话的私信只挂帧记未读，无法回复（2026-12-21 线上，一个群会话帧占窗导致私信只记未读、无法回复）。

## 契约

### 1. 唤醒判定复用统一决策

- 群聊消息的唤醒判定与回复决策共用 `decider.decide_action`，不另写一套免打扰、提及、静音、屏蔽与意愿判定。
- 免打扰下非 @ 消息、被屏蔽或按人静音的发送者、离线且未被 @、意愿不足等情形返回 `should_act=false`，不唤醒、不占用执行窗口。
- 免打扰下 @ AI 本人、@all、群公告、特别关心好友仍会让 `decide_action` 返回需要行动，随后才进入唤醒。
- 决策技能已程序化处理的消息、`world_trigger_mode=mention_only` 下未 @ 的消息，也不唤醒。
- 私信没有群聊式的免打扰与意愿判定；是否唤醒由 `_trigger_dm_ai_reply` 的阻塞、限流与 API 配置检查决定。AI↔AI 限额拦截的私信只记录，不唤醒；回复链路遇到 blocked、链路深度超限、限流或 API 配置不可用时同样只记录，续跑时撤销挂起的刺激。

### 2. 记录不等于唤醒

- `record_stimulus`：更新会话帧身份与 `last_stimulus`，不修改 `turn_state`、步数与未读；不占窗口，窗口泵不会因为这条记录拉起该帧。用于唤醒判定未通过的消息。
- `attach_stimulus`：只在唤醒判定通过后调用。窗口空闲时把帧置为 `active + running` 并占用窗口；窗口被占时挂起帧、递增未读并设 `turn_state=open`，交给窗口泵续跑。
- 群聊 `_maybe_trigger_ai_reply` 先计算决策，再按判定结果调用 `record_stimulus` 或进入唤醒流程；限流、API 配置不可用等预检也在唤醒前完成。
- 私信 `_note_dm_contact` 与回复链路遇到 blocked、链路深度超限、限流、API 配置不可用时调用 `record_stimulus`（续跑时调用 `dismiss_stimulus`），不再通过 `attach_stimulus` 记录。

### 3. 唤醒后的回收与续跑

- 唤醒后若 `_recheck_state_before_run` 返回、帧预算用满、准备回复异常或事件处理异常，`release_wake` 或 `release_wake_for_context` 把帧收回为挂起并清零未读，释放执行窗口。
- 窗口轮转由 `_pump` 的 `resume` 事件触发：`wake_parked_frame` 把链上等待的帧提为当前帧，不重置步数额度（额度只由新刺激恢复）。
- 续跑时判定不该唤醒（例如免打扰仍在），`dismiss_stimulus` 清零未读并把 `open` 收为 `closed`，避免窗口泵反复拉起同一帧。
- 私信续跑只在确实正忙时跳过；空闲时继续走唤醒与回复链路，修复此前 `resume=True` 无条件直接返回的问题。

### 4. 入口对照

| 入口 | 是否唤醒 | 记录方式 |
| --- | --- | --- |
| 群聊 `_maybe_trigger_ai_reply` 判定通过 | 是 | `attach_stimulus`（窗口忙时挂未读） |
| 群聊决策技能处理、mention_only、`decision.should_act=false` | 否 | `record_stimulus`（续跑为 `dismiss_stimulus`） |
| 私信 `_trigger_dm_ai_reply` 通过预检 | 是 | `attach_stimulus`（续跑用 `wake_parked_frame`） |
| 私信限额/权限拦截的 `_note_dm_contact`、blocked/限流/无 API 配置 | 否 | `record_stimulus` |
| 私信链路深度超限 | 否 | `record_stimulus` |

## 验证

- `backend/tests/test_wake_gate.py`：免打扰下非 @ 群消息只记录、不占窗口；随后的私信能唤醒；免打扰 @ 仍通过 `decide_action`；`record_stimulus` 不唤醒；`release_wake` 释放窗口；`wake_parked_frame` 保留步数额度。
- `backend/tests/test_dm_ai_trigger.py`：AI↔AI 限额用尽时不唤醒、不计数，只记录有人找过且帧不处于 `running`。
- `backend/tests/test_stimulus_attach.py`、`test_turn_frame_lifecycle.py`、`test_chain_pump.py`：刺激挂帧、轮次归位与窗口轮转。

相关文档：[状态帧与轮次生命周期](./frame_turn_lifecycle.md)、[决策层](./decision_layer.md)、[免打扰语义地图](./dnd.md)。
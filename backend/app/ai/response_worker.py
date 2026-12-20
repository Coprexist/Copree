# 从 services/ai_response_worker.py 搬迁而来
"""
AI 响应 Worker — 极薄大脑

职责：
- 维护全局状态（message_queue / _thinking_state / _agent_locks）
- 信号路由（ai_response_worker → _process_event）
- 编排入口（_maybe_trigger_ai_reply / _trigger_dm_ai_reply）

AI 执行的"肌肉"已抽离到：
  - app.ai.executor:  _tool_call_loop / _get_api_config / _send_system_error / ...
  - app.ai.alarm:     alarm_scheduler / _process_alarm_event / ...
"""
import asyncio
import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy import select
from app.database import work_session
from app.models.agent import Agent as AgentModel
from app.models.group import Group, GroupMember
from app.models.user import User
from app.config import settings
from app.chat import chat_api
from app.utils.display_name import display_name
from app.utils.text import extract_mentions as _extract_mentions, check_mention as _check_mention
from app.utils.crypto import APIKeyDecryptError
from app.ai.executor import (
    _tool_call_loop, _get_api_config, _check_rate_limit, _send_system_error,
    _send_system_error_notification, add_pending_interrupt, drain_pending_interrupts,
    is_agent_running, mark_agent_running, restore_pending_interrupts, unmark_agent_running,
)
from app.ai.alarm import _process_alarm_event, _process_world_event
from app.ai.failure_watch import FailureAlert, failure_watch
from app.services.infrastructure import capacity
from app.services.infrastructure.metrics_collector import metrics
from app.services.agent_endpoint import events as _endpoint_events
from app.services.inbound.event import (
    KIND_ALARM, KIND_DM, KIND_MESSAGE, KIND_RESUME, KIND_TRIGGER, KIND_WORLD_EVENT,
    InboundEvent,
)
# 活动状态（谁此刻在想 / 在输入）只有一份，在 app.ai.activity_state。这里 re-export 旧名：
# executor 与两个 router 一直从本模块取，换 import 路径只会制造无谓的改动面。
from app.ai.activity_state import (
    activity_key,
    begin as begin_activity,
    clear as clear_activity,
    get as get_thinking_state,
    mark as mark_activity_state,
)

logger = logging.getLogger(__name__)

# 全局消息队列（ws.py 推送，worker 消费）
message_queue: asyncio.Queue = asyncio.Queue(maxsize=500)

# 速率限制：{agent_id: last_call_timestamp}
_rate_limit_tracker: dict[int, float] = {}

# AI 并发锁：resonance/custom 类型同一 AI 串行执行 LLM 调用，general/semi_general 不锁
_agent_locks: dict[int, asyncio.Lock] = {}

# 活动状态的内存与生命周期都在 app.ai.activity_state，本模块只负责「什么时候开、什么时候收」


async def _run_serialized(agent, coro, conversation=None):
    """resonance/custom 类型加锁串行，general/semi_general 直接执行。

    conversation 是**这个轮次跑在哪个会话**（与 executor.conversation_of 同形：
    ("group", id) / ("dm", session_id)）。忙时注入按会话判断，标记必须带同一个键——
    不带会话只会往集合里塞一个空串，于是"这个会话忙吗"永远答否，中途消息全去排队。
    """
    if agent.ai_type in ("general", "semi_general"):
        return await coro
    lock = _agent_locks.get(agent.id)
    if lock is None:
        lock = asyncio.Lock()
        _agent_locks[agent.id] = lock
    async with lock:
        await mark_agent_running(agent.id, conversation)
        try:
            return await coro
        finally:
            await unmark_agent_running(agent.id, conversation)


async def _record_without_wake(
    db, agent_id: int, conv_type: str, context_ref: str,
    title: str, actor_name: str, summary: str = "", *, resume: bool = False,
) -> None:
    """唤醒判定未通过：只记录有人找过，不占执行窗口；续跑则撤销挂起的刺激。"""
    from app.services.agent.state_stack_service import dismiss_stimulus, record_stimulus
    try:
        if resume:
            await dismiss_stimulus(db, agent_id, context_ref)
        else:
            await record_stimulus(
                db, agent_id, conv_type, context_ref,
                title=title, actor_name=actor_name, summary=summary,
            )
    except Exception as e:
        logger.warning(f"会话刺激记录失败（非致命）: {e}")


async def _release_woken_frame(
    db, agent_id: int, frame_id: str | None, reason: str,
) -> None:
    """本轮没有实际开跑时回收唤醒；帧已出链时是幂等的。"""
    if not frame_id:
        return
    try:
        from app.services.agent.state_stack_service import release_wake
        await release_wake(db, agent_id, frame_id, reason=reason)
    except Exception as e:
        logger.warning(f"回收未开跑的唤醒失败（非致命）: {e}")


async def _release_wake_on_error(agent_id: int, context_ref: str, reason: str) -> None:
    """事件处理异常时按会话兜底回收唤醒（新开 work_session，避免复用已脏的事务）。"""
    if not agent_id:
        return
    try:
        from app.services.agent.state_stack_service import release_wake_for_context
        async with work_session() as cleanup_db:
            await release_wake_for_context(cleanup_db, agent_id, context_ref, reason=reason)
    except Exception as e:
        logger.warning(f"异常后回收唤醒失败（非致命）: {e}")


# ============================================================
# 主循环
# ============================================================

def _filter_by_only(candidates: list[int], only) -> list[int]:
    """only_ai_ids：忙时重排的事件只叫指定的那个 AI。

    为什么需要：这条消息**原本那次**已经给同群所有 AI 过过一遍了，重排只是补上当时忙着的
    那一个；不限定就会把已经答过、或不打算答的 AI 再叫一遍。
    """
    if not only:
        return candidates
    wanted = {int(x) for x in only}
    return [c for c in candidates if c in wanted]


async def _inject_busy_group_message(agent_id: int, *, group_id: int, content: str,
                                     message_id: int | None, sender_id: int | None,
                                     sender_name: str, sender_type: str = "human",
                                     message_type: str = "normal",
                                     attachments: tuple | None = None) -> None:
    """AI 正忙时：把这条消息投进它**当前那一轮**（下一轮 LLM 调用前注入，见 executor）。

    注入不用等这一轮结束——executor 每轮请求前都会把缓冲拼成一条 user 消息。
    整条链（抢 claim → 当前轮注入 → 轮末重排）见 docs/dev/conversation_history.md §4.2。
    """
    await add_pending_interrupt(agent_id, {
        "type": "user_message",
        "content": content,
        "message_id": message_id,
        "group_id": group_id,
        "sender_id": sender_id,
        "sender_type": sender_type,
        "sender_name": sender_name or "群成员",
        "message_type": message_type,
        "attachments": attachments,
    })


async def _requeue_leftover_interrupts(agent_id: int, ai_user_id: int, group_id: int,
                                       chain_depth: int) -> None:
    """这一轮跑完还没投出去的中断消息 → 自己排一轮（收尾轮之后到达的那条就靠这里）。

    注入点是每轮 LLM 调用**之前**，所以落在最后一次注入之后的消息只会在缓冲里等下一次有人来叫
    ——那时通常谁也不会来。这里把它捞出来重新投回队列，带 only_ai_ids 限定只叫这一个 AI。
    这条兜底在链路里的位置见 docs/dev/conversation_history.md §4.2。
    """
    leftovers = await drain_pending_interrupts(agent_id, group_id=group_id)
    requeued = 0
    for pm in leftovers:
        if pm.get("type") == "notice":
            continue        # 通知是提前量，账本那条才是底子：没赶上就丢掉，不重排也不回写
        if pm.get("type") != "user_message":
            await restore_pending_interrupts(agent_id, [pm])   # 认不出的类型原样放回
            continue
        try:
            message_queue.put_nowait(InboundEvent.message(
                group_id=group_id,
                message_id=pm.get("message_id"),
                content=pm.get("content", ""),
                sender_type=pm.get("sender_type") or "human",
                sender_id=pm.get("sender_id"),
                sender_name=pm.get("sender_name") or "",
                chain_depth=chain_depth,
                message_type=pm.get("message_type") or "normal",
                only_ai_ids=[ai_user_id],
                attachments=pm.get("attachments"),
            ))
            requeued += 1
        except asyncio.QueueFull:
            logger.warning("AI 回复队列已满，忙时到达的消息重排失败（这条不会被回应）")
    if requeued:
        logger.info(f"🔁 AI(agent={agent_id}) 正忙时到达的 {requeued} 条消息改为单独排一轮（群 {group_id}）")


async def _requeue_leftover_dm_interrupts(agent_id: int, session_id: str, chain_depth: int) -> None:
    """私信这一轮跑完还没投出去的中断消息 → 自己排一轮。

    群聊侧一直有这道兜底（_requeue_leftover_interrupts），私信没有：AI 正忙时到达的第二条私信
    会被注入缓冲，而它往往已经过了本轮最后一次注入点，之后没有任何人再叫它——表现出来就是
    「连发两条，只回了一条」。注入点在每轮 LLM 调用之前，链路见
    docs/dev/conversation_history.md §4.2。
    """
    leftovers = await drain_pending_interrupts(agent_id, session_id=session_id)
    requeued = 0
    for pm in leftovers:
        if pm.get("type") == "notice":
            continue        # 通知是提前量，账本那条才是底子：没赶上就丢掉
        if pm.get("type") != "user_message":
            await restore_pending_interrupts(agent_id, [pm])   # 认不出的类型原样放回
            continue
        try:
            message_queue.put_nowait(InboundEvent.dm(
                session_id=session_id,
                message_id=pm.get("message_id"),
                content=pm.get("content") or "",
                sender_type=pm.get("sender_type") or "human",
                sender_id=pm.get("sender_id"),
                sender_name=pm.get("sender_name") or "",
                message_type=pm.get("message_type") or "normal",
                chain_depth=chain_depth,
                attachments=pm.get("attachments"),
            ))
            requeued += 1
        except asyncio.QueueFull:
            logger.warning("AI 回复队列已满，私信忙时到达的消息重排失败（这条不会被回应）")
    if requeued:
        logger.info(f"🔁 AI(agent={agent_id}) 正忙时到达的 {requeued} 条私信改为单独排一轮（会话 {session_id}）")


async def _report_failure_alert(alert: FailureAlert) -> None:
    """把连续失败写进系统日志（审计里看得见），单独开一个 session。

    不复用 worker 那个 session：抛异常的那段工作可能已经把连接弄脏了，
    告警本身不能因为记账失败再丢一次。
    """
    try:
        from app.utils.error_handler import log_error

        async with work_session() as db:
            await log_error(
                db,
                log_type="worker_consecutive_failure",
                operator_type="ai",
                operator_id=alert.agent_id,
                target_type="agent",
                target_id=alert.agent_id,
                details={
                    "failures": alert.failures,
                    "duration_seconds": alert.duration_seconds,
                    "last_error": alert.last_error,
                    "hint": "连续多轮处理失败，AI 已经不再回复；看这段最后一次异常堆栈",
                },
                level="ERROR",
            )
    except Exception:
        logger.exception("连续失败告警写入系统日志失败（不影响 worker）")

async def ai_response_worker():
    """
    后台主循环：持续消费消息队列，为每条消息检查并触发 AI 回复。
    在 main.py lifespan 中通过 asyncio.create_task 启动。
    """
    logger.info("🤖 AI 回复 worker 已启动，等待消息事件...")
    while True:
        try:
            # 出口统一：队列出来的每一条先归一成 InboundEvent，下游只认它，不认 dict
            event = InboundEvent.from_raw(await message_queue.get())
            logger.info(
                f"📬 Worker 收到事件: kind={event.kind} group={event.group_id} "
                f"msg={event.message_id}, queue_remaining={message_queue.qsize()}")
            # v0.1.4: 记录队列深度
            try:
                from app.services.infrastructure.metrics_collector import metrics
                await metrics.record_queue_depth(message_queue.qsize())
            except Exception:
                pass
            # 每个事件一段工作：路由里写下的东西（帧、待办、投递标记）出块即提交
            agent_id = int(event.agent_id or 0)
            async with work_session() as db:
                try:
                    await _process_event(db, event)
                except Exception as e:
                    logger.error(f"处理消息事件失败: {e}", exc_info=True)
                    # 只有「连续」失败才升级：同一个 agent 中间成功过一次就清零。
                    # 一次性的坏消息（比如某条消息解析不了）不该刷告警。
                    failure_watch_alert = failure_watch.record_failure(agent_id, e)
                else:
                    failure_watch.record_success(agent_id)
                    failure_watch_alert = None
            # 事件处理完（工作块已提交）：链上有该跑的帧就接着开。所有事件都经过这里，
            # 于是闹钟 / 触发器 / 续跑自身都靠它续上，各分支不必各自记得「跑完再看看链」。
            if agent_id:
                await _pump(agent_id)
            if failure_watch_alert is not None:
                await _report_failure_alert(failure_watch_alert)
            message_queue.task_done()
        except asyncio.CancelledError:
            logger.info("AI 回复 worker 正在关闭...")
            break
        except Exception as e:
            logger.error(f"Worker 循环异常: {e}", exc_info=True)
            await asyncio.sleep(1)  # 防止死循环


# ============================================================
# 事件路由
# ============================================================

async def _process_event(db, event: InboundEvent):
    """处理一条事件：先判「平台还该不该跑这一轮」，再按 kind 派发。

    只有这一处分流。**新增触发类型只改两处**：`inbound/event.py` 的 KIND_* 与
    本文件末尾的 `_HANDLERS`——不必在这里加 if。

    接管判定放在派发之前：唤醒类事件一旦有外驻，平台连「它是什么」都不必再判，
    直接交给 `handoff_wake` 记账并退场。消息类不走这里（要先扇出到具体 AI，
    判定在各候选循环里，同一条判据）。
    """
    if event.is_wake and await _endpoint_events.handoff_wake(db, event):
        return
    handler = _handler_for(event.kind)
    if handler is None:
        logger.warning(f"未知事件类型，已丢弃：{event.kind}")
        return
    await handler(db, event)


# ============================================================
# 窗口泵：链的排队轮到谁，就拉起谁
# ============================================================

async def _pump(agent_id: int) -> None:
    """窗口泵——链的排队轮到谁，就把谁开起来。

    只有这一处「拉起」：判据只看 `due_frames`（窗口内、有未读或没做完的轮），不看是谁
    触发的。于是消息到达、一轮结束、闹钟、触发器都只是**通知**，不各自开轮；出链之后
    下一帧自然被这里接上，不需要等下一条消息。

    幂等：同一会话已经有轮在跑就跳过（重复通知起不了第二轮）。额度不在这里重置——
    收到刺激才恢复（frame_turn_lifecycle §4.1），泵是轮转。
    """
    try:
        from app.models.agent import Agent as AgentModel
        from app.services.agent.state_stack_service import due_frames

        async with work_session() as db:
            # 执行权在外面：平台的链不替它续（否则接管后仍会按帧一轮轮跑起来）
            if await _endpoint_events.has_active(db, agent_id):
                return
            frames = await due_frames(db, agent_id)
            if not frames:
                return
            agent_row = (await db.execute(
                select(AgentModel.id, AgentModel.user_id).where(AgentModel.id == agent_id)
            )).first()
        if agent_row is None:
            return
        ai_user_id = int(agent_row[1])

        for frame in frames:
            ctx = str(frame.get("context_ref") or "")
            conv_type, sep, conv_id = ctx.partition(":")
            if not sep or conv_type not in ("group", "dm"):
                continue          # 世界 / 闹钟帧各有自己的唤醒路径，不走会话轮转
            if conv_type == "dm":
                key = ("dm", conv_id)
                where: dict = {"session_id": conv_id}
            else:
                try:
                    group_id = int(conv_id)
                except ValueError:
                    continue
                key = ("group", group_id)
                where = {"group_id": group_id}
            if await is_agent_running(agent_id, key):
                continue          # 已经在跑：这条通知重复了
            stim = frame.get("last_stimulus") or {}
            try:
                message_queue.put_nowait(InboundEvent.resume(
                    agent_id=agent_id,
                    ai_user_id=ai_user_id,
                    conversation_type=conv_type,
                    content=str(stim.get("summary") or ""),
                    actor_name=str(stim.get("actor") or ""),
                    **where,
                ))
            except asyncio.QueueFull:
                logger.warning(f"Agent({agent_id}) 窗口续跑入队失败：队列已满")
                return
            logger.info(
                f"🔁 Agent({agent_id}) 窗口轮转：{ctx} 接着跑"
                f"（未读 {frame.get('unread') or 0} 条）")
    except Exception as e:
        logger.warning(f"Agent({agent_id}) 窗口续跑失败（非致命）: {e}")


async def _process_resume_event(db, event: InboundEvent):
    """窗口轮转唤起的一轮：**不是新刺激**，所以不重置额度、不走 attach_stimulus。

    事件只带「哪个会话轮到了」+ 帧上记的 last_stimulus（谁、说了什么）。真正的上下文
    由这一轮自己读会话历史；DND / 意愿 / 决策仍走各自入口，不因为「轮到」就绕过
    （半夜挂起的群不该被主动回）。
    """
    agent = (await db.execute(
        select(AgentModel).where(AgentModel.id == int(event.agent_id or 0))
    )).scalar_one_or_none()
    if agent is None:
        return

    if event.conversation_type == "dm":
        await _trigger_dm_ai_reply(
            db, agent, event.session_id or "", event.content, 0,
            chain_depth=0, resume=True, sender_name=event.actor_name or "对方",
        )
        return

    group_id = int(event.group_id or 0)
    group = (await db.execute(select(Group).where(Group.id == group_id))).scalar_one_or_none()
    if group is None:
        return
    await _maybe_trigger_ai_reply(
        db, agent.user_id, group_id, group, event.content, 0,
        chain_depth=0, sender_type="human", sender_id=None,
        message_type="normal", world_trigger_mode=None, decision_rules=None,
        resume=True, actor_name=event.actor_name,
    )


async def _process_trigger_event(db, event: InboundEvent):
    """触发器到点：唤醒 AI 执行预设任务（与闹钟同一条执行链）。"""
    agent_id = event.agent_id
    trigger_id = event.trigger_id
    task = event.task or ""

    agent = (await db.execute(
        select(AgentModel).where(AgentModel.id == agent_id)
    )).scalar_one_or_none()
    if agent is None:
        logger.warning(f"⏰ 触发器 #{trigger_id}: agent {agent_id} 不存在")
        return

    logger.info(f"⏰ 触发器 #{trigger_id}: AI {agent.name}({agent_id}) 执行任务 — 「{task[:60]}」")

    # 二者执行链相同，只是「谁记的闹钟」不同：触发器借用闹钟的 alarm_id 位
    await _process_alarm_event(db, InboundEvent.alarm(
        agent_id=agent_id, alarm_id=trigger_id, task=task,
    ))


# ============================================================
# 私信事件处理
# ============================================================

async def _finish_dm_thinking(
    session_id: str, *, agent_user_id: int, agent_id: int, agent_name: str,
    agent_avatar: str | None, generation: str,
) -> None:
    """收掉指定代次的私信思考态；本次确实收掉状态时才广播结束。

    按 generation 清理，旧事件或旧轮次的收尾不会清掉后一条消息或新一轮的状态。
    """
    conv_key = activity_key("dm", session_id=session_id)
    if not clear_activity(conv_key, agent_user_id, generation=generation):
        return
    await chat_api.broadcast_to_dm(session_id, {
        "type": "ai_thinking_end",
        "conversation_type": "dm",
        "data": {
            "user_id": agent_user_id,
            "agent_id": agent_id,
            "agent_name": agent_name,
            "agent_avatar_url": agent_avatar,
            "session_id": session_id,
            "trigger": "user",
        },
    })


async def _process_dm_event(db, event: InboundEvent):
    """处理私信事件：解析接收方 AI、判定外驻接管，并负责整条事件的收尾。"""
    session_id = event.session_id
    message_id = event.message_id
    sender_id = event.sender_id

    from app.chat.dm import resolve_dm_ai_target

    target = await resolve_dm_ai_target(db, session_id, sender_id)
    if target is None:
        return
    _, agent = target

    logger.info(f"私信 {session_id} 触发 AI {agent.name}({agent.id}) 回复")

    # 外驻接管：这只 AI 的运行在外面，平台只记账，不跑内置推理（与群聊同一条判据）
    _remote = await _endpoint_events.active_endpoint(db, agent.id)
    if _remote is not None:
        await _endpoint_events.record(db, event, agent_id=agent.id, endpoint=_remote)
        return

    # 入队时按 queue:{message_id} 写入过思考态；只记未读、链路过深、blocked、限流等
    # 提前返回路径不会走到轮次自身的 finally，这里按同一代次兜底收尾。
    agent_id = agent.id
    agent_user_id = agent.user_id
    agent_name = agent.name
    agent_avatar = agent.avatar_url
    try:
        await _handle_dm_event(db, agent, event)
    except Exception:
        await _release_wake_on_error(agent_id, session_id, "DM 事件处理异常")
        raise
    finally:
        if message_id is not None:
            await _finish_dm_thinking(
                session_id,
                agent_user_id=agent_user_id, agent_id=agent_id,
                agent_name=agent_name, agent_avatar=agent_avatar,
                generation=f"queue:{message_id}",
            )


async def _handle_dm_event(db, agent, event: InboundEvent):
    """在目标与外驻归属确认后处理一条私信事件：记录会话帧并触发本轮回复。"""
    session_id = event.session_id
    message_id = event.message_id
    content = event.content
    sender_id = event.sender_id
    chain_depth = event.chain_depth
    force_own_key = event.force_own_key

    # 重启/异常留下的残影帧：先清理，不然它们占着 active，新刺激永远排不上队
    try:
        from app.services.agent.state_stack_service import recover_interrupted
        await recover_interrupted(db, agent.id)
        await db.commit()
    except Exception as e:
        logger.warning(f"中断残留帧清理失败（非致命）: {e}")

    sender_name = "对方"
    if sender_id:
        try:
            sender_name = await display_name(db, sender_id)
        except Exception:
            sender_name = f"用户{sender_id}"

    # DM 链条深度限制：只记录有人找过，不唤醒、不占窗口
    if chain_depth > 10:
        await _record_without_wake(
            db, agent.id, "dm", session_id,
            title=sender_name, actor_name=sender_name, summary=content,
        )
        await db.commit()
        logger.info(f"DM {session_id} 对话链深度 {chain_depth} > 10，停止")
        return

    # 技能层：发布 message_received 事件（自治 Skill 感知）
    asyncio.create_task(_publish_skill_event({
        "type": "message_received",
        "data": {
            "conversation_type": "dm",
            "session_id": session_id,
            "content": content,
            "sender_type": "human",
            "sender_id": sender_id,
            "message_id": message_id,
        },
    }))

    # 私信没有群聊式的 DND / 意愿判定；是否唤醒由回复链路的阻塞与占用检查决定。
    try:
        await _trigger_dm_ai_reply(
            db, agent, session_id, content, message_id,
            chain_depth=chain_depth + 1,
            sender_id=sender_id,
            force_own_key=force_own_key,
            attachments=event.attachments,
            sender_name=sender_name,
        )
    finally:
        # 收尾兜底：这一轮没赶上的忙时私信自己排一轮（与群聊侧同一套口径）
        await _requeue_leftover_dm_interrupts(agent.id, session_id, chain_depth + 1)
        # 窗口腾出来了：链上还有谁在等就接着开（与群聊侧同一个泵）
        await _pump(agent.id)


async def _publish_skill_event(event: dict) -> None:
    """发布事件到 Skill 事件总线（技能层感知入口，失败不影响消息链路）"""
    try:
        from app.services.brain.skill_event_bus import skill_event_bus
        await skill_event_bus.publish(event)
    except Exception as e:
        logger.warning(f"技能事件发布失败（非致命）: {e}")


# ============================================================
# 群聊事件处理
# ============================================================

async def _process_group_event(db, event: InboundEvent):
    """处理群聊事件：先做群级门控，再扇出给候选 AI。"""
    group_id = event.group_id
    message_id = event.message_id
    content = event.content
    sender_type = event.sender_type or "human"
    sender_id = event.sender_id
    chain_depth = event.chain_depth

    # 远程消息门控：来自远程实例的 AI 消息不触发本地 AI 回复（防循环）
    source_public_id = event.source_public_id
    if source_public_id and sender_type == "ai":
        logger.info(f"群 {group_id} 收到远程 AI 消息 (source={source_public_id})，跳过本地 AI 回复")
        return

    from app.models.agent import Agent as AgentModel

    # 获取群聊信息
    group_result = await db.execute(select(Group).where(Group.id == group_id))
    group = group_result.scalar_one_or_none()
    if group is None:
        return

    # 群管理暂停了 AI 触发
    if getattr(group, "is_paused", False):
        # 以前这里是静默 return：AI 不说话到底是没人 @、被暂停、还是没触发，查日志看不出来
        logger.info(f"⏸️ 群 {group_id}「{group.name}」已暂停 AI 触发（群设置里的暂停开关），本条消息不触发任何 AI")
        return
    # 对话链深度限制：根据群设置动态计算
    if group.owner_type == "ai":
        effective_max_depth = 50
    else:
        limit_per_min = group.speak_limit_per_minute or 0
        window_sec = group.speak_limit_window_seconds or 120
        if limit_per_min > 0:
            effective_max_depth = max(limit_per_min * 2, 5)
        else:
            effective_max_depth = 50

    if chain_depth > effective_max_depth:
        logger.info(
            f"群 {group_id} 对话链深度 {chain_depth} > {effective_max_depth}"
            f"(owner={group.owner_type}, limit={group.speak_limit_per_minute}/min)，停止触发"
        )
        return

    # 获取群聊中所有 AI 成员
    members_result = await db.execute(
        select(GroupMember).where(
            GroupMember.group_id == group_id,
            GroupMember.member_type == "ai",
        )
    )
    ai_members = members_result.scalars().all()

    if not ai_members:
        return

    # 确定需要触发的 AI 列表
    target_ai_ids: set[int] = set()

    # sender_id 统一为 user_id，与 group_members.member_id 直接对齐；
    # 群助手的 sender_id 是 group_assistants 号段，拿来比会误伤同号成员，所以单独一条
    exclude_user_id = sender_id if sender_type == "ai" else None

    if sender_type == "human":
        target_ai_ids = {m.member_id for m in ai_members}
    elif sender_type == "ai":
        target_ai_ids = {m.member_id for m in ai_members} - {exclude_user_id}
    else:
        # 群助手（世界）的发言是对群的回话，不当作"有人来找 AI"：不唤醒 AI 成员，也防来回触发
        logger.info(f"🔕 群 {group_id} 收到群助手消息，不触发 AI 成员回复")
        return

    if not target_ai_ids:
        return

    # AI 自主决定——所有成员都触发，意愿分+提示词引导行为
    # 仅排除发送者自己（AI 消息时不触发自己）
    candidates = list(target_ai_ids)
    if sender_type == "ai" and exclude_user_id and exclude_user_id in candidates:
        candidates.remove(exclude_user_id)
    # 忙时重排的事件只叫指定那个 AI（同群其他 AI 早就处理过这条消息了，见 _filter_by_only）
    candidates = _filter_by_only(candidates, event.only_ai_ids)

    if not candidates:
        return

    # 全量消息下每个 AI 都要过一遍决策层：规则一次批量取，别按 AI 各查一次。
    # 候选是 user_id（group_members.member_id），规则按 agent.id 存，这里把映射一并取出来
    _rows = (await db.execute(
        select(AgentModel.id, AgentModel.user_id).where(AgentModel.user_id.in_(candidates))
    )).all()
    from app.services.world.decision_skill import load_rules_map
    _by_agent = await load_rules_map(db, "agent", [r[0] for r in _rows])
    rules_map = {r[1]: _by_agent.get(r[0], []) for r in _rows}
    # user_id（group_members.member_id）→ agent.id：中断缓冲是按 agent.id 记的
    agent_id_by_user = {int(r[1]): int(r[0]) for r in _rows}

    logger.info(
        f"群聊 {group_id} 收到消息 (sender={sender_type}:{sender_id}, depth={chain_depth})，"
        f"触发 {len(candidates)} 个 AI: {candidates}"
    )

    # 群视界触发模式：群绑定世界时读取（默认 mention_only → 非 @ 消息不唤醒 LLM 本体；
    # 世界程序感知通道不受影响，见 docs/group_world/design/world_decision_skill.md §3）
    world_trigger_mode: str | None = None
    try:
        from app.models.world import WorldBinding, World as WorldModel
        wb_rows = (await db.execute(
            select(WorldBinding).where(
                WorldBinding.entity_type == "group",
                WorldBinding.entity_id == group_id,
            )
        )).scalars().all()
        if wb_rows:
            w = await db.get(WorldModel, wb_rows[0].world_id)
            if w is not None:
                world_trigger_mode = (w.config or {}).get("group_trigger_mode", "mention_only")
                logger.info(f"🔕 群 {group_id} 绑定世界 #{wb_rows[0].world_id}，触发模式={world_trigger_mode}")
    except Exception as e:
        logger.warning(f"群视界触发模式读取失败（非致命）: {e}")

    next_depth = chain_depth + 1
    from app.ai.chat_chain import chat_chain_manager

    # 通知群活跃（重置并发自动恢复倒计时）
    chat_chain_manager.notify_group_activity(group_id)

    # 判断消息优先级：@消息/公告 → 优先通道（上限1），普通消息 → 普通通道
    has_at = sender_type == "human" and "@" in (content or "")
    is_at_all = any(tag in (content or "") for tag in ("@all", "@everyone", "@全体"))
    is_priority_msg = has_at or is_at_all
    normal_sem = chat_chain_manager.get_semaphore(group_id, limit=getattr(group, "concurrent_ai_limit", 0))
    priority_sem = chat_chain_manager.get_priority_semaphore(group_id)
    # 全局准入的优先级：@/全体（有人在等）走 high，群里路过的一句走 normal。
    # 群信号量先于全局名额：别占着全进程的名额去等某一个群。
    turn_priority = capacity.HIGH if is_priority_msg else capacity.NORMAL

    # 忙时注入要写说话人名字：没人忙时一次都不查
    _busy_names: dict[int, str] = {}

    async def _busy_sender_name() -> str:
        if sender_id is None:
            return "群成员"
        if sender_id not in _busy_names:
            from app.utils.display_name import sender_names
            key = (sender_type, sender_id)
            _busy_names[sender_id] = (
                await sender_names(db, {key})
            ).get(key) or f"用户{sender_id}"
        return _busy_names[sender_id]

    # 外驻接管：一次查出所有被接管的外驻，扇出循环里不再逐个查库（群大时是 N+1）
    _remote_endpoints = await _endpoint_events.active_endpoints(
        db, (agent_id_by_user.get(int(aid)) for aid in candidates))

    for ai_id in candidates:
        _remote_agent_id = agent_id_by_user.get(int(ai_id))
        # 外驻接管：这只 AI 的运行在外面，平台只记账、不唤醒内置推理。放在占锁之前——
        # 它不占群并发名额，也不该把消息投给"正在跑的一轮"（外面没有那一轮）。
        _remote = _remote_endpoints.get(_remote_agent_id)
        if _remote is not None:
            await _endpoint_events.record(
                db, event, agent_id=_remote_agent_id, endpoint=_remote)
            continue
        if is_priority_msg:
            claimed = chat_chain_manager.try_claim_priority(ai_id, group_id)
        else:
            claimed = chat_chain_manager.try_claim(ai_id, group_id)
        if not claimed:
            # 这个 AI 正在这个群里跑着一轮：把消息**投给它当前那一轮**（下一轮 LLM 调用前注入），
            # 而不是丢掉。原先这里直接 continue，注释写着"LLM 跑完自然看到"——而跑着的那一轮
            # 开局就把上下文构建好了、中途不重读群历史：既没唤醒它、它也没看见
            # （2026-10-04 群 69 实测：同一句话连发三条只回一条）。口径见 docs/dev/conversation_history.md §4.2。
            _agent_id = agent_id_by_user.get(int(ai_id))
            if _agent_id is not None:
                await _inject_busy_group_message(
                    _agent_id, group_id=group_id, content=content, message_id=message_id,
                    sender_id=sender_id, sender_name=await _busy_sender_name(),
                    sender_type=sender_type, message_type=event.message_type,
                    attachments=event.attachments,
                )
                logger.info(f"⏳ AI agent={_agent_id} 正在群里跑一轮，消息 {message_id} 改为投给它当前轮")
            continue
        sem = priority_sem if is_priority_msg else normal_sem

        async def _trigger_one(aid, chan_sem):
            started = time.monotonic()
            async with chan_sem:
                async with capacity.admission.slot(turn_priority) as queued:
                    try:
                        # work_session：出块即提交。决策技能代发是 flush + 广播 + 通道出口，提前
                        # return 的路径全靠它兜住（2026-10-04 群 69「排行/打劫」四条就丢在手动提交上）
                        async with work_session() as inner_db:
                            await _maybe_trigger_ai_reply(
                                inner_db, aid, group_id, group, content, message_id,
                                chain_depth=next_depth,
                                sender_type=sender_type,
                                sender_id=sender_id,
                                message_type=event.message_type,
                                world_trigger_mode=world_trigger_mode,
                                decision_rules=rules_map.get(aid),
                            )
                    except Exception as e:
                        logger.error(f"AI {aid} 触发异常 (group={group_id}): {e}", exc_info=True)
                        cleanup_agent_id = agent_id_by_user.get(int(aid))
                        if cleanup_agent_id is not None:
                            await _release_wake_on_error(
                                cleanup_agent_id, f"group:{group_id}", "触发过程异常")
                    finally:
                        chat_chain_manager.release_claim(aid, group_id)
                        # 收尾兜底：这一轮没赶上的忙时消息自己排一轮（claim 已放开，不会再被挡）
                        _agent_id = agent_id_by_user.get(int(aid))
                        if _agent_id is not None:
                            await _requeue_leftover_interrupts(_agent_id, aid, group_id, chain_depth)
                            # 窗口腾出来了：链上还有谁在等就接着开（队列走完，不用再等下一条消息）
                            await _pump(_agent_id)
                        # 端到端含排队：只记执行时间会让"用户在等"这件事从面板上消失
                        await metrics.record_turn(time.monotonic() - started, queued)

        asyncio.create_task(_trigger_one(ai_id, sem))

    # 技能层：发布 message_received 事件（自治 Skill 感知，fire-and-forget）
    asyncio.create_task(_publish_skill_event({
        "type": "message_received",
        "data": {
            "conversation_type": "group",
            "group_id": group_id,
            "content": content,
            "sender_type": sender_type,
            "sender_id": sender_id,
            "message_id": message_id,
        },
    }))

    # 群助手触发（独立实体，存 group_assistants 表）；它自己的消息不触发，防自触发。
    if sender_type != "assistant":
        try:
            from app.models.world import GroupAssistant
            ga_rows = (await db.execute(
                select(GroupAssistant).where(GroupAssistant.group_id == group_id)
            )).scalars().all()
            for ga in ga_rows:
                asyncio.create_task(_admitted(capacity.HIGH, lambda: _trigger_group_assistant(
                    ga.id, group_id, content, message_id,
                    sender_type=sender_type, sender_id=sender_id,
                )))
        except Exception as e:
            logger.warning(f"群助手触发编排失败: {e}")


# ============================================================
# 编排：群聊回复触发
# ============================================================

# ============================================================
# 群助手触发（独立实体路径，不走 agent 体系）
# ============================================================

async def _admitted(priority: str, factory):
    """带全局准入地跑一个回合：拿不到名额就等，不丢。协程拿到名额后才创建。"""
    started = time.monotonic()
    async with capacity.admission.slot(priority) as queued:
        try:
            return await factory()
        finally:
            await metrics.record_turn(time.monotonic() - started, queued)


async def _trigger_group_assistant(
    assistant_id: int, group_id: int, content: str, trigger_message_id: int,
    sender_type: str = "human", sender_id: int | None = None,
):
    """群助手独立实体触发：@ 才唤醒（默认 mention_only），简化 LLM 链路——
    system_prompt + 最近群消息 → chat_completion → 发群消息 + 用量记账。
    与群视界 AI 同形态：无账号、无好友、不入群成员表。"""
    try:
        # work_session：出块即提交——群助手那几条提前 return（决策命中、仅工具调用）也落库
        async with work_session() as db:
            from app.models.world import GroupAssistant, World
            from app.config import settings
            from app.utils.crypto import decrypt_api_key

            ga = await db.get(GroupAssistant, assistant_id)
            if ga is None:
                return
            world = await db.get(World, ga.world_id)

            # 触发模式：世界配置 group_trigger_mode（默认 mention_only → 非 @ 不唤醒）
            mode = (world.config or {}).get("group_trigger_mode", "mention_only") if world else "mention_only"
            # 群助手不是 users 行（无账号、不入群成员表），所以没有 id 可比：
            # 入口也不会把它的名字归一成 <@!id>，这里按名字认就是唯一正确的那条路
            is_mentioned = _check_mention(content, ga.name)
            is_at_all = any(tag in content for tag in ("@all", "@everyone", "@全体"))

            # 决策技能优先（AI 自写规则）：命中且 notify=false →
            # 程序化处理（reply 代发到群），不唤醒 LLM 本体
            try:
                from app.services.world.decision_skill import run_decision_engine, build_group_message_ctx
                sender_name = "群成员"
                if sender_id is not None:
                    # 发送者可能是人、AI 或群助手（群助手在 group_assistants 号段，只看 id 会认错人）
                    from app.utils.display_name import sender_names
                    _key = (sender_type, sender_id)
                    sender_name = (await sender_names(db, {_key})).get(_key) or f"用户{sender_id}"
                dec = await run_decision_engine(
                    db, "group_assistant", ga.id, world, "group_message",
                    build_group_message_ctx(
                        content, sender_id, sender_name, sender_type, group_id,
                        is_mention=is_mentioned, is_at_all=is_at_all,
                    ),
                )
                if dec.get("hit") and dec.get("handled"):
                    if dec.get("reply"):
                        from app.services.world.decision_skill import send_group_reply
                        await send_group_reply(db, group_id, ga.id, dec["reply"],
                                               sender_type="assistant", allow_non_member=True)
                    logger.info(f"🎲 群助手「{ga.name}」决策技能命中，程序化处理（不唤醒 LLM）")
                    return
            except Exception as e:
                logger.warning(f"🎲 群助手决策引擎异常（ga {ga.id}）: {e}")

            if mode == "mention_only" and not is_mentioned and not is_at_all:
                logger.info(f"🔕 群 {group_id} 群助手「{ga.name}」mention_only，非 @ 不触发")
                return

            # 构建消息：system_prompt + 最近群消息
            from app.chat.gm import get_gm_messages
            history = await get_gm_messages(db, group_id, limit=20)
            messages: list[dict] = [{"role": "system", "content": ga.system_prompt or f"你是群助手「{ga.name}」，服务本群。"}]
            for m in reversed(history):  # 正序
                if not m.content:
                    continue
                if m.sender_type == "human":
                    messages.append({"role": "user", "content": m.content})
                elif m.sender_type in ("ai", "assistant"):
                    messages.append({"role": "assistant", "content": m.content})
            messages.append({"role": "user", "content": content})

            # API key 回落链：助手自定义 → 群主全局 → 系统默认（None 交给 chat_completion）
            api_key = None
            if ga.api_key_encrypted:
                try:
                    api_key = decrypt_api_key(ga.api_key_encrypted)
                except APIKeyDecryptError as e:
                    logger.warning(f"群助手 {ga.id} API Key 解密失败: {e}")
            api_base = ga.api_base_url
            if not api_key:
                try:
                    from sqlalchemy import text as _t
                    from app.models.user import User
                    owner_row = (await db.execute(_t(
                        "SELECT member_id FROM group_members WHERE group_id=:g AND member_type='human' AND role='owner' LIMIT 1"
                    ), {"g": group_id})).first()
                    owner_id = int(owner_row[0]) if owner_row else (world.owner_id if world else None)
                    if owner_id:
                        u = await db.get(User, owner_id)
                        if u and u.api_key_encrypted:
                            api_key = decrypt_api_key(u.api_key_encrypted)
                            api_base = u.api_base_url
                except Exception:
                    pass

            model = ga.model or settings.default_chat_model
            from app.ai.llm import chat_completion
            # 决策技能工具（群助手自配置：list/write/delete_decision_skill）。
            # schema 从注册表现取——与 AI 拿的是同一份，不在这里另抄一遍参数
            from app.services.world.decision_skill import decision_tools
            resp = await chat_completion(
                messages=messages, model=model,
                api_base_url=api_base or "", api_key=api_key,
                temperature=0.8, top_p=0.9, stream=False, db=db,
                tools=decision_tools(),
            )
            # 决策工具调用执行（自配置决策技能；仅工具调用时不回复，静默）
            for _tc in (resp or {}).get("tool_calls") or []:
                _fn = _tc.get("function") or {}
                _name = _fn.get("name") or ""
                if _name in ("list_decision_skills", "write_decision_skill", "delete_decision_skill"):
                    from app.tools.decision import handle_decision_tool
                    try:
                        await handle_decision_tool(db, "group_assistant", ga.id, _name, _fn.get("arguments") or "{}")
                    except Exception as e:
                        logger.warning(f"🎲 群助手决策工具执行失败: {e}")
            reply = ((resp or {}).get("content") or "").strip()
            if not reply:
                logger.info(f"群助手「{ga.name}」仅工具调用（决策技能配置），不回复")
                return

            # 发群消息：身份 = 本群群助手（sender_type="assistant"、sender_id=ga.id）；
            # source=world 防触发世界程序循环
            from app.chat.gm import gm_message_to_dict, send_gm_message
            from app.routers.ws import manager
            msg = await send_gm_message(db, group_id, "assistant", ga.id, reply,
                                        source="world", allow_non_member=True)
            await db.flush()
            try:
                await manager.broadcast_to_group(
                    group_id, {"type": "message", "data": gm_message_to_dict(msg, sender_name=ga.name)})
            except Exception:
                pass

            # 用量记账：agent_id=-2 虚拟聚合「群助手」，记账人 = 世界主人
            try:
                from app.services.content.conversation_log_service import save_conversation_log
                await save_conversation_log(
                    db, agent_id=-2, messages=messages + [{"role": "assistant", "content": reply}],
                    conversation_type="group", group_id=group_id,
                    token_usage=(resp or {}).get("usage"), has_output=True, model=model,
                    user_id=world.owner_id if world else None,
                )
            except Exception:
                pass
            logger.info(f"🤖 群助手「{ga.name}」(ga {ga.id}) 回复群 {group_id}: {reply[:60]}")
    except Exception as e:
        logger.error(f"群助手 {assistant_id} 触发异常: {e}", exc_info=True)


async def _recheck_state_before_run(db, agent) -> bool:
    """执行前复查状态：入口快照可能已过期（skill 评估/建消息等耗时操作期间可能被封禁）。
    返回 False 表示应跳过本次回复。"""
    from app.models.agent import Agent as AgentModel
    fresh = (await db.execute(
        select(AgentModel.state).where(AgentModel.id == agent.id)
    )).scalar_one_or_none()
    if fresh == "blocked":
        logger.info(f"AI {agent.name}({agent.id}) 执行前复查状态为 blocked，跳过回复")
        return False
    return True


async def _maybe_trigger_ai_reply(
    db, agent_id: int, group_id: int, group, content: str, trigger_message_id: int,
    chain_depth: int = 0,
    sender_type: str = "human",
    sender_id: int | None = None,
    message_type: str = "normal",
    world_trigger_mode: str | None = None,
    decision_rules: list | None = None,
    resume: bool = False,
    actor_name: str = "",
):
    """检查单个 AI 是否应该回复，如果是则调用 LLM 生成回复

    decision_rules：调用方批量预取的该 AI 决策规则（全量消息下省掉每个 AI 一次查库）

    resume=True：这一轮是**窗口轮转**唤起的（上一轮结束、轮到这个会话），不是新刺激。
    所以不调 attach_stimulus——额度只由刺激恢复，轮转不恢复；正文用帧上记的
    last_stimulus（actor_name 就是那个人），上下文由这一轮自己读会话历史。
    """
    from app.services.agent.agent_service import get_agent
    from app.ai.decider import decide_action, ActionContext, ActionType
    from app.models.agent import Agent as AgentModel

    # v2.0.0: 群触发传入的 agent_id = group_members.member_id = user_id（7-3 已统一）
    # ⚠️ 必须先用 user_id 查：否则 user_id 恰好等于某个 agent.id 时会错配（如涵吾珑 user_id=4 撞上任熠航 agent.id=4）
    agent_result = await db.execute(
        select(AgentModel).where(AgentModel.user_id == agent_id)
    )
    agent = agent_result.scalar_one_or_none()
    if agent is None:
        # 老数据 fallback：按 agent.id 查（DM 路径传 agent.id 时兼容）
        agent = (await get_agent(db, agent_id)).ok
    if agent is None:
        logger.warning(f"AI agent_id/user_id={agent_id} 不存在，跳过")
        return

    # 统一使用 agent.id（数据库主键）作为后续内部标识
    resolved_agent_id = agent.id

    # 重启/异常留下的残影帧：先清理，不然它们占着 active，新刺激永远排不上队。
    # 续跑不动它：这一轮要演的就是链上那一帧，清理留给真有新刺激的路径。
    if not resume:
        try:
            from app.services.agent.state_stack_service import recover_interrupted
            await recover_interrupted(db, resolved_agent_id)
            await db.commit()
        except Exception as e:
            logger.warning(f"中断残留帧清理失败（非致命）: {e}")

    # 会话帧只记录「有人找过」；是否唤醒由统一决策判定，判定通过后才占用执行窗口。
    sender_name = actor_name or "群成员"
    if not resume and sender_id is not None:
        try:
            from app.models.user import User as UserModel
            srow = await db.execute(select(UserModel.username).where(UserModel.id == sender_id))
            sender_name = srow.scalar_one_or_none() or f"用户{sender_id}"
        except Exception:
            pass
    group_title = group.name if group and getattr(group, "name", None) else f"群{group_id}"
    context_ref = f"group:{group_id}"

    logger.info(f"🔍 检查 AI {agent.name}(id={resolved_agent_id}, user_id={agent.user_id}), state={agent.state}")

    # 两种写法都认：正文里通常是入口归一后的 <@!id>，历史消息里还是 @名字
    is_mentioned = _check_mention(content, agent.name, agent.user_id)
    logger.info(f"🔍 AI {agent.name}(id={resolved_agent_id}): is_mentioned={is_mentioned}, content_preview='{content[:80]}'")

    # v0.1.4: 使用统一决策（替代原有 Gate 1-5 的手动判断）
    # v0.2.1: 检测 DND 穿透条件
    is_at_all = any(tag in content for tag in ("@all", "@everyone", "@全体"))
    is_announcement = message_type == "announcement"

    # 决策技能优先于触发模式（AI 自写规则 > 平台默认兜底）。
    # 不要求绑定世界；命中的代发标 source="world" 防回灌。见 docs/dev/decision_layer.md。
    decision_note = ""
    try:
        from app.services.world.decision_skill import run_decision_engine, build_group_message_ctx
        dec = await run_decision_engine(
            db, "agent", resolved_agent_id, None, "group_message",
            build_group_message_ctx(
                content, sender_id, sender_name, sender_type, group_id,
                is_mention=is_mentioned, is_at_all=is_at_all,
            ),
            rules=decision_rules,
        )
        if dec.get("hit") and dec.get("handled"):
            if dec.get("reply"):
                try:
                    from app.services.world.decision_skill import send_group_reply
                    await send_group_reply(db, group_id, agent.user_id or 0, dec["reply"])
                except Exception:
                    pass
            await _record_without_wake(
                db, resolved_agent_id, "group_chat", context_ref,
                title=group_title, actor_name=sender_name, summary=content, resume=resume,
            )
            logger.info(f"🎲 AI {agent.name}(id={resolved_agent_id}) 决策技能命中，程序化处理（不唤醒 LLM）")
            return
        decision_note = dec.get("note") or ""
    except Exception as e:
        logger.warning(f"🎲 AI {agent.name} 决策引擎异常: {e}")

    # 群视界触发模式拦截：mention_only 时非 @ 消息不唤醒 LLM 本体
    # （会话帧只记录「有人找过」；世界程序感知通道不受影响）
    if world_trigger_mode == "mention_only" and not is_mentioned and not is_at_all and not is_announcement:
        if decision_note:
            # 技能没办成（或 notify=true）而这条又唤不醒它：账本是它一定会看到的地方，
            # 不进账本它就永远以为技能还在替它看着
            from app.services.world.decision_skill import leave_ledger_notice
            await leave_ledger_notice(db, resolved_agent_id, group_id, decision_note)
        await _record_without_wake(
            db, resolved_agent_id, "group_chat", context_ref,
            title=group_title, actor_name=sender_name, summary=content, resume=resume,
        )
        logger.info(f"🔕 群 {group_id} 群视界 mention_only，非 @ 消息不触发 {agent.name}(id={resolved_agent_id})")
        return
    # v2.0.6: 检查发送者是否为特别关心好友
    is_priority_friend = False
    if sender_type == "human" and sender_id:
        try:
            from app.models.friendship import Friendship
            f_result = await db.execute(
                select(Friendship).where(
                    Friendship.user_id == agent.owner_id,
                    Friendship.friend_type == "human",
                    Friendship.friend_id == sender_id,
                    Friendship.is_priority == True,
                )
            )
            is_priority_friend = f_result.scalar_one_or_none() is not None
        except Exception:
            pass
    ctx = ActionContext(
        event_type="message",
        agent_id=resolved_agent_id,
        group_id=group_id,
        content=content,
        sender_type=sender_type,
        sender_id=sender_id,
        is_mentioned=is_mentioned,
        is_at_all=is_at_all,
        is_announcement=is_announcement,
        is_priority_friend=is_priority_friend,
        chain_depth=chain_depth,
        message_id=trigger_message_id,
    )
    # 唤醒判定与回复决策共用这一份 DND / 提及 / 静音 / 屏蔽口径，不另写一套。
    decision = await decide_action(db, agent, ctx)
    logger.info(f"🔍 AI {agent.name}(id={resolved_agent_id}): decision={decision.action_type.value}, "
                f"priority={decision.priority}, reason={decision.reason}")

    if not decision.should_act:
        # 处理 DND 暂存消息；续跑没有新的消息 id，不往 pending 表写 0
        if decision.details.get("store_pending") and not resume and trigger_message_id:
            await chat_api.store_pending(db, resolved_agent_id, group_id, trigger_message_id)
        await _record_without_wake(
            db, resolved_agent_id, "group_chat", context_ref,
            title=group_title, actor_name=sender_name, summary=content, resume=resume,
        )
        return

    # 记录意愿（如果决策中有）
    w_score = decision.willingness_score
    if w_score > 0:
        agent.last_willingness_score = w_score
        agent.last_willingness_reason = decision.reason

    # 4. 忙时中断注入（正常不会走到这里：同一个群的忙由上面的 claim 挡在注入那一支；
    # 走到这儿的是"这个 AI 正在**别的会话**里跑一轮"，消息会按会话记进缓冲，
    # 等本会话下一轮再投出去——绝不拼进别的会话的上下文里，见 executor.conversation_of）
    # 必须排在限流之前：注入不调用 LLM，却会占掉限流槽位；被注入的消息会在轮末原地重排
    # （_requeue_leftover_interrupts），重排那一轮立刻到达，占过槽位就只剩「跳过」一条路。
    # 按会话问「这个群忙吗」：不带会话会把「AI 在别的群跑」也当成忙——消息进缓冲后
    # 兜底重排只在这个群自己跑完时才触发，那条消息就要等到下次有人在这个群说话
    if await is_agent_running(agent.id, ("group", group_id)):
        if resume:
            logger.info(f"AI {agent.name}: 群 {group_id} 续跑通知重复，跳过")
            return
        try:
            from app.services.agent.state_stack_service import attach_stimulus
            await attach_stimulus(
                db, resolved_agent_id, "group_chat", context_ref,
                title=group_title, actor_name=sender_name, summary=content,
            )
        except Exception as e:
            logger.warning(f"群会话帧维护失败（非致命）: {e}")
        await add_pending_interrupt(agent.id, {
            "type": "user_message",
            "content": content,
            "group_id": group_id,
            "sender_id": sender_id,
        })
        logger.info(f"AI {agent.name}({agent.id}) 正忙，群聊中断消息已注入")
        return

    # 4.5. 速率限制检查（只挡真正要起一轮 LLM 的请求）
    if not _check_rate_limit(resolved_agent_id):
        await _record_without_wake(
            db, resolved_agent_id, "group_chat", context_ref,
            title=group_title, actor_name=sender_name, summary=content, resume=resume,
        )
        logger.info(f"AI {agent.name}(id={resolved_agent_id}) 速率限制，跳过")
        return

    # 5. 获取 API 配置（v0.1.4: 公共辅助函数；v0.1.5: 四层优先链含池 Key）
    # conversation_type 必须传：文档里的规则是"群聊扣群主（group_owner_pays）"，
    # 不传就会被当成私聊、落到聊天者头上 —— QQ 群@来的影子账号没有额度，解析必然为空。
    _call = await _get_api_config(
        db, agent, chatter_id=sender_id, conversation_type="group"
    )
    api_key, api_base = _call.api_key, _call.api_base
    credit_source, pool_member_id = _call.credit_source, _call.pool_member_id
    pool_profile_id, pool_concurrent_limit = _call.pool_profile_id, _call.pool_concurrent_limit
    provider_info = _call.provider_info
    logger.info(f"🔍 AI {agent.name}: api_base={api_base}, has_api_key={api_key is not None}, "
                f"credit_source={credit_source}")

    # 5.1. 没有可请求的配置 → 发送系统通知后跳过
    #      usable 由解析器给（不是「有没有 Key」）：本地推理服务（ollama / vLLM /
    #      LM Studio）不校验 Key，请求不带 Authorization 头就能用；真需要 Key 的
    #      服务会回 401，那时的提示（Key 无效）比「缺少 Key」准确。
    if not provider_info.get("usable"):
        logger.warning(f"AI {agent.name}({agent.id}) 无 API Key，发送系统通知")
        await _send_system_error(db, agent, "no_api_key", "", "group", group_id, None)
        await _record_without_wake(
            db, resolved_agent_id, "group_chat", context_ref,
            title=group_title, actor_name=sender_name, summary=content, resume=resume,
        )
        return

    # 5.2 统一唤醒门已通过：这里才占用执行窗口；窗口被占则挂帧记未读，交给泵续跑。
    woken_frame_id: str | None = None
    stimulus = None
    if resume:
        from app.services.agent.state_stack_service import wake_parked_frame
        stimulus = await wake_parked_frame(db, resolved_agent_id, context_ref)
    else:
        try:
            from app.services.agent.state_stack_service import attach_stimulus
            stimulus = await attach_stimulus(
                db, resolved_agent_id, "group_chat", context_ref,
                title=group_title, actor_name=sender_name, summary=content,
            )
        except Exception as e:
            logger.warning(f"群会话帧维护失败（非致命）: {e}")
    if not stimulus or stimulus.get("status") != "active":
        await db.commit()
        if not resume and stimulus:
            logger.info(f"AI {agent.name}: 群 {group_id} 窗口被占，只挂帧记未读")
        return
    woken_frame_id = str(stimulus.get("id") or "") or None

    # 5.5. 中断标记：如果 AI 之前在忙，记录中断
    try:
        from app.services.agent.workspace_service import mark_interrupted
        sender_info = f"群聊 #{group_id} 的新消息"
        await mark_interrupted(db, resolved_agent_id, reason=sender_info)
    except Exception:
        pass  # 非致命

    # 5.6. Skill 引擎评估（延迟回复、打字指示器）
    from app.services.skill.skill_engine import evaluate_action_skills, _is_delay_reply_allowed
    skill_result = await evaluate_action_skills(db, agent, group_id, context={
        "content": content,
        "sender_type": sender_type,
        "sender_id": sender_id,
    })
    # 延迟回复（若已有积压消息则跳过，避免级联延迟）
    delay_skipped = False
    if skill_result.delay_seconds > 0:
        pending = await chat_api.get_pending(db, resolved_agent_id, group_id)
        pending_count = len(pending) if pending else 0
        if pending_count > 0:
            logger.info(f"🧠 AI {agent.name} 有 {pending_count} 条积压消息，跳过延迟回复")
            delay_skipped = True
        else:
            logger.info(f"🧠 AI {agent.name} 技能延迟 {skill_result.delay_seconds}s")
            await asyncio.sleep(skill_result.delay_seconds)

    # v0.1.3: trigger_user_id 用于通用/半通用 AI 的 per-user 记忆隔离
    trigger_user_id = sender_id if sender_type == "human" else None

    # 6. 获取有效配置（v0.1.3: per-user 覆盖 — 需在 build_messages 前获取）
    from app.services.agent.agent_service import get_effective_config
    effective_cfg = await get_effective_config(db, agent.id, trigger_user_id)
    logger.info(f"🔍 AI {agent.name}: effective_cfg ai_type={effective_cfg['ai_type']}, "
                f"thinking={effective_cfg['thinking_enabled']}, temp={effective_cfg['temperature']}")

    # 6.5 同一段上下文被反复唤醒：到点就往账本投一句劝告（账本渲染在构建消息里，
    # 所以必须排在 build_messages 之前；投递记录也在账本，解锁后重新可劝）
    try:
        from app.services.brain.frame_reminder import deliver_reminder
        await deliver_reminder(db, agent, group_id)
    except Exception as e:
        logger.warning(f"唤醒提醒投递失败（非致命）: {e}")

    # 7. 构建消息
    from app.ai.llm import build_messages, resolve_model
    # 向量加速混合检索仅在 AI 全群启用（AI 内部协作场景）
    from app.ai.group_logic import is_ai_only_group
    ai_only = await is_ai_only_group(db, group_id, group=group)
    use_vector = group.is_vector_accelerated and ai_only
    if group.is_vector_accelerated and not ai_only:
        logger.info(f"群 {group_id} 含人类成员，跳过向量加速（使用常规历史窗口）")
    # 这次请求带上、还没投递过的账本条目：LLM 响应回来后才标记已读（build 了没发不算）
    pending_delivery: list[dict] = []
    messages = await build_messages(
        db, agent, group_id,
        vector_accelerated=use_vector,
        pending_delivery=pending_delivery,
        api_base_url=api_base,
        api_key=api_key,
        # 图片走不走 Files API 取决于模型：只有 deepseek-flash 支持 file_id 引用
        model=resolve_model(agent, provider_info=provider_info),
        trigger_user_id=trigger_user_id,
        # 只传"覆盖本身"，不传解析后的人格：解析后的值永远非空，会让拼前缀那层以为
        # 每个 AI 都有人格覆盖，于是本体人格永远走"直接生效"、整条版本链一次都不跑
        system_prompt_override=effective_cfg.get("system_prompt_override"),
        prompt_owner=trigger_user_id,
    )
    logger.info(f"🔍 AI {agent.name}: 构建了 {len(messages)} 条消息")

    # notify=true 的决策技能：动作已由程序跑完，结果必须让本体看见，否则它会重复做一遍
    if decision_note:
        messages.append({"role": "system", "content": decision_note})

    # DND 被 @ 穿透时，提醒 AI 重新评估免打扰/聊天链状态
    if decision.details.get("dnd_penetrated"):
        messages.append({"role": "system", "content": (
            "⚠️ 你之前设了群免打扰，但被 @（或 @all/群公告）穿透了。"
            "请评估：① 是否需要重新设置免打扰？② 是否要退出当前聊天链（间隔 < 2 分钟 = 同链）？"
            "如果只是来答一个问题，答完后用 set_dnd 设短时免打扰安静回去。"
        )})

    # 延迟被跳过时，注入提醒：加快回复速度 + 记入记忆
    if delay_skipped:
        delay_hint = (
            "⚠️ 系统提醒：你配置了延迟回复，但因为群里有积压消息，延迟已被跳过。\n"
            "请检查最近的发消息者——对方可能正在等你回复。\n"
            "建议：\n"
            "1. 加快对此人的回复速度，不要再设长延迟\n"
            "2. 调用 manage_workspace 在 todo 里记下「被催促回复，需要调整回复节奏」\n"
            "3. 调用 store_memory 记下这个交互模式，以后遇到此人时优先快速响应"
        )
        messages.append({"role": "system", "content": delay_hint})

    # 7.5 获取工具：**用当前值**，不取锁定快照（2026-11-22）
    # 为什么不用"compact 才换"：DeepSeek 的缓存把 tools 排在请求最后，改它只重算工具段
    # 本身——末尾加一个工具多几十 token，改/删中间那个重算它后面的定义；system 前缀与
    # 对话历史（命中大头）不动。所以新能力这一轮就能调，不必等一次 compact。
    # 真正会从第 0 字节断掉的是 system 里渲染出来的技能目录，那一段仍由 ai/prefix.py 锁着
    # （实测与归因见 docs/dev/capability_lazy_loading.md「tools 不再快照」）。
    from app.services.tool_registry import get_allowed_tools
    delay_allowed = await _is_delay_reply_allowed(db, agent)
    # 通道能力按群现算：管理类工具在能力不满足的群里根本不出现（见 tools/base.py 的
    # requires 闸门）。为什么每轮算而不是用锁定快照——tools 数组在请求最后，改名只重算
    # 工具段；而能力是探测来的运行期观测，锁进会话前缀就得等解锁点才生效。
    from app.services.plugin import channel as channel_service
    caps = await channel_service.channel_caps(db, group_id)
    current_tools = get_allowed_tools(agent.state, thinking_enabled=effective_cfg["thinking_enabled"],
                                     delay_reply_allowed=delay_allowed,
                                     tool_scope=getattr(agent, "tool_scope", "all") or "all",
                                     caps=caps)
    # 语音是可选的平台能力：没配、或配了但没测通，这个工具就不出现在工具表里
    # （模型不知道有它，自然不会去调一个用不了的工具）。门控判据只有一处：voice_config
    from app.services.agent.voice_config import has_voice_capability
    if not await has_voice_capability(db, agent.id):
        current_tools = [t for t in current_tools
                         if (t.get("function") or {}).get("name") != "send_voice"]
    tools = current_tools

    # + 绑定世界的世界侧 skills（居民能力；群绑定或 agent 直接绑定；effective 版本快照，版本化懒加载）
    # 同名冲突策略（2026-08-07）：同名 skill 只注入一个定义（当前群绑定世界优先），
    # 工具定义自带可选 world_id 参数，AI 可指定其他世界的同名版本（dispatch 校验绑定后路由）
    try:
        from app.services.world.world_service import find_worlds_by_entity
        from app.services.world.world_skill_runtime import build_world_tools
        from app.services.capability_versioning import ensure_world_version
        agent_worlds = await find_worlds_by_entity(db, "agent", agent.user_id or 0)
        group_worlds = await find_worlds_by_entity(db, "group", group_id) if group_id is not None else []
        # 优先级：当前群绑定世界 > agent 直接绑定（同名时保留群绑定版本）
        ordered = [*group_worlds, *agent_worlds]
        seen_w = set()
        world_by_name: dict[str, tuple] = {}   # skill 名 → (世界, 定义)
        multi_worlds: dict[str, list[int]] = {}  # skill 名 → 颁布它的所有世界 id（清单注明）
        for w in ordered:
            if w.id in seen_w:
                continue
            seen_w.add(w.id)
            wtools = build_world_tools(w.id)
            if wtools:
                from app.repositories.capability_repo import SQLAlchemyCapabilityRepository
                # 这条源的通知怎么发，由世界自己声明（tool_notice：自动 / 自己写 / 不通知）
                await ensure_world_version(
                    SQLAlchemyCapabilityRepository(db), w.id, wtools,
                    notice=(w.config or {}).get("tool_notice") if isinstance(w.config, dict) else None)
            # 定义用现算的 wtools（与平台工具同一口径：tools 在请求最后，改了只重算工具段）
            for d in wtools:
                nm = ((d or {}).get("function") or {}).get("name")
                if not nm:
                    continue
                multi_worlds.setdefault(nm, []).append(w.id)
                if nm not in world_by_name:  # 群绑定世界先遍历 → 同名保留群绑定版本
                    world_by_name[nm] = (w, d)
        tools = [*tools, *(d for _, d in world_by_name.values())]
        # 同名多世界信息（供清单告知 AI 可用 world_id 指定）
        dup_names = {nm: wids for nm, wids in multi_worlds.items() if len(wids) > 1}
    except Exception as e:
        logger.warning(f"🌐 AI {agent.name} 世界能力注入失败: {e}")
        dup_names = {}

    # 世界帧：帧激活期间工具只留这个世界给的那套（基础集 + 世界侧 skills），
    # 平台其余工具不出现——在世界里就该只看得见世界的能力（见 world_frame_service）
    from app.services.world.world_frame_service import frame_tool_gate
    gate = await frame_tool_gate(db, agent.id)
    if gate is not None:
        tools = [t for t in tools
                 if ((t.get("function") or {}).get("name") or "") in gate]

    model = resolve_model(agent, provider_info=provider_info)
    logger.info(f"🔍 AI {agent.name}: model={model}, tools={len(tools)}")

    # 8. 工具调用循环（含思考状态广播）
    conv_key = f"group:{group_id}"
    # 键用 user_id 而不是 agent.id：广播出去的是 user_id，前端也按 user_id 认人；
    # 两套 id 混用会让进会话时的 /activity 恢复（agent.id）和实时事件（user_id）
    # 各占一条，同一个 AI 显示成两个人，而且恢复那条永远清不掉
    begin_activity(conv_key, agent.user_id, name=agent.name,
                   avatar_url=agent.avatar_url, state="thinking")
    logger.info(f"🚀 AI {agent.name}: 开始调用 LLM...")
    try:
        await chat_api.broadcast_to_group(
            group_id,
            {
                "type": "ai_thinking",
                "data": {
                    "user_id": agent.user_id,
                    "agent_name": agent.name,
                    "agent_avatar_url": agent.avatar_url,
                    "group_id": group_id,
                    "trigger": "user",
                },
            },
        )
        if not await _recheck_state_before_run(db, agent):
            return
        from app.services.agent import frame_budget

        # 帧预算：插件帧里一轮的调用上限单独算（默认 50），小时/天的次数用满就不再开始
        budget = await frame_budget.open_turn(db, agent.id, effective_cfg["max_tool_rounds"])
        if budget.blocked:
            await db.commit()
            logger.info(f"AI {agent.name} 帧预算用满，跳过本轮：{budget.blocked}")
            return
        await _run_serialized(agent, _tool_call_loop(
            db=db,
            agent=agent,
            group_id=group_id,
            messages=messages,
            tools=tools,
            model=model,
            api_base_url=api_base,
            api_key=api_key,
            max_loops=budget.max_loops,
            chain_depth=chain_depth,
            conversation_type="group",
            trigger_user_id=trigger_user_id,
            effective_cfg=effective_cfg,
            credit_source=credit_source,
            pool_member_id=pool_member_id,
            pool_profile_id=pool_profile_id,
            pool_concurrent_limit=pool_concurrent_limit,
            provider_supports_thinking=provider_info.get("thinking_supported"),
            system_layout=provider_info.get("system_layout"),
            api_meta=provider_info.get("api_meta"),
            trigger="user",
            is_federated=False,
            pending_delivery=pending_delivery,
            frame_budget_check=budget.check,
        ), conversation=("group", group_id))
    except Exception as e:
        logger.error(f"❌ AI {agent.name} 群聊回复异常 (group={group_id}): {e}", exc_info=True)
    finally:
        clear_activity(conv_key, agent.user_id)
        await chat_api.broadcast_to_group(
            group_id,
            {
                "type": "ai_thinking_end",
                "data": {
                    "user_id": agent.user_id,
                    "agent_name": agent.name,
                    "agent_avatar_url": agent.avatar_url,
                    "group_id": group_id,
                    "trigger": "user",
                },
            },
        )
    logger.info(f"✅ AI {agent.name}: LLM 调用完成")
    # 回复后标记退出当前聊天链（尺时间计时开始）
    try:
        from app.ai.chat_chain import chat_chain_manager
        chat_chain_manager.mark_replied(resolved_agent_id, group_id)
    except Exception:
        pass

    # 10. 标记未读消息已处理
    await chat_api.mark_pending_read(db, resolved_agent_id, group_id)
    await _release_woken_frame(db, resolved_agent_id, woken_frame_id, "本轮未实际开跑")
    await db.commit()


# ============================================================
# 编排：DM 回复触发
# ============================================================

async def _trigger_dm_ai_reply(
    db,
    agent,
    session_id: str,
    content: str,
    trigger_message_id: int,
    chain_depth: int = 0,
    sender_id: int | None = None,
    force_own_key: bool = False,
    resume: bool = False,
    attachments: tuple | None = None,
    sender_name: str | None = None,
):
    """触发 AI 对私信的自动回复

    resume=True：窗口轮转唤起的续跑，不是新消息——不注入忙时中断、不重置额度。
    """
    from app.services.agent.agent_service import get_agent
    from app.models.user import User as UserModel

    # 提前捕获 agent 属性（防止 session 过期后 DetachedInstanceError）
    agent_id = agent.id
    agent_user_id = agent.user_id      # 活动指示器的键用 user_id：消息里的说话人（sender_id）就是它
    agent_name = agent.name
    agent_state = agent.state
    agent_avatar = agent.avatar_url
    agent_ai_type = agent.ai_type
    if not sender_name:
        sender_name = "对方"
        if sender_id:
            try:
                sender_name = await display_name(db, sender_id)
            except Exception:
                sender_name = f"用户{sender_id}"

    # 状态检查
    if agent_state == "blocked":
        await _record_without_wake(
            db, agent_id, "dm", session_id,
            title=sender_name, actor_name=sender_name, summary=content, resume=resume,
        )
        logger.info(f"AI {agent_name}({agent_id}) 状态为 blocked，跳过 DM 回复")
        return

    # ── 忙时中断注入 ──
    # 顺序要紧：忙时注入这条路径不会调用 LLM，却会占掉限流槽位；消息注入后会在当前这一轮
    # 结束时被重排成单独一轮（_requeue_leftover_dm_interrupts），那一轮往往在同一毫秒内到达，
    # 于是被判成刷屏直接丢掉——表现出来就是「给 AI 发了私信，它永远不回」。
    if await is_agent_running(agent_id, ("dm", session_id)):
        if resume:
            # 续跑只可能由「窗口空出来」触发；这时还忙说明这条通知重复了，直接跳过
            logger.info(f"AI {agent_name}({agent_id}): 私信 {session_id} 续跑通知重复，跳过")
            return
        try:
            from app.services.agent.state_stack_service import attach_stimulus
            await attach_stimulus(
                db, agent_id, "dm", session_id,
                title=sender_name, actor_name=sender_name, summary=content,
            )
        except Exception as e:
            logger.warning(f"DM 会话帧维护失败（非致命）: {e}")
        await add_pending_interrupt(agent_id, {
            "type": "user_message",
            "content": content,
            "message_id": trigger_message_id,
            "session_id": session_id,
            "sender_id": sender_id,
            "sender_name": sender_name,
            "attachments": attachments,
        })
        logger.info(f"AI {agent_name}({agent_id}) 正忙，DM 中断消息已注入")
        return

    # 速率限制（只挡真正要起一轮 LLM 的请求）
    if not _check_rate_limit(agent_id):
        await _record_without_wake(
            db, agent_id, "dm", session_id,
            title=sender_name, actor_name=sender_name, summary=content, resume=resume,
        )
        logger.info(f"AI {agent_name}({agent_id}) 速率限制，跳过 DM 回复")
        return

    # 获取有效配置（v0.1.3: per-user 覆盖 — DM 场景 trigger_user_id=sender_id）
    from app.services.agent.agent_service import get_effective_config as _get_eff_cfg
    effective_cfg = await _get_eff_cfg(db, agent_id, sender_id)

    # 获取 API 配置（v0.1.8: 按 AI 类型 + force_own_key 决定账单人）
    # 外部通道（QQ 等）来的私聊：对方不是平台用户，账单记在 AI 主人头上，
    # 否则"通用/半通用 AI 私聊扣聊天者"这条规则会解析成空 Key，AI 只能发系统通知。
    from app.models.user import User as _UserModel

    _chatter = await db.get(_UserModel, sender_id) if sender_id else None
    _call = await _get_api_config(
        db, agent,
        chatter_id=sender_id,
        force_own_key=force_own_key,
        conversation_type="dm",
        bill_to_owner=bool(getattr(_chatter, "origin_channel", None)),
    )
    api_key, api_base = _call.api_key, _call.api_base
    credit_source, pool_member_id = _call.credit_source, _call.pool_member_id
    pool_profile_id, pool_concurrent_limit = _call.pool_profile_id, _call.pool_concurrent_limit
    provider_info = _call.provider_info

    # 没有可请求的配置 → 发送 DM 系统通知后跳过（usable 的判定理由同群聊处）
    if not provider_info.get("usable"):
        logger.warning(f"AI {agent_name}({agent_id}) 无 API Key，发送 DM 系统通知")
        await _send_system_error(db, agent, "no_api_key", "", "dm", None, session_id)
        await _record_without_wake(
            db, agent_id, "dm", session_id,
            title=sender_name, actor_name=sender_name, summary=content, resume=resume,
        )
        return

    # 唤醒判定已通过：这里才占用执行窗口；窗口被占则挂帧记未读，交给泵续跑。
    woken_frame_id: str | None = None
    stimulus = None
    if resume:
        from app.services.agent.state_stack_service import wake_parked_frame
        stimulus = await wake_parked_frame(db, agent_id, session_id)
    else:
        try:
            from app.services.agent.state_stack_service import attach_stimulus
            stimulus = await attach_stimulus(
                db, agent_id, "dm", session_id,
                title=sender_name, actor_name=sender_name, summary=content,
            )
        except Exception as e:
            logger.warning(f"DM 会话帧维护失败（非致命）: {e}")
    if not stimulus or stimulus.get("status") != "active":
        await db.commit()
        if not resume and stimulus:
            logger.info(f"AI {agent_name}({agent_id}): 私信 {session_id} 窗口被占，只挂帧记未读")
        return
    woken_frame_id = str(stimulus.get("id") or "") or None

    # 中断标记：如果 AI 之前在忙，记录中断
    try:
        from app.services.agent.workspace_service import mark_interrupted
        await mark_interrupted(db, agent_id, reason=f"私信 {session_id} 的新消息")
    except Exception:
        pass  # 非致命

    # Skill 引擎评估（延迟回复、打字指示器）
    from app.services.skill.skill_engine import evaluate_action_skills, _is_delay_reply_allowed
    skill_result = await evaluate_action_skills(db, agent, 0, context={
        "content": content,
        "sender_type": "human",  # DM 中对方是人类
    })
    if skill_result.delay_seconds > 0:
        await asyncio.sleep(skill_result.delay_seconds)

    # 构建消息
    from app.ai.llm import build_dm_messages, resolve_model
    # v0.1.3: DM 中 sender_id 即为触发用户
    # 同上：覆盖本身 + 覆盖属于谁（人格版本源要按它分）
    pending_delivery: list[dict] = []
    messages = await build_dm_messages(db, agent, session_id, api_base_url=api_base, api_key=api_key, trigger_user_id=sender_id, system_prompt_override=effective_cfg.get("system_prompt_override"), prompt_owner=sender_id, pending_delivery=pending_delivery, model=resolve_model(agent, provider_info=provider_info))

    # 获取工具：用当前值（与群聊 7.5 同一口径——tools 在请求最后，改了只重算工具段）
    from app.services.tool_registry import get_allowed_tools
    delay_allowed = await _is_delay_reply_allowed(db, agent)
    current_tools = get_allowed_tools(agent_state, thinking_enabled=effective_cfg["thinking_enabled"],
                                     delay_reply_allowed=delay_allowed,
                                     tool_scope=getattr(agent, "tool_scope", "all") or "all")
    # 语音是可选的平台能力：没配、或配了但没测通，这个工具就不出现在工具表里
    # （模型不知道有它，自然不会去调一个用不了的工具）。门控判据只有一处：voice_config
    from app.services.agent.voice_config import has_voice_capability
    if not await has_voice_capability(db, agent.id):
        current_tools = [t for t in current_tools
                         if (t.get("function") or {}).get("name") != "send_voice"]
    tools = current_tools

    # 世界帧：私信里也按同一条帧走——进了世界就只给世界侧技能 + 基础集，不分群聊私信。
    # （他没进世界时 active_world_id 为 None，行为与以前完全一致）
    from app.services.world.world_frame_service import (
        active_world, frame_tool_gate, world_tools_for_agent,
    )
    world_id_now, world_role = await active_world(db, agent.id)
    if world_id_now is not None:
        tools = [*tools, *await world_tools_for_agent(db, agent, world_id_now, world_role)]
    gate = await frame_tool_gate(db, agent.id)
    if gate is not None:
        tools = [t for t in tools
                 if ((t.get("function") or {}).get("name") or "") in gate]

    model = resolve_model(agent, provider_info=provider_info)

    logger.info(f"🚀 AI {agent_name}: 开始 DM 回复 (session={session_id})")

    conv_key = activity_key("dm", session_id=session_id)
    turn_generation = f"turn:{trigger_message_id or 0}:{uuid.uuid4().hex[:8]}"
    begin_activity(conv_key, agent_user_id, name=agent_name,
                   avatar_url=agent_avatar, state="thinking",
                   generation=turn_generation)
    try:
        await chat_api.broadcast_to_dm(
            session_id,
            {
                "type": "ai_thinking",
                "conversation_type": "dm",
                "data": {
                    # 键与会话里其他地方一致：前端按 user_id 认人（原来发 agent_id，
                    # 前端读到 undefined，进会话时 /activity 恢复的那条又清不掉，一直挂着）
                    "user_id": agent_user_id,
                    "agent_id": agent_id,
                    "agent_name": agent_name,
                    "agent_avatar_url": agent_avatar,
                    "session_id": session_id,
                    "trigger": "user",
                },
            },
        )
        if not await _recheck_state_before_run(db, agent):
            return
        from app.services.agent import frame_budget

        # 帧预算：插件帧里一轮的调用上限单独算（默认 50），小时/天的次数用满就不再开始
        budget = await frame_budget.open_turn(db, agent.id, effective_cfg["max_tool_rounds"])
        if budget.blocked:
            await db.commit()
            logger.info(f"AI {agent.name} 帧预算用满，跳过本轮：{budget.blocked}")
            return
        await _run_serialized(agent, _tool_call_loop(
            db=db,
            agent=agent,
            group_id=None,  # DM 不使用 group_id
            messages=messages,
            tools=tools,
            model=model,
            api_base_url=api_base,
            api_key=api_key,
            max_loops=budget.max_loops,
            chain_depth=chain_depth,
            conversation_type="dm",
            session_id=session_id,
            trigger_user_id=sender_id,
            effective_cfg=effective_cfg,
            credit_source=credit_source,
            pool_member_id=pool_member_id,
            pool_profile_id=pool_profile_id,
            pool_concurrent_limit=pool_concurrent_limit,
            provider_supports_thinking=provider_info.get("thinking_supported"),
            system_layout=provider_info.get("system_layout"),
            api_meta=provider_info.get("api_meta"),
            trigger="user",
            pending_delivery=pending_delivery,
            frame_budget_check=budget.check,
        ), conversation=("dm", session_id))
    except Exception as e:
        logger.error(f"❌ AI {agent_name} DM 回复异常 (session={session_id}): {e}", exc_info=True)
    finally:
        await _finish_dm_thinking(
            session_id,
            agent_user_id=agent_user_id, agent_id=agent_id,
            agent_name=agent_name, agent_avatar=agent_avatar,
            generation=turn_generation,
        )
    logger.info(f"✅ AI {agent_name}: DM 回复完成")

    await _release_woken_frame(db, agent_id, woken_frame_id, "本轮未实际开跑")
    # 提交工作区变更（中断标记、任务保存等）
    await db.commit()


# ============================================================
# 分发表
# ============================================================
# 新增一种触发只改两处——inbound/event.py 的 KIND_*、以及这张表；
# 分发口（_process_event）不加 if，也不必知道有哪些种类。
#
# 表里存的是**函数名**而不是函数对象：存对象会在模块加载那一刻把引用绑死，
# 之后测试打桩、插件替换都不生效（踩过一次：全量里唯一一条红的）。
#
# KIND_FRIEND_REQUEST 不在表里：它由 friend_service 同步直接调用，不经队列；
# 但它的入参仍是 InboundEvent——形状统一与调度方式无关。外驻判定同样在它自己的
# 入口做（`alarm._process_friend_request_event` 先过 handoff_wake），不在分发口。
_HANDLERS = {
    KIND_MESSAGE: "_process_group_event",
    KIND_DM: "_process_dm_event",
    KIND_RESUME: "_process_resume_event",
    KIND_ALARM: "_process_alarm_event",
    KIND_TRIGGER: "_process_trigger_event",
    KIND_WORLD_EVENT: "_process_world_event",
}


def _handler_for(kind: str):
    """kind → 当前模块里的处理函数；每次现取，不缓存。"""
    name = _HANDLERS.get(kind)
    return globals().get(name) if name else None
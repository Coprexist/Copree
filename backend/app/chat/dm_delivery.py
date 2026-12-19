"""
私信投递 —— 私信落库后「谁来收、怎么收」的唯一定义（与 group_delivery 对称）

为什么单独一层：同群消息——这套逻辑原本长在 WebSocket 路由里，但它跟 WebSocket 没关系。
网页端与外部通道（QQ 通道）必须共用：否则"网页上 AI 收得到、从 QQ 来的收不到"会一直长出来。

顺序：
    fanout_dm_message  → 推给会话另一端（调用方 commit 前）
    wake_dm_ai         → 唤醒 AI 回复 worker（调用方 commit 后）
    forward_dm_federated → 联邦转发（fire-and-forget）
"""
from __future__ import annotations

import asyncio
import logging

from app.services.inbound.event import InboundEvent

logger = logging.getLogger(__name__)

# 入队提示跑在旁路任务里：任务完成前保留引用，避免被事件循环回收；
# 异常由 announce_dm_thinking 自行收口，不让消息发送等待数据库查询或广播。
_announce_tasks: set[asyncio.Task] = set()


async def fanout_dm_message(session_id: str, msg: dict, sender_id: int) -> None:
    """把私信推给会话另一端（排除发送者自己）"""
    from app.routers.ws import manager  # 懒导入：ws 路由反向用本模块，顶层导入会成环

    await manager.broadcast_to_dm(
        session_id,
        {"type": "message", "conversation_type": "dm", "data": msg},
        exclude_user_id=sender_id,
    )


async def announce_dm_thinking(
    session_id: str, sender_id: int, message_id: int | None,
) -> None:
    """用户消息已入队后，为目标 AI 写入并广播「思考中」状态。

    状态只覆盖消息在队列中等待 worker 的时间，代次为 `queue:{message_id}`；worker
    开始本轮时以 `turn:{message_id}:{随机 8 位 hex}` 接管。旧事件的收尾按代次清理，
    不会清掉后一条消息的状态；同一消息的轮次已经开始时不覆盖状态。
    接收方不是 AI、AI 处于 blocked 状态或由外驻运行时接管时不广播。
    """
    if message_id is None:
        return
    try:
        from app.ai.activity_state import activity_key, begin as begin_activity, entry_of
        from app.chat import chat_api
        from app.chat.dm import resolve_dm_ai_target
        from app.database import async_session
        from app.services.agent_endpoint import events as endpoint_events

        async with async_session() as db:
            target = await resolve_dm_ai_target(db, session_id, sender_id)
            if target is None:
                return
            ai_user, agent = target
            if agent.state == "blocked":
                return
            if await endpoint_events.active_endpoint(db, agent.id) is not None:
                return
            agent_id = agent.id
            agent_user_id = ai_user.id
            agent_name = agent.name
            agent_avatar = agent.avatar_url

        conv_key = activity_key("dm", session_id=session_id)
        current = entry_of(conv_key, agent_user_id)
        if current is not None:
            existing = str(current.get("generation") or "")
            if existing.startswith(f"turn:{message_id}:"):
                return
            # 外驻运行时或未带代次的旧状态不归入队提示接管。
            if not (existing.startswith("queue:") or existing.startswith("turn:")):
                return
        begin_activity(
            conv_key, agent_user_id,
            name=agent_name, avatar_url=agent_avatar, state="thinking",
            generation=f"queue:{message_id}",
        )
        await chat_api.broadcast_to_dm(session_id, {
            "type": "ai_thinking",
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
    except Exception as e:  # noqa: BLE001 —— 提示是旁路，失败不影响消息入队与后续回复
        logger.warning("私信入队思考态广播失败（非致命）: %s", e)


def _schedule_thinking_announcement(
    session_id: str, sender_id: int, message_id: int | None,
) -> None:
    """把入队提示排到旁路任务，不让入站消息处理等待查询与广播。"""
    if message_id is None:
        return
    try:
        task = asyncio.get_running_loop().create_task(
            announce_dm_thinking(session_id, sender_id, message_id))
    except RuntimeError:
        return
    _announce_tasks.add(task)
    task.add_done_callback(_announce_tasks.discard)


def wake_dm_ai(
    session_id: str, msg: dict, sender_id: int, sender_type: str = "human"
) -> bool:
    """推给 AI 回复 worker（仅人类发的私信；AI 自己发的不再触发，避免自问自答）"""
    if sender_type != "human":
        return False
    from app.ai.response_worker import message_queue

    try:
        message_queue.put_nowait(InboundEvent.dm(
            session_id=session_id,
            message_id=msg.get("id"),
            content=msg.get("content") or "",
            sender_type=sender_type,
            sender_id=sender_id,
            sender_name=msg.get("sender_name") or "",
            message_type=msg.get("message_type") or "normal",
            attachments=msg.get("attachments"),
        ))
    except asyncio.QueueFull:
        logger.warning("AI 回复队列已满，丢弃 DM 事件")
        return False
    _schedule_thinking_announcement(session_id, sender_id, msg.get("id"))
    return True


async def forward_dm_federated(session_id: str, msg: dict) -> None:
    """联邦：把私信转发给共享此会话的对等端（失败不影响本地消息）"""
    try:
        from app.services.federation.federation_manager import federation_manager as fed_mgr

        asyncio.create_task(fed_mgr.forward_dm_message(session_id, msg))
    except Exception:
        pass

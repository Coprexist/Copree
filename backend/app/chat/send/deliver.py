"""投递层：收下一条已经合规的消息，落库、取时间、去重、广播。

它不问「该不该发」——那是受理层的事；也不问「谁发的」——Envelope 里已经认定过了。
**实时消息的唯一落库点**：迁移期内未迁的工具还直接调 send_gm_message / send_dm_message
（见 docs/dev/outbound.md §十一 的四步），但新代码一律从这里发。

时间口径是硬约束：created_at 只在这里取 utc_now()。模型上的 server_default=func.now()
在 PostgreSQL 里是**事务开始时间**，任何在事务里等外部 IO 的路径（语音合成）都会让它
失真——消息时间比实际发出早一大截，前端按 id 排序后出现「晚的在上面」（2026-11-30 线上）。
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.send.contracts import Delivered, Envelope
from app.utils.pure.timeutil import utc_now

logger = logging.getLogger(__name__)

# 进程内幂等表：同一 origin 只投一次（同一轮重复 drain、一次超时续跑都落在这里）。
# 为什么不是数据库：现在没有可用的列（background_task 只有状态与时间戳），给 origin 建
# 唯一索引是迁移第 1 步要定的事；在那之前只承诺「同进程内不重复」，不承诺跨重启。
_seen: set[str] = set()
_SEEN_MAX = 2048


def reset_seen() -> None:
    """清空幂等表（测试用；生产不需要）。"""
    _seen.clear()


def default_manager():
    """默认广播口：聊天服务的全局 ChatApi 单例（`routers/ws.py` 启动时注入连接管理器）。

    为什么默认广播、而不是默认静默：广播是投递的一部分，不是调用方的可选装饰。
    靠每个调用方记得传 manager 的写法漏过一次——外驻（agent endpoint）的工具上下文
    是另一处手写的，没有这个字段，于是它发的消息要刷新才出现（2026-12-04 用户实测）。
    单一口径放在这里：谁投递都广播，要换出口才显式传。
    """
    from app.chat import chat_api

    return chat_api


async def deliver(
    db: AsyncSession,
    envelopes,
    *,
    manager: Any = None,
    commit: bool = True,
) -> list[Delivered]:
    """落库 + 广播。空列表直接返回，不碰数据库。

    manager：广播出口，默认取 `default_manager()`（全局 ChatApi）。传别的是覆盖——
    测试替身、或明确要走另一条出口的场景。**不传不会静默丢掉实时性**，这是刻意的：
    漏传一次就是「消息在、前端看不见」，比多广播一次难以发现得多。
    广播失败只记日志，不回滚消息。
    commit：默认由本层提交——投递的终点就是「消息已经在库里了」，调用方不必再管事务。
    """
    if manager is None:
        manager = default_manager()
    pending = [e for e in envelopes if e.request.origin not in _seen]
    if not pending:
        return []

    delivered: list[Delivered] = []
    try:
        for envelope in pending:
            message_id, payload = await _persist(db, envelope)
            delivered.append(Delivered(envelope=envelope, message_id=message_id, payload=payload))
    except Exception:
        if commit:
            await db.rollback()
        raise

    if commit:
        await db.commit()

    # 广播在 commit 之后：前端收到消息时它一定已经可读，避免「推到前端但查不到」
    for item in delivered:
        await _broadcast(manager, item)

    for item in delivered:
        _remember(item.envelope.request.origin)
    return delivered


async def _persist(db: AsyncSession, envelope: Envelope) -> tuple[int, dict]:
    """落一条库，返回 (message_id, 广播用的消息字典)。"""
    request = envelope.request
    # 落库那一刻：同一批投递共用同一个时刻，逐条取也只是微秒差，没有意义
    stamp = utc_now()
    if request.address.kind == "group":
        from app.chat.gm import gm_message_to_dict, send_gm_message

        message = await send_gm_message(
            db,
            group_id=int(request.address.id),
            sender_type=envelope.sender_type,
            sender_id=envelope.sender_id,
            content=request.content,
            reply_to=request.reply_to,
            attachments=list(request.attachments) or None,
            # 群助手无账号、不入成员表；其余身份在受理层已经校验过成员资格
            allow_non_member=(envelope.sender_type == "assistant"),
            via=request.via,
            created_at=stamp,
        )
        payload = gm_message_to_dict(
            message,
            sender_name=envelope.sender_name,
            sender_avatar_url=envelope.sender_avatar_url,
        )
        return message.id, payload

    from app.chat.dm import send_dm_message

    payload = await send_dm_message(
        db,
        str(request.address.id),
        sender_id=envelope.sender_id,
        content=request.content,
        reply_to=request.reply_to,
        attachments=list(request.attachments) or None,
        message_type=request.message_type,
        created_at=stamp,
    )
    # send_dm_message 自己查了一遍发送者名（display_name），以 Envelope 认定的为准：
    # 工具侧的人格名比 users 行更准时，用它
    payload = {
        **payload,
        "sender_name": envelope.sender_name,
        "sender_avatar_url": envelope.sender_avatar_url,
    }
    return int(payload["id"]), payload


async def _broadcast(manager: Any, item: Delivered) -> None:
    if manager is None:
        return
    address = item.envelope.request.address
    try:
        if address.kind == "group":
            await manager.broadcast_to_group(
                int(address.id), {"type": "message", "data": item.payload},
            )
        else:
            await manager.broadcast_to_dm(
                str(address.id),
                {
                    "type": "message",
                    "conversation_type": "dm",
                    "data": item.payload,
                },
            )
    except Exception as e:  # noqa: BLE001 —— 消息已落库，广播失败不许把结果变成失败
        logger.warning("投递广播失败（消息已落库）：%s", e)


def _remember(origin: str) -> None:
    if len(_seen) >= _SEEN_MAX:
        # 宁可多投一次，也不让这张表无界增长（跨重启本来就不保证去重）
        _seen.clear()
    _seen.add(origin)

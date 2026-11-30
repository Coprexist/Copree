"""受理层：把「我想发这个」变成一条已经合规、可以投递的消息。

只做三件事：解析地址 → 认定身份 → 校验资格与内容。失败即返回，**不写库**。
唯一产物是 Envelope；它不知道投递层怎么落库，投递层也不知道它校验了什么。

判什么、不判什么（口径见 docs/dev/outbound.md）：

- **判**：地址存在、发送者是成员/有资格、内容非空（或带附件）。
- **不判 DND**：免打扰是**接收方**的可达性问题（chat/delivery.py 的 set_group_dnd、
  ai/decider.py 的 in_dnd），发送方照发。放在受理层会让 AI 在别人免打扰期间连话都说不出。
- **不判发送频率**：speak_limit_per_minute 管的是「谁被叫起来说话」
  （ai/response_worker.py 的 _maybe_trigger_ai_reply），不是「能不能发出去」。
"""
from __future__ import annotations

import logging
from dataclasses import replace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.send.contracts import Actor, Address, Envelope, IntakeRejected, SendRequest
from app.utils.pure.timeutil import utc_now

logger = logging.getLogger(__name__)


async def accept(db: AsyncSession, request: SendRequest) -> Envelope:
    """受理一条。拒绝时抛 IntakeRejected，调用方把它翻成给 AI/用户看的文案。"""
    return await _accept_one(db, request)


async def accept_many(db: AsyncSession, requests) -> list[Envelope]:
    """批量受理。任何一条不合规都整体抛出——受理不写库，所以没有「前一半生效」的问题。"""
    return [await _accept_one(db, r) for r in requests]


async def _accept_one(db: AsyncSession, request: SendRequest) -> Envelope:
    if not isinstance(request.origin, str) or not request.origin.strip():
        raise IntakeRejected("missing_origin", "受理失败：缺少幂等键 origin")

    sender_type, sender_id, sender_name, avatar = await _resolve_sender(db, request)

    # 顺序有讲究：先地址（写错 id 就不该继续花力气）→ 再资格 → 再内容。
    if request.address.kind == "group":
        await _check_group(db, request.address, sender_type, sender_id)
    elif request.address.kind == "dm":
        await _check_dm(db, request.address, sender_id)
    else:
        raise IntakeRejected("bad_address", f"未知的地址类型：{request.address.kind!r}")

    _check_shape(request)

    # 平台/系统通知：身份不变，变的只是消息类型（现成例子：routers/agents.py 的
    # 「AI 创建成功！」）。这一处是受理层对 system 唯一的区别对待。
    accepted = request
    if request.sender.kind == "system" and request.message_type != "system":
        accepted = replace(request, message_type="system")

    return Envelope(
        request=accepted,
        resolved_sender=(sender_type, sender_id),
        sender_name=sender_name,
        sender_avatar_url=avatar,
        accepted_at=utc_now(),
    )


async def _resolve_sender(
    db: AsyncSession, request: SendRequest,
) -> tuple[str, int, str, str | None]:
    """认定身份：把 Actor 换成消息表里的 (sender_type, sender_id)，顺带拿显示名与头像。"""
    actor: Actor = request.sender

    if actor.kind in ("ai", "system"):
        from app.chat.gm import ai_sender_id
        from app.models.agent import Agent

        agent = await db.get(Agent, actor.id)
        if agent is None:
            raise IntakeRejected("sender_not_found", f"AI #{actor.id} 不存在")
        # 换算只在入口做一次：消息表认 users.id，工具手里是 agents.id（见 ai_sender_id）
        user_id = await ai_sender_id(db, int(actor.id))
        name = request.sender_name or agent.name or f"AI:{actor.id}"
        return "ai", user_id, name, agent.avatar_url

    if actor.kind == "human":
        from app.models.user import User

        user = await db.get(User, actor.id)
        if user is None:
            raise IntakeRejected("sender_not_found", f"用户 #{actor.id} 不存在")
        from app.utils.display_name import display_name

        name = request.sender_name or await display_name(db, actor.id)
        return "human", int(actor.id), name, user.avatar_url

    if actor.kind == "assistant":
        from app.models.world import GroupAssistant

        assistant = await db.get(GroupAssistant, actor.id)
        if assistant is None:
            raise IntakeRejected("sender_not_found", f"群助手 #{actor.id} 不存在")
        # 群助手无账号、无头像（见 models/world.py 的 GroupAssistant）
        return "assistant", int(assistant.id), request.sender_name or assistant.name, None

    raise IntakeRejected("bad_sender", f"未知的发送者类型：{actor.kind!r}")


async def _check_group(db: AsyncSession, address: Address, sender_type: str, sender_id: int) -> None:
    from app.chat.gm import is_group_member
    from app.models.group import Group

    group_id = int(address.id)
    exists = (await db.execute(select(Group.id).where(Group.id == group_id))).first()
    if exists is None:
        raise IntakeRejected("address_not_found", f"群 #{group_id} 不存在")

    # 群助手没有账号、不入群成员表（见 models/world.py），靠 gm 层的 allow_non_member 放行；
    # 其余身份必须真的是这个群的成员——否则任意 AI 都能给任意群灌水。
    if sender_type == "assistant":
        return
    if not await is_group_member(db, group_id, sender_type, sender_id):
        raise IntakeRejected(
            "sender_not_member",
            "你不在这个群里，无法发言（AI 若传了 agents.id，平台会自己换算，不用你处理）",
        )


async def _check_dm(db: AsyncSession, address: Address, sender_id: int) -> None:
    from app.models.dm import DMSession

    session_id = str(address.id)
    row = (await db.execute(
        select(DMSession.user1_id, DMSession.user2_id).where(DMSession.session_id == session_id)
    )).first()
    if row is None:
        raise IntakeRejected("address_not_found", "私信会话不存在")
    # sender_id=0 是平台自己的通知通道（配额耗尽、使用自有 Key 提示），不属于任何一端
    if sender_id != 0 and sender_id not in (row[0], row[1]):
        raise IntakeRejected("sender_not_member", "你不在这个私信里，无法发言")


def _check_shape(request: SendRequest) -> None:
    if not request.content.strip() and not request.attachments:
        raise IntakeRejected("empty_content", "消息内容不能为空（正文和附件至少要有一个）")

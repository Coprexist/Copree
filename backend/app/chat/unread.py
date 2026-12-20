"""未读口径的唯一来源：已读位与消息 id。

群聊已读位存 group_members.last_read_message_id，私信已读位存
dm_sessions.user1_last_read_message_id 与 user2_last_read_message_id。
未读消息满足两个条件：消息 id 大于已读位，且发送者不是当前用户。
已读位为 NULL 时按 0 计算；first_unread_message_id 取未读消息中 id 最小的一条，
没有未读消息时为 None。已读接口返回的权威快照由 dm_read_state 与 group_read_state 组装，
包含当前用户的已读位、未读条数、首条未读 id 与会话最新消息 id。
"""
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dm import DMMessage, DMSession
from app.models.group import GroupMember
from app.models.message import Message


def _empty_unread() -> dict:
    return {"unread_count": 0, "first_unread_message_id": None}


def _empty_read_state() -> dict:
    return {
        "unread_count": 0,
        "first_unread_message_id": None,
        "last_read_message_id": None,
        "last_message_id": None,
    }


def _read_state(read_pos, latest, unread: dict) -> dict:
    return {
        "unread_count": unread["unread_count"],
        "first_unread_message_id": unread["first_unread_message_id"],
        "last_read_message_id": int(read_pos) if read_pos is not None else None,
        "last_message_id": int(latest) if latest is not None else None,
    }


async def group_unread_map(
    db: AsyncSession,
    group_ids: list[int],
    user_id: int,
) -> dict[int, dict]:
    """批量计算 user_id 在指定群里的未读条数与首条未读消息 id。

    一次分组聚合查询覆盖全部群，group_ids 中的每个群都会出现在返回字典中。
    群聊未读排除 sender_type = 'human' 且 sender_id = user_id 的消息；成员行缺失时已读位按 0 计算。
    """
    out = {int(gid): _empty_unread() for gid in group_ids}
    if not out:
        return out

    read_pos = func.coalesce(GroupMember.last_read_message_id, 0)
    rows = (await db.execute(
        select(Message.group_id, func.count(Message.id), func.min(Message.id))
        .outerjoin(GroupMember, and_(
            GroupMember.group_id == Message.group_id,
            GroupMember.member_type == "human",
            GroupMember.member_id == user_id,
        ))
        .where(
            Message.group_id.in_(list(out.keys())),
            Message.id > read_pos,
            ~((Message.sender_type == "human") & (Message.sender_id == user_id)),
        )
        .group_by(Message.group_id)
    )).all()

    for gid, count, first_id in rows:
        out[int(gid)] = {
            "unread_count": int(count),
            "first_unread_message_id": int(first_id) if first_id is not None else None,
        }
    return out


async def dm_unread_map(
    db: AsyncSession,
    session_ids: list[str],
    user_id: int,
) -> dict[str, dict]:
    """批量计算 user_id 在指定私信会话里的未读条数与首条未读消息 id。

    一次分组聚合查询覆盖全部会话，session_ids 中的每个会话都会出现在返回字典中。
    私信未读排除 sender_id = user_id 的消息；已读位从会话行中当前用户对应的一端读取，
    非会话参与者的会话返回 0。
    """
    out = {str(sid): _empty_unread() for sid in session_ids}
    if not out:
        return out

    read_pos = case(
        (DMSession.user1_id == user_id, func.coalesce(DMSession.user1_last_read_message_id, 0)),
        else_=func.coalesce(DMSession.user2_last_read_message_id, 0),
    )
    rows = (await db.execute(
        select(DMMessage.session_id, func.count(DMMessage.id), func.min(DMMessage.id))
        .join(DMSession, DMSession.session_id == DMMessage.session_id)
        .where(
            DMMessage.session_id.in_(list(out.keys())),
            or_(DMSession.user1_id == user_id, DMSession.user2_id == user_id),
            DMMessage.sender_id != user_id,
            DMMessage.id > read_pos,
        )
        .group_by(DMMessage.session_id)
    )).all()

    for sid, count, first_id in rows:
        out[str(sid)] = {
            "unread_count": int(count),
            "first_unread_message_id": int(first_id) if first_id is not None else None,
        }
    return out


async def dm_read_state(db: AsyncSession, session_id: str, user_id: int) -> dict:
    """计算当前用户在私信会话中的权威已读状态。

    返回当前用户的已读位（last_read_message_id）、未读条数、首条未读消息 id
    与会话最新消息 id（last_message_id）。会话不存在或用户不是参与者时返回空状态。
    """
    row = (await db.execute(
        select(
            DMSession.user1_id,
            DMSession.user2_id,
            DMSession.user1_last_read_message_id,
            DMSession.user2_last_read_message_id,
        ).where(DMSession.session_id == session_id)
    )).first()
    if row is None:
        return _empty_read_state()
    user1_id, user2_id, user1_read, user2_read = row
    if user_id == user1_id:
        read_pos = user1_read
    elif user_id == user2_id:
        read_pos = user2_read
    else:
        return _empty_read_state()

    latest = (await db.execute(
        select(func.max(DMMessage.id)).where(DMMessage.session_id == session_id)
    )).scalar()
    unread = (await dm_unread_map(db, [session_id], user_id)).get(str(session_id)) or _empty_unread()
    return _read_state(read_pos, latest, unread)


async def group_read_state(db: AsyncSession, group_id: int, user_id: int) -> dict:
    """计算当前用户在群聊中的权威已读状态。

    返回当前用户的已读位（last_read_message_id）、未读条数、首条未读消息 id
    与群聊最新消息 id（last_message_id）。成员记录缺失时已读位为 None。
    """
    read_pos = (await db.execute(
        select(GroupMember.last_read_message_id).where(
            GroupMember.group_id == group_id,
            GroupMember.member_type == "human",
            GroupMember.member_id == user_id,
        )
    )).scalar_one_or_none()
    latest = (await db.execute(
        select(func.max(Message.id)).where(Message.group_id == group_id)
    )).scalar()
    unread = (await group_unread_map(db, [group_id], user_id)).get(int(group_id)) or _empty_unread()
    return _read_state(read_pos, latest, unread)

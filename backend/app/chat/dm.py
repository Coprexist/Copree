"""
私信（DM）服务 —— 纯 CRUD，不含 AI 决策逻辑

职责：私信会话的创建、查询、消息发送
"""

import json
import logging
from datetime import datetime, timedelta, timezone
from enum import Enum
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, update, func

from app.models.dm import DMSession, DMMessage
from app.chat.unread import dm_unread_map
from app.models.user import User
from app.models.sender import SYSTEM_SENDER
from app.models.agent import Agent
from app.models.federation import FederatedEntity
from app.models.friendship import Friendship
from app.utils.display_name import display_name, display_names
from app.utils.message_serializer import reply_summaries
from app.utils.pure.message_block import MISSING_PREVIEW, ReplyTarget, speaker_label
from app.config import settings
from app.utils.pure.prompting import format_message_time
from app.utils.pure.timeutil import active_until, to_iso

logger = logging.getLogger(__name__)


def _dm_message_to_dict(m: DMMessage, sender_name: str, sender_type: str,
                        sender_avatar_url: str | None = None,
                        reply_summary: dict | None = None) -> dict:
    """将 DMMessage ORM 对象转为字典。

    reply_summary 由调用方传入（历史列表为批量构造，发送路径为目标摘要）。
    """
    from app.utils.message_serializer import serialize_message
    return serialize_message(
        m,
        sender_name=sender_name,
        sender_type=sender_type,
        sender_avatar_url=sender_avatar_url,
        conversation_key='session_id',
        include_read_at=True,
        reply_summary=reply_summary,
    )


async def resolve_dm_sender_names(db, messages, *, with_channel: bool = False) -> dict[int, str]:
    """一次把私信里「谁在说话」查成名字（同一人只查一次）。

    with_channel=True 时在外部通道用户的显示名后追加通道标记（如「书爱[QQ]」），供 AI 账本使用。
    站内界面使用默认值 False，避免在「来自 QQ」标签之外重复显示通道来源。
    """
    return await display_names(db, {m.sender_id for m in messages}, with_channel=with_channel)


async def resolve_dm_ai_target(db: AsyncSession, session_id: str, sender_id: int):
    """解析私信的接收方 AI：返回 (ai_user, agent)；接收方不是 AI 时返回 None。

    发送方必须是会话成员。worker 触发回复与入队时的「思考中」提示共用这一个入口，
    避免两处各自查询时把接收方算错。
    """
    session = (await db.execute(
        select(DMSession).where(DMSession.session_id == session_id)
    )).scalar_one_or_none()
    if session is None or sender_id not in (session.user1_id, session.user2_id):
        return None
    receiver_id = session.user2_id if session.user1_id == sender_id else session.user1_id
    ai_user = (await db.execute(
        select(User).where(User.id == receiver_id, User.type == "ai")
    )).scalar_one_or_none()
    if ai_user is None:
        return None
    agent = (await db.execute(
        select(Agent).where(Agent.user_id == receiver_id)
    )).scalar_one_or_none()
    if agent is None:
        return None
    return ai_user, agent


def dm_message_entry(message, *, agent_name: str, agent_user_id: int | None,
                     sender_name: str | None = None,
                     transcripts: dict[int, str] | None = None,
                     details: dict[int, str] | None = None,
                     reply: ReplyTarget | None = None) -> dict:
    """一条私信 → 账本条目（**渲染即落库**：content 就是发给模型的最终字节）。

    与群聊同一处装配（`chat.entry`）；私信不折叠正文（与旧路径同口径）。
    """
    from app.chat.entry import message_entry

    is_self = message.sender_id == agent_user_id
    speaker = speaker_label(
        name=sender_name or "", speaker_id=None if is_self else message.sender_id,
        is_self=is_self, agent_name=agent_name,
    )
    revoked = bool(getattr(message, "revoked_at", None))
    return message_entry(
        time=format_message_time(message.created_at, settings.display_timezone or "UTC"), speaker=speaker,
        message_id=message.id, actor="self" if is_self else "user",
        text="" if revoked else (message.content or ""),
        attachments=getattr(message, "attachments", None), transcripts=transcripts,
        details=details, reply=reply, revoked=revoked,
    )


async def resolve_reply_targets(db, rows, *, agent_name: str,
                                agent_user_id: int | None,
                                with_channel: bool = False) -> dict[int, ReplyTarget]:
    """这批私信"在回哪条" → {**这条消息**的 id: 回复段素材}（一次查完）。

    与群聊同一套口径（`gm.resolve_reply_targets` 那份注释讲清了为什么回复是消息层的事实）；
    差别只有模型与号段：私信没有 sender_type，名字一律走 display_names。
    with_channel=True 时回复段中的外部通道用户带通道标记，与消息条目的说话人口径一致。
    """
    from sqlalchemy import select as sa_select

    from app.utils.multimodal import reply_preview

    returning = {int(m.id): int(m.reply_to) for m in rows or []
                 if getattr(m, "reply_to", None)}
    if not returning:
        return {}
    targets = (await db.execute(
        sa_select(DMMessage).where(DMMessage.id.in_(set(returning.values())))
    )).scalars().all()
    names = await resolve_dm_sender_names(db, targets, with_channel=with_channel) if targets else {}
    by_id = {t.id: t for t in targets}
    out: dict[int, ReplyTarget] = {}
    for message_id, target_id in returning.items():
        target = by_id.get(target_id)
        if target is None:
            out[message_id] = ReplyTarget(target_id, "", MISSING_PREVIEW)
            continue
        out[message_id] = ReplyTarget(
            message_id=target_id,
            speaker=speaker_label(
                name=names.get(target.sender_id) or "",
                speaker_id=None if target.sender_id == agent_user_id else target.sender_id,
                is_self=target.sender_id == agent_user_id, agent_name=agent_name,
            ),
            preview=reply_preview(
                text=target.content or "",
                attachments=getattr(target, "attachments", None),
                revoked=bool(getattr(target, "revoked_at", None)),
            ),
        )
    return out


class DMIntent(str, Enum):
    """这次发言的性质——决定要不要判"谁在发起"。"""

    NEW = "new"      # 新开会话：谁先开口谁负责，必须互为好友
    REPLY = "reply"  # 已有会话里回复：通道双方早就开了，不判发起方


def _friend_request_hint() -> str:
    """AI 被拒时指条路：工具名从工具自身取，改名不会漏（函数内导入避开层级冲突）"""
    from app.tools.chat_social.send_friend_request import SendFriendRequest

    return (f"你们还不是好友，不能主动私信生人。先用 {SendFriendRequest.name} 发好友申请，"
            "或等对方先来找你。")


async def ensure_dm_allowed(db: AsyncSession, user_a_id: int, user_b_id: int,
                            *, intent: DMIntent, initiator_id: int | None = None):
    """校验这次私信是否放行。

    - system：永远放行（系统通知不拦）
    - 找 AI、AI 之间：放行（AI 公开可聊）
    - 人 → 人、AI → 人：必须互为好友。**"涉及 AI 一律放行"曾是漏洞**——AI 因此能给任意
      生人开新私信，现按骚扰拒绝（AI 与它的主人本来就是好友，不受影响）
    - REPLY（已有会话里发言）：AI 参与即放行——会话是对方开的通道，
      QQ / 外部通道的被动回复靠这条活着
    """
    if intent is DMIntent.NEW and initiator_id not in (user_a_id, user_b_id):
        # 判不出"谁先开口"会退化成按 user_a 处理，正好放过"AI 主动私信生人"
        raise ValueError(f"DMIntent.NEW 必须传发起方 id（收到 {initiator_id}）")

    result = await db.execute(
        select(User.id, User.type).where(User.id.in_([user_a_id, user_b_id]))
    )
    types = {row[0]: row[1] for row in result.all()}
    if "system" in types.values():
        return
    if intent is DMIntent.REPLY and "ai" in types.values():
        return
    if intent is DMIntent.NEW:
        other = user_b_id if initiator_id == user_a_id else user_a_id
        if types.get(other) == "ai":
            return
    friendship = await db.execute(
        select(Friendship).where(
            ((Friendship.user_id == user_a_id) & (Friendship.friend_id == user_b_id) & (Friendship.friend_type == "human")) |
            ((Friendship.user_id == user_b_id) & (Friendship.friend_id == user_a_id) & (Friendship.friend_type == "human"))
        )
    )
    if friendship.first():
        return
    if intent is DMIntent.NEW and types.get(initiator_id) == "ai":
        raise ValueError(_friend_request_hint())
    raise ValueError("你们还不是好友，无法发送私信。请先添加好友后再试。")


def generate_dm_session_id(user_a_id: int, user_b_id: int) -> str:
    """生成排序拼接的会话 ID（幂等）"""
    ids = sorted([user_a_id, user_b_id])
    return f"{ids[0]}_{ids[1]}"


async def get_or_create_dm_session(
    db: AsyncSession,
    current_user_id: int,
    target_user_id: int,
    skip_friendship_check: bool = False,
) -> dict:
    """获取或创建私信会话"""
    if current_user_id == target_user_id:
        raise ValueError("不能和自己私信")

    target = await db.execute(select(User).where(User.id == target_user_id))
    target_user = target.scalar_one_or_none()
    if target_user is None:
        raise ValueError("目标用户不存在")

    session_id = generate_dm_session_id(current_user_id, target_user_id)

    result = await db.execute(
        select(DMSession).where(DMSession.session_id == session_id)
    )
    session = result.scalar_one_or_none()

    is_new = False
    if session is None:
        if not skip_friendship_check:
            # 建新会话才判"谁在发起"：已有会话里的回复不受好友关系限制
            await ensure_dm_allowed(db, current_user_id, target_user_id,
                                    intent=DMIntent.NEW, initiator_id=current_user_id)
        is_new = True
        user_ids = sorted([current_user_id, target_user_id])
        session = DMSession(
            session_id=session_id,
            user1_id=user_ids[0],
            user2_id=user_ids[1],
        )
        db.add(session)
        await db.flush()
        await db.refresh(session)

    partner = await _get_partner_info(db, target_user_id)

    return {
        "session_id": session.session_id,
        "is_new": is_new,
        "partner": partner,
    }


async def list_dm_sessions(db: AsyncSession, user_id: int) -> list[dict]:
    """获取用户的所有私信会话列表。

    整批算：对方资料、未读数、每个会话最后一条、联邦标记各一条查询。
    原先每个会话各查一轮（资料 + 未读 + 最后一条 + 联邦标记），一屏会话就是几十条 SQL，
    而侧栏、未读计数、弹窗缓存都要拿它。
    """
    result = await db.execute(
        select(DMSession).where(
            or_(
                DMSession.user1_id == user_id,
                DMSession.user2_id == user_id,
            )
        ).order_by(DMSession.last_message_at.desc().nullslast(), DMSession.session_id.asc())
    )
    sessions = result.scalars().all()
    if not sessions:
        return []

    session_ids = [s.session_id for s in sessions]

    partners = await _partners_info(db, [
        s.user2_id if s.user1_id == user_id else s.user1_id for s in sessions
    ])

    # 未读数与首条未读消息 id 由未读模块统一计算：私信以会话行上的已读位为基线
    unread = await dm_unread_map(db, session_ids, user_id)

    # 最后一条：last_message_id 本来就在会话行上，一次按 id 取回来
    last_msgs: dict[int, DMMessage] = {}
    names: dict[int, str] = {}
    last_ids = [s.last_message_id for s in sessions if s.last_message_id]
    if last_ids:
        from app.utils.message_serializer import mention_names

        last_msgs = {
            m.id: m for m in (await db.execute(
                select(DMMessage).where(DMMessage.id.in_(last_ids))
            )).scalars().all()
        }
        names = await mention_names(db, [m.content for m in last_msgs.values()])

    # 末尾那条被撤回的：要写"谁撤回了一条消息"，名字按 users 号段一次查齐
    revoked_sender_ids = {
        int(m.sender_id) for m in last_msgs.values() if getattr(m, "revoked_at", None)
    }
    revoked_names: dict[int, str] = {}
    if revoked_sender_ids:
        from app.utils.display_name import display_names

        revoked_names = await display_names(db, revoked_sender_ids)

    federated = {
        row[0] for row in (await db.execute(
            select(FederatedEntity.local_ref_id).where(
                FederatedEntity.entity_type == "dm",
                FederatedEntity.local_ref_id.in_(session_ids),
                FederatedEntity.is_enabled == True,
            )
        )).all()
    }

    from app.utils.message_serializer import preview_of, revoked_preview

    dm_list = []
    for s in sessions:
        partner_id = s.user2_id if s.user1_id == user_id else s.user1_id
        my_dnd_until = active_until(s.user1_dnd_until if s.user1_id == user_id else s.user2_dnd_until)

        last_msg = last_msgs.get(s.last_message_id) if s.last_message_id else None
        last_message_preview = None
        revoked_name = None
        if last_msg:
            # 撤回的私信也要说清是谁撤的（与群、与消息胶囊同一个口径：名字 + 撤回了一条消息）
            if getattr(last_msg, "revoked_at", None):
                revoked_name = revoked_names.get(int(last_msg.sender_id))
                last_message_preview = revoked_preview(revoked_name)
            else:
                revoked_name = None
                last_message_preview = preview_of(last_msg, names, max_len=100)

        unread_info = unread.get(s.session_id) or {
            "unread_count": 0, "first_unread_message_id": None,
        }
        dm_list.append({
            "session_id": s.session_id,
            "partner": partners.get(partner_id) or {
                "id": partner_id, "name": f"未知:{partner_id}", "type": "unknown", "state": None,
            },
            "last_message_preview": last_message_preview,
            # 撤回那行要把名字单独给出去：侧栏要"宽度不够先缩名字"，得能分开渲染
            "last_message_revoked_name": revoked_name,
            "last_message_at": to_iso(s.last_message_at),
            "unread_count": unread_info["unread_count"],
            "first_unread_message_id": unread_info["first_unread_message_id"],
            "last_message_id": last_msg.id if last_msg else None,
            "my_dnd_until": to_iso(my_dnd_until),
            "is_federated": s.session_id in federated,
            "is_pinned": False,
        })

    return dm_list


async def _require_session(db: AsyncSession, session_id: str, user_id: int) -> DMSession:
    """取会话并校验 user_id 是其中一方（私信的唯一准入判据）"""
    result = await db.execute(
        select(DMSession).where(DMSession.session_id == session_id)
    )
    session = result.scalar_one_or_none()
    if session is None:
        raise ValueError("会话不存在")
    if user_id not in (session.user1_id, session.user2_id):
        raise ValueError("无权访问此会话")
    return session


async def mark_dm_read(
    db: AsyncSession,
    session_id: str,
    user_id: int,
    last_read_message_id: int | None = None,
) -> int:
    """推进当前用户在会话中的已读位，并把已读位以内的对方消息标为已读。

    未传入 last_read_message_id 时取会话当前最大消息 id；传入时校验该消息属于 session_id，
    不属于该会话时抛出 ValueError。已读位只前进不回退。
    返回本次新增 read_at 的对方消息条数。
    """
    session = await _require_session(db, session_id, user_id)
    target = last_read_message_id
    if target is not None:
        belongs = (await db.execute(
            select(DMMessage.id).where(
                DMMessage.id == target,
                DMMessage.session_id == session_id,
            )
        )).scalar_one_or_none()
        if belongs is None:
            raise ValueError("消息不属于该会话")
    else:
        target = (await db.execute(
            select(func.max(DMMessage.id)).where(DMMessage.session_id == session_id)
        )).scalar()

    if target is not None:
        if session.user1_id == user_id:
            current = session.user1_last_read_message_id
            if current is None or target > current:
                session.user1_last_read_message_id = target
        else:
            current = session.user2_last_read_message_id
            if current is None or target > current:
                session.user2_last_read_message_id = target

    if target is None:
        await db.flush()
        return 0

    result = await db.execute(
        update(DMMessage)
        .where(
            DMMessage.session_id == session_id,
            DMMessage.sender_id != user_id,
            DMMessage.read_at.is_(None),
            DMMessage.id <= target,
        )
        .values(read_at=datetime.now(timezone.utc).replace(tzinfo=None))
    )
    await db.flush()
    return result.rowcount or 0


async def get_dm_session(db: AsyncSession, session_id: str, user_id: int,
                          message_limit: int = 50, summary: bool = False) -> dict:
    """获取会话详情（summary=True 时跳过消息加载，仅返回元数据）。

    读取会话不更新已读位与 read_at；已读只由 POST /dm/{session_id}/read 与回复即已读更新。
    """
    session = await _require_session(db, session_id, user_id)

    partner_id = session.user2_id if session.user1_id == user_id else session.user1_id
    partner = await _get_partner_info(db, partner_id)

    if summary:
        messages = []
    else:
        messages = await _get_messages(db, session_id, limit=message_limit)

    my_dnd_until = active_until(session.user1_dnd_until if session.user1_id == user_id else session.user2_dnd_until)

    fed_check = await db.execute(
        select(FederatedEntity).where(
            FederatedEntity.entity_type == "dm",
            FederatedEntity.local_ref_id == session_id,
            FederatedEntity.is_enabled == True,
        )
    )
    is_federated = fed_check.first() is not None

    return {
        "session_id": session.session_id,
        "partner": partner,
        "my_dnd_until": to_iso(my_dnd_until),
        "messages": messages,
        "is_federated": is_federated,
    }


async def get_dm_messages(db: AsyncSession, session_id: str, user_id: int,
                           limit: int = 50, before_id: int | None = None,
                           after_id: int | None = None) -> list[dict]:
    """获取私信消息列表（游标分页）。

    读取消息不更新已读位与 read_at；已读只由 POST /dm/{session_id}/read 与回复即已读更新。
    """
    await _require_session(db, session_id, user_id)

    return await _get_messages(db, session_id, limit=limit, before_id=before_id, after_id=after_id)


async def send_dm_message(
    db: AsyncSession,
    session_id: str,
    sender_id: int,
    content: str,
    reply_to: int | None = None,
    created_at: datetime | None = None,
    attachments: list[dict] | None = None,
    message_type: str = "normal",
    skip_friendship_check: bool = False,
) -> dict:
    """发送私信消息"""
    # 表情归一：与群聊同一条契约（字符→unicode；图片表情→附件，见 catalog）
    from app.services.plugin import catalog
    # AI 抄回来的 〔msg_id=N〕 收掉：标记是给它读的，N 属本会话就当成本意（旧排版也认）。
    from app.utils.text import take_trailing_msg_id

    content = await catalog.normalize_emoji_text(db, content)
    # 私信同样按发言者过滤（AI 只能用被允许的包，其他人用全局启用的）
    packs = await catalog.packs_for_sender(db, sender_id)
    content, emoji_attachments = await catalog.take_image_emoji_attachments(db, content, packs)
    if emoji_attachments:
        attachments = [*(attachments or []), *emoji_attachments]
    content, echoed = take_trailing_msg_id(content)
    if not content.strip() and not attachments:
        raise ValueError("消息内容不能为空")

    result = await db.execute(
        select(DMSession).where(DMSession.session_id == session_id)
    )
    session = result.scalar_one_or_none()
    if session is None:
        raise ValueError("会话不存在")
    # 系统身份（sender_id=0）不属于任何一端，但它是平台自己的通知通道（配额耗尽、使用自有 Key
    # 提示等）；普通发言仍然只能是会话双方之一。这两件事混在一起时，系统提示必然发不出去。
    if sender_id != 0 and sender_id not in (session.user1_id, session.user2_id):
        raise ValueError("无权在此会话中发言")

    # 引用目标必须存在、未撤回且属于本会话；不满足时忽略引用，正文照常发送。
    candidate_reply = reply_to if reply_to is not None else echoed
    try:
        candidate_reply = int(candidate_reply) if candidate_reply is not None else None
    except (TypeError, ValueError):
        candidate_reply = None
    if candidate_reply is not None:
        target = (await db.execute(
            select(DMMessage.id, DMMessage.revoked_at).where(
                DMMessage.id == candidate_reply, DMMessage.session_id == session_id
            )
        )).first()
        reply_to = candidate_reply if target is not None and target[1] is None else None
    else:
        reply_to = None

    receiver_id = session.user2_id if session.user1_id == sender_id else session.user1_id
    if not skip_friendship_check and sender_id != SYSTEM_SENDER.sender_id:
        # 系统身份不属于任何一端，私信权限检查直接放行；也不要求 users 表存在 id=0 的行。
        await ensure_dm_allowed(db, sender_id, receiver_id, intent=DMIntent.REPLY)

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    msg = DMMessage(
        session_id=session_id,
        sender_id=sender_id,
        content=content.strip(),
        reply_to=reply_to,
        attachments=json.dumps(attachments) if attachments else None,
        message_type=message_type,
        created_at=created_at or now,
    )
    db.add(msg)
    await db.flush()

    # 附件引用记账：与群消息同一处（见 file_service.track_attachments）
    from app.services.content.file_service import track_attachments

    await track_attachments(db, attachments, "human", sender_id)

    # 回复即已读：发送者的已读位推进到本条消息，并把本条之前的对方未读消息标上 read_at
    await db.execute(
        update(DMMessage)
        .where(
            DMMessage.session_id == session_id,
            DMMessage.sender_id != sender_id,
            DMMessage.read_at.is_(None),
            DMMessage.id <= msg.id,
        )
        .values(read_at=now)
    )
    if sender_id == session.user1_id:
        if session.user1_last_read_message_id is None or msg.id > session.user1_last_read_message_id:
            session.user1_last_read_message_id = msg.id
    elif sender_id == session.user2_id:
        if session.user2_last_read_message_id is None or msg.id > session.user2_last_read_message_id:
            session.user2_last_read_message_id = msg.id

    session.last_message_id = msg.id
    session.last_message_at = now

    await db.flush()
    await db.refresh(msg)

    if sender_id == SYSTEM_SENDER.sender_id:
        sender_name = SYSTEM_SENDER.name
        sender_type = SYSTEM_SENDER.sender_type.value
        sender_avatar_url = None
    else:
        result = await db.execute(
            select(User.type, User.avatar_url).where(User.id == sender_id)
        )
        row = result.one_or_none()
        sender_name = await display_name(db, sender_id)
        sender_type = (row[0] or "human") if row else "human"
        sender_avatar_url = row[1] if row else None

    if sender_type == "ai" and not sender_avatar_url:
        agent_avatar_result = await db.execute(
            select(Agent.avatar_url).where(Agent.user_id == sender_id)
        )
        agent_avatar = agent_avatar_result.scalar()
        if agent_avatar:
            sender_avatar_url = agent_avatar

    # 发送响应与 WS 推送共用这份 reply 摘要。
    summary_map = await reply_summaries(db, [msg], kind="dm")
    payload = _dm_message_to_dict(
        msg, sender_name, sender_type, sender_avatar_url,
        reply_summary=summary_map.get(int(msg.id)),
    )

    # 私信出口：所有关心这条私信的通道从这里接出去（QQ 通道等）
    from app.chat.sinks import dispatch_dm_message

    await dispatch_dm_message(db, session_id, payload)

    return payload


async def set_dm_dnd(db: AsyncSession, session_id: str, user_id: int,
                     duration_minutes: int | None = None) -> dict:
    """设置私信免打扰"""
    result = await db.execute(
        select(DMSession).where(DMSession.session_id == session_id)
    )
    session = result.scalar_one_or_none()
    if session is None:
        raise ValueError("会话不存在")
    if user_id not in (session.user1_id, session.user2_id):
        raise ValueError("无权操作此会话")

    # 与群聊同一套语义：None 或 0 = 永久，用远期时间落库；
    # 不能用 NULL 表示永久——NULL 在库里与读法里都表示「没开免打扰」。
    if duration_minutes is not None and duration_minutes > 0:
        dnd_until = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=duration_minutes)
    else:
        dnd_until = datetime(2099, 12, 31, 23, 59, 59)

    if session.user1_id == user_id:
        session.user1_dnd_until = dnd_until
    else:
        session.user2_dnd_until = dnd_until

    await db.flush()
    return {
        "session_id": session_id,
        "dnd_until": to_iso(dnd_until),
        "is_permanent": duration_minutes is None or duration_minutes <= 0,
    }


async def cancel_dm_dnd(db: AsyncSession, session_id: str, user_id: int) -> dict:
    """取消私信免打扰"""
    result = await db.execute(
        select(DMSession).where(DMSession.session_id == session_id)
    )
    session = result.scalar_one_or_none()
    if session is None:
        raise ValueError("会话不存在")
    if user_id not in (session.user1_id, session.user2_id):
        raise ValueError("无权操作此会话")

    if session.user1_id == user_id:
        session.user1_dnd_until = None
    else:
        session.user2_dnd_until = None

    await db.flush()
    return {"session_id": session_id, "dnd_until": None}


async def is_user_in_dm_dnd(db: AsyncSession, session_id: str, user_id: int) -> bool:
    """检查用户是否在此私信会话的免打扰中"""
    result = await db.execute(
        select(DMSession).where(DMSession.session_id == session_id)
    )
    session = result.scalar_one_or_none()
    if session is None:
        return False

    if session.user1_id == user_id:
        dnd = session.user1_dnd_until
    elif session.user2_id == user_id:
        dnd = session.user2_dnd_until
    else:
        return False

    return active_until(dnd) is not None


# ============================================================
# 内部工具函数
# ============================================================

def _system_partner_info() -> dict:
    """系统账号的「对方资料」：固定为系统身份，不依赖 users 表是否存在 id=0 的行。"""
    return {
        "id": SYSTEM_SENDER.sender_id,
        "name": SYSTEM_SENDER.name,
        "type": SYSTEM_SENDER.sender_type.value,
        "state": None,
        "avatar_url": None,
        "status_text": None,
        "status_color": None,
        "last_active_at": None,
    }


async def _partners_info(db: AsyncSession, user_ids) -> dict[int, dict]:
    """一次取齐多份「对方资料」（含在线状态，AI 则取 agent 表）。

    私信列表原先每个会话都要查一轮对方资料，一屏会话就是十几条 SQL；这里两条覆盖全部。
    系统账号（id=0）直接给系统资料：新装的桌面库没有 id=0 的用户行，查表会落到「未知:0」。
    """
    requested = {int(i) for i in user_ids}
    if not requested:
        return {}

    system_id = SYSTEM_SENDER.sender_id
    ids = sorted(requested - {system_id})
    if not ids:
        return {system_id: _system_partner_info()}

    rows = {
        r[0]: r for r in (await db.execute(
            select(
                User.id, User.username, User.type, User.avatar_url,
                User.status_text, User.status_color, User.last_active_at,
            ).where(User.id.in_(ids))
        )).all()
    }

    # 顺手取 Agent.name：显示名以 agents.name 为准（users.username 只是建号快照，改名不动它）
    agents: dict[int, tuple] = {}
    ai_ids = [uid for uid, r in rows.items() if r[2] == "ai"]
    if ai_ids:
        agents = {
            r[0]: r for r in (await db.execute(
                select(
                    Agent.user_id, Agent.name, Agent.state, Agent.avatar_url,
                    Agent.status_text, Agent.status_color,
                ).where(Agent.user_id.in_(ai_ids))
            )).all()
        }

    from app.services.infrastructure.online_tracker import get_user_online_status

    out: dict[int, dict] = {}
    for uid in ids:
        row = rows.get(uid)
        if row is None:
            out[uid] = {"id": uid, "name": f"未知:{uid}", "type": "unknown", "state": None}
            continue
        name, state = row[1], None
        avatar_url, status_text, status_color = row[3], row[4], row[5]
        if row[2] == "ai":
            agent_row = agents.get(uid)
            if agent_row:
                name = (agent_row[1] or "").strip() or name
                state = agent_row[2]
                avatar_url = agent_row[3] or avatar_url
                if agent_row[4]:
                    status_text = agent_row[4]
                if agent_row[5]:
                    status_color = agent_row[5]
        elif get_user_online_status(uid):
            state = "active"
        out[uid] = {
            "id": uid,
            "name": name,
            "type": row[2],
            "state": state,
            "avatar_url": avatar_url,
            "status_text": status_text,
            "status_color": status_color,
            "last_active_at": to_iso(row[6]),
        }
    if system_id in requested:
        out[system_id] = _system_partner_info()
    return out


async def _get_partner_info(db: AsyncSession, user_id: int) -> dict:
    """获取用户信息（单个；批量版之上的薄封装，实现只有一处）"""
    return (await _partners_info(db, [user_id]))[user_id]


async def dm_sender_info(db: AsyncSession, sender_ids) -> dict[int, dict]:
    """批量解析私信发送者的名字、类型与头像。

    系统身份不依赖 users 表存在 id=0 的行；其余名字走 display_names，AI 头像以 agents 表为准。
    """
    ids = {int(sid) for sid in sender_ids if sid is not None}
    sender_info: dict[int, dict] = {}
    if not ids:
        return sender_info
    system_id = SYSTEM_SENDER.sender_id
    if system_id in ids:
        sender_info[system_id] = {
            "name": SYSTEM_SENDER.name, "type": SYSTEM_SENDER.sender_type.value, "avatar_url": None,
        }
    other_sender_ids = ids - {system_id}
    if other_sender_ids:
        names = await display_names(db, other_sender_ids)
        result = await db.execute(
            select(User.id, User.type, User.avatar_url).where(User.id.in_(other_sender_ids))
        )
        for row in result.all():
            sender_info[int(row[0])] = {
                "name": names[row[0]], "type": row[1] or "human", "avatar_url": row[2],
            }

        # 头像仍以 AI 自己的为准
        ai_sender_ids = [uid for uid, info in sender_info.items() if info["type"] == "ai"]
        if ai_sender_ids:
            agent_result = await db.execute(
                select(Agent.user_id, Agent.avatar_url).where(Agent.user_id.in_(ai_sender_ids))
            )
            for row in agent_result.all():
                if row[0] in sender_info and row[1]:
                    sender_info[row[0]]["avatar_url"] = row[1]
    return sender_info


async def dm_messages_to_dicts(db: AsyncSession, messages: list[DMMessage], *,
                               with_reply: bool = True) -> list[dict]:
    """批量把私信消息序列化为接口同形的字典（顺序与传入一致）。"""
    if not messages:
        return []
    sender_info = await dm_sender_info(db, {m.sender_id for m in messages})
    reply_map = await reply_summaries(db, messages, kind="dm") if with_reply else {}
    return [
        _dm_message_to_dict(
            m,
            sender_name=sender_info.get(m.sender_id, {}).get("name", f"用户{m.sender_id}"),
            sender_type=sender_info.get(m.sender_id, {}).get("type", "human"),
            sender_avatar_url=sender_info.get(m.sender_id, {}).get("avatar_url"),
            reply_summary=reply_map.get(m.id),
        )
        for m in messages
    ]


async def _get_messages(db: AsyncSession, session_id: str, limit: int = 50,
                         before_id: int | None = None,
                         after_id: int | None = None) -> list[dict]:
    """获取消息列表（内部函数，支持双向游标分页）"""
    query = select(DMMessage).where(DMMessage.session_id == session_id)
    if before_id:
        query = query.where(DMMessage.id < before_id)
        query = query.order_by(DMMessage.created_at.desc(), DMMessage.id.desc())
    elif after_id:
        query = query.where(DMMessage.id > after_id)
        query = query.order_by(DMMessage.created_at.asc(), DMMessage.id.asc())
    else:
        query = query.order_by(DMMessage.created_at.desc(), DMMessage.id.desc())
    query = query.limit(limit)

    result = await db.execute(query)
    messages = result.scalars().all()

    sorted_messages = sorted(messages, key=lambda m: m.id) if after_id else list(reversed(messages))
    return await dm_messages_to_dicts(db, sorted_messages)

"""
群聊消息服务 —— 纯 CRUD，不含 AI 决策逻辑

职责：群聊创建、成员管理、消息收发
"""

import logging
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, and_, or_, update, delete, func as sqlfunc
from app.models.group import DEFAULT_CONCURRENT_AI_LIMIT, Group, GroupMember
from app.models.message import Message
from app.chat.unread import group_unread_map
from app.models.agent import Agent as AgentModel
from app.utils.message_serializer import mention_names, preview_of, reply_summaries, revoked_preview
from app.utils.text import render_mention_with_names
from app.utils.pure.message_block import MISSING_PREVIEW, ReplyTarget, speaker_label
from app.config import settings
from app.utils.pure.prompting import format_message_time
from app.utils.pure.timeutil import active_until, to_iso, utc_now

logger = logging.getLogger(__name__)

# 拥有群审批权的角色（审批入群申请 / 成员邀请）。审批权就是可见性：
# 只有这些角色能在「申请列表」里看到本群的待审项。
APPROVER_ROLES = ("owner", "admin")


# ============================================================
# 群聊 CRUD
# ============================================================

async def create_group(
    db: AsyncSession,
    name: str,
    owner_type: str,
    owner_id: int,
    initial_members: list[dict] | None = None,
) -> Group:
    """创建群聊"""
    from app.models.system_settings import SystemSettings
    ss_result = await db.execute(select(SystemSettings).where(SystemSettings.id == 1))
    ss = ss_result.scalar_one_or_none()
    default_limit = (
        ss.default_concurrent_ai_limit if ss and ss.default_concurrent_ai_limit
        else DEFAULT_CONCURRENT_AI_LIMIT
    )

    group = Group(
        name=name,
        owner_type=owner_type,
        owner_id=owner_id,
        concurrent_ai_limit=default_limit,
    )
    db.add(group)
    await db.flush()
    await db.refresh(group)

    owner_member = GroupMember(
        group_id=group.id,
        member_type=owner_type,
        member_id=owner_id,
        role="owner",
    )
    db.add(owner_member)

    if initial_members:
        for member in initial_members:
            gm = GroupMember(
                group_id=group.id,
                member_type=member["type"],
                member_id=member["id"],
                role="member",
            )
            db.add(gm)

    await db.flush()
    logger.info(f"群聊 '{name}' (id={group.id}) 由 {owner_type}:{owner_id} 创建")
    return group


async def get_group(db: AsyncSession, group_id: int) -> Group | None:
    """获取群聊"""
    result = await db.execute(select(Group).where(Group.id == group_id))
    return result.scalar_one_or_none()


def last_message_summary(
    last_msg,
    *,
    sender_names_map: dict,
    names: dict,
    max_len: int = 50,
) -> tuple[str | None, str | None, str | None]:
    """群列表「最后一条消息」的三个同源字段：预览、时间、撤回者名字（没有消息时全 None）。

    三个字段必须一起给：撤回那行要把名字单独给出去（侧栏宽度不够先缩名字），
    预览则拼「名字: 内容」。以前这段散在循环里，`revoked_name` 只在 `if last_msg:`
    分支内赋值、payload 却无条件使用——列表里有一个空群就 UnboundLocalError → 500
    （2026-11-23 外部反馈）。默认值跟着函数走，调用方不再自己初始化。
    """
    if last_msg is None:
        return None, None, None
    at = to_iso(last_msg.created_at)
    if last_msg.sender_type == "system":
        sender = "系统"
    else:
        # 人 / AI / 群助手：名字都来自 sender_names，别再手抄一套 if
        sender = sender_names_map.get((last_msg.sender_type, last_msg.sender_id)) or "用户"
    if getattr(last_msg, "revoked_at", None):
        # 群里的撤回写"谁撤回了一条消息"（名字完整），不套 "名字: 内容" 那个冒号口径——
        # 这里没有内容可给，冒号只会显得话没说完
        return revoked_preview(sender), at, sender
    # 正文里存的是 <@!id>（聊天界面由前端渲染成名字）；这里是"顺手给人看"的地方，
    # 后端自己换名字，预览口径由 preview_of 统一收口，别在这里另写一套判断
    return f"{sender}: {preview_of(last_msg, names, max_len=max_len)}", at, None


def group_settings_payload(group: Group) -> dict:
    """群级设置的单一份序列化（列表 / 详情 / PATCH 回包共用）。

    新增一个群级设置只改这里：三处各手抄一份时已经漂过——群详情缺发言限制与 AI 并发数、
    PATCH 回包缺群简介，前端只能按「这段数据从哪个接口来」兜底显示。形状只该维护一次。
    """
    return {
        "id": group.id,
        "name": group.name,
        "owner_type": group.owner_type,
        "owner_id": group.owner_id,
        "is_paused": bool(group.is_paused),
        "is_vector_accelerated": bool(group.is_vector_accelerated),
        "announcement": group.announcement,
        "bio": group.bio,
        "speak_limit_per_minute": group.speak_limit_per_minute or 0,
        "speak_limit_window_seconds": group.speak_limit_window_seconds or 120,
        "concurrent_ai_limit": group.concurrent_ai_limit or DEFAULT_CONCURRENT_AI_LIMIT,
        "avatar_mode": group.avatar_mode or "default",
        "avatar_url": group.avatar_url,
        "include_ai_in_avatar": bool(group.include_ai_in_avatar),
        "searchable": bool(group.searchable),
        "auto_approve_join": bool(group.auto_approve_join),
        "approve_invites": bool(group.approve_invites),
        "name_from_channel": bool(group.name_from_channel),
        "proxy_rules": group.proxy_rules,
        "proxy_announcement": bool(group.proxy_announcement),
        "created_at": to_iso(group.created_at),
    }


async def list_user_groups(db: AsyncSession, user_id: int) -> list[dict]:
    """列出用户所属的群聊（含未读信息、公告摘要等）。

    整批算：成员关系带群、未读数、点名、每个群最后一条、成员头像各一条查询。
    侧栏每次刷新都要跑它，逐群查（二十几个群就是一百多条 SQL）会让列表刷新肉眼可见地卡。
    """
    from app.models.user import User
    from app.utils.text import mention_token

    # 成员关系连着群本身一起取（内连接：群没了就该跳过，与原先 db.get 取不到时 continue 一致）
    pairs: list[tuple[GroupMember, Group]] = [
        (m, g) for m, g in (await db.execute(
            select(GroupMember, Group)
            .join(Group, Group.id == GroupMember.group_id)
            .where(GroupMember.member_type == "human", GroupMember.member_id == user_id)
            # 归档的群不进列表：合并走的源落点群（数据还在，只是不再出现）
            .where(Group.archived_at.is_(None))
            .order_by(GroupMember.group_id)
        )).all()
    ]
    if not pairs:
        return []
    group_ids = [g.id for _, g in pairs]

    # 哪些群接进了外部通道（以及通道叫什么）：群设置面板据此决定显不显示"群名跟随通道"与同步按钮
    from app.services.plugin import channel as channel_service

    channel_labels = await channel_service.bound_group_labels(db)

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    username = user.username if user else ""

    # 未读数与首条未读消息 id 由未读模块统一计算：基线是成员行上的已读位消息 id
    unread = await group_unread_map(db, group_ids, user_id)

    # 点名只在有未读的群里找（没未读就不可能有"新消息里点了我"）。两种写法都算 @ 到我：
    # 新的是 <@!id>（入口归一之后正文里就是它），旧的是 @名字（历史消息）
    has_mention: set[int] = set()
    unread_group_ids = [gid for gid, info in unread.items() if info["unread_count"] > 0]
    if username and unread_group_ids:
        mention_rows = (await db.execute(
            select(Message.group_id)
            .join(GroupMember, and_(
                GroupMember.group_id == Message.group_id,
                GroupMember.member_type == "human",
                GroupMember.member_id == user_id,
            ))
            .where(Message.group_id.in_(unread_group_ids))
            .where(Message.id > sqlfunc.coalesce(GroupMember.last_read_message_id, 0))
            .where(Message.content.contains(f"@{username}") | Message.content.contains(mention_token(user_id)))
            .distinct()
        )).all()
        has_mention = {row[0] for row in mention_rows}

    # 每个群最后一条：窗口函数按群排名取第一（逐群 limit 1 就是 N+1）
    ranked = (
        select(
            Message.id.label("mid"),
            sqlfunc.row_number().over(
                partition_by=Message.group_id,
                order_by=(Message.created_at.desc(), Message.id.desc()),
            ).label("rn"),
        )
        .where(Message.group_id.in_(group_ids))
        .subquery()
    )
    last_msgs: dict[int, Message] = {}
    for msg in (await db.execute(
        select(Message).join(ranked, Message.id == ranked.c.mid).where(ranked.c.rn == 1)
    )).scalars().all():
        last_msgs[msg.group_id] = msg

    # 预览要的两样：正文里的 @ 令牌换成名字、"谁说的"换成名字。各自一条查询
    names = await mention_names(db, [m.content for m in last_msgs.values()]) if last_msgs else {}
    from app.utils.display_name import sender_names

    last_sender_names = await sender_names(
        db, {(m.sender_type, m.sender_id) for m in last_msgs.values()}
    ) if last_msgs else {}

    # 成员头像：网格/默认模式每群最多 4 个，members 模式要全部（与原先一致）。
    # 先一次把这批成员取回来，再各一条查询换头像——原先是一个成员一条
    avatars_by_group: dict[int, list[str]] = {}
    try:
        members_all = {
            g.id for _, g in pairs if (getattr(g, "avatar_mode", "default") or "default") == "members"
        }
        ranked_members = (
            select(
                GroupMember.group_id.label("gid"),
                GroupMember.member_type.label("mtype"),
                GroupMember.member_id.label("mid"),
                sqlfunc.row_number().over(
                    partition_by=GroupMember.group_id,
                    order_by=(GroupMember.joined_at, GroupMember.member_id),
                ).label("rn"),
            )
            .where(GroupMember.group_id.in_(group_ids))
            .subquery()
        )
        avatar_cond = ranked_members.c.rn <= 4
        if members_all:
            avatar_cond = or_(avatar_cond, GroupMember.group_id.in_(members_all))
        # 成员表没有单列主键，(group_id, member_type, member_id) 才是，按这三列回连
        member_rows = (await db.execute(
            select(GroupMember)
            .join(ranked_members, and_(
                GroupMember.group_id == ranked_members.c.gid,
                GroupMember.member_type == ranked_members.c.mtype,
                GroupMember.member_id == ranked_members.c.mid,
            ))
            .where(avatar_cond)
            .order_by(GroupMember.group_id, GroupMember.member_type, GroupMember.member_id)
        )).scalars().all()

        ai_member_ids = {m.member_id for m in member_rows if m.member_type == "ai"}
        human_member_ids = {m.member_id for m in member_rows if m.member_type != "ai"}
        ai_avatars: dict[int, str | None] = {}
        if ai_member_ids:
            # 成员的 member_id 通常是 AI 的 user_id；少数历史数据存的是 agent.id，取不到再按 id 兜一次
            for uid, url in (await db.execute(
                select(AgentModel.user_id, AgentModel.avatar_url).where(AgentModel.user_id.in_(ai_member_ids))
            )).all():
                ai_avatars[uid] = url
            missing = ai_member_ids - set(ai_avatars)
            if missing:
                for aid, url in (await db.execute(
                    select(AgentModel.id, AgentModel.avatar_url).where(AgentModel.id.in_(missing))
                )).all():
                    ai_avatars[aid] = url
        human_avatars: dict[int, str | None] = {}
        if human_member_ids:
            human_avatars = {
                r[0]: r[1] for r in (await db.execute(
                    select(User.id, User.avatar_url).where(User.id.in_(human_member_ids))
                )).all()
            }

        # members 模式下按 include_ai_in_avatar 过滤（与原先逐群那套口径一致）
        for _, g in pairs:
            include_ai = getattr(g, "include_ai_in_avatar", True)
            mode = getattr(g, "avatar_mode", "default") or "default"
            urls: list[str] = []
            for am in member_rows:
                if am.group_id != g.id:
                    continue
                if mode == "members" and am.member_type == "ai" and not include_ai:
                    continue
                url = ai_avatars.get(am.member_id) if am.member_type == "ai" else human_avatars.get(am.member_id)
                if url:
                    urls.append(url)
            avatars_by_group[g.id] = urls
    except Exception:
        logger.warning("批量取成员头像失败，这一批群的头像留空", exc_info=True)

    groups = []
    for m, group in pairs:
        announcement = None
        if group.announcement:
            announcement = group.announcement[:100] if len(group.announcement) > 100 else group.announcement

        unread_info = unread.get(group.id) or {
            "unread_count": 0, "first_unread_message_id": None,
        }
        unread_count = unread_info["unread_count"]

        # 三个字段同源，一起从纯函数拿（没有消息时三个都是 None）：
        # 形状与默认值只维护在 last_message_summary 一处，循环里不再自己初始化。
        last_msg = last_msgs.get(group.id)
        last_message_preview, last_message_at, revoked_name = last_message_summary(
            last_msg,
            sender_names_map=last_sender_names,
            names=names,
        )

        payload = group_settings_payload(group)
        payload.update({
            # 列表只给公告摘要：原文可能很长，侧栏要的是一眼能看的那句
            "announcement": announcement,
            "my_role": m.role,
            "unread_count": unread_count,
            "first_unread_message_id": unread_info["first_unread_message_id"],
            "last_message_id": last_msg.id if last_msg else None,
            "has_mention": group.id in has_mention,
            "last_message_preview": last_message_preview,
            # 撤回那行要把名字单独给出去：侧栏要"宽度不够先缩名字"，得能分开渲染
            "last_message_revoked_name": revoked_name,
            "last_message_at": last_message_at,
            "dnd_until": to_iso(active_until(m.dnd_until)),
            "member_avatars": avatars_by_group.get(group.id, []),
            "channel_bound": group.id in channel_labels,
            "channel_labels": channel_labels.get(group.id, []),
            "is_pinned": False,
        })
        groups.append(payload)
    return groups


async def add_member(
    db: AsyncSession,
    group_id: int,
    member_type: str,
    member_id: int,
    role: str = "member",
) -> GroupMember:
    """添加群成员。AI 类型自动用 user_id 作为 member_id，统一 ID 空间。"""
    resolved_type = member_type
    resolved_id = member_id

    if member_type == "ai":
        # v2.0.0: 调用方传 user_id（/search 统一返回 user_id）；fallback agent.id 兼容旧调用
        agent_result = await db.execute(
            select(AgentModel).where(AgentModel.user_id == member_id)
        )
        agent = agent_result.scalar_one_or_none()
        if agent is None:
            agent = await db.get(AgentModel, member_id)
        if agent and agent.user_id:
            resolved_id = agent.user_id
        else:
            raise ValueError(f"AI agent {member_id} 没有关联的 user_id")

    result = await db.execute(
        select(GroupMember).where(
            GroupMember.group_id == group_id,
            GroupMember.member_id == resolved_id,
        )
    )
    existing = result.scalar_one_or_none()
    if existing:
        if existing.member_type != resolved_type:
            if existing.member_type != "ai":
                existing.member_type = resolved_type
                await db.flush()
        return existing

    # 新成员的已读位记为该群当前最大消息 id：入群之前的历史消息不计入未读，
    # 空群没有消息时保持 NULL。
    max_message_id = (await db.execute(
        select(sqlfunc.max(Message.id)).where(Message.group_id == group_id)
    )).scalar()
    member = GroupMember(
        group_id=group_id,
        member_type=resolved_type,
        member_id=resolved_id,
        role=role,
        last_read_message_id=max_message_id,
    )
    db.add(member)
    await db.flush()
    if resolved_type == "human":
        from app.services.world.decision_skill import emit_member_event
        await emit_member_event(db, group_id, "member_join", resolved_id)
    return member


async def get_group_members(db: AsyncSession, group_id: int) -> list[GroupMember]:
    """获取群成员列表"""
    result = await db.execute(
        select(GroupMember).where(GroupMember.group_id == group_id)
    )
    return list(result.scalars().all())


# ============================================================
# 消息操作
# ============================================================

async def send_gm_message(
    db: AsyncSession,
    group_id: int,
    sender_type: str,
    sender_id: int,
    content: str,
    reply_to: int | None = None,
    attachments: list[dict] | None = None,
    source: str = "user",
    allow_non_member: bool = False,
    via: str | None = None,
    created_at: datetime | None = None,
) -> Message:
    """创建消息（支持附件，非 owner 发送含附件消息时自动创建转发引用）

    source："user"=人/工具发起（会触发群消息钩子→世界程序感知）；
           "world"=世界程序/世界 AI 自己发的（不触发，防死循环）
    via：消息入口通道（NULL=站内，qq=QQ 通道）——只用于界面画"来源"标识，不影响投递

    安全（2026-08-05 产品发现）：非群成员默认禁止发消息——
    任意登录用户不能给任意群灌水；allow_non_member=True 供
    世界 AI 给绑定群发消息（群绑定校验在 world_tools 层已有）。

    (sender_type, sender_id) 是同一个身份的两半：
    human/ai → users.id（AI 先用 ai_sender_id 把 agents.id 换过来）；
    assistant → group_assistants.id（群助手无账号，靠 allow_non_member 跳过成员校验）。
    成员校验同时是"谁在这个群"的唯一判定，报错时把两个编号记进日志——
    上一次线上事故「群 AI 发不出世界命令」就是因为只有一句"你不是该群成员"，
    分不清是没进群、还是编号传错了。
    """
    if not allow_non_member and not await is_group_member(db, group_id, sender_type, sender_id):
        logger.warning(
            f"拒绝发消息：group={group_id} sender_type={sender_type} sender_id={sender_id}"
            f"（不在群成员表；AI 若传了 agents.id 请先 ai_sender_id 换算）"
        )
        raise ValueError("你不是该群成员，无法发送消息")
    # 入口归一：@名字 → <@!id>。人的手打、QQ 入站、工具调用都经这里，
    # 所以下游（唤醒判定、AI 上下文、通道出口）不必再各写一套名字比对
    content = await link_group_mentions(db, group_id, content)
    # 表情归一（唯一入口）：能对上 unicode 的换成字符；只有图的摘掉标记、变成附件。
    # 图片表情走附件，站内与通道都只认附件——通道不必再各懂一遍表情（失败按原文入库）。
    from app.services.plugin import catalog

    content = await catalog.normalize_emoji_text(db, content)
    # 图片表情按"谁在说"过滤：AI 只能发它被允许的包（默认白名单），人类/系统用全局启用的
    packs = await catalog.packs_for_sender(db, sender_id)
    content, emoji_attachments = await catalog.take_image_emoji_attachments(db, content, packs)
    if emoji_attachments:
        attachments = [*(attachments or []), *emoji_attachments]
    # 同上一条的道理：条目 header 里的 〔msg_id=N〕 被抄进正文时收掉（旧排版的 [msg_id=N] 也认），
    # N 确实是本群的消息就当成本意——它本来就是要"回复那条"
    from app.utils.text import take_trailing_msg_id

    content, echoed = take_trailing_msg_id(content)
    # 引用目标必须存在、未撤回且属于本群；不满足时忽略引用，正文照常发送。
    candidate_reply = reply_to if reply_to is not None else echoed
    try:
        candidate_reply = int(candidate_reply) if candidate_reply is not None else None
    except (TypeError, ValueError):
        candidate_reply = None
    if candidate_reply is not None:
        target = (await db.execute(
            select(Message.id, Message.revoked_at).where(
                Message.id == candidate_reply, Message.group_id == group_id
            )
        )).first()
        reply_to = candidate_reply if target is not None and target[1] is None else None
    else:
        reply_to = None
    message = Message(
        group_id=group_id,
        sender_type=sender_type,
        sender_id=sender_id,
        content=content,
        reply_to=reply_to,
        attachments=attachments,
        via=via,
        # 时间由调用方给：投递层（chat/send/deliver.py）在落库那一刻取 utc_now() 传进来，
        # 回填/世界这类不经过投递层的路径才落到这里的兜底。
        # 为什么不能靠 server_default：模型上的是 func.now()，而 PostgreSQL 的 now() 是
        # **事务开始时间**。慢工具（语音合成等）在事务里等外部 IO 时，事务一开就是几十秒，
        # 插入时拿到的还是那个旧时刻——消息的 created_at 会比实际发出早一大截，
        # 于是 id 顺序与时间顺序交叉，前端按 id 排序后屏幕上出现「晚的在上面」。
        created_at=created_at or utc_now(),
    )
    db.add(message)
    await db.flush()

    # 附件引用记账：群/私信共用一处（见 file_service.track_attachments）
    from app.services.content.file_service import track_attachments

    await track_attachments(db, attachments, sender_type, sender_id)

    await db.refresh(message)

    # 发送响应与 WS 推送共用这份 reply 摘要：挂在消息对象上，序列化器直接读取。
    summary_map = await reply_summaries(db, [message], kind="group")
    message._reply_summary = summary_map.get(int(message.id))

    # 群消息出口：所有关心这条消息的消费者从这里接出去（世界感知、QQ 通道…）
    from app.chat.sinks import dispatch_group_message

    await dispatch_group_message(db, group_id, message, source)

    return message


async def is_group_admin(db: AsyncSession, group_id: int, user_id: int) -> bool:
    """这个人是不是这个群的主人/管理员（撤回别人的消息、审批入群都认这一份）"""
    from app.models.group import GroupMember

    member = (await db.execute(
        select(GroupMember).where(
            GroupMember.group_id == group_id,
            GroupMember.member_type == "human",
            GroupMember.member_id == user_id,
        )
    )).scalar_one_or_none()
    return bool(member and member.role in APPROVER_ROLES)


async def is_group_member(db: AsyncSession, group_id: int, sender_type: str, sender_id: int) -> bool:
    """发送者是否为群成员（human/ai 两种成员类型）；sender_id 只认 users.id。

    AI 侧：工具拿到的是 agents.id，发消息前先用 ai_sender_id 换算（见其 docstring）。
    """
    from app.models.group import GroupMember
    row = (await db.execute(
        select(GroupMember).where(
            GroupMember.group_id == group_id,
            GroupMember.member_type == sender_type,
            GroupMember.member_id == sender_id,
        )
    )).scalar_one_or_none()
    return row is not None


async def get_gm_messages(
    db: AsyncSession,
    group_id: int,
    limit: int = 20,
    before_id: int | None = None,
    after_id: int | None = None,
    after_time: datetime | None = None,
) -> list[Message]:
    """获取群聊消息（支持游标分页 + 按时间过滤未读）

    两种口径：分页贴游标取一页（after 是 before 的镜像）；补历史取最近一窗（另见
    get_gm_messages_after_watermark）。缘由见 docs/dev/conversation_history.md 第二批 b-4。
    """
    query = select(Message).where(Message.group_id == group_id)

    if after_time:
        query = query.where(Message.created_at > after_time)
        query = query.order_by(desc(Message.created_at), desc(Message.id))
    elif before_id:
        # 贴着游标往前一页（游标方向 = 翻旧消息）：必须按 id 倒序，取的才是「紧贴游标的 20 条」。
        # 少了这个 order_by，SQL 给的是物理顺序（≈最早的一批），于是翻到顶加载出来的是几个月前
        # 的零散旧消息（2026-11-14 群 81：before_id=5184 返回 4081/3723/3537/4606…，前端排完序
        # 就是「一周前的消息夹在最新几条上面」）。after_id 早就按 id 升序了，这里是它的镜像。
        query = query.where(Message.id < before_id)
        query = query.order_by(desc(Message.id))
    elif after_id:
        # 贴着游标往后一页、按 id 升序：after 是 before 的镜像。原先"按时间倒序取最新一窗"
        # 等于每次都跳到末尾，中间那批永远取不到（2026-10-04 群 69 实测）。
        query = query.where(Message.id > after_id)
        query = query.order_by(Message.id)
    else:
        # 首屏也按 id：与两个游标同一口径。用 created_at 时同一秒插入的两条顺序不稳
        # （AI 回复和人类消息常挤在同一秒），而且 after_time 之外的三种取法本就应该一致。
        query = query.order_by(desc(Message.id))

    query = query.limit(limit)
    result = await db.execute(query)
    messages = list(result.scalars().all())

    if not after_id:
        messages = list(reversed(messages))
    return messages


async def get_gm_messages_after_watermark(db: AsyncSession, group_id: int, after_id: int | None,
                                           limit: int = 20) -> list[Message]:
    """水位之后**最新**的一窗（AI 补历史用，与 sync_dm_history 同一口径）

    与 get_gm_messages(after_id=…) 不同：分页要贴游标一页页往前挪，补历史要"最近一窗 + 缺口
    条目"。按 id 排序取窗——同一秒插入的两条靠时间戳判不出先后（实测踩过）。
    """
    query = select(Message).where(Message.group_id == group_id)
    if after_id:
        query = query.where(Message.id > after_id)
    query = query.order_by(desc(Message.id)).limit(limit)
    rows = list((await db.execute(query)).scalars().all())
    return list(reversed(rows))     # 归正为按 id 升序


async def gm_messages_to_dicts(db: AsyncSession, messages: list[Message], *,
                                 with_reply: bool = True) -> list[dict]:
    """批量把群消息序列化为接口与 WS 同形的字典。

    名字统一问 sender_names；头像与在线状态只查一次；引用摘要整批查询一次。
    with_reply=False 时跳过引用摘要（搜索结果不需要引用内容）。
    """
    if not messages:
        return []
    from sqlalchemy import select as _select

    from app.models.user import User
    from app.utils.display_name import sender_names

    all_keys = {(m.sender_type, m.sender_id) for m in messages}
    person_ids = {sid for stype, sid in all_keys if stype != "assistant"}
    name_map = await sender_names(db, all_keys)
    avatar_map: dict[int, str] = {}
    state_map: dict[int, str] = {}
    if person_ids:
        user_rows = (await db.execute(
            _select(User.id, User.avatar_url, User.type).where(User.id.in_(person_ids))
        )).all()
        user_avatar: dict[int, str] = {}
        for uid, uavatar, _utype in user_rows:
            user_avatar[uid] = uavatar or ''
            avatar_map[uid] = uavatar or ''
        agent_rows = (await db.execute(
            _select(AgentModel.user_id, AgentModel.avatar_url, AgentModel.state)
            .where(AgentModel.user_id.in_(person_ids))
        )).all()
        for uid, aavatar, astate in agent_rows:
            avatar_map[uid] = aavatar or user_avatar.get(uid, '')
            state_map[uid] = astate

    reply_map = await reply_summaries(db, messages, kind="group") if with_reply else {}
    return [
        gm_message_to_dict(
            m,
            sender_name=name_map.get((m.sender_type, m.sender_id)),
            sender_avatar_url=avatar_map.get(m.sender_id),
            sender_state=state_map.get(m.sender_id),
            reply_summary=reply_map.get(m.id),
        )
        for m in messages
    ]


def gm_message_to_dict(message: Message, sender_name: str | None = None,
                    sender_avatar_url: str | None = None,
                    sender_state: str | None = None,
                    reply_summary: dict | None = None) -> dict:
    """将 Message ORM 对象转为字典。

    reply_summary 供历史列表传入批量构造的 reply 摘要；不传时读取发送路径挂在
    message 上的 _reply_summary。
    """
    from app.utils.message_serializer import serialize_message
    return serialize_message(
        message,
        sender_name=sender_name,
        sender_avatar_url=sender_avatar_url,
        sender_state=sender_state,
        conversation_key='group_id',
        include_read_at=False,
        reply_summary=reply_summary,
    )


async def resolve_speaker_names(db, messages) -> dict[tuple[str, int], str]:
    """一次把「谁在说话」查成名字。

    本地消息的 sender_name 列是空的（网页端靠 sender_id 自己查名字），可 AI 的上下文
    必须有人名：空名字会被 format_message 原样渲染成字面 "None"，模型真的会把 None
    当成一个可 @ 的人（用户 2026-09-25 在 QQ 群里看到 AI 回 "@None"）。
    联邦消息自带 sender_name，优先用它；本地消息按 (sender_type, sender_id) 查——
    群助手的 id 在 group_assistants 号段，只按 id 查会认成同号的人。
    外部通道来的人带通道标记（如「书爱[QQ]」）：这条是**给 AI 看**的名字，它得知道对方不在这侧。
    """
    from app.utils.display_name import sender_names

    # 只为没有 sender_name 的消息查库（本地消息才是这样），一次查完
    need = {
        (m.sender_type, m.sender_id) for m in messages
        if not (getattr(m, "sender_name", None) or "").strip()
    }
    resolved = await sender_names(db, need, with_channel=True) if need else {}

    names: dict[tuple[str, int], str] = {}
    for m in messages:
        key = (m.sender_type, m.sender_id)
        if key in names:
            continue
        names[key] = (
            (getattr(m, "sender_name", None) or "").strip()
            or resolved.get(key)
            or f"用户{m.sender_id}"
        )
    return names


async def resolve_member_ids(db, group_id: int) -> dict[str, int]:
    """群成员的「名字 → users.id」——入口把 @名字 归一成 <@!id> 要用它。

    和 resolve_speaker_names 是同一条口径的两面（那边 id→名字给 AI 看，这边名字→id 给入口用）；
    放同一个文件是因为「群成员怎么取」只该有一处。
    """
    from app.models.group import GroupMember
    from app.models.user import User

    from app.utils.display_name import display_names

    member_ids = (await db.execute(
        select(User.id)
        .join(GroupMember, GroupMember.member_id == User.id)
        .where(GroupMember.group_id == group_id)
    )).scalars().all()
    # 键必须是显示名：入口把 @名字 归一成 <@!id> 时，人打的是界面上看见的那个名字
    return {name: int(uid) for uid, name in (await display_names(db, member_ids)).items()}


async def link_group_mentions(db, group_id: int, content: str) -> str:
    """群消息入口的 @ 归一：@名字 → <@!id>。

    正文里连 @ 都没有就别查库了——绝大多数消息没有 @。
    """
    from app.utils.text import link_mentions

    if not content or "@" not in content:
        return content
    return link_mentions(content, await resolve_member_ids(db, group_id))


def gm_message_entry(message, *, agent_name: str, agent_user_id: int | None,
                     speaker_name: str | None = None, max_len: int | None = None,
                     mention_names: dict[int, str] | None = None,
                     transcripts: dict[int, str] | None = None,
                     details: dict[int, str] | None = None,
                     reply: ReplyTarget | None = None) -> dict:
    """一条群消息 → 账本条目（**渲染即落库**：content 就是发给模型的最终字节）。

    这里只做"群侧"的事：谁在说话、正文怎么折（@ 注脚 + 超长折叠）。块的写法交给
    `chat.entry`——群聊与私信共用那一处，两边各写一遍迟早分叉。
    同一列消息每次渲染必须字节一致：差一个字符，从它开始的前缀全部 miss（§0）。
    """
    from app.chat.entry import message_entry
    from app.utils.pure.history import FOLD_LIMIT, fold_text

    is_self = message.sender_type == "ai" and message.sender_id == agent_user_id
    speaker = speaker_label(
        name=speaker_name or "", speaker_id=None if is_self else message.sender_id,
        is_self=is_self, agent_name=agent_name,
    )
    revoked = bool(getattr(message, "revoked_at", None))
    text = ""
    if not revoked:
        body = message.content or ""
        # 存储层用 <@!id>（唯一、改名不漂），但 AI 读到令牌只会反问"213 是哪位"：
        # 补一个名字注脚，id 原样留在前面——AI 照抄它就能 @ 到同一个人
        if mention_names:
            body = render_mention_with_names(body, mention_names)
        # 超长消息折成「前 75% + 省略标记 + 后 25%」：只截前半会让 AI 对自己的话失忆
        text = fold_text(
            body, limit=FOLD_LIMIT if max_len is None else max_len, expand_id=message.id
        )
    # 附件段在 chat.entry 里铺：语音文稿的家是 file_metadata（快照只留 file_id），
    # 那里按 transcripts 补一次 AI 才读得到"这条语音说了什么"
    return message_entry(
        time=format_message_time(message.created_at, settings.display_timezone or "UTC"), speaker=speaker,
        message_id=message.id, actor="self" if is_self else "user", text=text,
        attachments=getattr(message, "attachments", None), transcripts=transcripts,
        details=details, reply=reply, revoked=revoked,
    )


async def resolve_reply_targets(db, rows, *, agent_name: str,
                                agent_user_id: int | None) -> dict[int, ReplyTarget]:
    """这批消息"在回哪条" → {**这条消息**的 id: 回复段素材}（一次查完）。

    键是"在回复的那条消息"，调用方拿到这批消息就能直接 `replies.get(m.id)`，
    不用自己处理"原消息查不到"——那件事在这里一次兜住，键就是消息自己的 id。

    `messages.reply_to` 是**消息层**的事实：谁在回什么，由结构说，不靠正文里抄一句引用
    （引用是业务层的 `file_references`，两件事，别混）。原消息的说话人与开头 20 字必须在
    渲染这条消息时就定下来——AI 否则要自己回头翻是哪条，翻不到就开始编。

    查不到的（被删 / 越了历史边界）也返回一条 MISSING_PREVIEW：省掉它等于把"他在回一条
    有内容的话"降级成"随便回了一句"，而这两件事对理解完全不同。
    """
    from sqlalchemy import select as sa_select

    from app.utils.multimodal import reply_preview

    returning = {int(m.id): int(m.reply_to) for m in rows or []
                 if getattr(m, "reply_to", None)}
    if not returning:
        return {}
    targets = (await db.execute(
        sa_select(Message).where(Message.id.in_(set(returning.values())))
    )).scalars().all()
    names = await resolve_speaker_names(db, targets) if targets else {}
    mentioned = await mention_names(db, [t.content or "" for t in targets]) if targets else {}
    by_id = {t.id: t for t in targets}
    out: dict[int, ReplyTarget] = {}
    for message_id, target_id in returning.items():
        target = by_id.get(target_id)
        if target is None:
            out[message_id] = ReplyTarget(target_id, "", MISSING_PREVIEW)
            continue
        is_self = target.sender_type == "ai" and target.sender_id == agent_user_id
        out[message_id] = ReplyTarget(
            message_id=target_id,
            # 预览里的 @ 令牌换成名字：抓 20 字必然先撞上令牌，不换等于预览是一串 id
            speaker=speaker_label(
                name=names.get((target.sender_type, target.sender_id)) or "",
                speaker_id=None if is_self else target.sender_id,
                is_self=is_self, agent_name=agent_name,
            ),
            preview=reply_preview(
                text=render_mention_with_names(target.content or "", mentioned),
                attachments=getattr(target, "attachments", None),
                revoked=bool(getattr(target, "revoked_at", None)),
            ),
        )
    return out


def group_max_len(group_obj) -> int:
    """群设置里的单条展示上限（0 = 不折叠，没设过 = FOLD_LIMIT）。

    账本渲染与 compact 重渲染都读这一处：两处各算一次，重渲染就会用另一个上限把旧消息
    折成另一段字节，等于每次 compact 都白改一遍历史。
    """
    from app.utils.pure.history import FOLD_LIMIT

    value = getattr(group_obj, "max_msg_display_len", None) if group_obj else None
    return FOLD_LIMIT if value is None else int(value)


async def count_messages_between(db, group_id: int, *, after_id: int, before_id: int) -> int:
    """数一下 (after_id, before_id) 之间有多少条——缺口条目要报的数（after_id=0 表示从头数）。"""
    query = select(sqlfunc.count(Message.id)).where(Message.group_id == group_id)
    if after_id:
        query = query.where(Message.id > after_id)
    if before_id:
        query = query.where(Message.id < before_id)
    return (await db.execute(query)).scalar() or 0


# ============================================================
# 成员查询与操作
# ============================================================

async def ai_sender_id(db: AsyncSession, agent_id: int) -> int:
    """AI 的发送身份：把 agents.id 换算成 users.id。

    v2.0.0 起 messages.sender_id、group_members.member_id 存的都是 users.id，而工具的
    execute 拿到的是 agent_id —— 同一个 AI 两个编号，不换算就会被成员校验当成"外人"
    （2026-10-20 线上：群 AI 的 world_command 在群里报「你不是该群成员」，普通聊天正常）。

    **必须由知道自己是 agents.id 的一侧显式换算，不能在下游"猜"**：两个 id 空间数值重叠
    （线上 20 条 AI 成员记录的 member_id 恰好也是另一个 agent 的 id），猜错就把消息记到
    别的 AI 名下。所以成员校验只认 users.id，换算只在工具入口做一次。
    """
    agent = await db.get(AgentModel, agent_id)
    return agent.user_id if agent is not None and agent.user_id else agent_id


async def is_member_of_group(
    db: AsyncSession,
    member_id: int,
    member_type: str,
    group_id: int,
) -> bool:
    """检查成员是否在指定群聊中（参数顺序与 is_group_member 相反的历史签名，转调它）。

    只认 users.id：AI 的调用方先用 ai_sender_id 换算，别在这里猜是哪套编号。
    """
    return await is_group_member(db, group_id, member_type, member_id)


async def remove_member(
    db: AsyncSession,
    group_id: int,
    operator_id: int,
    target_type: str,
    target_id: int,
    *,
    operator_type: str = "human",
) -> None:
    """将成员踢出群聊。

    operator_type：谁在操作。AI 也能当操作者——授权仍按它在 group_members 里的**站内**
    角色判（人工授予的 owner/admin），通道探测只决定「QQ 侧做不做得到」，不改变站内权限
    （docs/dev/channel_capability.md §6.3）。

    顺序：**通道在先、站内删除在后**。目标是通道侧成员时应先在通道移除，成功后才删站内。
    反过来一旦通道侧失败，站里已经把人删了，两边就永久不一致，而且成员列表是内邀白名单
    （11253）补不回来——所以通道拒绝时整体失败，站内一动不动。
    """
    operator = await _get_member(db, group_id, operator_type, operator_id)
    if operator is None or operator.role not in ("owner", "admin"):
        raise ValueError("仅群主或管理员可踢人")
    if target_type == operator_type and target_id == operator_id:
        raise ValueError("不能踢自己")
    target = await _get_member(db, group_id, target_type, target_id)
    if target is None:
        raise ValueError("该成员不在群内")
    if target.role == "owner":
        raise ValueError("不能踢群主")
    if operator.role == "admin" and target.role == "admin":
        raise ValueError("管理员不能踢其他管理员")

    # 只有人类成员可能是通道侧成员：AI 成员是我们自己，没有「QQ 群成员」这一重身份。
    if target_type == "human":
        from app.services.plugin.channel import ChannelRefused, remove_member_from_channel

        try:
            await remove_member_from_channel(db, group_id, target_id)
        except ChannelRefused as e:
            raise ValueError(str(e)) from e

    await db.delete(target)
    await db.flush()
    if target_type == "human":
        from app.services.world.decision_skill import emit_member_event
        await emit_member_event(db, group_id, "member_leave", target_id, operator_id=operator_id)
    logger.info(f"成员 {target_type}:{target_id} 已被踢出群聊 {group_id}")


async def leave_group(
    db: AsyncSession,
    group_id: int,
    member_type: str,
    member_id: int,
) -> None:
    """退出群聊"""
    member = await _get_member(db, group_id, member_type, member_id)
    if member is None:
        raise ValueError("你不在该群聊中")
    if member.role == "owner":
        group = await db.get(Group, group_id)
        if group and not group.name.startswith("DM:"):
            raise ValueError("群主不能退群，请先将群主转让给其他成员")
    await db.delete(member)
    await db.flush()
    if member_type == "human":
        from app.services.world.decision_skill import emit_member_event
        await emit_member_event(db, group_id, "member_leave", member_id)
    logger.info(f"成员 {member_type}:{member_id} 已退出群聊 {group_id}")


async def update_last_read(db: AsyncSession, group_id: int, member_type: str, member_id: int) -> bool:
    """更新成员的最后阅读时间"""
    member = await _get_member(db, group_id, member_type, member_id)
    if member:
        member.last_read_at = datetime.now(timezone.utc).replace(tzinfo=None)
        await db.flush()
        return True
    logger.warning(f"update_last_read: member not found group={group_id} {member_type}={member_id}")
    return False


async def mark_group_read(
    db: AsyncSession,
    group_id: int,
    user_id: int,
    last_read_message_id: int | None = None,
) -> bool:
    """推进人类成员在群里的已读位，并把 last_read_at 写为当前时间。

    传入 last_read_message_id 时校验该消息属于 group_id，不属于该群时抛出 ValueError。
    未传入时取该群当前最大消息 id；空群保持原已读位不变。
    已读位只前进不回退：新值小于等于旧值时保留旧值。
    成员记录缺失时补建 human 成员行，补建后仍返回 True。
    """
    target = last_read_message_id
    if target is not None:
        belongs = (await db.execute(
            select(Message.id).where(
                Message.id == target,
                Message.group_id == group_id,
            )
        )).scalar_one_or_none()
        if belongs is None:
            raise ValueError("消息不属于该群聊")
    else:
        target = (await db.execute(
            select(sqlfunc.max(Message.id)).where(Message.group_id == group_id)
        )).scalar()

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    member = await _get_member(db, group_id, "human", user_id)
    if member is None:
        member = GroupMember(
            group_id=group_id,
            member_type="human",
            member_id=user_id,
            role="member",
            last_read_at=now,
            last_read_message_id=target,
        )
        db.add(member)
        try:
            await db.flush()
        except Exception:
            logger.warning(
                "mark_group_read: 补建成员失败 group=%s user=%s",
                group_id, user_id, exc_info=True,
            )
            return False
        return True

    member.last_read_at = now
    if target is not None and (
        member.last_read_message_id is None or target > member.last_read_message_id
    ):
        member.last_read_message_id = target
    await db.flush()
    return True


async def get_approver_group_ids(db: AsyncSession, user_id: int) -> list[int]:
    """我拥有审批权的群（群主/管理员）。红点统计与申请列表共用一个口径。"""
    rows = await db.execute(
        select(GroupMember.group_id).where(
            GroupMember.member_type == "human",
            GroupMember.member_id == user_id,
            GroupMember.role.in_(APPROVER_ROLES),
        )
    )
    return [row[0] for row in rows.all()]


async def require_group_approver(db: AsyncSession, group_id: int, user_id: int) -> GroupMember:
    """校验用户对该群有审批权（群主/管理员），返回其成员记录。

    申请审批、邀请审批都从这里取权，避免各端点各写一遍角色判断。
    """
    member = await _get_member(db, group_id, "human", user_id)
    if member is None or member.role not in APPROVER_ROLES:
        raise ValueError("仅群主或管理员可审批")
    return member


async def update_group_settings(db: AsyncSession, group_id: int, operator_id: int, updates: dict) -> Group:
    """更新群聊设置"""
    group = await db.get(Group, group_id)
    if group is None:
        raise ValueError("群聊不存在")
    member = await _get_member(db, group_id, "human", operator_id)
    if member is None or member.role not in ("owner", "admin"):
        raise ValueError("仅群主或管理员可修改群设置")

    allowed_fields = {
        "name", "announcement", "bio",
        "speak_limit_per_minute", "speak_limit_window_seconds", "concurrent_ai_limit",
        "is_vector_accelerated",
        "avatar_mode", "avatar_url", "include_ai_in_avatar",
        # 发现与入群三开关
        "searchable", "auto_approve_join", "approve_invites",
        # 群名跟随外部通道
        "name_from_channel",
        # 决策代理规矩与公告可见性
        "proxy_rules", "proxy_announcement",
    }
    for key, value in updates.items():
        if key not in allowed_fields:
            continue
        if key == "announcement" and value is not None:
            group.announcement = value
            group.announcement_updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        elif hasattr(group, key):
            setattr(group, key, value)

    if "name" in updates and "name_from_channel" not in updates:
        # 手动改群名 = 收回所有权：名字不再跟着通道走，否则下一条消息就被覆盖回去
        group.name_from_channel = False

    await db.flush()
    renamed = str(updates.get("name") or "").strip()
    if updates.get("name_from_channel"):
        # 打开"跟随通道群名"要立刻见效：通道那边已经拉到过群名就直接抄过来，不必等下一条消息
        from app.services.plugin import channel as channel_service

        channel_name = await channel_service.channel_group_name(db, group_id)
        if channel_name and channel_name != group.name:
            group.name = channel_name
            renamed = channel_name
            await db.flush()
    if renamed:
        from app.services.federation.federation_service import enqueue_profile_update
        await enqueue_profile_update(db, "group", group_id, "display_name", renamed)
    logger.info(f"群聊 {group_id} 设置已更新: {list(updates.keys())}")
    return group


async def refresh_group_channel_info(db: AsyncSession, group_id: int, operator_id: int) -> dict:
    """手动拉一次通道那边这个群的信息（群主/管理员）：群设置里的「刷新」

    按钮的语义是「现在就按通道那边的来」，所以拉到的**群名与群简介**当场写到这个群上：
    名字与跟随开关无关（开关管的是以后要不要自动跟），群简介只在通道侧那份非空时才覆盖。
    通道那边还没消息进来、或通道没实现群信息接口时返回空列表（按钮照旧不报错，界面说"没拉到"）。
    """
    group = await db.get(Group, group_id)
    if group is None:
        raise ValueError("群聊不存在")
    member = await _get_member(db, group_id, "human", operator_id)
    if member is None or member.role not in ("owner", "admin"):
        raise ValueError("仅群主或管理员可同步通道信息")

    from app.services.plugin import channel as channel_service

    channels = await channel_service.describe_group(db, group_id, refresh=True)
    info = channels[0] if channels else {}
    name = str(info.get("name") or "").strip()
    memo = str(info.get("memo") or "").strip()

    if name and name[:100] != group.name:
        group.name = name[:100]
        await db.flush()
        from app.services.federation.federation_service import enqueue_profile_update

        await enqueue_profile_update(db, "group", group_id, "display_name", group.name)
        logger.info(f"群聊 {group_id} 群名对齐通道群名（手动同步）")
    if memo and memo[:300] != (group.bio or ""):
        group.bio = memo[:300]
        await db.flush()
        logger.info(f"群聊 {group_id} 群简介对齐通道群简介（手动同步）")

    return {
        "id": group.id,
        "name": group.name,
        "bio": group.bio,
        "name_from_channel": bool(group.name_from_channel),
        "channels": channels,
    }


async def change_member_role(db: AsyncSession, group_id: int, operator_id: int,
                              target_type: str, target_id: int, new_role: str) -> GroupMember:
    """修改成员角色"""
    if new_role not in ("admin", "member"):
        raise ValueError("角色只能是 admin 或 member")
    operator = await _get_member(db, group_id, "human", operator_id)
    if operator is None or operator.role != "owner":
        raise ValueError("仅群主可修改成员角色")
    if target_type == operator.member_type and target_id == operator_id:
        raise ValueError("不能修改自己的角色")
    target = await _get_member(db, group_id, target_type, target_id)
    if target is None:
        raise ValueError("该成员不在群内")
    if target.role == "owner":
        raise ValueError("不能修改群主的角色")
    target.role = new_role
    await db.flush()
    logger.info(f"群 {group_id} 成员 {target_type}:{target_id} 角色变更为 {new_role}")
    return target


async def disband_group(db: AsyncSession, group_id: int, operator_id: int | None = None) -> Group:
    """解散群聊 —— 退场收尾的唯一入口（operator_id 为空 = 管理员强制解散，不做群主校验）。

    收尾为什么必须做齐：
    - `rough_memories.group_id` 外键是 NO ACTION：不清它根本删不掉群（管理员那条路曾直接
      `db.delete(group)`，只要该群有群共享记忆就撞外键）；
    - 群共享记忆改成"该 AI 私有"并原样保留：群没了，事还在它自己心里。留成
      `scope='group' AND group_id IS NULL` 是错的——召回的群记忆条件按 group_id 匹配，
      那种行谁也召不回，等于**数据在、再也想不起来**；
    - 锚在这个会话上的锚点改锚「所有聊天」：会话一消失，可达性判定会让它处处够不着；
    - 悬空指针一起清：闹钟的 `origin_context_ref`、世界绑定、焦段元素。
    """
    group = await db.get(Group, group_id)
    if group is None:
        raise ValueError("群聊不存在")
    if operator_id is not None:
        member = await _get_member(db, group_id, "human", operator_id)
        if member is None or member.role != "owner":
            raise ValueError("仅群主可解散群聊")

    from app.services.history.context_sync import context_ref as _context_ref
    ref = _context_ref(group_id=group_id)

    moved = await release_group_memories(db, group_id, ref)
    cleared = await clear_dangling_group_refs(db, group_id, ref)

    from app.models.conversation_log import ConversationLog
    await db.execute(delete(ConversationLog).where(ConversationLog.group_id == group_id))
    await db.delete(group)
    await db.flush()
    logger.info(
        f"群聊 '{group.name}' (id={group_id}) 已解散 "
        f"（操作者 {operator_id or 'admin'}；{moved} 条记忆改为私有、{cleared} 处悬空引用已清）")
    return group


async def release_group_memories(db: AsyncSession, group_id: int, ref: str) -> int:
    """群共享记忆 → 该 AI 私有；锚在这个会话上的锚点改锚「所有聊天」。返回改锚条数。

    改锚是必需的：解散后这个会话键不复存在，留着它的锚点会让那条记忆在任何上下文都
    够不着（见 docs/memory_system/design/focus_and_memory_reach.md §九）。
    数量可控（单个 AI 的记忆规模），所以在 Python 里筛，不跟各后端的 JSON 语法较劲。
    """
    from app.models.memory import RoughMemory
    from app.models.structured_record import StructuredRecord
    from app.utils.pure.focus import ALL_CHATS_ID

    await db.execute(update(RoughMemory)
                     .where(RoughMemory.group_id == group_id)
                     .values(group_id=None, scope="private"))

    hit = 0
    for model, filters in ((RoughMemory, (RoughMemory.owner_type == "ai",)),
                           (StructuredRecord, ())):
        rows = (await db.execute(select(model).where(*filters))).scalars().all()
        for row in rows:
            refs = list(row.session_refs or [])
            if ref in refs:
                row.session_refs = [ALL_CHATS_ID if r == ref else r for r in refs]
                hit += 1
    return hit


async def clear_dangling_group_refs(db: AsyncSession, group_id: int, ref: str) -> int:
    """清掉指向这个群的悬空引用：闹钟来源、世界绑定、焦段元素、会话帧。返回处理处数。"""
    from app.models.agent import Agent
    from app.models.alarm import AgentAlarm
    from app.models.world import WorldBinding
    from app.services.agent import focus_service
    from app.services.agent.state_stack_service import dispose_context_frames

    hit = 0
    # 闹钟：计划原本"在那个状态里执行"，群没了就没有那个状态；任务本身留着，等它自己再排
    result = await db.execute(
        update(AgentAlarm).where(AgentAlarm.origin_context_ref == ref)
        .values(origin_context_ref=None))
    hit += result.rowcount or 0
    # 世界绑定：群是世界的入口，入口没了，绑定一起走
    result = await db.execute(delete(WorldBinding).where(
        WorldBinding.entity_type == "group", WorldBinding.entity_id == group_id))
    hit += result.rowcount or 0
    # 焦段元素：会话焦段里不该留着已经消失的会话
    for agent_id, foci in (await db.execute(select(Agent.id, Agent.foci))).all():
        gone = sum(1 for f in (foci or [])
                   if f.get("axis") == "session" and ref in (f.get("elements") or []))
        if gone:
            await focus_service.forget_session(db, agent_id, ref)
            hit += gone
    # 会话帧：会话没了，帧就再也跑不起来。按各 AI 的档位取向处置，两条路都留告知
    # （接手后事的挂起待交接、办完调 finish_frame；不接手的平台代销 + 一条「会话已不存在」）
    disposed = await dispose_context_frames(db, ref)
    hit += disposed["retired"] + disposed["dropped"]
    return hit


# ============================================================
# 内部辅助函数
# ============================================================

async def _get_member(db: AsyncSession, group_id: int, member_type: str, member_id: int) -> GroupMember | None:
    """获取群成员记录。"""
    result = await db.execute(
        select(GroupMember).where(
            GroupMember.group_id == group_id,
            GroupMember.member_type == member_type,
            GroupMember.member_id == member_id,
        )
    )
    member = result.scalar_one_or_none()
    if member is None and member_type == "ai":
        agent_result = await db.execute(
            select(AgentModel).where(AgentModel.user_id == member_id)
        )
        agent = agent_result.scalar_one_or_none()
        if agent is None:
            agent = await db.get(AgentModel, member_id)
        if agent and agent.user_id and agent.user_id != member_id:
            result = await db.execute(
                select(GroupMember).where(
                    GroupMember.group_id == group_id,
                    GroupMember.member_type == member_type,
                    GroupMember.member_id == agent.user_id,
                )
            )
            member = result.scalar_one_or_none()
    return member


# ============================================================
# 群公告 & 未读信息
# ============================================================

async def set_announcement(
    db: AsyncSession,
    group_id: int,
    content: str,
    operator_id: int,
) -> str:
    """
    设置群公告，返回公告内容。
    仅群主或管理员可操作。
    """
    group = await db.get(Group, group_id)
    if group is None:
        raise ValueError("群聊不存在")

    member = await _get_member(db, group_id, "human", operator_id)
    if member is None or member.role not in ("owner", "admin"):
        raise ValueError("仅群主或管理员可设置群公告")

    group.announcement = content
    group.announcement_updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.flush()
    logger.info(f"群聊 {group_id} 公告已更新")
    return content


async def delete_announcement(
    db: AsyncSession,
    group_id: int,
    operator_id: int,
) -> None:
    """删除群公告"""
    group = await db.get(Group, group_id)
    if group is None:
        raise ValueError("群聊不存在")

    member = await _get_member(db, group_id, "human", operator_id)
    if member is None or member.role not in ("owner", "admin"):
        raise ValueError("仅群主或管理员可删除群公告")

    group.announcement = None
    group.announcement_updated_at = None
    await db.flush()


async def get_unread_info(
    db: AsyncSession,
    group_id: int,
    user_id: int,
) -> dict:
    """
    获取用户在指定群聊的未读信息。

    返回: {unread_count, first_unread_message_id, has_mention, has_announcement, last_message}
    未读数与首条未读消息 id 由未读模块按已读位计算；has_announcement 仍按 last_read_at 判断。
    """
    member = await _get_member(db, group_id, "human", user_id)
    last_read = member.last_read_at if member else None

    unread_info = (await group_unread_map(db, [group_id], user_id)).get(group_id) or {
        "unread_count": 0, "first_unread_message_id": None,
    }
    read_pos = member.last_read_message_id if member else None

    # 未读消息列表用于点名判断与最后一条摘要，条件与未读模块的已读位口径一致
    unread_query = select(Message).where(
        Message.group_id == group_id,
        Message.id > (read_pos or 0),
        ~((Message.sender_type == "human") & (Message.sender_id == user_id)),
    )
    # 同时间戳消息以 id 兜底：最近未读与前端按 id 计算的未读区间使用同一顺序。
    unread_result = await db.execute(unread_query.order_by(Message.created_at.desc(), Message.id.desc()))
    unread_messages = unread_result.scalars().all()

    unread_count = unread_info["unread_count"]

    # 检查是否有 @提及
    has_mention = False
    user_name = None
    from app.models.user import User
    user = await db.get(User, user_id)
    if user:
        user_name = user.username
        for msg in unread_messages:
            if f"@{user_name}" in msg.content:
                has_mention = True
                break

    # 检查是否有未读公告
    group = await db.get(Group, group_id)
    has_announcement = False
    if group and group.announcement and group.announcement_updated_at:
        if last_read is None or group.announcement_updated_at > last_read:
            has_announcement = True

    # 最后一条消息
    last_msg = unread_messages[0] if unread_messages else None
    last_message = None
    if last_msg:
        sender_name = getattr(last_msg, "sender_name", None) or "未知"
        if last_msg.sender_type == "human":
            u = await db.get(User, last_msg.sender_id)
            if u:
                sender_name = u.username
        else:
            a_result2 = await db.execute(select(AgentModel).where(AgentModel.user_id == last_msg.sender_id))
            a = a_result2.scalar_one_or_none()
            if a:
                sender_name = a.name

        last_message = {
            "content": last_msg.content[:100],
            "sender_name": sender_name,
            "created_at": to_iso(last_msg.created_at),
        }

    return {
        "unread_count": unread_count,
        "first_unread_message_id": unread_info["first_unread_message_id"],
        "has_mention": has_mention,
        "has_announcement": has_announcement,
        "last_message": last_message,
    }

"""
群聊消息路由

与 routers/dm.py 对称：
    GET/POST /gm/{group_id}/messages  ↔  GET/POST /dm/{session_id}/messages

群管理（成员/公告/头像/邀请等）见 routers/groups.py。
"""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.gm import get_gm_messages, gm_message_to_dict, send_gm_message
from app.database import get_db
from app.routers.deps import require_group_member
from app.services.inbound.event import InboundEvent
from app.utils.auth import get_current_user

router = APIRouter(tags=["群聊消息"])


# 不声明 response_model：响应体即 gm_message_to_dict → serialize_message 的产物，与 WS 推送同形。
# 另立响应模型等同于手抄第二份字段清单，超出清单的字段会被静默丢弃
# （via / revoked / sender_state 曾因此丢失：刷新后「来自 QQ」标签与撤回状态一并消失）。
@router.get("/gm/{group_id}/messages")
async def get_gm_message_list(
    group_id: int,
    limit: int = Query(20, ge=1, le=200),
    before_id: int | None = Query(None),
    after_id: int | None = Query(None),
    current_user: dict = Depends(require_group_member),
    db: AsyncSession = Depends(get_db),
):
    """获取群聊消息历史（游标分页，仅群成员）"""
    from app.models.user import User
    from app.models.agent import Agent

    messages = await get_gm_messages(db, group_id, limit, before_id=before_id, after_id=after_id)

    # 发送者身份 = (sender_type, sender_id)：群助手在 group_assistants 号段，只按 id 查会认错人
    all_keys = {(m.sender_type, m.sender_id) for m in messages}
    person_ids = {sid for stype, sid in all_keys if stype != "assistant"}
    name_map: dict[tuple[str, int], str] = {}
    avatar_map: dict[int, str] = {}
    state_map: dict[int, str] = {}

    if all_keys:
        # 名字统一问 sender_names（AI 取 agents.name、群助手取 group_assistants.name、其余取用户名）；
        # 这里只补界面要的头像与在线状态，别再手抄一份取名规则
        from app.utils.display_name import sender_names

        name_map = await sender_names(db, all_keys)
        u_result = await db.execute(select(User.id, User.avatar_url, User.type).where(User.id.in_(person_ids)))
        for uid, uavatar, utype in u_result.all():
            avatar_map[uid] = uavatar or ''
            if utype == "ai":
                a = (await db.execute(select(Agent.avatar_url, Agent.state).where(Agent.user_id == uid))).first()
                if a:
                    avatar_map[uid] = a[0] or uavatar or ''
                    state_map[uid] = a[1]

    # 引用摘要整批查询一次；reply_to 为空的消息在 map 中取不到，序列化为 reply=null。
    from app.utils.message_serializer import reply_summaries

    reply_map = await reply_summaries(db, messages, kind="group")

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


@router.post("/gm/{group_id}/messages/{message_id}/revoke")
async def revoke_gm_message(
    group_id: int,
    message_id: int,
    current_user: dict = Depends(require_group_member),
    db: AsyncSession = Depends(get_db),
):
    """撤回一条群消息（站内 2 分钟内；别人发的只有群主/管理员能撤）。

    与发送对称：撤回同样是"动一条消息"，所以走同一个鉴权口径与同一条广播链路，
    站内事实、AI 通知、通道侧联动都在 chat/revoke.py 一处完成。
    """
    from app.chat.gm import is_group_admin
    from app.chat.revoke import RevokeDenied, RevokeExpired, revoke_group_message
    from app.models.message import Message
    from app.routers.ws import manager

    message = await db.get(Message, message_id)
    if message is None or int(message.group_id) != int(group_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="消息不存在")

    user_id = int(current_user["user_id"])
    try:
        result = await revoke_group_message(
            db, message, actor_id=user_id, is_admin=await is_group_admin(db, group_id, user_id)
        )
    except RevokeDenied as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except RevokeExpired as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    await db.commit()

    # 所有在线客户端把这条变成「撤回了一条消息」
    await manager.broadcast_to_group(group_id, {
        "type": "message_revoked",
        "conversation_type": "group",
        "data": {"id": message_id, "group_id": group_id},
    })
    return result


@router.post("/gm/{group_id}/messages", status_code=status.HTTP_201_CREATED)
async def send_gm(
    group_id: int,
    body: dict,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """发送群聊消息（含附件）"""
    from app.models.user import User as UserModel

    content = body.get("content", "")
    attachments = body.get("attachments")
    reply_to = body.get("reply_to")

    if not content.strip() and not attachments:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="消息内容或附件不能都为空")

    try:
        message = await send_gm_message(
            db, group_id=group_id, sender_type="human",
            sender_id=current_user["user_id"], content=content,
            reply_to=reply_to, attachments=attachments,
        )
        await db.flush()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # 取发送者头像
    sender_avatar = None
    u_result = await db.execute(select(UserModel).where(UserModel.id == current_user["user_id"]))
    u = u_result.scalar_one_or_none()
    if u:
        sender_avatar = u.avatar_url

    msg_data = gm_message_to_dict(message, sender_name=current_user["username"], sender_avatar_url=sender_avatar)

    # WebSocket 广播（外部通道也用同一个入口，别让两条链路各写一遍）
    from app.chat.group_delivery import broadcast_group_message

    await broadcast_group_message(group_id, msg_data)

    # 触发 AI 回复
    try:
        from app.ai.response_worker import message_queue
        message_queue.put_nowait(InboundEvent.message(
            group_id=group_id,
            message_id=message.id,
            content=content,
            sender_id=current_user["user_id"],
            sender_name=current_user.get("username") or "",
            attachments=message.attachments,
        ))
    except asyncio.QueueFull:
        pass

    return msg_data

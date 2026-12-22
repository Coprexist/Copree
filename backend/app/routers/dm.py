"""
私信（DM）路由
"""
import logging
from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.repositories.export_repo import ExportRepository
from app.services.inbound.event import InboundEvent
from app.routers.deps import get_export_repo
from app.utils.auth import get_current_user
from app.chat.dm import (
    get_or_create_dm_session,
    list_dm_sessions,
    get_dm_session,
    get_dm_messages,
    mark_dm_read,
    send_dm_message,
    set_dm_dnd,
    cancel_dm_dnd,
)
from app.chat.message_search import get_dm_messages_around, search_dm_messages
from app.chat.unread import dm_read_state

logger = logging.getLogger(__name__)

router = APIRouter(tags=["私信"])


class MarkDMReadRequest(BaseModel):
    """标记私信已读请求（可选指定最后已读消息 id）"""
    last_read_message_id: int | None = None


@router.post("/dm/{target_user_id}")
async def create_or_get_dm(
    target_user_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取或创建与目标用户的私信会话"""
    try:
        return await get_or_create_dm_session(
            db,
            current_user_id=current_user["user_id"],
            target_user_id=target_user_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/dm/sessions")
async def list_my_dm_sessions(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取当前用户的所有私信会话列表（含置顶/特别关心信息）"""
    from app.models.user_preferences import UserDMPreference
    from sqlalchemy import select

    sessions = await list_dm_sessions(db, user_id=current_user["user_id"])

    # 查当前用户的置顶偏好
    pref_result = await db.execute(
        select(UserDMPreference).where(
            UserDMPreference.user_id == current_user["user_id"]
        )
    )
    prefs = {p.session_id: p for p in pref_result.scalars().all()}

    # 备注：列表优先显示它（目标是私信对端那个人）
    from app.services.social import remark_service

    remarks = await remark_service.remarks_map(db, current_user["user_id"])

    for s in sessions:
        p = prefs.get(s["session_id"])
        s["is_pinned"] = p.is_pinned if p else False
        s["is_special_care"] = p.is_special_care if p else False
        s["remark"] = remarks.get(("user", s["partner"]["id"]), "")

    # 置顶优先，然后按最后消息时间降序
    def sort_key(s):
        t = 0
        if s.get("last_message_at"):
            try:
                t = datetime.fromisoformat(s["last_message_at"]).timestamp()
            except Exception:
                t = 0
        return (0 if s.get("is_pinned") else 1, -t)

    sessions.sort(key=sort_key)
    return sessions


@router.post("/dm/{session_id}/pin")
async def pin_dm(
    session_id: str,
    body: dict,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """置顶/取消置顶私信会话（含特别关心）"""
    from app.models.user_preferences import UserDMPreference
    from sqlalchemy import select
    result = await db.execute(select(UserDMPreference).where(
        UserDMPreference.user_id == current_user["user_id"],
        UserDMPreference.session_id == session_id,
    ))
    pref = result.scalar_one_or_none()
    if pref:
        pref.is_pinned = body.get("is_pinned", True)
        if "is_special_care" in body:
            pref.is_special_care = body["is_special_care"]
    else:
        pref = UserDMPreference(
            user_id=current_user["user_id"],
            session_id=session_id,
            is_pinned=body.get("is_pinned", True),
            is_special_care=body.get("is_special_care", False),
        )
        db.add(pref)
    await db.commit()
    return {"is_pinned": pref.is_pinned, "is_special_care": pref.is_special_care}


@router.get("/dm/{session_id}")
async def get_dm_detail(
    session_id: str,
    limit: int = Query(50, ge=1, le=200),
    summary: bool = Query(False, description="仅返回会话摘要（不含消息），供快速切换会话时使用"),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取私信会话详情（summary=true 时仅元数据，不含消息）"""
    try:
        return await get_dm_session(
            db, session_id, current_user["user_id"], message_limit=limit, summary=summary,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/dm/{session_id}/messages")
async def get_dm_message_list(
    session_id: str,
    limit: int = Query(50, ge=1, le=200),
    before_id: int | None = Query(None),
    after_id: int | None = Query(None),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取私信消息列表（游标分页）。读取消息不更新已读位。"""
    try:
        return await get_dm_messages(
            db, session_id, current_user["user_id"],
            limit=limit, before_id=before_id, after_id=after_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/dm/{session_id}/read")
async def mark_dm_read_endpoint(
    session_id: str,
    body: MarkDMReadRequest | None = None,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """推进当前用户在该私信会话中的已读位（与群聊 /groups/{id}/read 对称）。

    body.last_read_message_id 不传时把已读位推进到请求时的会话最大消息 id。
    传入的消息不属于该会话时返回 400。
    返回本次新标记 read_at 的对方消息条数，以及服务端事务内计算的最新已读状态：
    unread_count、first_unread_message_id、last_read_message_id 与 last_message_id。
    """
    try:
        read_count = await mark_dm_read(
            db,
            session_id,
            current_user["user_id"],
            last_read_message_id=body.last_read_message_id if body else None,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    state = await dm_read_state(db, session_id, current_user["user_id"])
    return {"ok": True, "read_count": read_count, **state}


@router.post("/dm/{session_id}/messages", status_code=status.HTTP_201_CREATED)
async def send_dm(
    session_id: str,
    body: dict,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """发送私信消息"""
    try:
        msg = await send_dm_message(
            db, session_id,
            sender_id=current_user["user_id"],
            content=body.get("content", ""),
            reply_to=body.get("reply_to"),
            attachments=body.get("attachments"),
        )
        # 推给对方：人类发的私信以前**没有任何 WebSocket 推送**，对方只能等轮询
        #（AI 回复走 agent_service/response_worker 自己的 broadcast，人类这条要在这里补）
        try:
            from app.routers.ws import manager
            await manager.broadcast_to_dm(
                session_id,
                {"type": "message", "conversation_type": "dm", "data": msg},
                exclude_user_id=current_user["user_id"],
            )
        except Exception as e:
            logger.warning(f"私信推送失败（非致命）: {e}")

        # 触发 AI 回复（如果对方是 AI）
        await _maybe_trigger_dm_ai_reply(
            db, session_id, msg, current_user["user_id"],
            sender_name=current_user.get("username"),
        )
        return msg
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.exception(f"send_dm 失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/dm/{session_id}/messages/search")
async def search_dm_messages_endpoint(
    session_id: str,
    q: str = Query(..., min_length=1, max_length=100, description="搜索关键词"),
    limit: int = Query(20, ge=1, le=50),
    before_id: int | None = Query(None, description="只返回 id 小于该值的更旧命中"),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """搜索当前私信会话的全部历史消息。正文与附件文件名按字面匹配，撤回消息不进入结果。"""
    keyword = q.strip()
    if not keyword:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="搜索关键词不能为空")
    try:
        return await search_dm_messages(
            db, session_id, current_user["user_id"], keyword, limit=limit, before_id=before_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/dm/{session_id}/messages/around")
async def get_dm_message_around(
    session_id: str,
    message_id: int = Query(..., description="目标消息 id"),
    limit: int = Query(40, ge=3, le=80),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """取目标消息与前后连续一页，供搜索结果跳转定位。"""
    try:
        return await get_dm_messages_around(
            db, session_id, current_user["user_id"], message_id, limit=limit,
        )
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/dm/{session_id}/messages/{message_id}/revoke")
async def revoke_dm_message_route(
    session_id: str,
    message_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """撤回一条私信（2 分钟内、只能撤自己的；私信没有管理员这回事）。"""
    from app.chat.revoke import RevokeDenied, RevokeExpired, revoke_dm_message
    from app.models.dm import DMMessage
    from app.routers.ws import manager

    message = await db.get(DMMessage, message_id)
    if message is None or str(message.session_id) != str(session_id):
        raise HTTPException(status_code=404, detail="消息不存在")

    user_id = int(current_user["user_id"])
    try:
        result = await revoke_dm_message(db, message, actor_id=user_id)
    except RevokeDenied as e:
        raise HTTPException(status_code=403, detail=str(e))
    except RevokeExpired as e:
        raise HTTPException(status_code=400, detail=str(e))
    await db.commit()

    await manager.broadcast_to_dm(session_id, {
        "type": "message_revoked",
        "conversation_type": "dm",
        "data": {"id": message_id, "session_id": session_id},
    }, exclude_user_id=user_id)
    return result


@router.get("/dm/{session_id}/my-token-usage")
async def get_my_token_usage(
    session_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取当前用户在此 DM 中的 token 消耗（自费聊天时显示）"""
    from app.services.content.conversation_log_service import get_session_token_usage
    usage = await get_session_token_usage(db, session_id, current_user["user_id"])
    return usage


@router.get("/dm/{session_id}/activity")
async def get_dm_activity(
    session_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取私信当前 AI 思考状态（用于进入对话时恢复活动指示器）"""
    from app.ai.response_worker import activity_key, get_thinking_state
    return get_thinking_state(activity_key("dm", session_id=session_id))


@router.post("/dm/{session_id}/dnd")
async def set_dm_dnd_endpoint(
    session_id: str,
    body: dict,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """设置私信免打扰（body: { duration_minutes: int | null }）"""
    try:
        return await set_dm_dnd(
            db, session_id, current_user["user_id"],
            duration_minutes=body.get("duration_minutes"),
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/dm/{session_id}/export")
async def export_dm_chat(
    session_id: str,
    fmt: str = Query("json", pattern="^(json|txt|html)$"),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    export_repo: ExportRepository = Depends(get_export_repo),
):
    """导出私信记录（json / txt / html）"""
    from app.chat.dm import get_dm_session as _get_dm
    from app.services.content.export_service import export_dm_chat_history

    # 校验用户是参与者
    try:
        await _get_dm(db, session_id, current_user["user_id"], message_limit=1)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))

    try:
        content, media_type, filename = await export_dm_chat_history(
            export_repo, session_id, fmt, date_from, date_to
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@router.post("/dm/{session_id}/dnd/cancel")
async def cancel_dm_dnd_endpoint(
    session_id: str,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """取消私信免打扰"""
    try:
        return await cancel_dm_dnd(db, session_id, current_user["user_id"])
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# ──────────────────────────── 余额弹窗重试 ────────────────────────────

class ContinueWithOwnKeyRequest(BaseModel):
    session_id: str


@router.post("/continue-with-own-key")
async def continue_with_own_key(
    req: ContinueWithOwnKeyRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """用户确认使用自有 API Key 后重新触发 AI 回复"""
    from sqlalchemy import select as sa_select, desc
    from app.models.dm import DMSession
    from app.models.message import Message

    # 验证会话存在且用户是参与者
    sess_result = await db.execute(
        sa_select(DMSession).where(DMSession.session_id == req.session_id)
    )
    session = sess_result.scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    if current_user["user_id"] not in (session.user1_id, session.user2_id):
        raise HTTPException(status_code=403, detail="无权操作此会话")

    # 获取最后一条消息
    msg_result = await db.execute(
        sa_select(Message)
        .where(Message.session_id == req.session_id)
        .order_by(desc(Message.created_at))
        .limit(1)
    )
    msg_row = msg_result.scalar_one_or_none()
    if msg_row is None:
        raise HTTPException(status_code=404, detail="消息不存在")

    # 重新触发 AI 回复，使用自有 Key
    await _maybe_trigger_dm_ai_reply(
        db, req.session_id,
        {"id": msg_row.id, "content": msg_row.content},
        current_user["user_id"],
        force_own_key=True,
    )
    return {"ok": True}


# ============================================================
# 内部：AI 回复触发
# ============================================================

async def _has_own_llm_config(db, user_id: int) -> bool:
    """这个人有没有自己的 LLM 配置（③ 用户默认档）。

    以前直接读 users.api_key_encrypted；裸 Key 两档随迁移清空后，这个判断会
    永远返回「没有」，own_key 模式就再也放不进人来（见 api_config_chain.md §3.3）。
    """
    from app.services.agent.api_config_resolver import LEVEL_POOL, resolve_user_llm
    resolved = await resolve_user_llm(db, user_id, exclude={LEVEL_POOL})
    return resolved.usable


async def _maybe_trigger_dm_ai_reply(
    db: AsyncSession,
    session_id: str,
    msg: dict,
    sender_id: int,
    force_own_key: bool = False,
    sender_name: str | None = None,
):
    """如果消息的接收方是 AI，触发 AI 自动回复"""
    import logging
    logger = logging.getLogger(__name__)
    from sqlalchemy import select
    from app.models.dm import DMSession
    from app.models.user import User

    # 找到接收方
    result = await db.execute(
        select(DMSession).where(DMSession.session_id == session_id)
    )
    session = result.scalar_one_or_none()
    if session is None:
        return

    receiver_id = session.user2_id if session.user1_id == sender_id else session.user1_id

    # 检查接收方是否是 AI
    user_result = await db.execute(
        select(User).where(User.id == receiver_id, User.type == "ai")
    )
    ai_user = user_result.scalar_one_or_none()
    if ai_user is None:
        return

    # 找到对应的 agent
    from app.models.agent import Agent
    agent_result = await db.execute(
        select(Agent).where(Agent.user_id == receiver_id)
    )
    agent = agent_result.scalar_one_or_none()
    if agent is None:
        return

    if not sender_name:
        from app.utils.display_name import display_name
        sender_name = await display_name(db, sender_id)

    # ── 2026-08-09: AI↔AI 私信限额 ──
    from datetime import datetime
    from app.config import settings
    from app.services.social import dm_quota
    from app.utils.pure.timeutil import get_zoneinfo
    now = datetime.now(get_zoneinfo(settings.display_timezone))

    # 创建者发消息 → 重置该 AI 的 creator_chat 计数
    if sender_id == agent.owner_id:
        dm_quota.reset_by_creator(agent, now)

    # 发信人身份决定走哪套规则，两套并列、不叠加（docs/dev/ai_ai_dm_quota.md:34-36）：
    #   human→AI：「对话权限与限额」——allow_others_chat / own_key / 余额，谁聊谁付
    #   AI↔AI：    只受双向限额——接收方那一轮记接收方创建者的账
    # AI 的 Key 存在 agents.api_key_encrypted，AI 用户的 users.api_key_encrypted 恒为空，
    # 把 own_key 那套套到 AI 发信人身上等于永久拉黑别的 AI（v0.3.2 的对话链直接哑掉）
    sender_is_ai = await db.scalar(
        select(User.type).where(User.id == sender_id)
    ) == "ai"
    sender_agent = None
    if sender_is_ai:
        sender_agent = await db.scalar(
            select(Agent).where(Agent.user_id == sender_id)
        )
        if sender_agent is None:
            return
        if not dm_quota.quota_allows(sender_agent, "send", now) or not dm_quota.quota_allows(agent, "receive", now):
            # 限额是 AI↔AI 唯一该拦的地方；拦下也把「有人找过」记进状态链，
            # 否则 AI 下次开口时完全不知道这条私信来过（同上文档「超配额也建帧」）
            await _note_dm_contact(db, agent, session_id, sender_id)
            return

    # ── v0.1.8: 对话权限与限额决策（只对 human→AI；AI↔AI 在上面按限额处理完了）──
    is_owner = sender_id == agent.owner_id

    if not is_owner and not sender_is_ai:
        # 检查是否允许他人对话
        if not agent.allow_others_chat:
            # 禁止模式
            if agent.disallow_mode == "own_key" and not force_own_key:
                # 检查聊天者是否有自有 Key
                if await _has_own_llm_config(db, sender_id):
                    force_own_key = True  # 允许，走他自己的配置
                else:
                    # 聊天者无自有 Key → 发系统 DM 提示
                    await _send_system_dm_notice(
                        db, session_id, agent,
                        "此 AI 需要你使用自有 API Key 才能对话，请在设置中配置 API Key。"
                    )
                    return
            elif agent.disallow_mode == "strict":
                return  # 严格禁止，静默跳过
        else:
            # 允许模式 → 检查配额
            if agent.others_chat_mode == "quota":
                used = agent.others_chat_used or 0
                quota = agent.others_chat_quota or 30
                if used >= quota:
                    # 配额耗尽 → 自动关闭 + 通知主人
                    agent.allow_others_chat = False
                    await db.flush()
                    await _notify_owner_quota_exhausted(db, agent, used, quota)
                    # 进入禁止分支
                    if agent.disallow_mode == "own_key":
                        if await _has_own_llm_config(db, sender_id):
                            force_own_key = True
                        else:
                            await _send_system_dm_notice(
                                db, session_id, agent,
                                "此 AI 的对话配额已用完，且需要你使用自有 API Key，请在设置中配置。"
                            )
                            return
                    else:
                        return  # strict
                else:
                    # 配额未满 → 计数 +1
                    agent.others_chat_used = used + 1
                    await db.flush()

    # ── v0.1.8: 余额检查（通用/半通用 AI，聊天者要付）──
    if not is_owner and not force_own_key and agent.ai_type in ("general", "semi_general"):
        chatter_result = await db.execute(
            select(User).where(User.id == sender_id)
        )
        chatter = chatter_result.scalar_one_or_none()
        if chatter:
            chatter_eff = max(0, (chatter.platform_gifted_credit or 0)) + (chatter.api_credit or 0)
            if chatter_eff <= 0:
                if await _has_own_llm_config(db, sender_id):
                    # 有自有 Key → WebSocket 弹窗询问
                    from app.routers.ws import manager
                    await manager.send_to_user(sender_id, {
                        "type": "balance_prompt",
                        "data": {
                            "agent_id": agent.id,
                            "agent_name": agent.name,
                            "session_id": session_id,
                        }
                    })
                    return  # 不入队，等用户确认
                else:
                    # 没余额也没 Key → 系统提示
                    await _send_system_dm_notice(
                        db, session_id, agent,
                        "你的额度不足，请在设置中配置 API Key 或联系管理员充值。"
                    )
                    return

    # ── v1.1.0: 自动重置配额 ──
    if getattr(agent, 'auto_reset_quota', False) and not is_owner:
        agent.others_chat_used = 0
        await db.flush()

    # 限额在「确定要交给这个 AI」之后才扣：被权限 / 余额 / 限额拒掉的轮次不该计费
    if sender_agent is not None:
        dm_quota.consume(sender_agent, "send", now)
        dm_quota.consume(agent, "receive", now)
        await db.flush()

    # ── 忙时中断注入：AI 正在执行，直接注入当前 tool loop ──
    from app.ai.executor import add_pending_interrupt, is_agent_running
    # 必须按会话问「这个会话忙吗」：不带会话时，AI 在别的群/私信里跑一轮也会被当成忙，
    # 消息只进中断缓冲、不排本轮——而兜底重排只在这个会话自己跑完时才触发，结果是这条
    # 消息一直等下一次有人在这个会话说话（表现为「中途发的消息她没看到」）。
    if await is_agent_running(agent.id, ("dm", session_id)):
        await add_pending_interrupt(agent.id, {
            "type": "user_message",
            "content": msg["content"],
            "message_id": msg["id"],
            "session_id": session_id,
            "sender_id": sender_id,
            "sender_type": "ai" if sender_is_ai else "human",
            "sender_name": sender_name,
            "message_type": msg.get("message_type") or "normal",
            "attachments": msg.get("attachments"),
        })
        logger.info(f"AI {agent.name}({agent.id}) 正忙，DM 中断消息已注入")
    else:
        # ── 推入 AI 回复队列 ──
        from app.ai.response_worker import message_queue
        import asyncio
        try:
            message_queue.put_nowait(InboundEvent.dm(
                session_id=session_id,
                message_id=msg["id"],
                content=msg["content"],
                sender_type="ai" if sender_is_ai else "human",
                sender_id=sender_id,
                sender_name=sender_name or "",
                message_type=msg.get("message_type") or "normal",
                force_own_key=force_own_key,  # v0.1.8
                attachments=msg.get("attachments"),
            ))
        except asyncio.QueueFull:
            logger.warning("AI 回复队列已满，丢弃 DM 事件")


async def _note_dm_contact(db: AsyncSession, agent, session_id: str, sender_id: int) -> None:
    """把「这个私信会话里有人找过我」记进状态链——不触发唤醒的路径也要记。

    走 record_stimulus：只更新会话帧与最后刺激，不占执行窗口。唤醒只在真正要跑一轮时
    才发生，不能因为一条被限额/权限拦下的私信卡住别的会话。失败只告警。
    """
    try:
        from app.services.agent.state_stack_service import record_stimulus
        from app.utils.display_name import display_name

        name = await display_name(db, sender_id)
        await record_stimulus(
            db, agent.id, "dm", session_id, title=name, actor_name=name,
        )
    except Exception as e:
        logging.getLogger(__name__).warning(f"私信拒绝路径建帧失败（非致命）: {e}")


async def _send_system_dm_notice(db: AsyncSession, session_id: str, agent, text: str):
    """向 DM 会话发送系统提示消息

    sender_id=0 是系统身份，不属于会话任何一端，所以走 send_dm_message 的系统放行
    （chat/dm.py 的成员校验放 0 通过）；message_type 标出来，前端才把它当通知样式。
    """
    from app.chat.dm import send_dm_message
    try:
        await send_dm_message(
            db, session_id=session_id,
            sender_id=0,
            content=f"🤖 {agent.name}：{text}",
            message_type="system",
        )
    except Exception as e:
        # 以前这里 except: pass——提示发不出去几个月都没人发现（三个调用点全是死代码）
        logging.getLogger(__name__).warning(f"私信系统提示发送失败（非致命）: {e}")


async def _notify_owner_quota_exhausted(db: AsyncSession, agent, used: int, quota: int):
    """通知 AI 主人：他人对话配额已用完"""
    from app.chat.dm import get_or_create_dm_session, send_dm_message
    from app.models.user import User as UserModel
    try:
        owner_result = await db.execute(
            select(UserModel).where(UserModel.id == agent.owner_id)
        )
        owner = owner_result.scalar_one_or_none()
        if owner is None:
            return
        # 获取或创建 DM 会话
        dm = await get_or_create_dm_session(db, agent.user_id, agent.owner_id)
        await send_dm_message(
            db, session_id=dm["session_id"],
            sender_id=0,
            content=(
                f"📊 你的 AI「{agent.name}」已被其他人触发 {used} 次对话，"
                f"已达到配额上限（{quota} 条），已自动关闭「允许他人对话」。"
                f"你可以在 AI 设置中重置计数或调整配额。"
            ),
            message_type="system",
        )
    except Exception as e:
        logging.getLogger(__name__).warning(f"配额耗尽通知发送失败（非致命）: {e}")

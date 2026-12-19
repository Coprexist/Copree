"""
好友系统服务
处理好友申请、接受、拒绝、删除、搜索
"""
import logging
from datetime import datetime, timezone

from app.repositories.friend_repo import FriendRepository
from app.models.agent import Agent
from app.models.friendship import Friendship, FriendshipRequest
from app.models.user import User
from app.chat.dm import generate_dm_session_id
from app.utils.display_name import display_name, display_names
from app.utils.pure.timeutil import to_iso

logger = logging.getLogger(__name__)


async def _create_friend_request(
    *,
    friend_repo: FriendRepository,
    requester_id: int,
    target_type: str,
    target_id: int,
    message: str | None = None,
) -> dict:
    """创建好友申请记录，返回申请结果；不发送通知，也不触发目标 AI。"""
    # 检查是否已是好友
    if await friend_repo.is_friend(requester_id, target_type, target_id):
        raise ValueError("已经是好友了")

    # 检查是否已有待处理的申请
    existing_req = await friend_repo.get_pending_request(requester_id, target_type, target_id)
    if existing_req:
        raise ValueError("已发送过好友申请，请等待对方处理")

    # 检查对方是否已向自己发送申请（双向申请自动接受）
    reverse = await friend_repo.get_reverse_pending_request(requester_id, target_type, target_id)
    if reverse:
        reverse.status = "accepted"
        reverse.resolved_at = datetime.now(timezone.utc).replace(tzinfo=None)
        r_user_id = reverse.requester_id
        r_type = reverse.target_type
        r_target = reverse.target_id
        await friend_repo.add_friendship(requester_id, target_type, target_id)
        await friend_repo.add_friendship(r_user_id, r_type, r_target)
        await friend_repo.flush()

        # 获取反向申请发起者的名称
        reverse_name = None
        try:
            reverse_name = await display_name(friend_repo, r_user_id)
        except Exception:
            pass

        # 获取目标 AI 的 auto_respond 状态
        auto_respond = None
        if target_type == "ai":
            target_agent = await friend_repo.get_agent_by_user_id(target_id)
            if target_agent:
                auto_respond = target_agent.auto_respond_friend_request
        result = {
            "status": "accepted", "auto": True,
            "message": "对方已向你发送申请，已自动成为好友",
            "reverse_message": reverse.message,
            "reverse_target_name": reverse_name or f"用户{r_user_id}",
        }
        if auto_respond is not None:
            result["auto_respond"] = auto_respond
        return result

    # 如果目标是 AI，检查是否允许接收好友申请
    auto_respond = None
    if target_type == "ai":
        agent_obj = await friend_repo.get_agent_by_user_id(target_id)
        if agent_obj is None:
            raise ValueError("AI 不存在")
        if not agent_obj.allow_friend_requests:
            raise ValueError(f"AI「{agent_obj.name}」已关闭好友申请，无法发送")
        auto_respond = agent_obj.auto_respond_friend_request

    # 创建申请
    req = await friend_repo.create_friend_request(requester_id, target_type, target_id, message)

    logger.info(f"用户 {requester_id} 向 {target_type}:{target_id} 发送好友申请")
    result = {"status": "pending", "request_id": req.id}
    if auto_respond is not None:
        result["auto_respond"] = auto_respond
    return result


async def notify_friend_request(event_type: str, data: dict, target_user_id: int) -> None:
    """通过 WebSocket 向目标用户推送好友相关通知。"""
    try:
        from app.routers.ws import manager

        await manager.send_to_user(target_user_id, {
            "type": "friend_notification",
            "data": {
                "event": event_type,
                **data,
            },
        })
    except Exception as e:
        logger.warning(f"推送好友通知给用户 {target_user_id} 失败: {e}")


async def inject_friend_greeting(
    friend_repo: FriendRepository,
    from_user_id: int,
    to_user_id: int,
    greeting: str,
    created_at=None,
    prefix: str = "🤝 ",
) -> None:
    """好友通过后，将附言注入 DM 对话开头（使用申请时间戳）。"""
    from app.chat.dm import get_or_create_dm_session, send_dm_message

    try:
        dm = await get_or_create_dm_session(friend_repo.session, from_user_id, to_user_id)
        await send_dm_message(
            friend_repo.session, dm["session_id"], from_user_id,
            f"{prefix}{greeting}", created_at=created_at,
        )
    except Exception as e:
        logger.warning(f"注入好友附言到 DM 失败: {e}")


async def send_friend_request(
    *,
    friend_repo: FriendRepository,
    requester_id: int,
    target_type: str,
    target_id: int,
    message: str | None = None,
) -> dict:
    """创建好友申请，并完成目标通知、附言注入与目标 AI 的事件分发。

    这是好友申请的唯一公开入口：HTTP 路由与 AI 工具都调用它，避免某个入口漏发通知
    或漏交给外驻（2026-12-18）。外驻 AI 无论 auto_respond 取值都收到 friend_request 事件；
    只有未外驻且开启自动响应的 AI 才由平台内置推理处理。
    """
    result = await _create_friend_request(
        friend_repo=friend_repo,
        requester_id=requester_id,
        target_type=target_type,
        target_id=target_id,
        message=message,
    )

    requester_name = await display_name(friend_repo, requester_id)
    requester_user = await friend_repo.get_user_by_id(requester_id)
    requester_type = "ai" if requester_user is not None and requester_user.type == "ai" else "human"

    await notify_friend_request("request_received", {
        "request_id": result.get("request_id"),
        "requester_id": requester_id,
        "requester_name": requester_name,
        "target_type": target_type,
        "target_id": target_id,
        "message": message,
        "status": result.get("status", "pending"),
        "auto_respond": result.get("auto_respond", False),
    }, target_id)

    if result.get("auto"):
        if message:
            await inject_friend_greeting(friend_repo, requester_id, target_id, message, prefix="")
        reverse_message = result.get("reverse_message")
        if reverse_message:
            await inject_friend_greeting(friend_repo, target_id, requester_id, reverse_message, prefix="")

    if target_type == "ai" and result.get("status") == "pending":
        try:
            target_agent = await friend_repo.get_agent_by_user_id(target_id)
            if target_agent is not None:
                await dispatch_ai_friend_request(
                    friend_repo=friend_repo,
                    agent=target_agent,
                    requester_id=requester_id,
                    requester_name=requester_name,
                    requester_type=requester_type,
                    message=message or "",
                    request_id=result.get("request_id"),
                )
        except Exception as e:
            logger.warning(f"AI 好友申请事件分发失败: {e}")

    return result


async def _may_resolve_request(
    friend_repo: FriendRepository, req: FriendshipRequest, user_id: int, *, accepting: bool
) -> bool:
    """这条申请能不能由 user_id 处理。判据只写这一处，接受与拒绝共用。

    - 收件方本人：能接受、也能拒绝。
    - 收件方是 AI 时认两个主体：AI 自己的账号，和它的主人（主人在这个平台上就是替它负责的人，
      代它点一次"通过"不该被拦）。不认这两个主体，就等于谁都能替任意 AI 结掉任意一条申请。
    - 发起者：只能拒绝/撤回，**不能替对方答应**——否则一条申请自己点一下就成立了。
    """
    if req.requester_id == user_id:
        return not accepting
    if req.target_type == "human":
        return req.target_id == user_id
    if req.target_type == "ai":
        if req.target_id == user_id:
            return True
        agent = await friend_repo.get_agent_by_user_id(req.target_id)
        return bool(agent and agent.owner_id == user_id)
    return False


async def accept_friend_request(
    *,
    friend_repo: FriendRepository,
    request_id: int,
    user_id: int,
) -> dict:
    """接受好友申请"""
    req = await friend_repo.get_friend_request_by_id(request_id)
    if req is None:
        raise ValueError("申请不存在")

    if not await _may_resolve_request(friend_repo, req, user_id, accepting=True):
        raise ValueError("无权操作此申请")

    if req.status != "pending":
        raise ValueError(f"申请状态为 {req.status}，无法接受")

    req.status = "accepted"
    req.resolved_at = datetime.now(timezone.utc).replace(tzinfo=None)

    await friend_repo.add_friendship(req.requester_id, req.target_type, req.target_id)
    if req.target_type == "human":
        await friend_repo.add_friendship(req.target_id, "human", req.requester_id)
    elif req.target_type == "ai":
        await friend_repo.add_friendship(req.target_id, "human", req.requester_id)

    await friend_repo.flush()
    logger.info(f"好友申请 {request_id} 已接受")
    return {"status": "accepted"}


async def reject_friend_request(
    *,
    friend_repo: FriendRepository,
    request_id: int,
    user_id: int,
) -> dict:
    """拒绝好友申请"""
    req = await friend_repo.get_friend_request_by_id(request_id)
    if req is None:
        raise ValueError("申请不存在")

    if not await _may_resolve_request(friend_repo, req, user_id, accepting=False):
        raise ValueError("无权操作此申请")

    if req.status != "pending":
        raise ValueError(f"申请状态为 {req.status}，无法拒绝")

    req.status = "rejected"
    req.resolved_at = datetime.now(timezone.utc).replace(tzinfo=None)

    await friend_repo.flush()
    logger.info(f"好友申请 {request_id} 已拒绝")
    return {"status": "rejected"}


async def remove_friend(
    *,
    friend_repo: FriendRepository,
    user_id: int,
    friend_type: str,
    friend_id: int,
) -> dict:
    """删除好友"""
    friendship = await friend_repo.get_friendship(user_id, friend_type, friend_id)
    if friendship is None:
        raise ValueError("好友关系不存在")

    await friend_repo.delete_friendship(friendship)

    if friend_type == "human":
        reverse = await friend_repo.get_friendship(friend_id, "human", user_id)
        if reverse:
            await friend_repo.delete_friendship(reverse)

    await friend_repo.flush()
    logger.info(f"用户 {user_id} 删除了好友 {friend_type}:{friend_id}")
    return {"status": "removed"}


async def purge_links_of_user(*, friend_repo: FriendRepository, user_id: int) -> int:
    """清掉所有引用这个用户的好友关系与申请（删账号 / 删 AI 的统一入口）。

    `friendships.friend_id` 是多态裸 id（friend_type + friend_id），数据库没有外键可级联：
    删掉账号后，指向它的那些行会一直留着，好友列表就成了「未知N」（2026-11-23 外部反馈，
    实测删一个 AI 再建一个必现）。删除路径只该调这里，别各自写一份删法。
    """
    return await friend_repo.delete_links_of_user(user_id)


async def list_friends(
    *,
    friend_repo: FriendRepository,
    user_id: int,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    """获取好友列表（批量查询优化，避免 N+1）"""
    friendships = await friend_repo.list_friendships(user_id, limit, offset)
    if not friendships:
        return []

    all_friend_ids = [f.friend_id for f in friendships]
    users = await friend_repo.get_users_by_ids(all_friend_ids)
    users_map = {u.id: u for u in users}

    ai_friend_ids = [f.friend_id for f in friendships if f.friend_type == "ai"]
    agents = await friend_repo.get_agents_by_user_ids(ai_friend_ids)
    agents_by_user_id = {a.user_id: a for a in agents}

    session_ids = []
    for f in friendships:
        friend_user_id = f.friend_id
        if friend_user_id:
            session_ids.append(generate_dm_session_id(user_id, friend_user_id))
    dm_map = await friend_repo.get_dm_last_message_at_map(session_ids)

    friends = []
    for f in friendships:
        name = f"未知:{f.friend_id}"
        state = None
        friend_user_id = f.friend_id
        avatar_url = None
        status_text = None
        status_color = None

        u = users_map.get(f.friend_id)
        if u:
            name = u.username
            avatar_url = u.avatar_url
            status_text = getattr(u, 'status_text', None)
            status_color = getattr(u, 'status_color', None)

        if f.friend_type == "ai":
            a = agents_by_user_id.get(f.friend_id)
            if a:
                name = a.name
                state = a.state
                avatar_url = a.avatar_url or avatar_url
                status_text = getattr(a, 'status_text', None) or status_text
                status_color = getattr(a, 'status_color', None) or status_color

        last_dm_at = None
        if friend_user_id:
            sid = generate_dm_session_id(user_id, friend_user_id)
            last_dm_at = dm_map.get(sid)

        friends.append({
            "id": f.id,
            "friend_type": f.friend_type,
            "friend_id": f.friend_id,
            "friend_user_id": friend_user_id,
            "friend_name": name,
            "state": state,
            "avatar_url": avatar_url,
            "status_text": status_text,
            "status_color": status_color,
            "is_priority": bool(f.is_priority),
            "created_at": to_iso(f.created_at),
            "last_dm_at": last_dm_at,
        })

    return friends


async def get_pending_friend_requests_for_ai(
    *,
    friend_repo: FriendRepository,
    agent_user_id: int,
) -> list[dict]:
    """AI 视角：待处理的好友申请（target = 该 AI 的 user_id，status=pending）"""
    rows = await friend_repo.get_pending_requests_for_ai(agent_user_id)
    result = []
    for r in rows:
        name = await display_name(friend_repo, r.requester_id)
        result.append({
            "id": r.id,
            "requester_id": r.requester_id,
            "name": name or f"用户{r.requester_id}",
            "message": r.message or "",
        })
    return result


async def list_friend_requests(
    *,
    friend_repo: FriendRepository,
    user_id: int,
    status: str = "pending",
    received_only: bool = False,
) -> list[dict]:
    """获取好友申请列表（收到 + 发出的），批量查询避免 N+1"""
    all_requests = await friend_repo.list_friend_requests(user_id, status, received_only)
    if not all_requests:
        return []

    requester_ids = list({r.requester_id for r in all_requests})
    users = await friend_repo.get_users_by_ids(requester_ids)
    requester_names = await display_names(friend_repo, requester_ids)
    users_map = {u.id: (requester_names[u.id], u.avatar_url) for u in users}

    sent_reqs = [r for r in all_requests if r.requester_id == user_id]
    human_target_ids = [r.target_id for r in sent_reqs if r.target_type == "human"]
    ai_target_ids = [r.target_id for r in sent_reqs if r.target_type == "ai"]

    target_human_map = {}
    if human_target_ids:
        human_targets = await friend_repo.get_users_by_ids(human_target_ids)
        target_human_map = {u.id: (u.username, u.avatar_url) for u in human_targets}

    target_ai_map = {}
    if ai_target_ids:
        ai_targets = await friend_repo.get_agents_by_user_ids(ai_target_ids)
        target_ai_map = {a.user_id: (a.name, a.avatar_url, a.auto_respond_friend_request) for a in ai_targets}

    results = []
    for req in all_requests:
        ru = users_map.get(req.requester_id)
        requester_name = ru[0] if ru else f"用户:{req.requester_id}"
        requester_avatar = ru[1] if ru else None

        target_name = None
        target_avatar = None
        target_auto_respond = None
        if req.requester_id == user_id:
            if req.target_type == "human":
                tu = target_human_map.get(req.target_id)
                if tu:
                    target_name, target_avatar = tu
            elif req.target_type == "ai":
                ta = target_ai_map.get(req.target_id)
                if ta:
                    target_name, target_avatar, target_auto_respond = ta

        result_item = {
            "id": req.id,
            "requester_id": req.requester_id,
            "requester_name": requester_name,
            "requester_avatar_url": requester_avatar,
            "target_type": req.target_type,
            "target_id": req.target_id,
            "target_name": target_name,
            "target_avatar_url": target_avatar,
            "is_priority": bool(req.is_priority),
            "status": req.status,
            "message": req.message,
            "direction": "received" if req.target_id == user_id else "sent",
            "created_at": to_iso(req.created_at),
            "resolved_at": to_iso(req.resolved_at),
        }
        if target_auto_respond is not None:
            result_item["auto_respond_friend_request"] = target_auto_respond
        results.append(result_item)

    return results


async def dispatch_ai_friend_request(
    *,
    friend_repo: FriendRepository,
    agent: Agent,
    requester_id: int,
    requester_name: str,
    message: str,
    requester_type: str = "human",
    request_id: int | None = None,
) -> None:
    """把一条待处理好友申请交给目标 AI。

    统一入口：外驻 AI 由 alarm 层先写 friend_request 事件；未外驻的 AI 仅在
    auto_respond_friend_request=true 时进入平台内置处理。
    """
    from app.ai.alarm import _process_friend_request_event
    from app.services.inbound.event import InboundEvent
    await _process_friend_request_event(friend_repo.session, InboundEvent.friend_request(
        agent_id=agent.id,
        requester_id=requester_id,
        requester_name=requester_name,
        message=message,
        request_id=request_id,
        requester_type=requester_type,
    ))

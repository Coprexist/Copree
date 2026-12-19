"""
好友系统路由
搜索、好友申请、好友列表管理
"""
import logging
from fastapi import APIRouter, Depends, HTTPException, status, Query
from app.repositories.friend_repo import FriendRepository
from app.schemas.friendship import (
    FriendRequestCreate, FriendRequestResponse, FriendResponse,
)
from app.services.social.friend_service import (
    send_friend_request, accept_friend_request, reject_friend_request,
    remove_friend, list_friends, list_friend_requests,
    notify_friend_request, inject_friend_greeting,
)
from app.utils.auth import get_current_user
from app.routers.deps import get_friend_repo

logger = logging.getLogger(__name__)
router = APIRouter(tags=["好友"])


@router.get("/friends", response_model=list[FriendResponse])
async def list_my_friends(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: dict = Depends(get_current_user),
    friend_repo: FriendRepository = Depends(get_friend_repo),
):
    """获取我的好友列表"""
    friends = await list_friends(
        friend_repo=friend_repo,
        user_id=current_user["user_id"],
        limit=limit,
        offset=offset,
    )
    # 注入在线状态（统一函数）
    from app.services.infrastructure.online_tracker import get_user_online_status
    for f in friends:
        friend_uid = f.get("friend_user_id")
        if friend_uid and f["friend_type"] == "human" and get_user_online_status(friend_uid):
            f["state"] = "active"
    return friends


@router.post("/friends/{friendship_id}/toggle-priority")
async def toggle_friend_priority(
    friendship_id: int,
    current_user: dict = Depends(get_current_user),
    friend_repo: FriendRepository = Depends(get_friend_repo),
):
    """切换特别关心状态"""
    friendship = await friend_repo.get_friendship_by_id(friendship_id, current_user["user_id"])
    if friendship is None:
        raise HTTPException(status_code=404, detail="好友关系不存在")
    friendship.is_priority = not friendship.is_priority
    await friend_repo.flush()
    return {"is_priority": friendship.is_priority}


@router.post("/friends/requests", status_code=status.HTTP_201_CREATED)
async def create_friend_request(
    req: FriendRequestCreate,
    current_user: dict = Depends(get_current_user),
    friend_repo: FriendRepository = Depends(get_friend_repo),
):
    """发送好友申请"""
    try:
        return await send_friend_request(
            friend_repo=friend_repo,
            requester_id=current_user["user_id"],
            target_type=req.target_type,
            target_id=req.target_id,
            message=req.message,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/friends/requests", response_model=list[FriendRequestResponse])
async def list_requests(
    status_filter: str = Query("pending", description="pending | accepted | rejected"),
    received_only: bool = Query(False, description="仅返回收到的申请（用于红点计数）"),
    current_user: dict = Depends(get_current_user),
    friend_repo: FriendRepository = Depends(get_friend_repo),
):
    """获取我的好友申请（默认收到 + 发出，received_only 仅返回收到的）"""
    return await list_friend_requests(
        friend_repo=friend_repo,
        user_id=current_user["user_id"],
        status=status_filter,
        received_only=received_only,
    )


@router.post("/friends/requests/{request_id}/accept")
async def accept_request(
    request_id: int,
    current_user: dict = Depends(get_current_user),
    friend_repo: FriendRepository = Depends(get_friend_repo),
):
    """接受好友申请"""
    try:
        # 先获取请求详情（用于后续 DM 附言注入）
        f_req = await friend_repo.get_friend_request_by_id(request_id)
        req_message = f_req.message if f_req else None
        req_created_at = f_req.created_at if f_req else None
        req_requester_id = f_req.requester_id if f_req else None
        req_target_type = f_req.target_type if f_req else None
        req_target_id = f_req.target_id if f_req else None

        result = await accept_friend_request(
            friend_repo=friend_repo,
            request_id=request_id,
            user_id=current_user["user_id"],
        )

        # 通知发起者：申请已被接受。一并带上私聊会话 id —— 点通知直接进新好友的对话，
        # 而不是又绕回申请列表；会话在这里先建好，下面的附言注入也直接复用它。
        # 会话 id 建失败（对方已注销等）不影响通过本身，退回让前端跳申请列表
        if req_requester_id:
            session_id = None
            try:
                from app.chat.dm import get_or_create_dm_session
                dm = await get_or_create_dm_session(
                    friend_repo.session, current_user["user_id"], req_requester_id,
                )
                session_id = dm["session_id"]
            except Exception as e:
                logger.warning(f"接受好友后建私聊会话失败: {e}")
            await notify_friend_request("request_accepted", {
                "request_id": request_id,
                "accepter_name": current_user.get("username", ""),
                "accepter_id": current_user["user_id"],
                "session_id": session_id,
            }, req_requester_id)

        # 将附言注入 DM 对话（先发对方附言，再发通过通知）
        if req_message and req_requester_id and req_target_type:
            accepter_uid = current_user["user_id"]
            requester_uid = req_requester_id if req_target_type == "human" else req_requester_id
            await inject_friend_greeting(
                friend_repo, requester_uid, accepter_uid,
                req_message, created_at=req_created_at,
                prefix="",
            )
            await inject_friend_greeting(
                friend_repo, accepter_uid, requester_uid,
                "好友申请已通过", created_at=req_created_at,
            )

        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/friends/requests/{request_id}/reject")
async def reject_request(
    request_id: int,
    current_user: dict = Depends(get_current_user),
    friend_repo: FriendRepository = Depends(get_friend_repo),
):
    """拒绝好友申请"""
    try:
        result = await reject_friend_request(
            friend_repo=friend_repo,
            request_id=request_id,
            user_id=current_user["user_id"],
        )
        # 通知发起者：申请已被拒绝
        req = await friend_repo.get_friend_request_by_id(request_id)
        if req:
            await notify_friend_request("request_rejected", {
                "request_id": request_id,
                "rejecter_name": current_user.get("username", ""),
            }, req.requester_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.delete("/friends/{friend_type}/{friend_id}")
async def delete_friend(
    friend_type: str,
    friend_id: int,
    current_user: dict = Depends(get_current_user),
    friend_repo: FriendRepository = Depends(get_friend_repo),
):
    """删除好友"""
    if friend_type not in ("human", "ai"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="无效的好友类型")
    try:
        return await remove_friend(
            friend_repo=friend_repo,
            user_id=current_user["user_id"],
            friend_type=friend_type,
            friend_id=friend_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))



# ⚠️ 旧版 POST /dm/{friend_type}/{friend_id} 已移除（v0.1.1 统一 ID 后不再使用）。
# 移除原因：该路由与 dm.py 的 POST /dm/{session_id}/dnd 冲突——
#   FastAPI 将 "dnd" 当作 friend_id 的 int 参数解析，导致 422 错误。
# 私信请使用 POST /dm/{target_user_id}（见 dm.py）。
# 新增 /dm/ 子路由时注意：friends.router 先于 dm.router 注册，任何模糊匹配都会优先命中 friends 的路由。

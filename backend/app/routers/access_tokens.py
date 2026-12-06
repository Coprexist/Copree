"""访问令牌：确认票据、列表、撤销（个人令牌与设备码随后接入同一套依赖）。

外部路径是 `/api/tokens/*`，nginx 会把 `/api` 前缀剥掉，所以这里的装饰器写
`/tokens/*`——写成 `/api/tokens` 会变成 `/api/api/tokens`，而且不报错，只是 404。

写操作按同一套流程走：`require_confirm_ticket(purpose)` 校验
`X-Confirm-Ticket`，票据由 `POST /tokens/reauth` 用密码换取。
"""
from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.services.access_tokens import confirm as confirm_ticket
from app.services.access_tokens import service as token_service
from app.services.agent_endpoint.connections import endpoint_connections
from app.utils.auth import get_current_user, verify_password
from app.utils.rate_limit import FailureGuard, SlidingWindow

logger = logging.getLogger(__name__)

router = APIRouter(tags=["访问令牌"])

# 两档都要：单点频率管「手滑连点」，连续失败管「猜密码」——它们的口径不一样
_REAUTH_WINDOW = SlidingWindow(limit=5, window=60.0)
_REAUTH_FAILURES = FailureGuard(threshold=10, lock_seconds=900.0)


class ReauthBody(BaseModel):
    """换确认票据的请求体。"""

    password: str = Field(..., min_length=1, max_length=256, description="当前账号的密码")
    purpose: Literal["token_write", "device_approve"] = Field(
        ...,
        description="票据用途：token_write=令牌增删改，device_approve=设备码确认页",
    )


def require_confirm_ticket(purpose: str):
    """依赖工厂：要求请求带一张用途匹配的确认票据。

    同时钉死「只认登录态」——个人令牌（auth_type=token）再换一张票也不能做令牌管理，
    否则泄漏一把只读令牌就够自己签出一把全权令牌。
    """

    async def _dependency(
        x_confirm_ticket: str | None = Header(default=None, alias="X-Confirm-Ticket"),
        current_user: dict = Depends(get_current_user),
    ) -> dict:
        if current_user.get("auth_type") != "login":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="该操作只允许登录态",
            )
        user_id = confirm_ticket.read(x_confirm_ticket, purpose=purpose)
        if user_id is None or user_id != int(current_user["user_id"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "confirm_required", "message": "需要重新输入密码确认"},
            )
        return current_user

    return _dependency


@router.post("/tokens/reauth")
async def reauth(
    body: ReauthBody,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """用密码换一张 5 分钟的确认票据。

    票据只存前端内存、用完即弃；它能做的也只有 `purpose` 那一类写操作。
    """
    if current_user.get("auth_type") != "login":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="确认票据只能由登录态换取",
        )

    user_id = int(current_user["user_id"])
    locked = _REAUTH_FAILURES.retry_after(str(user_id))
    if locked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"密码错误次数过多，请 {locked} 秒后再试",
            headers={"Retry-After": str(locked)},
        )
    wait = _REAUTH_WINDOW.hit(str(user_id))
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"操作过于频繁，请 {wait} 秒后再试",
            headers={"Retry-After": str(wait)},
        )

    user = await db.get(User, user_id)
    # 用户不存在与密码不对回同一个响应：区分开等于给攻击者一个枚举账号的探针
    if user is None or not verify_password(body.password, user.password_hash):
        lock = _REAUTH_FAILURES.record(str(user_id))
        if lock:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"密码错误次数过多，请 {lock} 秒后再试",
                headers={"Retry-After": str(lock)},
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="密码不正确",
        )

    _REAUTH_FAILURES.clear(str(user_id))
    return {
        "confirm_ticket": confirm_ticket.issue(user_id=user_id, purpose=body.purpose),
        "expires_in": confirm_ticket.TTL_SECONDS,
    }

@router.get("/tokens")
async def list_tokens(
    type: Literal["all", "endpoint", "user"] = Query(
        default="all", description="只看某一类；默认两类混排"),
    # 参数名不能叫 status：那会遮蔽 fastapi.status 模块，函数体里的
    # status.HTTP_422_UNPROCESSABLE_ENTITY 会变成 None 的属性访问（已踩过一次）
    status_filter: Literal["active", "revoked", "expired"] | None = Query(
        default=None, alias="status", description="按状态过滤；不传 = 全部"),
    limit: int = Query(default=50, ge=1, le=100, description="每页条数"),
    cursor: str | None = Query(default=None, description="上一页的 next_cursor"),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """这两类令牌混排，按创建时间倒序。

    只认登录态：令牌列表会暴露「你名下所有令牌的前缀与作用域」，对一把只读令牌来说
    信息量过大，也让令牌具备自我侦察能力。
    """
    if current_user.get("auth_type") != "login":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="令牌列表只允许登录态查看",
        )
    try:
        items, next_cursor = await token_service.list_tokens(
            db,
            user_id=int(current_user["user_id"]),
            kind=type,
            status=status_filter,
            limit=limit,
            cursor=cursor,
        )
    except token_service.BadCursor as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="分页游标无效",
        ) from exc
    return {"tokens": items, "next_cursor": next_cursor}


@router.delete("/tokens/endpoint/{endpoint_id}")
async def revoke_endpoint_token(
    endpoint_id: int,
    current_user: dict = Depends(require_confirm_ticket("token_write")),
    db: AsyncSession = Depends(get_db),
):
    """撤销一把外驻令牌，并主动断开它的响铃长连接。

    路径里带 `endpoint` 而不是只给 id：外驻与个人令牌的自增 id 会撞，类型必须由
    路径决定，不能靠调用方「记得传对 type」。
    """
    revoked = await token_service.revoke_endpoint_for_user(
        db, user_id=int(current_user["user_id"]), endpoint_id=endpoint_id)
    if not revoked:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="没有这把令牌，或它不属于你",
        )
    closed = await endpoint_connections.close(endpoint_id)
    return {"revoked": True, "connections_closed": closed}

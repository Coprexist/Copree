"""令牌列表与撤销：两类令牌读成同一种形状。

列表的排序键固定为 `(created_at DESC, type, id DESC)`，游标就是上一页最后一条的
这个键——按位置翻页容易在「刚创建了一把」时重出一条，按键翻页不会。

为什么在内存里排序：每个用户的令牌数天然有限（外驻按「一个 AI 一把」算，个人令牌
是手工建的），两张表各取全量再合并是最直白的正确解；真到需要分表分页时再换成
UNION + keyset，接口形状不变。
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.agent_endpoint import AgentEndpoint
from app.models.user_token import UserToken
from app.services.access_tokens import cursor as cursor_codec
from app.utils.pure.timeutil import as_utc, to_epoch, to_iso, utc_now

STATUS_ACTIVE = "active"
STATUS_REVOKED = "revoked"
STATUS_EXPIRED = "expired"

TYPES = ("endpoint", "user")
STATUSES = (STATUS_ACTIVE, STATUS_REVOKED, STATUS_EXPIRED)


class BadCursor(ValueError):
    """游标解析失败——路由层转 422。"""


def _status(revoked_at, expires_at) -> str:
    if revoked_at is not None:
        return STATUS_REVOKED
    if expires_at is not None and as_utc(expires_at) <= as_utc(utc_now()):
        return STATUS_EXPIRED
    return STATUS_ACTIVE


def _endpoint_view(endpoint: AgentEndpoint, agent: Agent) -> dict:
    return {
        "type": "endpoint",
        "id": endpoint.id,
        "name": endpoint.name,
        "prefix": endpoint.token_prefix,
        "agent": {"id": agent.id, "name": agent.name},
        # 外驻的权限由协议族与 tool_scope 决定，没有 scope 列表，显式给 null
        "scopes": None,
        "last_used_at": to_iso(endpoint.last_seen_at),
        "expires_at": None,
        "status": _status(endpoint.revoked_at, None),
        "created_at": to_iso(endpoint.created_at),
        "revoked_at": to_iso(endpoint.revoked_at),
        "_epoch": to_epoch(endpoint.created_at) or 0,
    }


def _user_view(token: UserToken) -> dict:
    return {
        "type": "user",
        "id": token.id,
        "name": token.name,
        "prefix": token.token_prefix,
        "agent": None,
        "scopes": list(token.scopes or []),
        "last_used_at": to_iso(token.last_used_at),
        "expires_at": to_iso(token.expires_at),
        "status": _status(token.revoked_at, token.expires_at),
        "created_at": to_iso(token.created_at),
        "revoked_at": to_iso(token.revoked_at),
        "_epoch": to_epoch(token.created_at) or 0,
    }


def _sort_key(item: dict) -> tuple[int, str, int]:
    return item["_epoch"], item["type"], item["id"]


async def _collect(db: AsyncSession, *, user_id: int, kind: str) -> list[dict]:
    rows: list[dict] = []
    if kind in ("all", "endpoint"):
        result = await db.execute(
            select(AgentEndpoint, Agent)
            .join(Agent, Agent.id == AgentEndpoint.agent_id)
            .where(Agent.owner_id == user_id)
        )
        rows.extend(_endpoint_view(endpoint, agent) for endpoint, agent in result.all())
    if kind in ("all", "user"):
        result = await db.execute(select(UserToken).where(UserToken.user_id == user_id))
        rows.extend(_user_view(token) for token in result.scalars().all())
    return rows


async def list_tokens(
    db: AsyncSession,
    *,
    user_id: int,
    kind: str = "all",
    status: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> tuple[list[dict], str | None]:
    """返回这一页与下一页游标（None = 没有下一页）。"""
    rows = await _collect(db, user_id=user_id, kind=kind)
    if status:
        rows = [row for row in rows if row["status"] == status]
    rows.sort(key=_sort_key, reverse=True)

    if cursor:
        decoded = cursor_codec.decode(cursor)
        if decoded is None:
            raise BadCursor(cursor)
        rows = [row for row in rows if _sort_key(row) < decoded]

    page = rows[:limit]
    next_cursor = None
    if len(rows) > limit and page:
        last = page[-1]
        next_cursor = cursor_codec.encode(
            created_at_epoch=last["_epoch"], kind=last["type"], item_id=last["id"])
    return [
        {key: value for key, value in row.items() if not key.startswith("_")}
        for row in page
    ], next_cursor


async def revoke_endpoint_for_user(
    db: AsyncSession, *, user_id: int, endpoint_id: int
) -> bool:
    """软撤销一把外驻令牌：只认「这个用户名下的 AI 的」那一行，别的回 False。

    不删行：撤销记录要回答「谁在什么时候接过这个 AI」（agent_endpoints 的文件头）。
    幂等：已撤销的再撤一次仍返回 True。
    """
    result = await db.execute(
        select(AgentEndpoint)
        .join(Agent, Agent.id == AgentEndpoint.agent_id)
        .where(Agent.owner_id == user_id, AgentEndpoint.id == endpoint_id)
    )
    endpoint = result.scalar_one_or_none()
    if endpoint is None:
        return False
    if endpoint.revoked_at is None:
        endpoint.revoked_at = utc_now()
        await db.commit()
    return True

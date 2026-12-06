"""外驻接入点的认证部件 —— 不是路由模块，是协议族共用的两把钥匙。

工具面（/agent-endpoint/mcp）、状态回传、资料读写、分片上传是同一族接口，认同一把
Bearer：外驻令牌。令牌换成 HTTP 主体的规则只写一份 —— 否则每加一条路径就要再抄一遍
校验，抄漏一次就是一条没有门的旁路。

本模块没有 router，routers/ 的自动发现会跳过它（只会 import 一次）。
"""
from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.agent_endpoint import service as endpoint_service


def bearer_token(authorization: str | None) -> str | None:
    """从 `Authorization: Bearer <token>` 里取出令牌；形态不对就当没有。"""
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


async def endpoint_from_request(db: AsyncSession, authorization: str | None):
    """认证一次外驻请求。失败抛 401：这里还没进协议层，没有 JSON-RPC 的错误结构可回。"""
    endpoint = await endpoint_service.authenticate(db, bearer_token(authorization))
    if endpoint is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="外驻令牌无效或已撤销。到 AI 详情的「外驻」页确认它仍在生效；撤销了就重新创建。",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return endpoint


async def user_from_bearer(db: AsyncSession, authorization: str | None) -> dict:
    """浏览器登录态（JWT）。外驻运行时不走这里——它用自己的令牌，见 connect-token。"""
    from app.utils.auth import decode_access_token

    raw = bearer_token(authorization)
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少凭据：带外驻令牌（Bearer）或登录态调用。",
            headers={"WWW-Authenticate": "Bearer"},
        )
    result = decode_access_token(raw)
    if result.is_err() or not (result.ok or {}).get("user_id"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="凭据无效或已过期。外驻令牌与登录态都不匹配。",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {"user_id": int(result.ok["user_id"])}

"""外驻的分片上传入口 —— 与 /uploads 同一份落盘实现，认证面不同。

为什么不直接复用 /uploads：那条通道认浏览器登录态（JWT），主体是「这个人」；外驻手里
只有自己的令牌，它代表的是「这只 AI」。两种主体混进同一条路由，每加一个用途都要再想
一次「这次是谁」，而出错的代价是把一个人的上传认给另一个人。

落盘、聚合、过期清理都在 services/upload_chunks（同一个实现，只有一条通道）。这里只
做三件事：认证、把归属记成 owner_id、在 meta 里写下「哪个接入点开的单」—— 认领时据此
拒绝跨 AI 认领（同一个主人名下的两只 AI 也不该互相顶替）。

两种形态与 /uploads 完全一致，客户端按大小自适应：
- 小文件 POST /agent-endpoint/uploads/direct，一次到齐；
- 大文件 init → 逐片 PUT → complete。
图片与其它文件走同一条路：头像就是「传完之后认领成头像」的一次正常上传，不另开直传。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.agent import Agent
from app.routers import agent_endpoint_auth as endpoint_auth
from app.routers.uploads import http_error
from app.services import upload_chunks

router = APIRouter(tags=["外部 AI 接入点"])


class UploadCreateRequest(BaseModel):
    """开一个上传会话：size 是客户端声明的总字节数（算片数、提前拦超限）。"""

    filename: str = Field(..., max_length=200)
    size: int = Field(..., ge=0)
    purpose: str = Field(
        default="endpoint_upload", max_length=64,
        description="用途标记，随 meta 存下；头像用 avatar，消息附件用 attachment",
    )


async def _owner_id(db: AsyncSession, endpoint) -> int:
    """这份上传算在谁头上：AI 的主人。配额的账单与「我的文件」都按人算。

    不用 agent.user_id（AI 的虚拟账号）：那是社交身份，文件空间与配额从来挂在人身上；
    两者的分工见 models/agent.py 模块注释。
    """
    agent = await db.get(Agent, endpoint.agent_id)
    if agent is None or agent.owner_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="这个外驻关联的 AI 已不存在")
    return int(agent.owner_id)


def _extra(endpoint) -> dict:
    """写进 meta 的额外归属：来源与开单的接入点。"""
    return {"origin": "endpoint", "endpoint_id": endpoint.id}


@router.post("/agent-endpoint/uploads")
async def create_upload(
    req: UploadCreateRequest,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """开一个上传会话，返回 upload_id、单片大小与两个上限（总上限 / 直传上限）。"""
    endpoint = await endpoint_auth.endpoint_from_request(db, authorization)
    owner_id = await _owner_id(db, endpoint)
    try:
        return upload_chunks.create(
            user_id=owner_id,
            filename=req.filename.strip() or "上传文件",
            size=req.size,
            purpose=req.purpose,
            extra=_extra(endpoint),
        )
    except (upload_chunks.UploadError, ValueError) as exc:
        raise http_error(exc)


@router.post("/agent-endpoint/uploads/direct")
async def direct_upload(
    request: Request,
    filename: str = "",
    purpose: str = "endpoint_upload",
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """小文件一次到齐：body 就是原始字节，返回与 complete 相同的形状。

    参数走 query 不走 JSON —— body 已经被文件内容占满了。
    """
    endpoint = await endpoint_auth.endpoint_from_request(db, authorization)
    owner_id = await _owner_id(db, endpoint)

    from app.services import upload_policy

    # 先看 Content-Length：超了连读都不读（读进来再拒等于自己吃下这次传输）
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > upload_policy.DIRECT_MAX_BYTES:
        raise http_error(upload_chunks.UploadTooLarge(
            f"单次直传不能超过 {upload_policy.DIRECT_MAX_BYTES // (1024 * 1024)}MB，请改用分片上传"))
    data = await request.body()
    try:
        return upload_chunks.direct(
            user_id=owner_id,
            filename=filename.strip() or "上传文件",
            purpose=purpose,
            data=data,
            extra=_extra(endpoint),
        )
    except (upload_chunks.UploadError, ValueError) as exc:
        raise http_error(exc)


@router.put("/agent-endpoint/uploads/{upload_id}/chunks/{index}")
async def put_chunk(
    upload_id: str,
    index: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """写一个分片（原始字节）。乱序、重传同一片都允许，complete 时按序号拼。"""
    endpoint = await endpoint_auth.endpoint_from_request(db, authorization)
    owner_id = await _owner_id(db, endpoint)

    from app.services import upload_policy

    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > upload_policy.CHUNK_SIZE:
        raise http_error(upload_chunks.UploadTooLarge(
            f"单片不能超过 {upload_policy.CHUNK_SIZE // (1024 * 1024)}MB"))
    data = await request.body()
    try:
        return upload_chunks.append_chunk(upload_id, owner_id, index, data)
    except (upload_chunks.UploadError, ValueError) as exc:
        raise http_error(exc)


@router.post("/agent-endpoint/uploads/{upload_id}/complete")
async def complete_upload(
    upload_id: str,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """分片到齐后校验并聚合成 {upload_id}.bin；重复调用幂等，同时返回存档的 sha256。"""
    endpoint = await endpoint_auth.endpoint_from_request(db, authorization)
    owner_id = await _owner_id(db, endpoint)
    try:
        return upload_chunks.complete(upload_id, owner_id)
    except (upload_chunks.UploadError, ValueError) as exc:
        raise http_error(exc)


@router.delete("/agent-endpoint/uploads/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_upload(
    upload_id: str,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """取消上传：删掉临时目录。已完成的一并作废（放弃这次上传）。"""
    endpoint = await endpoint_auth.endpoint_from_request(db, authorization)
    owner_id = await _owner_id(db, endpoint)
    try:
        upload_chunks.delete(upload_id, owner_id)
    except (upload_chunks.UploadError, ValueError) as exc:
        raise http_error(exc)

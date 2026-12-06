"""
分片上传通道 —— 平台级的「大文件先拼好，再交给业务方」入口。

为什么是平台件而不是导入的私产：一次请求的请求体受浏览器内存、反向代理体积上限、
后端进程内存三层约束，这三层随部署而变。任何收文件的地方都会撞上同一堵墙，所以
通道只认「上传 id + 分片」，不认识业务；聚合好的文件由业务方凭 upload_id 取走。

两种形态按大小自适应（契约见 docs/dev/upload_chunks.md）：
- 小文件（≤ DIRECT_MAX_BYTES）走 POST /uploads/direct，一次请求到齐；
- 大文件走 init → 逐片 PUT → complete，单片大小由后端给。

旧路径 /imports/uploads 保留为别名（见 routers/imports.py），下一个版本周期删掉。
落盘与生命周期见 services/upload_chunks.py。
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.services import upload_chunks, upload_policy
from app.utils.auth import get_current_user

router = APIRouter(prefix="/uploads", tags=["分片上传"])


class UploadCreateRequest(BaseModel):
    """开一个上传会话：size 是客户端声明的总字节数（算片数、提前拦超限）。"""

    filename: str = Field(..., max_length=200)
    size: int = Field(..., ge=0)
    purpose: str = Field("chat_import", max_length=64)


def http_error(exc: Exception) -> HTTPException:
    """业务错误 → HTTP。状态码只在这里定义：落盘层不 import fastapi，测试也就直接测得到它。

    公开（无下划线）是因为外驻的分片入口（routers/agent_endpoint_uploads.py）也要用
    同一张映射表：认证面不同、落盘与错误语义必须一致，否则同一个超限在两条路上报
    出两个状态码，客户端要多写一个分支去猜。
    """
    if isinstance(exc, upload_chunks.UploadNotFound):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, upload_chunks.UploadForbidden):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, upload_chunks.UploadTooLarge):
        return HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc))
    if isinstance(exc, upload_chunks.UploadConflict):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("")
async def create_upload(
    req: UploadCreateRequest,
    current_user: dict = Depends(get_current_user),
):
    """开一个上传会话，返回 upload_id、单片大小与两个上限（总上限 / 直传上限）。"""
    try:
        return upload_chunks.create(
            user_id=int(current_user["user_id"]),
            filename=req.filename.strip() or "上传文件",
            size=req.size,
            purpose=req.purpose,
        )
    except (upload_chunks.UploadError, ValueError) as e:
        raise http_error(e)


@router.post("/direct")
async def direct_upload(
    request: Request,
    filename: str = "",
    purpose: str = "chat_import",
    current_user: dict = Depends(get_current_user),
):
    """小文件一次到齐：body 就是原始字节，返回与 complete 相同的形状。

    参数走 query 不走 JSON body——body 已经被文件内容占满了。
    """
    # 先看 Content-Length：超了就一片也别读（读进来再拒等于自己吃下这次传输）
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > upload_policy.DIRECT_MAX_BYTES:
        raise http_error(upload_chunks.UploadTooLarge(
            f"单次直传不能超过 {upload_policy.DIRECT_MAX_BYTES // (1024 * 1024)}MB，请改用分片上传"))
    data = await request.body()
    try:
        return upload_chunks.direct(
            user_id=int(current_user["user_id"]),
            filename=filename.strip() or "上传文件",
            purpose=purpose,
            data=data,
        )
    except (upload_chunks.UploadError, ValueError) as e:
        raise http_error(e)


@router.put("/{upload_id}/chunks/{index}")
async def put_chunk(
    upload_id: str,
    index: int,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """写一个分片（原始字节）。乱序、重传同一片都允许，complete 时按序号拼。"""
    # 先看 Content-Length：超过一片就别读进内存了。没带长度头的客户端仍由落盘层再判一次
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > upload_policy.CHUNK_SIZE:
        raise http_error(upload_chunks.UploadTooLarge(
            f"单片不能超过 {upload_policy.CHUNK_SIZE // (1024 * 1024)}MB"))
    data = await request.body()
    try:
        return upload_chunks.append_chunk(
            upload_id, int(current_user["user_id"]), index, data)
    except (upload_chunks.UploadError, ValueError) as e:
        raise http_error(e)


@router.post("/{upload_id}/complete")
async def complete_upload(
    upload_id: str,
    current_user: dict = Depends(get_current_user),
):
    """分片到齐后校验并聚合成 {upload_id}.bin；重复调用幂等，同时返回存档的 sha256。"""
    try:
        return upload_chunks.complete(upload_id, int(current_user["user_id"]))
    except (upload_chunks.UploadError, ValueError) as e:
        raise http_error(e)


@router.delete("/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_upload(
    upload_id: str,
    current_user: dict = Depends(get_current_user),
):
    """取消上传：删掉临时目录。已完成的也一并作废（用户放弃这次上传）。"""
    try:
        upload_chunks.delete(upload_id, int(current_user["user_id"]))
    except (upload_chunks.UploadError, ValueError) as e:
        raise http_error(e)

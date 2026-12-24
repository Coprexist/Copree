"""附件访问服务：按查看者解析附件，并复用正文读取与渲染实现。

平台内工具按当前会话的可见消息校验归属。外驻工具按该 AI 可读的消息附件校验，
只接受 `file_id` 定位附件，不接受缺少会话上下文的 `message_id` 与 `indexes`。

解析成功后，正文读取由 `attachment_read.read_attachment_payload` 执行，渲染由
`document_render.attachment_render_payload` 执行。工具层只负责构造查看者并转换返回形状。
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.content.attachment_read import pick_attachment, read_attachment_payload
from app.services.content.attachment_source import (
    attachment_in_conversation,
    message_attachments,
)
from app.services.content.document_render import (
    DocumentRenderError,
    attachment_render_payload,
)
from app.services.content.file_service import attachment_snapshot, check_file_access


@dataclass(frozen=True)
class AttachmentViewer:
    """一次附件读取请求的查看者与会话范围。"""

    agent_id: int
    group_id: int | None = None
    session_id: str | None = None
    external: bool = False

    @classmethod
    def from_tool_context(
        cls, agent_id: int, group_id: int | None, context: dict | None,
    ) -> "AttachmentViewer":
        """从工具上下文取会话范围；外驻调用在上下文中带 `external=True`。"""
        ctx = context or {}
        return cls(
            agent_id=agent_id,
            group_id=group_id,
            session_id=ctx.get("session_id"),
            external=bool(ctx.get("external")),
        )


async def resolve_attachment(
    db: AsyncSession,
    viewer: AttachmentViewer,
    *,
    file_id=None,
    message_id=None,
    indexes=None,
) -> tuple[dict | None, str | None]:
    """按查看者解析一条消息附件快照；失败返回 (None, 错误文案)。"""
    if viewer.external:
        if message_id is not None or indexes is not None:
            return None, "外驻按 file_id 定位附件；message_id 与 indexes 只在平台会话内可用"
        if file_id is None or file_id == "":
            return None, "外驻读取附件需要 file_id"
        try:
            fid = int(file_id)
        except (TypeError, ValueError):
            return None, "file_id 必须是整数"
        metadata = await check_file_access(db, fid, "ai", viewer.agent_id, "read")
        if metadata is None:
            return None, "找不到这个附件：它不在你可访问的消息附件里"
        return attachment_snapshot(metadata), None

    if file_id:
        att = await attachment_in_conversation(
            db, group_id=viewer.group_id, session_id=viewer.session_id, file_id=file_id,
        )
        if att is None:
            return None, "找不到这个附件：它不在当前会话的可见消息里"
        return att, None

    try:
        attachments = await message_attachments(
            db, group_id=viewer.group_id, session_id=viewer.session_id,
            message_id=message_id,
        )
    except (TypeError, ValueError):
        return None, "message_id 必须是整数"
    att, err = pick_attachment(attachments, indexes=indexes, message_id=message_id)
    if err:
        return None, err
    return att, None


async def read_attachment_for_viewer(
    db: AsyncSession,
    viewer: AttachmentViewer,
    *,
    args: dict,
    data_dir: str | None = None,
) -> tuple[dict | None, str | None]:
    """按查看者读取附件正文并按行分页；返回 (结果字段, 错误文案)。"""
    args = args or {}
    if args.get("file_id"):
        att, err = await resolve_attachment(db, viewer, file_id=args.get("file_id"))
    else:
        att, err = await resolve_attachment(
            db, viewer, message_id=args.get("message_id"), indexes=args.get("indexes"),
        )
    if err:
        return None, err
    return await read_attachment_payload(db, att, args=args, data_dir=data_dir)


async def render_attachment_for_viewer(
    db: AsyncSession,
    viewer: AttachmentViewer,
    *,
    args: dict,
    data_dir: str | None = None,
) -> tuple[dict | None, str | None]:
    """按查看者渲染附件原图、文档页图或内嵌图片；返回 (工具结果, 错误文案)。"""
    args = args or {}
    if args.get("file_id"):
        att, err = await resolve_attachment(db, viewer, file_id=args.get("file_id"))
    else:
        att, err = await resolve_attachment(
            db, viewer, message_id=args.get("message_id"), indexes=args.get("indexes"),
        )
    if err:
        return None, err
    try:
        payload = await attachment_render_payload(
            db, att, pages=args.get("pages"), images=args.get("images"),
            data_dir=data_dir,
        )
    except DocumentRenderError as e:
        return None, str(e)
    return payload, None

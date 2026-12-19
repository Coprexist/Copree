"""attachment_read — 读取当前世界会话消息附件的正文（文本与 Word/PPT/Excel/PDF 文档）。

会话边界由当前轮次的 ``session_id``（turn_state）限定：只能读取本世界当前会话
可见消息里的附件；file_id 最准，也可以按 message_id + indexes 取。
"""
from __future__ import annotations

from sqlalchemy import select

from app.services.content.attachment_read import (
    READ_PARAMETERS,
    pick_attachment,
    read_attachment_payload,
)
from app.tools.world.base import WorldToolContext, WorldToolPlugin


def _session_cond(model, session_id: str | None):
    return model.session_id.is_(None) if session_id is None else model.session_id == session_id


async def _find_by_file_id(db, world_id: int, session_id: str | None, fid: int) -> dict | None:
    from app.models.world import WorldChatMessage
    from app.utils.multimodal import file_id_of, is_file_attachment

    rows = (await db.execute(
        select(WorldChatMessage.attachments).where(
            WorldChatMessage.world_id == world_id,
            _session_cond(WorldChatMessage, session_id),
            WorldChatMessage.attachments.is_not(None),
        ).order_by(WorldChatMessage.id.desc())
    )).all()
    for (atts,) in rows:
        if not isinstance(atts, list):
            continue
        for att in atts:
            if is_file_attachment(att) and file_id_of(att) == fid:
                return att
    return None


async def _load_message(db, world_id: int, session_id: str | None, message_id: int):
    from app.models.world import WorldChatMessage

    return (await db.execute(
        select(WorldChatMessage).where(
            WorldChatMessage.id == int(message_id),
            WorldChatMessage.world_id == world_id,
            _session_cond(WorldChatMessage, session_id),
        )
    )).scalar_one_or_none()


class AttachmentRead(WorldToolPlugin):
    name = "attachment_read"
    label = "读附件"
    segment = "file"
    description = (
        "读取当前世界会话消息附件的正文（文本文件与 Word / PowerPoint / Excel / PDF 文档）。"
        "历史消息里的附件显示为 `- 文件 名字（大小）〔file_id=N〕`，下方带文档索引与摘要；"
        "读取完整正文或后续内容时使用本工具按 file_id 分页读取（file_id 必须属于当前世界会话的可见消息），"
        "查看页面截图或内嵌图片用 attachment_render；"
        "也可以给 message_id + indexes 按消息里的编号取。"
        "返回按行切片：start_line（从 1 起，默认 1）、end_line（包含，默认读到末尾）；"
        "根据 total_lines 与 end_line 判断是否继续读取。"
    )
    parameters = READ_PARAMETERS
    required = []

    async def execute(self, ctx: WorldToolContext) -> dict:
        from app.config import settings

        args = ctx.args or {}
        state = ctx.turn_state or {}
        if "session_id" not in state:
            return {"success": False,
                    "error": "无法确定当前会话：attachment_read 仅在世界对话轮次中可用"}
        session_id = state["session_id"]
        db = ctx.world_repo.session
        world_id = int(ctx.world.id)

        att = None
        if args.get("file_id"):
            try:
                fid = int(args["file_id"])
            except (TypeError, ValueError):
                return {"success": False, "error": "file_id 必须是整数"}
            att = await _find_by_file_id(db, world_id, session_id, fid)
            if att is None:
                return {"success": False,
                        "error": "找不到这个附件：它不在当前世界会话的可见消息里"}
        else:
            message_id = args.get("message_id")
            try:
                row = (
                    await _load_message(db, world_id, session_id, message_id)
                    if message_id else None
                )
            except (TypeError, ValueError):
                return {"success": False, "error": "message_id 必须是整数"}
            attachments = (
                row.attachments
                if row is not None and isinstance(row.attachments, list) else []
            )
            att, err = pick_attachment(
                attachments, indexes=args.get("indexes"), message_id=message_id,
                empty_message="请指定 file_id，或指定当前会话的 message_id",
            )
            if err:
                return {"success": False, "error": err}

        payload, err = await read_attachment_payload(
            db, att, args=args, data_dir=settings.data_dir,
        )
        if err:
            return {"success": False, "error": err}
        return {"success": True, **payload}

    def summary(self, result: dict) -> str:
        if result.get("success"):
            content = result.get("content") or ""
            parts = [
                f"第{result.get('start_line')}-{result.get('end_line')}行",
                f"共{result.get('total_lines')}行",
                f"{len(content)}字符",
            ]
            if result.get("truncated"):
                parts.append("已截断")
            return f"已读取 {result.get('name')}（{'，'.join(parts)}）"
        return f"读取失败：{result.get('error', '未知错误')}"

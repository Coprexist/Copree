"""attachment_render 工具 — 查看当前会话文档的整页截图或内嵌图片。

只要文字时用 attachment_read；本工具用于版式、图表、扫描件与图片内容。
归属边界与 attachment_read 相同：file_id 必须出现在当前会话的可见消息里。
"""
from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.content.attachment_read import pick_attachment
from app.tools.base import ToolPlugin, ToolRegistry

logger = logging.getLogger(__name__)

RENDER_PARAMETERS = {
    "file_id": {"type": "integer",
                "description": "附件 id（上下文附件段里的 〔file_id=N〕）"},
    "message_id": {"type": "integer",
                   "description": "可选：当前会话的消息 id；配合 indexes 取该消息里的附件"},
    "indexes": {"type": "array", "items": {"type": "integer"},
                "description": "可选：消息里的附件编号（1 起，与附件段一致）"},
    "pages": {"type": "string",
              "description": "要渲染的页码：如 \"1\"、\"1-3\"、\"1,3\"（从 1 起）"},
    "images": {"type": "array", "items": {"type": "string"},
               "description": "要查看的内嵌图片 id，如 [\"img_1\"]"},
}


class AttachmentRender(ToolPlugin):
    name = "attachment_render"
    description = (
        "查看当前会话消息附件的页面截图或内嵌图片（Word / PowerPoint / Excel / PDF；"
        "旧格式需要已安装文档处理组件）。文档的索引摘要里有图片 id（img_1 等）与读取提示。"
        "参数：file_id 或 message_id + indexes 定位附件；pages 渲染整页截图（如 \"1\"、\"1-3\"）；"
        "images 查看内嵌图片（如 [\"img_1\"]）；两者都不传时只返回页数与图片清单。"
        "一次最多返回 4 张图片，超出时请分批指定。只要文字内容时用 attachment_read，"
        "不要用本工具消耗视觉 token。图片会作为附图发送给模型；当前模型不支持图片时返回文字说明。"
    )
    segment = "file_operations"
    parameters = RENDER_PARAMETERS
    required = []
    states = ["active", "dnd"]
    admin_description = "查看消息附件的页面截图或内嵌图片（Word、PPT、Excel、PDF），可指定页或图片 id。"
    trigger_condition = "需要查看文档版式、图表、扫描件或内嵌图片时"

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        from app.config import settings
        from app.services.content.attachment_source import (
            attachment_in_conversation, message_attachments,
        )
        from app.services.content.document_render import (
            DocumentRenderError, attachment_render_payload,
        )

        args = arguments or {}
        session_id = (context or {}).get("session_id")
        if args.get("file_id"):
            att = await attachment_in_conversation(
                db, group_id=group_id, session_id=session_id, file_id=args.get("file_id"),
            )
            if att is None:
                return {"error": True, "message": "找不到这个附件：它不在当前会话的可见消息里"}
        else:
            message_id = args.get("message_id")
            try:
                attachments = await message_attachments(
                    db, group_id=group_id, session_id=session_id, message_id=message_id,
                )
            except (TypeError, ValueError):
                return {"error": True, "message": "message_id 必须是整数"}
            att, err = pick_attachment(
                attachments, indexes=args.get("indexes"), message_id=message_id,
            )
            if err:
                return {"error": True, "message": err}

        try:
            payload = await attachment_render_payload(
                db, att, pages=args.get("pages"), images=args.get("images"),
                data_dir=settings.data_dir,
            )
        except DocumentRenderError as e:
            return {"error": True, "message": str(e)}
        return payload


ToolRegistry.register(AttachmentRender)

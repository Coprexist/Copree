"""attachment_read 工具 — 按需分页读取当前会话消息附件的正文。

与 file_read 的分工：file_read 读取 AI 自己文件空间里的文件；本工具读取消息附件
（文本类与 Word / PowerPoint / Excel / PDF 文档），无需先调用 file_fetch。
归属边界：file_id 必须出现在当前会话（群聊 group_id 或私信 session_id）的可见消息里。
"""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.content.attachment_read import (
    READ_PARAMETERS,
    pick_attachment,
    read_attachment_payload,
)
from app.tools.base import ToolPlugin, ToolRegistry

logger = logging.getLogger(__name__)


class AttachmentRead(ToolPlugin):
    name = "attachment_read"
    description = (
        "读取当前会话消息附件的正文（文本文件与 Word / PowerPoint / Excel / PDF 文档）。"
        "上下文里的附件段形如 `- 文件 报告.docx（13.9 KB）〔file_id=613〕`，下方带文档索引与摘要；"
        "读取完整正文或后续内容时使用本工具按 file_id 分页读取；查看页面截图或内嵌图片用 attachment_render。"
        "file_id 必须属于当前会话的可见消息；也可以给 message_id + indexes 按消息里的编号取"
        "（编号与附件段一致，从 1 起）。返回按行切片：start_line（从 1 起，默认 1）、"
        "end_line（包含，默认读到末尾）；根据 total_lines 与 end_line 判断是否继续读取。"
        "保留或转发文件使用 file_fetch / send_file。"
    )
    segment = "file_operations"
    parameters = READ_PARAMETERS
    required = []
    states = ["active", "dnd"]
    admin_description = "读取当前会话消息附件的正文（文本、Word、PPT、Excel、PDF），支持按行分页。"
    trigger_condition = "AI 需要读取消息附件里的完整正文时"

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        from app.config import settings
        from app.services.content.attachment_source import (
            attachment_in_conversation, message_attachments,
        )

        args = arguments or {}
        session_id = (context or {}).get("session_id")
        att = None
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

        payload, err = await read_attachment_payload(
            db, att, args=args, data_dir=settings.data_dir,
        )
        if err:
            return {"error": True, "message": err}
        return {"success": True, **payload}


ToolRegistry.register(AttachmentRead)

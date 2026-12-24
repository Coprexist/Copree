"""attachment_read 工具：按需分页读取消息附件的正文。

与 file_read 的分工：file_read 读取 AI 自己文件空间里的文件；本工具读取消息附件
（文本类与 Word / PowerPoint / Excel / PDF 文档），无需先调用 file_fetch。
归属边界：平台内按当前会话（群聊 group_id 或私信 session_id）校验；外驻按该 AI
可访问的消息附件校验，并且只用 file_id 定位。
"""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.content.attachment_read import READ_PARAMETERS
from app.tools.base import ToolPlugin, ToolRegistry

logger = logging.getLogger(__name__)


class AttachmentRead(ToolPlugin):
    name = "attachment_read"
    description = (
        "读取消息附件的正文（文本文件与 Word / PowerPoint / Excel / PDF 文档）。"
        "上下文里的附件段形如 `- 文件 报告.docx（13.9 KB）〔file_id=613〕`，下方带文档索引与摘要；"
        "读取完整正文或后续内容时使用本工具按 file_id 分页读取；查看图片原图、页面截图或内嵌图片用 attachment_render。"
        "平台内调用按当前会话校验归属；外驻调用按该 AI 可访问的消息附件校验，只用 file_id 定位。"
        "平台内也可以给 message_id + indexes 按消息里的编号取（编号与附件段一致，从 1 起）。"
        "返回按行切片：start_line（从 1 起，默认 1）、end_line（包含，默认读到末尾）；"
        "根据 total_lines 与 end_line 判断是否继续读取。保留或转发文件使用 file_fetch / send_file。"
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
        from app.services.content.attachment_access import (
            AttachmentViewer, read_attachment_for_viewer,
        )

        viewer = AttachmentViewer.from_tool_context(agent_id, group_id, context)
        payload, err = await read_attachment_for_viewer(
            db, viewer, args=arguments or {}, data_dir=settings.data_dir,
        )
        if err:
            return {"error": True, "message": err}
        return {"success": True, **payload}


ToolRegistry.register(AttachmentRead)

"""attachment_render 工具：查看消息附件的图片，或文档的整页截图与内嵌图片。

只要文字时用 attachment_read；本工具用于图片原图、版式、图表、扫描件与文档内嵌图片。
归属边界与 attachment_read 相同：平台内按当前会话校验；外驻按该 AI 可访问的
消息附件校验，并且只用 file_id 定位。
"""
from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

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
        "查看消息附件的图片内容：图片附件返回原图，文档返回整页截图或内嵌图片"
        "（Word / PowerPoint / Excel / PDF；旧格式需要已安装文档处理组件）。"
        "文档的索引摘要里有图片 id（img_1 等）与读取提示。"
        "参数：file_id 或 message_id + indexes 定位附件；图片附件不传 pages 与 images 即返回原图；"
        "文档用 pages 渲染整页截图（如 \"1\"、\"1-3\"），用 images 查看内嵌图片（如 [\"img_1\"]），"
        "两者都不传时只返回页数与图片清单。一次最多返回 4 张图片，超出时请分批指定。"
        "只要文字内容时用 attachment_read，不要用本工具消耗视觉 token。"
        "图片会作为附图发送给模型；当前模型不支持图片时返回文字说明。"
        "平台内调用按当前会话校验归属；外驻调用按该 AI 可访问的消息附件校验，只用 file_id 定位。"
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
        from app.services.content.attachment_access import (
            AttachmentViewer, render_attachment_for_viewer,
        )

        viewer = AttachmentViewer.from_tool_context(agent_id, group_id, context)
        payload, err = await render_attachment_for_viewer(
            db, viewer, args=arguments or {}, data_dir=settings.data_dir,
        )
        if err:
            return {"error": True, "message": err}
        return payload


ToolRegistry.register(AttachmentRender)

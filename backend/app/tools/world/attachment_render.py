"""attachment_render — 查看当前世界会话消息附件的页面截图或内嵌图片。

会话边界由当前轮次的 ``session_id``（turn_state）限定；参数与主站 attachment_render 一致。
"""
from __future__ import annotations

from app.services.content.attachment_read import pick_attachment
from app.tools.world.attachment_read import _find_by_file_id, _load_message
from app.tools.world.base import WorldToolContext, WorldToolPlugin
from app.tools.file_operations.attachment_render import RENDER_PARAMETERS


class AttachmentRender(WorldToolPlugin):
    name = "attachment_render"
    label = "看文档图"
    segment = "file"
    description = (
        "查看当前世界会话消息附件的页面截图或内嵌图片（Word / PowerPoint / Excel / PDF；"
        "旧格式需要已安装文档处理组件）。文档索引摘要里有图片 id（img_1 等）与读取提示。"
        "参数：file_id，或 message_id + indexes 定位附件；pages 渲染整页截图（如 \"1\"、\"1-3\"）；"
        "images 查看内嵌图片（如 [\"img_1\"]）；两者都不传时只返回页数与图片清单。"
        "一次最多返回 4 张图片。只要文字内容时用 attachment_read。图片会作为附图发送给模型。"
    )
    parameters = RENDER_PARAMETERS
    required = []

    async def execute(self, ctx: WorldToolContext) -> dict:
        from app.config import settings
        from app.services.content.document_render import (
            DocumentRenderError, attachment_render_payload,
        )

        args = ctx.args or {}
        state = ctx.turn_state or {}
        if "session_id" not in state:
            return {"success": False,
                    "error": "无法确定当前会话：attachment_render 仅在世界对话轮次中可用"}
        session_id = state["session_id"]
        db = ctx.world_repo.session
        world_id = int(ctx.world.id)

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

        try:
            payload = await attachment_render_payload(
                db, att, pages=args.get("pages"), images=args.get("images"),
                data_dir=settings.data_dir,
            )
        except DocumentRenderError as e:
            return {"success": False, "error": str(e)}
        return payload

    def summary(self, result: dict) -> str:
        if not result.get("success"):
            return f"查看失败：{result.get('error', '未知错误')}"
        name = result.get("name") or "文档"
        ids = result.get("image_ids") or []
        kind = result.get("kind")
        if kind == "info":
            return f"查看 {name}：共 {result.get('page_count') or '?'} 页，图片 {len(ids)} 张"
        return f"已查看 {name}：{'、'.join(ids)}"

"""attachment_read 工具 — 按需分页读当前会话消息附件的正文。

与 file_read 的分工：file_read 读 AI 自己文件空间里的文件；本工具读消息里的附件
（文本类与 Word / PowerPoint / Excel / PDF 文档），不需要先 file_fetch。
归属边界：file_id 必须出现在当前会话（群聊 group_id 或私信 session_id）的可见消息里。
"""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.tools.base import ToolPlugin, ToolRegistry

logger = logging.getLogger(__name__)


class AttachmentRead(ToolPlugin):
    name = "attachment_read"
    description = (
        "读取当前会话消息里附件的正文（文本文件与 Word / PowerPoint / Excel / PDF 文档）。"
        "上下文里的附件段形如 `- 文件 报告.docx（13.9 KB）〔file_id=613〕`，最新消息只内联了前 3000 字；"
        "要读完整正文或长文档的后续内容时用本工具按 file_id 分页读取。"
        "file_id 最准，且必须属于当前会话的可见消息；也可以给 message_id + indexes 按消息里的编号取"
        "（编号与附件段一致，1 起）。返回按行切片：start_line（1 起，默认 1）、end_line（包含，默认读到末尾）；"
        "根据 total_lines 与 end_line 判断是否继续读。只是留下或转发文件用 file_fetch / send_file。"
    )
    segment = "file_operations"
    parameters = {
        "file_id": {"type": "integer", "description": "附件 id（上下文附件段里的 〔file_id=N〕）"},
        "message_id": {"type": "integer", "description": "可选：当前会话的消息 id；配合 indexes 取该消息里的附件"},
        "indexes": {"type": "array", "items": {"type": "integer"},
                    "description": "可选：消息里的附件编号（1 起，与附件段一致）"},
        "start_line": {"type": "integer", "description": "起始行号（1 起，默认 1）", "default": 1},
        "end_line": {"type": "integer", "description": "结束行号（包含；默认 -1 读到末尾）", "default": -1},
    }
    required = []
    states = ["active", "dnd"]
    admin_description = "读取当前会话消息附件的正文（文本、Word、PPT、Excel、PDF），支持按行分页。"
    trigger_condition = "AI 需要读取消息附件里的完整正文时"

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        from app.config import settings
        from app.services.content.attachment_content import attachment_body
        from app.services.content.attachment_source import (
            attachment_in_conversation, message_attachments, select_for_fetch,
        )
        from app.utils.multimodal import file_id_of, is_file_attachment
        from app.utils.pure.pagination import paginate_text, parse_line_range

        args = arguments or {}
        session_id = (context or {}).get("session_id")
        try:
            start_line, end_line = parse_line_range(args)
        except (TypeError, ValueError):
            return {"error": True, "message": "start_line / end_line 必须是整数"}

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
            selection = select_for_fetch(attachments, indexes=args.get("indexes"))
            if selection.missing_indexes:
                missing = "、".join(str(n) for n in selection.missing_indexes)
                have = "、".join(str(n) for n in selection.available_indexes) or "无"
                return {"error": True,
                        "message": f"消息里没有第 {missing} 个附件；可读的编号是：{have}"}
            if selection.is_empty:
                if message_id:
                    return {"error": True,
                            "message": f"消息 {int(message_id)} 不存在、不属于当前会话或没有附件"}
                return {"error": True, "message": "当前会话里没有可读的附件消息"}
            if len(selection.file_ids) > 1:
                have = "、".join(str(n) for n in selection.available_indexes)
                if args.get("indexes"):
                    msg = f"一次只能读取一个附件；请只指定一个 index（可读编号：{have}）"
                else:
                    msg = (f"这条消息有 {len(selection.file_ids)} 个附件，"
                           f"请用 indexes 指定要读第几个（可读编号：{have}）")
                return {"error": True, "message": msg}
            target_fid = selection.file_ids[0]
            att = next(
                (a for a in attachments
                 if is_file_attachment(a) and file_id_of(a) == target_fid),
                None,
            )
            if att is None:
                return {"error": True, "message": "找不到这个附件：它不在当前会话的可见消息里"}

        name = str(att.get("name") or att.get("path") or "附件")
        try:
            body = await attachment_body(db, att, data_dir=settings.data_dir)
        except ValueError as e:
            return {"error": True, "message": f"{name}：无法读取正文（{e}）"}

        page = paginate_text(body, start_line=start_line, end_line=end_line)
        result = {
            "success": True,
            "file_id": file_id_of(att),
            "name": name,
            "content": page["content"],
            "total_lines": page["total_lines"],
            "start_line": page["start_line"],
            "end_line": page["end_line"],
            "truncated": page["truncated"],
        }
        if page["truncated"]:
            result["note"] = (
                f"本次返回达到字符上限，可继续用 start_line={page['end_line'] + 1} 读取后续行"
            )
        elif page["content"] and page["end_line"] < page["total_lines"]:
            result["note"] = f"还有后续行，可用 start_line={page['end_line'] + 1} 继续读"
        return result


ToolRegistry.register(AttachmentRead)

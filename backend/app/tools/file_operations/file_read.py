"""
file_read 工具 — AI 读取自己的文件
"""
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from app.tools.base import ToolPlugin, ToolRegistry

logger = logging.getLogger(__name__)


class FileRead(ToolPlugin):
    name = "file_read"
    description = ("读取自己文件空间中的一个文件。文本文件返回原文；"
                   "Word / PowerPoint / Excel / PDF 文档返回抽取的正文文本；"
                   "支持按行分页：start_line（1 起，默认 1）、end_line（包含，默认 -1 读到末尾）；"
                   "不按字符数截断。"
                   "路径相对你的文件空间根（开头的 / 同义）；此空间即 run_script 的工作目录，两边文件同一。")
    segment = "file_operations"
    parameters = {
        "path": {"type": "string", "description": "要读取的文件路径（相对于你的文件空间根目录）"},
        "start_line": {"type": "integer", "description": "起始行号（从 1 开始，不传则从第 1 行开始）", "default": 1},
        "end_line": {"type": "integer", "description": "结束行号（包含此行，不传则读到末尾）", "default": -1},
    }
    required = ["path"]
    states = ["active", "dnd"]
    admin_description = ("读取自己的文件内容，含 Word / PPT / Excel / PDF 文档。"
                         "AI 查看工作笔记、代码、数据或其他持久化资料时调用。")
    trigger_condition = "AI 需要读取文件或文档内容时"

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        from app.services.content.file_service import ai_read_file
        from app.utils.pure.pagination import paginate_text, parse_line_range

        path = arguments.get("path", "")
        try:
            start_line, end_line = parse_line_range(arguments)
        except (TypeError, ValueError):
            return {"error": True, "message": "start_line / end_line 必须是整数"}
        try:
            content = await ai_read_file(db, agent_id, path)
        except ValueError as e:
            return {"error": True, "message": str(e)}
        except Exception as e:
            logger.error(f"file_read 失败: {e}", exc_info=True)
            return {"error": True, "message": f"读取失败：{e}"}
        page = paginate_text(
            content, start_line=start_line, end_line=end_line, max_chars=None,
        )
        return {
            "success": True,
            "path": path,
            "content": page["content"],
            "total_lines": page["total_lines"],
            "start_line": page["start_line"],
            "end_line": page["end_line"],
            "truncated": page["truncated"],
        }


ToolRegistry.register(FileRead)

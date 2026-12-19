"""
expand_message 工具 — AI 展开被折叠的消息完整内容
"""
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from app.tools.base import ToolPlugin, ToolRegistry

logger = logging.getLogger(__name__)


class ExpandMessage(ToolPlugin):
    name = "expand_message"
    description = (
        "展开被折叠的群聊消息完整内容。群聊消息超过一定长度会被折成"
        "「前 75% + …（中间省略 N 字）… + 后 25%」并带 [展开 id=N] 标记。"
        "**在引用、反驳或否认自己/别人说过某句话之前，只要看到这个标记就必须先展开核对**"
        "（只看折叠后的正文很容易漏掉中间那段，而那段往往就是要紧的结论）。"
        "可一次展开多条。消息带附件时会连**附件编号**一起展开（形如 `- 图片〔file_id=617〕`）"
        "——历史里较早的图片段没有编号时，展开那条消息取编号，可直接填进 `send_file` 的 `file_ids`；"
        "文本文件与 Word / PPT / Excel / PDF 文档还会附上索引与摘要（不内联全文；"
        "读取全文用 attachment_read，查看页图或内嵌图片用 attachment_render；文档无法读取时返回具体原因）。"
        "展开的内容不计入上下文限制，会追加在当前消息末尾。"
    )
    segment = "chat_social"
    parameters = {
        "group_id": {"type": "integer", "description": "目标群聊 ID"},
        "msg_ids": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "要展开的消息 ID 列表",
        },
    }
    required = ["group_id", "msg_ids"]
    states = ["active", "dnd"]

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        from app.models.message import Message
        from sqlalchemy import select

        target_group = arguments.get("group_id", group_id)
        msg_ids = arguments["msg_ids"]

        if not msg_ids:
            return {"error": True, "message": "请指定要展开的消息 ID"}

        from app.config import settings
        from app.services.content.attachment_detail import attachment_index_blocks
        from app.utils.multimodal import attachment_segments
        from app.utils.pure.message_block import render_segments

        from app.utils.pure.history import revoked_text

        result = await db.execute(
            select(Message.id, Message.content, Message.attachments, Message.revoked_at)
            .where(Message.id.in_(msg_ids), Message.group_id == target_group)
        )
        rows = {r[0]: r for r in result.all()}

        from app.utils.message_serializer import mention_names
        from app.utils.text import render_mention_with_names

        mentioned = await mention_names(db, [row[1] or "" for row in rows.values()])
        expanded = {}
        inlined = 0
        for mid in msg_ids:
            row = rows.get(mid)
            if not row:
                expanded[str(mid)] = f"[消息 {mid} 不存在或不属于此群]"
                continue
            # 撤回后的原文只留在库里（审计与排障），任何渲染都不再显示——展开也算渲染。
            # 漏了这一处，AI 就能用 expand_message 拿到一条它不该再看见的话。
            if row[3] is not None:
                expanded[str(mid)] = revoked_text()
                continue
            content = render_mention_with_names(row[1] or "", mentioned)
            # 附件按段铺（与账本同一份写法）：展开出来的内容也是给 AI 读的，
            # 两处各写一种，就会"历史里是段行、展开后变成一行标记"
            lines = render_segments(attachment_segments(row[2]))
            if lines:
                segment_block = "\n".join(lines)
                content = f"{content}\n{segment_block}" if content else segment_block
            # 文本与文档附件附索引摘要（不内联全文）；一次最多两份，避免展开多条撑爆回复
            if inlined < 2:
                block = await attachment_index_blocks(
                    db, row[2], data_dir=settings.data_dir,
                )
                if block:
                    content = f"{content}\n\n{block}" if content else block
                    inlined += 1
            expanded[str(mid)] = content

        return {"success": True, "expanded": expanded}


ToolRegistry.register(ExpandMessage)

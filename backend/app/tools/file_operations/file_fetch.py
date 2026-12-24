"""
file_fetch 工具 — 把别人发来的附件收进自己的文件空间

编排层：哪条消息算数、编号怎么算在 services/content/attachment_source，
收取与归属在 services/content/file_service.ai_fetch_attachment。
这里只做三件事：把参数翻成一次选区、逐个收、拼回执。
"""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.tools.base import ToolPlugin, ToolRegistry

logger = logging.getLogger(__name__)


class FileFetch(ToolPlugin):
    name = "file_fetch"
    description = (
        "把别人发给你的文件（消息附件）收进你自己的文件空间。群聊与私信都能收，任何文件类型都能收"
        "（图片、文档、音频……）。"
        "**首选 file_ids**：上下文里每个附件段后面都写着 〔file_id=N〕，那个 N 就是这里要的数"
        "（附件段形如 - 图片 1〔file_id=613〕，就填 file_ids=[613]）。它全局唯一，"
        "跨群、跨私信都认，不会认错。"
        "message_id 只用来收**当前会话里某条消息**的全部附件，消息 id 见 header 的 〔msg_id=N〕；"
        "群聊与私信的 msg_id 是两套独立编号，拿别的会话的号来这里查会落到另一条消息上——"
        "所以跨会话要收的东西，用它的 file_id，不要用 msg_id。"
        "一条消息带多个附件时还可以按编号挑（- 图片 2 就是 indexes=[2]），可一次给多个。"
        "不传参数 = 收最近一条带附件的消息，这是兜底、最容易收错（可能收到你自己刚发出去的那张）；"
        "拿不准就先读上下文里的 〔file_id=N〕。"
        "收进来之后就能用 file_read / file_share 正常使用它。"
        "**转给别人不用先收**：send_file 的 file_ids 直接填附件段里的 〔file_id=N〕 就能发出去。"
        "只是看一眼也不用收——当轮消息的图片和文本内容平台已经放进上下文了（历史里只剩图片段）；"
        "收是为了留下、读取或二次加工（改内容、当自己的文件长期持有）。"
    )
    segment = "file_operations"
    parameters = {
        "file_ids": {"type": "array", "items": {"type": "integer"},
                     "description": "要收的附件 id，就是附件段后面的 〔file_id=N〕，"
                                    "可一次给多个（如 [613, 614]）。最准的一路，跨群/跨私信都认。"},
        "message_id": {"type": "integer",
                       "description": "按消息收：**当前会话里**这条消息的全部附件，消息 id 见 "
                                      "header 的 〔msg_id=N〕。不给则取最近一条带附件的消息。"},
        "indexes": {"type": "array", "items": {"type": "integer"},
                    "description": "按编号收：当前这条（或 message_id 指定的）消息里第几个附件"
                                   "（1 起，如 [1, 3]）。与 file_ids 二选一。"},
    }
    required = []
    states = ["active", "dnd"]
    admin_description = "把收到的附件（图片/文档）收进自己的文件空间，一次可收多个；之后可读取、编辑或长期持有。"
    trigger_condition = "AI 想留下或再使用别人发来的附件时"

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        from app.services.content.attachment_source import (
            message_attachments, select_for_fetch,
        )
        from app.services.content.file_service import ai_fetch_attachment

        arguments = arguments or {}
        if arguments.get("file_ids") and arguments.get("indexes"):
            return {"error": True,
                    "message": "file_ids 与 indexes 二选一：前者按 id，后者按消息里的编号。"}
        if context.get("external") and not arguments.get("file_ids"):
            return {"error": True,
                    "message": "外驻收附件时使用 file_ids；message_id 与 indexes 只在平台会话内可用。"}

        message_id = arguments.get("message_id")
        attachments = await message_attachments(
            db, group_id=group_id, session_id=context.get("session_id"),
            message_id=message_id,
        )
        selection = select_for_fetch(
            attachments,
            file_ids=arguments.get("file_ids"),
            indexes=arguments.get("indexes"),
        )
        if selection.missing_indexes:
            have = "、".join(str(n) for n in selection.available_indexes) or "无"
            missing = "、".join(str(n) for n in selection.missing_indexes)
            where = f"消息 {int(message_id)} " if message_id else "最近这条带附件的消息 "
            return {"error": True, "message": (
                f"{where}没有第 {missing} 个附件；可收的编号是：{have}"
            )}
        if selection.is_empty:
            # 三种空不是一回事：指定了消息却没附件 / 最近那条里的附件都收不了 / 压根没有带附件的消息
            if message_id:
                why = f"消息 {int(message_id)} 里没有可收的附件"
            elif attachments:
                why = "最近这条带附件的消息里没有可收的附件"
            else:
                why = "当前会话里还没有带附件的消息可以收"
            return {"error": True, "message": why}

        fetched: list[dict] = []
        failed: list[dict] = []
        for file_id in selection.file_ids:
            try:
                fetched.append(await ai_fetch_attachment(db, agent_id, file_id))
            except ValueError as e:
                failed.append({"file_id": file_id, "message": str(e)})
            except Exception as e:  # noqa: BLE001 —— 一份失败不拖累其余，如实回给模型
                logger.error(f"file_fetch 失败（file_id={file_id}）: {e}", exc_info=True)
                failed.append({"file_id": file_id, "message": f"收文件失败：{e}"})

        if not fetched:
            return {"error": True, "message": failed[0]["message"] if failed else "没有可收的附件"}

        result: dict = {"success": True, "count": len(fetched), "fetched": fetched}
        if failed:
            result["failed"] = failed
        return result


ToolRegistry.register(FileFetch)

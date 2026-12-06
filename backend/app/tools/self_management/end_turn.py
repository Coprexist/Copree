"""
end_turn 工具 — 结束本轮（轮末结算）：本轮到此为止，并交代思考留不留。

设计见 docs/dev/conversation_history.md §5：
- 语义是通用的"结束本轮 + 结算"，"把发言权交还给对方"只是群聊/私信场景下的效果；
- `keep_thinking`：本轮思考原文要不要留给后面的自己（默认 false = 不保留，省 token）；
- `key_note`：要留给后面自己的关键信息（为什么这么定、结论、下一步）；
- 两个参数都省着走默认，兜底逻辑在平台侧（永不空：正文本身就是"干了什么"）。
"""
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from app.tools.base import ToolPlugin, ToolRegistry

logger = logging.getLogger(__name__)


class EndTurn(ToolPlugin):
    name = "end_turn"
    description = (
        "结束本轮（轮末结算）：本轮至此结束，不再触发后续 API，同时声明思考是否保留与本轮动作摘要。\n"
        "群聊与私信中，其效果为交还发言权；任务型对话中，即本轮收尾。\n"
        "参数均可省略，省略时按「不保留」处理：\n"
        "- keep_thinking：本轮思考是否留存（true=留存，后续轮次可见；false/省略=思考与工具过程均不留存）；\n"
        "- key_note：本轮做了什么——一两句写清动作、结论与下一步。\n"
        "  该字段写入两处：同段对话的下一轮交接，以及跨场景经历（其他会话中的同一 AI 可据此召回）。\n"
        "  因此，他人姓名与隐私、金额、群内私事不写入本字段：此类内容改用 store_memory 记录，\n"
        "  并以 session_foci / semantic_foci 锚定可见范围；本字段仅保留指向该记录的说明。\n"
        "  约定暗号、口令与内部称谓不受此限，应写入本字段——其用途即在场景间传递。\n"
        "  记录动作与结果（改动位置、排除项、续接点）优于概括性描述。\n"
        "不保留时，仅保留已发正文、key_note 与未完成事项；平台另附一条概要（本轮调用过的工具与结果）。"
        "细节需写入 key_note，否则后续排查只能回翻文件。\n"
        "选用 true 的情形：仍有内容未表达完，但需暂时收尾（等待回复、等待工具结果、被打断）。\n"
        "边界：思考仅在当前上下文内有效，不跨状态传递；其他群、私信与世界会话均不可见。"
    )
    segment = "self_management"
    parameters = {
        "keep_thinking": {"type": "boolean", "nullable": True,
                          "description": "本轮思考是否留存于当前上下文（默认 false：节省 token）"},
        "key_note": {"type": "string", "nullable": True,
                     "description": "本轮动作摘要（动作 / 结论 / 下一步），同时写入跨场景经历；"
                                    "他人隐私与群内私事应先记入 store_memory 并在此注明其位置"},
    }
    required = []
    states = ["active", "dnd", "inactive"]
    admin_description = "结束本轮（轮末结算）：终止后续 API 触发，并记录本轮的思考保留决定与关键信息。"
    trigger_condition = "AI 认为本轮已可收尾时"

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        keep = bool(arguments.get("keep_thinking"))
        key_note = (arguments.get("key_note") or "").strip()
        return {
            "success": True,
            "end_turn": True,
            "keep_thinking": keep,
            "key_note": key_note,
            "message": "已结束本轮回复" + ("（思考保留）" if keep else ""),
        }


ToolRegistry.register(EndTurn)

"""remove_group_member 工具 — 把某个成员移出本群（群主/管理员，且通道侧有管理权限时才出现）

为什么这个工具要声明 requires：它执行的是**改外部世界状态**的动作，通道侧没权限时注定失败。
模型看见工具就会规划它，给一个注定失败的入口等于替它许下空头承诺——所以在名单里就消失，
而不是"给了再在执行时报错"（见 docs/dev/channel_capability.md §5.1）。
"""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.plugin.channel import CAP_CHANNEL_MANAGE
from app.tools.base import ToolPlugin

logger = logging.getLogger(__name__)


class RemoveGroupMember(ToolPlugin):
    name = "remove_group_member"
    description = (
        "把一个成员移出本群（仅群主/管理员）。"
        "如果这个人在对应的外部群里，会**先在外部群移出，成功后才移出站内**；"
        "外部侧没权限或失败时整体失败、站内成员保持不动。"
        "踢不了群主，管理员之间也不能互相踢。"
    )
    segment = "chat_social"
    parameters = {
        "member_id": {
            "type": "integer",
            "description": "要移出的成员 ID（群成员列表里那个人类成员的 id）",
        },
        "reason": {
            "type": "string",
            "description": "一句话原因，写进日志与群事件（可选）",
        },
    }
    required = ["member_id"]
    requires = frozenset({CAP_CHANNEL_MANAGE})
    states = ["active"]
    admin_description = "把成员移出本群：先在通道侧（QQ 群）移出，成功后再移出站内。"
    trigger_condition = "群主/管理员需要移除成员时"
    usage_notes = [(300, "先确认要移出的是谁：ID 来自群成员列表，不要凭名字猜。")]

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        if group_id is None:
            return {"error": True, "message": "只能在群聊里使用"}
        from app.chat import gm

        try:
            member_id = int(arguments["member_id"])
        except (KeyError, TypeError, ValueError):
            return {"error": True, "message": "member_id 必须是整数"}

        operator_id = await gm.ai_sender_id(db, agent_id)
        try:
            await gm.remove_member(
                db, group_id,
                operator_id=operator_id,
                target_type="human",
                target_id=member_id,
                operator_type="ai",
            )
        except ValueError as e:
            # 授权、目标、通道权限的拒绝都是 ValueError：原话回给 AI，它才能准确转述
            return {"error": True, "message": str(e)}

        reason = str(arguments.get("reason") or "").strip()
        logger.info("AI %s 把成员 %s 移出群 %s（原因：%s）",
                    agent_id, member_id, group_id, reason or "未说明")
        return {"ok": True, "message": f"已把成员 {member_id} 移出本群。"}

"""
cross_post 工具 — AI 跨对话发消息（群↔群、群↔私信、私信↔私信）
"""
import logging
from sqlalchemy import select as sa_select
from sqlalchemy.ext.asyncio import AsyncSession
from app.tools.base import ToolPlugin, ToolRegistry

logger = logging.getLogger(__name__)


class CrossPost(ToolPlugin):
    name = "cross_post"
    description = "跨对话发消息——把你在一个群聊/私信里知道的信息，带到另一个群聊/私信里去。你的记忆是跨对话共享的，这个工具让你能主动传递信息。使用场景：群A讨论了一个结论，你觉得群B也需要知道→ cross_post(source_type='group', source_id=群A的ID, target_type='group', target_id=群B的ID, content='之前在群A我们讨论过…')。也可在群聊和私信之间互相传递。"
    segment = "chat_social"
    parameters = {
        "source_type": {
            "type": "string", "enum": ["group", "dm"],
            "description": "来源对话类型：group（群聊）或 dm（私信）",
        },
        "source_id": {
            "type": "integer",
            "description": "来源对话 ID（group_id 或 session 内部 id）",
        },
        "target_type": {
            "type": "string", "enum": ["group", "dm"],
            "description": "目标对话类型：group（群聊）或 dm（私信）",
        },
        "target_id": {
            "type": "integer",
            "description": "目标对话 ID（group_id 或 dm_sessions.id）",
        },
        "content": {
            "type": "string",
            "description": "要在目标对话中发送的内容。系统会自动加上「跨群引用」标记和来源名称。",
        },
    }
    required = ["source_type", "source_id", "target_type", "target_id", "content"]
    states = ["active", "dnd"]
    admin_description = "跨群转发消息到其他群聊。AI 判断某条消息对其他群有价值时自动调用。"
    trigger_condition = "消息对其他群有价值时"

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        from app.models.agent import Agent as AgentModel

        source_type = arguments["source_type"]
        source_id = arguments["source_id"]
        target_type = arguments["target_type"]
        target_id = arguments["target_id"]
        content = arguments["content"]

        agent_result = await db.execute(sa_select(AgentModel).where(AgentModel.id == agent_id))
        agent = agent_result.scalar_one_or_none()
        if agent is None:
            return {"error": True, "message": "AI 不存在"}
        if agent.user_id is None:
            return {"error": True, "message": "AI 尚未初始化统一 ID"}

        source_name = f"#{source_id}"
        try:
            if source_type == "group":
                from app.models.group import Group as GroupModel
                g_result = await db.execute(sa_select(GroupModel).where(GroupModel.id == source_id))
                g = g_result.scalar_one_or_none()
                if g:
                    source_name = g.name
            else:
                from app.models.dm import DMSession
                dm_result = await db.execute(sa_select(DMSession).where(DMSession.id == source_id))
                dm = dm_result.scalar_one_or_none()
                if dm:
                    source_name = f"私信会话#{dm.session_id}"
        except Exception:
            pass

        full_content = f"📢 **跨对话引用**（来自「{source_name}」）\n\n{content}"

        # 目标地址：群直接是群号；私信参数给的是 dm_sessions.id（内部主键），
        # 而消息要的是 session_id（"小id_大id"），这里换一次
        from app.chat.send import Actor, Address, IntakeRejected, SendRequest, accept, deliver

        try:
            if target_type == "group":
                address = Address.group(int(target_id))
            else:
                from app.models.dm import DMSession
                dm_result = await db.execute(sa_select(DMSession).where(DMSession.id == target_id))
                dm_session = dm_result.scalar_one_or_none()
                if dm_session is None:
                    return {"error": True, "message": f"私信会话 #{target_id} 不存在"}
                address = Address.dm(dm_session.session_id)

            # 资格（在不在群 / 是不是会话参与者）由受理层判，工具不再各查一遍
            envelope = await accept(db, SendRequest(
                address=address,
                sender=Actor.ai(int(agent_id)),
                origin=self.outbound_origin(context, self.name),
                content=full_content,
                sender_name=agent.name,
            ))
            delivered = await deliver(db, [envelope], manager=context.get("manager"))
        except IntakeRejected as e:
            return {"error": True, "message": e.message}
        except Exception as e:
            logger.error(f"cross_post 失败 (agent={agent_id}): {e}", exc_info=True)
            return {"error": True, "message": f"跨对话发消息失败: {e}"}

        if target_type == "group":
            return {"success": True, "message_id": delivered[0].message_id,
                    "target_type": "group", "target_id": target_id}
        return {"success": True, "message_id": delivered[0].message_id,
                "target_type": "dm", "session_id": delivered[0].envelope.request.address.id}


ToolRegistry.register(CrossPost)

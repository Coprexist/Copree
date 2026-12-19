"""
send_gm（群聊消息）工具 — AI 在群聊中发送消息
"""
import asyncio
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.inbound.event import InboundEvent
from app.tools.base import ToolPlugin, ToolRegistry
from app.utils.text import COLOR_SYNTAX_HINT

logger = logging.getLogger(__name__)


class SendGm(ToolPlugin):
    name = "send_gm"
    description = "在群聊中发送消息（Group Message）。仅用于群聊！私信请用 send_dm。要 @ 谁就在正文里写 <@!对方的id>（id 见每条消息说话人后面的「（id=N）」，人和 AI 都能 @），被 @ 的 AI 一定会注意到你的消息。@all 或 @ai 可以通知所有 AI。"
    segment = "chat_social"
    parameters = {
        "group_id": {"type": "integer", "description": "目标群聊 ID"},
        "content": {"type": "string", "description": f"消息内容（支持 Markdown + 彩色文字）。{COLOR_SYNTAX_HINT}"},
        "reply_to": {"type": "integer", "nullable": True, "description": "要引用（回复）的那条消息的 ID（可选）。注意：每条消息块 header 里的 〔msg_id=N〕 是给你读的标记，回复某条消息请用这个参数，不要把它抄进正文。"},
    }
    required = ["group_id", "content"]
    states = ["active"]
    admin_description = "在群聊中发送消息。AI 决定回复、主动发言或回应@时自动调用。消息内容支持文字和附件引用。"
    trigger_condition = "AI 决定回复或主动发言时"

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        from app.chat.send import Actor, Address, IntakeRejected, SendRequest, accept, deliver

        target_group = int(arguments.get("group_id", group_id))
        content = arguments["content"]
        reply_to = arguments.get("reply_to")

        # 只构造请求：地址、身份、正文。落库、取时间、广播都在受理/投递两层
        try:
            envelope = await accept(db, SendRequest(
                address=Address.group(target_group),
                sender=Actor.ai(int(agent_id)),
                origin=self.outbound_origin(context, self.name),
                content=content,
                reply_to=reply_to,
                sender_name=context.get("agent_name"),
            ))
        except IntakeRejected as e:
            return {"error": True, "message": e.message}

        try:
            delivered = await deliver(db, [envelope], manager=context.get("manager"))
        except Exception as e:
            return {"error": True, "message": f"消息发不出去：{e}"}
        message_id = delivered[0].message_id

        # 推入消息队列，触发其他 AI 回复。
        # 这**不是**投递的职责，也不属于受理：入站的 wake_group_ai 明确只认人类消息
        # （避免 AI 自问自答），AI 之间的接话靠工具这条链续，所以它留在工具里，
        # 排在投递之后（见 docs/dev/outbound.md §6.4 的口径说明）。
        from app.ai.response_worker import message_queue
        next_depth = context.get("chain_depth", 0) + 1
        try:
            message_queue.put_nowait(InboundEvent.message(
                group_id=target_group,
                message_id=message_id,
                content=content,
                sender_type="ai",
                sender_id=envelope.sender_id,  # v2.0.0: 统一用 user_id
                sender_name=context.get("agent_name") or "",
                chain_depth=next_depth,
            ))
        except asyncio.QueueFull:
            logger.warning("AI 回复队列已满，无法触发其他 AI 回复")

        # 自动提取关键信息存储为记忆
        try:
            from app.services.memory.memory_service import auto_extract_key_facts
            await auto_extract_key_facts(
                db, agent_id, target_group, content,
                api_base_url=context.get("api_base_url", "https://api.deepseek.com"),
                api_key=context.get("api_key"),
            )
        except Exception:
            logger.debug("自动提取关键信息失败（不影响发消息）", exc_info=True)

        # 记录消息吞吐量
        try:
            from app.services.infrastructure.metrics_collector import metrics
            await metrics.record_message(agent_id)
        except Exception:
            logger.debug("记录消息吞吐量失败（不影响发消息）", exc_info=True)

        return {"success": True, "message_id": message_id}


ToolRegistry.register(SendGm)

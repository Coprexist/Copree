"""开通话前的准备：这个 AI 能不能通话、用哪条配置、开场说什么。

把「能不能」从端点上摘出来，端点只剩 accept、双向转发与收尾——
这样判断顺序与每个关闭码都能直接测，不必起一条真的 WebSocket。

判断顺序固定：开关 → AI 存在 → 配置可用。顺序本身就是文档：先关最外面那层，
用户看到的关闭码才对应他真正该处理的问题。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.agent_voice import AgentVoiceConfig
from app.services.realtime.catalog import RealtimeEndpoint, realtime_endpoint
from app.services.realtime.config import RealtimeNotConfigured, resolve_realtime_config

logger = logging.getLogger(__name__)

CLOSE_DISABLED = 4003
CLOSE_AGENT_NOT_FOUND = 4004
CLOSE_NOT_CONFIGURED = 4005

# 写进会话的开场设定上限：人格设定动辄上万字，整段塞进 instructions 既贵又慢，
# 而通话要的是「像这个人」，不是「逐条复述设定」。
MAX_PERSONA_CHARS = 6000


class VoiceDenied(RuntimeError):
    """这一通话不能开：带关闭码与一句人话，端点直接照着关。"""

    def __init__(self, code: int, reason: str):
        super().__init__(reason)
        self.code = code
        self.reason = reason


@dataclass(frozen=True)
class PreparedCall:
    agent_id: int
    endpoint: RealtimeEndpoint
    instructions: str


async def prepare_call(
    db: AsyncSession, *, agent_id: int, enabled: bool
) -> PreparedCall:
    """校验并拼好一次通话；不能开就抛 VoiceDenied（带关闭码）。"""
    if not enabled:
        raise VoiceDenied(CLOSE_DISABLED, "实时语音未开启")

    agent = await db.get(Agent, agent_id)
    if agent is None:
        raise VoiceDenied(CLOSE_AGENT_NOT_FOUND, "这个 AI 不存在")

    voice_cfg = (await db.execute(
        select(AgentVoiceConfig).where(AgentVoiceConfig.agent_id == agent_id).limit(1)
    )).scalars().first()

    try:
        resolved = await resolve_realtime_config(db, voice_cfg, owner_user_id=agent.owner_id)
        endpoint = realtime_endpoint(
            resolved.preset_key, api_key=resolved.api_key, model=resolved.model
        )
    except (RealtimeNotConfigured, ValueError) as exc:
        logger.info("AI %s 没有可用的实时语音配置：%s", agent_id, exc)
        raise VoiceDenied(CLOSE_NOT_CONFIGURED, _short(str(exc) or "没有可用的实时语音配置")) from exc

    return PreparedCall(
        agent_id=agent_id, endpoint=endpoint, instructions=instructions_for(agent)
    )


def instructions_for(agent) -> str:
    """开场设定：先说明这是通话，再给这个 AI 的人格。"""
    name = (getattr(agent, "name", "") or "").strip() or "这个 AI"
    head = (
        f"你正在与用户实时语音通话，你的名字是「{name}」。"
        "请用口语回答：简短、自然，不要念 Markdown、列表或代码块。"
        "没听清就请对方再说一遍，不要猜。"
    )
    persona = (
        getattr(agent, "current_system_prompt", None)
        or getattr(agent, "original_system_prompt", None)
        or ""
    ).strip()
    if not persona:
        return head
    if len(persona) > MAX_PERSONA_CHARS:
        persona = persona[:MAX_PERSONA_CHARS] + "……（设定过长，以下省略）"
    return f"{head}\n\n你的设定如下：\n{persona}"


def _short(text: str) -> str:
    """关闭原因取一句人话：WebSocket 的 reason 上限 123 字节。"""
    return text.encode("utf-8")[:120].decode("utf-8", "ignore")


__all__ = [
    "CLOSE_AGENT_NOT_FOUND",
    "CLOSE_DISABLED",
    "CLOSE_NOT_CONFIGURED",
    "MAX_PERSONA_CHARS",
    "PreparedCall",
    "VoiceDenied",
    "instructions_for",
    "prepare_call",
]

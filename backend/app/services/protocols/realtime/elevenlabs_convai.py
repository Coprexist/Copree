"""ElevenLabs ConvAI 实时语音分支：先用 API Key 与 Agent ID 换取签名地址，再连接。"""

from __future__ import annotations

from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.elevenlabs_convai import ADAPTER as _MAPPING, build_adapter

ADAPTER = RealtimeAdapter(
    key="elevenlabs-convai",
    family="elevenlabs-convai",
    branch="elevenlabs",
    branch_label="ElevenLabs",
    branch_summary="API Key 与 Agent ID 换取签名地址；音色、提示词与音频格式由 Agent 配置决定。",
    auth_scheme="elevenlabs-convai",
    adapter=_MAPPING,
    make_adapter=build_adapter,
    model_in_query=False,
    requires_model=False,
)

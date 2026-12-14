"""OpenAI Realtime 协议的登记（事件映射实现见 realtime/providers/openai_realtime.py）。"""
from __future__ import annotations

from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.openai_realtime import ADAPTER as _MAPPING

ADAPTER = RealtimeAdapter(
    key="openai-realtime",
    label="OpenAI Realtime",
    summary="WebSocket 长连接，事件名以 input_audio_buffer.* 与 response.* 开头。",
    adapter=_MAPPING,
)

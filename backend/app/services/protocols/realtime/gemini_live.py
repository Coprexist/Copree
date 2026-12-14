"""Gemini Live 实时语音分支：BidiGenerateContent WebSocket，x-goog-api-key 鉴权。

模型写在首帧 setup 里，连接地址不拼 model 查询参数；输出为 24 kHz PCM。
"""
from __future__ import annotations

from app.services.protocols.auth.api_key import header_placement
from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.gemini_live import ADAPTER as _MAPPING

ADAPTER = RealtimeAdapter(
    key="gemini-live",
    family="gemini-live",
    branch="gemini",
    branch_label="Google Gemini",
    branch_summary="x-goog-api-key 鉴权；首帧 setup 传模型与音色，输出 24 kHz PCM。",
    auth_scheme="api-key",
    auth_params=header_placement("x-goog-api-key", ""),
    adapter=_MAPPING,
    model_in_query=False,
)

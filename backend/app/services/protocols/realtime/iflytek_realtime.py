"""讯飞超拟人交互分支：WebSocket /v1/openapi/chat，URL 签名鉴权。

第一帧发送完整会话配置，后续只发音频帧；输出为 16 kHz 16-bit 单声道 PCM。
"""
from __future__ import annotations

from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.iflytek_realtime import ADAPTER as _MAPPING

ADAPTER = RealtimeAdapter(
    key="iflytek-realtime",
    family="iflytek-realtime",
    branch="iflytek",
    branch_label="讯飞开放平台",
    branch_summary="URL 签名鉴权；header/parameter/payload JSON，输出 16 kHz PCM。",
    auth_scheme="iflytek-ws",
    adapter=_MAPPING,
    model_in_query=False,
)

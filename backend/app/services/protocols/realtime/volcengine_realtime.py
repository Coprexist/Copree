"""火山引擎豆包实时语音（Seeduplex）分支：Realtime 风格 JSON 事件，握手 Header 鉴权。

新版控制台使用 X-Api-Key 鉴权；输出选择 pcm_s16le 24 kHz，与平台下行采样率约定一致。
"""
from __future__ import annotations

from app.services.protocols.auth.api_key import header_placement
from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.volcengine_seeduplex import ADAPTER as _MAPPING

ADAPTER = RealtimeAdapter(
    key="volcengine-realtime",
    family="volcengine-realtime",
    branch="volcengine",
    branch_label="火山引擎",
    branch_summary="X-Api-Key 鉴权；session.create 建会话，输出 pcm_s16le 24 kHz。",
    auth_scheme="api-key",
    auth_params=header_placement("X-Api-Key", ""),
    adapter=_MAPPING,
    model_in_query=False,
)

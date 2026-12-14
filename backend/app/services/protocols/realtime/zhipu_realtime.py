"""智谱 GLM-Realtime 实时语音分支：OpenAI Realtime 风格事件，Bearer 鉴权。

输出固定为 24 kHz PCM；默认改用 server_vad，由服务端判断轮次。
"""
from __future__ import annotations

from app.services.protocols.auth.api_key import header_placement
from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.zhipu_realtime import ADAPTER as _MAPPING

ADAPTER = RealtimeAdapter(
    key="zhipu-realtime",
    family="zhipu-realtime",
    branch="zhipu",
    branch_label="智谱",
    branch_summary="Bearer 鉴权；session.update 使用 server_vad，输出 24 kHz PCM。",
    auth_scheme="api-key",
    auth_params=header_placement(),
    adapter=_MAPPING,
)

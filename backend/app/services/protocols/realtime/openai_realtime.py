"""OpenAI Realtime 实时语音族（openai-realtime）的默认分支。

事件映射实现见 realtime/providers/openai_realtime.py；Azure 分支只替换鉴权头。
"""
from __future__ import annotations

from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.openai_realtime import ADAPTER as _MAPPING

ADAPTER = RealtimeAdapter(
    key="openai-realtime",
    family="openai-realtime",
    branch="openai",
    branch_label="OpenAI 官方",
    branch_summary="Bearer 鉴权；端点形如 /v1/realtime。",
    adapter=_MAPPING,
)

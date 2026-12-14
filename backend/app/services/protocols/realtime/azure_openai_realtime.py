"""Azure OpenAI 实时语音分支：OpenAI Realtime 族，差别只有鉴权头与端点路径。

端点形如 wss://<resource>.openai.azure.com/openai/v1/realtime，模型以 ?model=<部署名> 拼上；
鉴权用 api-key 头，不需要 api-version，也不需要 OpenAI-Beta。
"""
from __future__ import annotations

from dataclasses import replace

from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.openai_realtime import ADAPTER as _MAPPING


def auth_headers(api_key: str) -> dict[str, str]:
    return {"api-key": api_key}


ADAPTER = RealtimeAdapter(
    key="azure-openai-realtime",
    family="openai-realtime",
    branch="azure",
    branch_label="Azure OpenAI",
    branch_summary="鉴权改走 api-key 头；端点形如 /openai/v1/realtime。",
    adapter=replace(_MAPPING, name="azure-openai-realtime", auth_headers=auth_headers),
)

__all__ = ["ADAPTER", "auth_headers"]

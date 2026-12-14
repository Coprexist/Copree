"""Azure OpenAI 实时语音：事件与 OpenAI Realtime 同源，只有鉴权与端点不同。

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
    label="Azure OpenAI 实时语音",
    summary="与 OpenAI Realtime 同一套事件，鉴权换成 api-key；端点形如 /openai/v1/realtime。",
    adapter=replace(_MAPPING, name="azure-openai-realtime", auth_headers=auth_headers),
)

__all__ = ["ADAPTER", "auth_headers"]

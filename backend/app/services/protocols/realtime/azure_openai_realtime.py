"""Azure OpenAI 实时语音分支：OpenAI Realtime 族，差别只有凭据放置位置与端点路径。

端点形如 wss://<resource>.openai.azure.com/openai/v1/realtime，模型以 ?model=<部署名> 拼上；
凭据放进 api-key 头，不需要 api-version，也不需要 OpenAI-Beta。
"""
from __future__ import annotations

from dataclasses import replace

from app.services.protocols.auth.api_key import header_placement
from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.openai_realtime import ADAPTER as _MAPPING

ADAPTER = RealtimeAdapter(
    key="azure-openai-realtime",
    family="openai-realtime",
    branch="azure",
    branch_label="Azure OpenAI",
    branch_summary="凭据放进 api-key 头；端点形如 /openai/v1/realtime。",
    auth_scheme="api-key",
    auth_params=header_placement("api-key", ""),
    adapter=replace(_MAPPING, name="azure-openai-realtime"),
)

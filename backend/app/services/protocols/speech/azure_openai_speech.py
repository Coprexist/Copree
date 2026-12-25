"""Azure OpenAI 语音分支：OpenAI 兼容语音合成族，差别只有凭据放置位置。

base_url 形如 https://<resource>.openai.azure.com/openai/v1；model 填 Azure 上的部署名。
认证方案仍为 api-key，Key 放进 api-key 头。
"""
from __future__ import annotations

from app.services.protocols.auth.api_key import header_placement
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.openai_speech import build_synthesizer
from app.utils.pure.voice_speed import ProtocolSpeed

ADAPTER = SpeechAdapter(
    key="azure-openai-speech",
    family="openai-speech",
    branch="azure",
    branch_label="Azure OpenAI",
    branch_summary="凭据放进 api-key 头；model 填 Azure 上的部署名。",
    auth_scheme="api-key",
    auth_params=header_placement("api-key", ""),
    synthesize=build_synthesizer(
        placement=header_placement("api-key", ""),
        error_what="Azure 语音合成失败", audio_what="Azure ",
    ),
    speed=ProtocolSpeed(field="speed", minimum=0.25, maximum=4.0),
)

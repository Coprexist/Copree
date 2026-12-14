"""Azure OpenAI 语音分支：OpenAI 兼容语音合成族，差别只有鉴权头。

base_url 形如 https://<resource>.openai.azure.com/openai/v1；model 填 Azure 上的部署名。
"""
from __future__ import annotations

from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.openai_speech import build_synthesizer

ADAPTER = SpeechAdapter(
    key="azure-openai-speech",
    family="openai-speech",
    branch="azure",
    branch_label="Azure OpenAI",
    branch_summary="鉴权改走 api-key 头；model 填 Azure 上的部署名。",
    synthesize=build_synthesizer(
        auth_header="api-key", auth_prefix="",
        error_what="Azure 语音合成失败", audio_what="Azure ",
    ),
)

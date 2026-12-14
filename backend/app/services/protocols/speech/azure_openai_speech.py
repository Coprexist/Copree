"""Azure OpenAI 的语音合成：v1 端点下的 /audio/speech，鉴权走 api-key 头。

base_url 形如 https://<resource>.openai.azure.com/openai/v1；model 填 Azure 上的部署名。
"""
from __future__ import annotations

import httpx

from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    base_of, http_error, openai_speech_body, post, require_audio,
)


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, api_key: str, voice_id: str, text: str,
    style: str = "", model: str = "",
) -> bytes:
    resp = await post(
        client, f"{base_of(base_url)}/audio/speech",
        headers={"api-key": api_key, "Content-Type": "application/json"},
        json=openai_speech_body(text=text, voice_id=voice_id, model=model),
    )
    if resp.status_code != 200:
        raise http_error(resp, api_key, "Azure 语音合成失败")
    return require_audio(resp.content, "Azure ")


ADAPTER = SpeechAdapter(
    key="azure-openai-speech",
    label="Azure OpenAI 语音合成",
    summary="v1 端点下的 /audio/speech，api-key 鉴权；model 填 Azure 上建好的部署名。",
    synthesize=synthesize,
)

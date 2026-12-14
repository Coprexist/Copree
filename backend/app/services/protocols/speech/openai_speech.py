"""OpenAI 兼容语音合成：POST /audio/speech。

多数转售、自建网关与部分云厂商沿用这一协议，所以它下面可以挂多家厂商，
换厂商只改地址、Key 与模型名。
"""
from __future__ import annotations

import httpx

from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import base_of, http_error, post, require_audio


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, api_key: str, voice_id: str, text: str,
    style: str = "", model: str = "",
) -> bytes:
    resp = await post(
        client, f"{base_of(base_url)}/audio/speech",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": (model or "").strip() or "tts-1",
            "input": text,
            "voice": voice_id,
            "response_format": "mp3",
        },
    )
    if resp.status_code != 200:
        raise http_error(resp, api_key, "语音合成失败")
    return require_audio(resp.content, "供应商")


ADAPTER = SpeechAdapter(
    key="openai-speech",
    label="OpenAI 兼容语音合成",
    summary="POST /audio/speech，请求体含 model、voice、input。多数转售与自建网关沿用这一协议。",
    synthesize=synthesize,
)

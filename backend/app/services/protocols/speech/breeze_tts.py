"""Breeze 语音合成：沿用 ElevenLabs 那套 /text-to-speech/{voice}。

返回裸 mp3；instructions 字段就是「这句怎么说」。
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
    body: dict = {"text": text}
    if style.strip():
        body["instructions"] = style.strip()
    resp = await post(
        client,
        f"{base_of(base_url)}/text-to-speech/{voice_id}?output_format=mp3",
        headers={"Content-Type": "application/json", "xi-api-key": api_key},
        json=body,
    )
    if resp.status_code != 200:
        raise http_error(resp, api_key, "Breeze 合成失败")
    return require_audio(resp.content, "Breeze ")


ADAPTER = SpeechAdapter(
    key="breeze-tts",
    label="Breeze 语音合成",
    summary="POST /text-to-speech/{voice}，接受自由语气描述（instructions）。",
    synthesize=synthesize,
)

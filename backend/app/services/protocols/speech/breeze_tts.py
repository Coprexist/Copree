"""Breeze 语音合成：沿用 ElevenLabs 那套 /text-to-speech/{voice}。

返回裸 mp3；instructions 字段就是「这句怎么说」。model 可选（Breeze 侧默认可用）。
"""
from __future__ import annotations

import httpx

from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.elevenlabs_style import synthesize_style


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, api_key: str, voice_id: str, text: str,
    style: str = "", model: str = "",
) -> bytes:
    return await synthesize_style(
        client, base_url=base_url, api_key=api_key, voice_id=voice_id,
        text=text, style=style, model=model, output_format="mp3", what="Breeze 合成",
    )


ADAPTER = SpeechAdapter(
    key="breeze-tts",
    label="ElevenLabs 风格语音合成（Breeze 等）",
    summary="POST /text-to-speech/{voice}，接受自由语气描述（instructions），按 mp3 返回。",
    synthesize=synthesize,
)

"""Breeze 语音分支：ElevenLabs 风格语音合成族，差异是输出格式与可省略的模型字段。"""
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
    family="elevenlabs-tts",
    branch="breeze",
    branch_label="Breeze",
    branch_summary="output_format=mp3；model_id 可省略。",
    synthesize=synthesize,
)

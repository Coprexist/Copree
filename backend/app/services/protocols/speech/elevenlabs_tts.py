"""ElevenLabs 语音分支：ElevenLabs 风格语音合成族，差异是输出格式与默认模型。"""
from __future__ import annotations

from typing import Mapping

import httpx

from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.elevenlabs_style import PLACEMENT, synthesize_style

DEFAULT_MODEL = "eleven_multilingual_v2"


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "",
) -> bytes:
    return await synthesize_style(
        client, base_url=base_url, credentials=credentials, voice_id=voice_id,
        text=text, style=style, model=model or DEFAULT_MODEL,
        output_format="mp3_44100_128", what="ElevenLabs 合成",
    )


ADAPTER = SpeechAdapter(
    key="elevenlabs-tts",
    family="elevenlabs-tts",
    branch="elevenlabs",
    branch_label="ElevenLabs",
    branch_summary="output_format=mp3_44100_128；model_id 默认 eleven_multilingual_v2。",
    auth_scheme="api-key",
    auth_params=PLACEMENT,
    synthesize=synthesize,
)

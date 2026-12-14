"""ElevenLabs 原生语音合成：与 Breeze 同形，输出格式与模型字段按 ElevenLabs 的取值。"""
from __future__ import annotations

import httpx

from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.elevenlabs_style import synthesize_style

DEFAULT_MODEL = "eleven_multilingual_v2"


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, api_key: str, voice_id: str, text: str,
    style: str = "", model: str = "",
) -> bytes:
    return await synthesize_style(
        client, base_url=base_url, api_key=api_key, voice_id=voice_id,
        text=text, style=style, model=model or DEFAULT_MODEL,
        output_format="mp3_44100_128", what="ElevenLabs 合成",
    )


ADAPTER = SpeechAdapter(
    key="elevenlabs-tts",
    label="ElevenLabs 语音合成",
    summary="POST /text-to-speech/{voice}，xi-api-key 鉴权，model_id 选模型，输出 mp3。",
    synthesize=synthesize,
)

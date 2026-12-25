"""Breeze 语音分支：ElevenLabs 风格语音合成族，差异是输出格式与可省略的模型字段。"""
from __future__ import annotations

from typing import Mapping

import httpx

from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.elevenlabs_style import PLACEMENT, synthesize_style
from app.utils.pure.voice_speed import ProtocolSpeed


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    return await synthesize_style(
        client, base_url=base_url, credentials=credentials, voice_id=voice_id,
        text=text, style=style, model=model, speed=speed,
        output_format="mp3", what="Breeze 合成",
    )


ADAPTER = SpeechAdapter(
    key="breeze-tts",
    family="elevenlabs-tts",
    branch="breeze",
    branch_label="Breeze",
    branch_summary="output_format=mp3；model_id 可省略。",
    auth_scheme="api-key",
    auth_params=PLACEMENT,
    synthesize=synthesize,
    speed=ProtocolSpeed(field="voice_settings.speed", minimum=0.5, maximum=2.0),
)

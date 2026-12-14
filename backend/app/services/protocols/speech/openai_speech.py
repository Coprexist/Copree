"""OpenAI 兼容语音合成族（openai-speech）：POST /audio/speech，Bearer 鉴权，直接返回 mp3。

族写请求、响应与错误处理的共性；分支只声明不同点（见 azure_openai_speech.py）。
"""
from __future__ import annotations

import httpx

from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    base_of, http_error, openai_speech_body, post, require_audio,
)


def build_synthesizer(
    *,
    auth_header: str = "Authorization",
    auth_prefix: str = "Bearer ",
    error_what: str = "语音合成失败",
    audio_what: str = "供应商",
):
    """按鉴权头与提示词生成 synthesize；分支只传自己的差异。"""

    async def synthesize(
        client: httpx.AsyncClient, *,
        base_url: str, api_key: str, voice_id: str, text: str,
        style: str = "", model: str = "",
    ) -> bytes:
        resp = await post(
            client, f"{base_of(base_url)}/audio/speech",
            headers={auth_header: f"{auth_prefix}{api_key}", "Content-Type": "application/json"},
            json=openai_speech_body(text=text, voice_id=voice_id, model=model),
        )
        if resp.status_code != 200:
            raise http_error(resp, api_key, error_what)
        return require_audio(resp.content, audio_what)

    return synthesize


ADAPTER = SpeechAdapter(
    key="openai-speech",
    family="openai-speech",
    branch="openai",
    branch_label="OpenAI 官方",
    branch_summary="Bearer 鉴权；model 填合成模型名（如 tts-1）。",
    synthesize=build_synthesizer(),
)

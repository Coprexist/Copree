"""OpenAI 兼容语音合成族（openai-speech）：POST /audio/speech，Bearer 鉴权，直接返回 mp3。

族写请求、响应与错误处理的共性；分支只声明不同点（见 azure_openai_speech.py）。
认证方案为 api-key：Key 放在哪个头由分支的放置参数决定。
"""
from __future__ import annotations

from typing import Mapping

import httpx

from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, header_placement
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    base_of, http_error, openai_speech_body, post_json_auth, require_audio, secret_values,
)
from app.utils.pure.voice_speed import ProtocolSpeed


def build_synthesizer(
    *,
    placement: Mapping[str, str] | None = None,
    error_what: str = "语音合成失败",
    audio_what: str = "供应商",
):
    """按凭据放置参数与提示词生成 synthesize；分支只传自己的差异。"""
    config = dict(placement or header_placement())

    async def synthesize(
        client: httpx.AsyncClient, *,
        base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
        style: str = "", model: str = "", speed: float | None = None,
    ) -> bytes:
        resp = await post_json_auth(
            client, f"{base_of(base_url)}/audio/speech",
            body=openai_speech_body(text=text, voice_id=voice_id, model=model, speed=speed),
            auth_scheme="api-key", credentials=credentials, params=config,
        )
        if resp.status_code != 200:
            raise http_error(resp, secret_values(API_KEY_SCHEME, credentials), error_what)
        return require_audio(resp.content, audio_what)

    return synthesize


ADAPTER = SpeechAdapter(
    key="openai-speech",
    family="openai-speech",
    branch="openai",
    branch_label="OpenAI 官方",
    branch_summary="Bearer 鉴权；model 填合成模型名（如 tts-1）。",
    auth_scheme="api-key",
    auth_params=header_placement(),
    synthesize=build_synthesizer(placement=header_placement()),
    speed=ProtocolSpeed(field="speed", minimum=0.25, maximum=4.0),
)

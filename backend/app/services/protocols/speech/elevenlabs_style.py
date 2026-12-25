"""ElevenLabs 风格语音合成族（elevenlabs-tts）的公共实现：POST /text-to-speech/{voice_id}，xi-api-key 鉴权。

族写请求形状与响应处理；两个分支只在两处参数上不同：
- output_format：ElevenLabs 用 mp3_44100_128，Breeze 用 mp3；
- 模型字段：两家都叫 model_id，ElevenLabs 默认 eleven_multilingual_v2，Breeze 可省略。
"""
from __future__ import annotations

from typing import Mapping

import httpx

from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, header_placement
from app.services.protocols.speech.common import (
    base_of, http_error, post_json_auth, require_audio, secret_values,
)

PLACEMENT = header_placement("xi-api-key", "")


async def synthesize_style(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", output_format: str = "mp3",
    what: str = "语音合成", speed: float | None = None,
) -> bytes:
    body: dict = {"text": text}
    if style.strip():
        body["instructions"] = style.strip()
    if speed is not None:
        body["voice_settings"] = {"speed": speed}
    if model.strip():
        body["model_id"] = model.strip()
    resp = await post_json_auth(
        client,
        f"{base_of(base_url)}/text-to-speech/{voice_id}?output_format={output_format}",
        body=body,
        auth_scheme="api-key", credentials=credentials, params=PLACEMENT,
    )
    if resp.status_code != 200:
        raise http_error(resp, secret_values(API_KEY_SCHEME, credentials), f"{what}失败")
    return require_audio(resp.content, f"{what} ")


__all__ = ["PLACEMENT", "synthesize_style"]

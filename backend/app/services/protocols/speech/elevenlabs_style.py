"""ElevenLabs 风格的语音合成：POST /text-to-speech/{voice_id}，xi-api-key 鉴权。

Breeze 与 ElevenLabs 共用这一形状，差别只有两处，做成参数：
- output_format：Breeze 收 mp3，ElevenLabs 要 mp3_44100_128；
- 模型字段：两家都叫 model_id，Breeze 可省略、ElevenLabs 必须给。
"""
from __future__ import annotations

import httpx

from app.services.protocols.speech.common import base_of, http_error, post, require_audio


async def synthesize_style(
    client: httpx.AsyncClient, *,
    base_url: str, api_key: str, voice_id: str, text: str,
    style: str = "", model: str = "", output_format: str = "mp3",
    what: str = "语音合成",
) -> bytes:
    body: dict = {"text": text}
    if style.strip():
        body["instructions"] = style.strip()
    if model.strip():
        body["model_id"] = model.strip()
    resp = await post(
        client,
        f"{base_of(base_url)}/text-to-speech/{voice_id}?output_format={output_format}",
        headers={"Content-Type": "application/json", "xi-api-key": api_key},
        json=body,
    )
    if resp.status_code != 200:
        raise http_error(resp, api_key, f"{what}失败")
    return require_audio(resp.content, f"{what} ")


__all__ = ["synthesize_style"]

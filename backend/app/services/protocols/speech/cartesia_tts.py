"""Cartesia 语音合成族（cartesia-tts）：POST /tts/bytes。

Bearer 鉴权，请求头 Cartesia-Version 必填；body 含 model_id、transcript、voice 与
output_format，container=mp3 时响应体直接是 mp3 字节。
"""
from __future__ import annotations

from typing import Mapping

import httpx

from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, header_placement
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, post_json_auth, redact, require_audio, secret_values,
)

CARTESIA_VERSION = "2026-08-14"
DEFAULT_MODEL = "sonic-3.6"
PLACEMENT = header_placement()


def _error(resp: httpx.Response, secrets: tuple[str, ...]) -> VoiceSynthError:
    message = ""
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            message = str(payload.get("message") or payload.get("title") or "")
    except ValueError:
        message = resp.text
    status = resp.status_code
    if status in (401, 403):
        kind = "auth"
    elif status == 402:
        kind = "quota"
    elif status == 429:
        kind = "rate_limited"
    elif status >= 500:
        kind = "server_error"
    else:
        kind = "bad_request"
    return VoiceSynthError(kind, f"Cartesia 语音合成失败（HTTP {status}）：{redact(message, secrets)}")


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    body = {
        "model_id": (model or "").strip() or DEFAULT_MODEL,
        "transcript": text,
        "voice": {"id": voice_id},
        "output_format": {"container": "mp3", "sample_rate": 44100, "bit_rate": 128000},
    }
    resp = await post_json_auth(
        client, f"{base_of(base_url)}/tts/bytes",
        body=body, auth_scheme="api-key", credentials=credentials, params=PLACEMENT,
        headers={"Cartesia-Version": CARTESIA_VERSION},
    )
    secrets = secret_values(API_KEY_SCHEME, credentials)
    if resp.status_code != 200:
        raise _error(resp, secrets)
    return require_audio(resp.content, "Cartesia ")


ADAPTER = SpeechAdapter(
    key="cartesia-tts",
    family="cartesia-tts",
    branch="cartesia",
    branch_label="Cartesia",
    branch_summary="Bearer 鉴权；Cartesia-Version=2026-08-14；voice 传音色 ID，output_format 指定 mp3。",
    auth_scheme="api-key",
    auth_params=PLACEMENT,
    synthesize=synthesize,
)

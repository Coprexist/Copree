"""Fish Audio 语音合成族（fish-tts）：POST /v1/tts。

Bearer 鉴权，模型放 model 请求头（默认 s3-pro），音色放 body 的 reference_id；
format=mp3 时响应体直接是 mp3 字节，失败时返回含 message 与 status 的 JSON。
"""
from __future__ import annotations

from typing import Mapping

import httpx

from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, header_placement
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, post_json_auth, redact, require_audio, secret_values,
)

DEFAULT_MODEL = "s3-pro"
PLACEMENT = header_placement()


def _error(resp: httpx.Response, secrets: tuple[str, ...]) -> VoiceSynthError:
    message = ""
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            message = str(payload.get("message") or payload.get("error") or "")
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
        kind = "bad_request" if status < 500 else "http_error"
    return VoiceSynthError(kind, f"Fish Audio 语音合成失败（HTTP {status}）：{redact(message, secrets)}")


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    body = {
        "text": text,
        "reference_id": voice_id,
        "format": "mp3",
        "mp3_bitrate": 128,
        "latency": "balanced",
    }
    resp = await post_json_auth(
        client, f"{base_of(base_url)}/v1/tts",
        body=body, auth_scheme="api-key", credentials=credentials, params=PLACEMENT,
        headers={"model": (model or "").strip() or DEFAULT_MODEL},
    )
    secrets = secret_values(API_KEY_SCHEME, credentials)
    if resp.status_code != 200:
        raise _error(resp, secrets)
    return require_audio(resp.content, "Fish Audio ")


ADAPTER = SpeechAdapter(
    key="fish-tts",
    family="fish-tts",
    branch="fish",
    branch_label="Fish Audio",
    branch_summary="Bearer 鉴权；model 头指定模型（默认 s3-pro），reference_id 指定音色，format=mp3 直接返回 mp3。",
    auth_scheme="api-key",
    auth_params=PLACEMENT,
    synthesize=synthesize,
)

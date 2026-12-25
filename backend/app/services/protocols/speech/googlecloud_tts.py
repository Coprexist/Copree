"""Google Cloud Text-to-Speech 语音合成族（googlecloud-tts）：POST /v1/text:synthesize。

API Key 放查询参数 key；请求体含 input、voice 与 audioConfig，audioEncoding=MP3；
响应为 JSON，音频在 audioContent 的 Base64 里。
"""
from __future__ import annotations

import base64
from typing import Mapping

import httpx

from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, query_placement
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, post_json_auth, redact, require_audio, secret_values,
)
from app.utils.pure.voice_speed import ProtocolSpeed

PLACEMENT = query_placement("key")


def _language_of(voice_id: str) -> str:
    parts = voice_id.split("-")
    return "-".join(parts[:2]) if len(parts) >= 2 else "zh-CN"


def _error(resp: httpx.Response, secrets: tuple[str, ...]) -> VoiceSynthError:
    message = ""
    try:
        payload = resp.json()
        error = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(error, dict):
            message = str(error.get("message") or "")
    except ValueError:
        message = resp.text
    status = resp.status_code
    if status in (401, 403):
        kind = "auth"
    elif status == 429:
        kind = "rate_limited"
    elif status >= 500:
        kind = "server_error"
    else:
        kind = "bad_request"
    return VoiceSynthError(kind, f"Google Cloud TTS 合成失败（HTTP {status}）：{redact(message, secrets)}")


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    audio_config = {"audioEncoding": "MP3"}
    if speed is not None:
        audio_config["speakingRate"] = speed
    body = {
        "input": {"text": text},
        "voice": {"languageCode": _language_of(voice_id), "name": voice_id},
        "audioConfig": audio_config,
    }
    resp = await post_json_auth(
        client, f"{base_of(base_url)}/v1/text:synthesize",
        body=body, auth_scheme="api-key", credentials=credentials, params=PLACEMENT,
    )
    secrets = secret_values(API_KEY_SCHEME, credentials)
    if resp.status_code != 200:
        raise _error(resp, secrets)
    try:
        payload = resp.json()
    except ValueError as exc:
        raise VoiceSynthError("http_error", f"Google Cloud TTS 返回的不是 JSON：{exc}") from exc
    if isinstance(payload, dict) and payload.get("error"):
        raise _error(resp, secrets)
    encoded = str((payload or {}).get("audioContent") or "")
    if not encoded:
        raise VoiceSynthError("http_error", "Google Cloud TTS 没有返回音频")
    try:
        audio = base64.b64decode(encoded)
    except (ValueError, TypeError) as exc:
        raise VoiceSynthError("http_error", f"Google Cloud TTS 音频解码失败：{exc}") from exc
    return require_audio(audio, "Google Cloud TTS ")


ADAPTER = SpeechAdapter(
    key="googlecloud-tts",
    family="googlecloud-tts",
    branch="googlecloud",
    branch_label="Google Cloud",
    branch_summary="API Key 放查询参数 key；voice.name 与 voice.languageCode 由音色 ID 推导；audioEncoding=MP3。",
    auth_scheme="api-key",
    auth_params=PLACEMENT,
    synthesize=synthesize,
    speed=ProtocolSpeed(field="audioConfig.speakingRate", minimum=0.25, maximum=4.0),
)

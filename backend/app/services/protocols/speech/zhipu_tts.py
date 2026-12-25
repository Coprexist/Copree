"""智谱语音合成族（zhipu-tts）：POST /api/paas/v4/audio/speech。

请求体含 model、input、voice、response_format；接口只返回 wav 或 pcm，
这里固定请求 wav，再用 lameenc 转为 mp3，保持平台输出统一。
"""
from __future__ import annotations

from typing import Mapping

import httpx

from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, header_placement
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, http_error, post_json_auth, redact, require_audio, secret_values,
)
from app.utils.audio_mp3 import wav_to_mp3

DEFAULT_MODEL = "glm-tts"
PLACEMENT = header_placement()


def _raise_payload_error(payload, secrets: tuple[str, ...]) -> None:
    error = (payload or {}).get("error") if isinstance(payload, dict) else None
    if not isinstance(error, dict):
        raise VoiceSynthError("http_error", "智谱语音合成失败：返回内容无法解析")
    code = str(error.get("code") or "")
    message = str(error.get("message") or "")
    if code in ("1000", "1001", "1003"):
        kind = "auth"
    elif code in ("1113", "1302", "1305"):
        kind = "rate_limited"
    elif code == "1220":
        kind = "permission"
    elif code.startswith("121"):
        kind = "bad_request"
    else:
        kind = "http_error"
    raise VoiceSynthError(kind, f"智谱语音合成失败（{code}）：{redact(message, secrets)}")


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    body = {
        "model": (model or "").strip() or DEFAULT_MODEL,
        "input": text,
        "voice": voice_id,
        "response_format": "wav",
    }
    resp = await post_json_auth(
        client, f"{base_of(base_url)}/api/paas/v4/audio/speech",
        body=body, auth_scheme="api-key", credentials=credentials, params=PLACEMENT,
    )
    secrets = secret_values(API_KEY_SCHEME, credentials)
    if resp.status_code != 200:
        try:
            _raise_payload_error(resp.json(), secrets)
        except ValueError:
            raise http_error(resp, secrets, "智谱语音合成失败") from None
    content_type = (resp.headers.get("content-type") or "").lower()
    if "json" in content_type and "audio" not in content_type:
        try:
            payload = resp.json()
        except ValueError as exc:
            raise VoiceSynthError("http_error", f"智谱返回的不是音频：{exc}") from exc
        _raise_payload_error(payload, secrets)
    if not resp.content:
        raise VoiceSynthError("http_error", "智谱没有返回音频")
    try:
        audio = wav_to_mp3(resp.content)
    except ValueError as exc:
        raise VoiceSynthError("http_error", f"智谱语音合成失败：{exc}") from exc
    return require_audio(audio, "智谱 ")


ADAPTER = SpeechAdapter(
    key="zhipu-tts",
    family="zhipu-tts",
    branch="zhipu",
    branch_label="智谱",
    branch_summary="Bearer 鉴权；请求 response_format=wav，由平台转为 mp3；voice 取 tongtong 等枚举或复刻音色 ID。",
    auth_scheme="api-key",
    auth_params=PLACEMENT,
    synthesize=synthesize,
)

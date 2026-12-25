"""Gemini TTS 语音合成族（gemini-tts）：POST /v1beta/models/{model}:generateContent。

x-goog-api-key 鉴权；模型在 URL 路径上；请求 responseModalities=AUDIO 与 responseFormat
AUDIO_WAV 时响应为 JSON，音频在 candidates[].content.parts[].inlineData.data 的 Base64 里。
接口不返回 mp3：WAV 由平台用 lameenc 转为 mp3。
"""
from __future__ import annotations

import base64
import re
from typing import Mapping

import httpx

from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, header_placement
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, http_error, post_json_auth, redact, require_audio, secret_values,
)
from app.utils.audio_mp3 import pcm_to_mp3, wav_to_mp3

DEFAULT_MODEL = "gemini-3.8-flash-tts"
DEFAULT_VOICE = "Kore"
PLACEMENT = header_placement("x-goog-api-key", "")
_RATE = re.compile(r"rate=(\d+)")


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
    lowered = message.lower()
    if status in (401, 403) or "api key" in lowered or "permission" in lowered:
        kind = "auth"
    elif status == 429 or "resource_exhausted" in lowered:
        kind = "rate_limited"
    elif status >= 500:
        kind = "server_error"
    else:
        kind = "bad_request"
    return VoiceSynthError(kind, f"Gemini 语音合成失败（HTTP {status}）：{redact(message, secrets)}")


def _extract_audio(payload: dict, secrets: tuple[str, ...]) -> tuple[bytes, str]:
    candidates = payload.get("candidates") or []
    for candidate in candidates:
        content = (candidate or {}).get("content") or {}
        for part in content.get("parts") or []:
            inline = (part or {}).get("inlineData") or (part or {}).get("inline_data") or {}
            data = inline.get("data")
            if isinstance(data, str) and data:
                try:
                    audio = base64.b64decode(data)
                except (ValueError, TypeError) as exc:
                    raise VoiceSynthError("http_error", f"Gemini 音频解码失败：{exc}") from exc
                mime = str(inline.get("mimeType") or inline.get("mime_type") or "")
                return audio, mime
    raise VoiceSynthError("http_error", "Gemini 没有返回音频")


def _to_mp3(audio: bytes, mime: str) -> bytes:
    if audio[:4] == b"RIFF" or "wav" in mime.lower():
        try:
            return wav_to_mp3(audio)
        except ValueError as exc:
            raise VoiceSynthError("http_error", f"Gemini 语音合成失败：{exc}") from exc
    if "mp3" in mime.lower() or "mpeg" in mime.lower():
        return audio
    match = _RATE.search(mime)
    rate = int(match.group(1)) if match else 24000
    try:
        return pcm_to_mp3(audio, sample_rate=rate)
    except Exception as exc:  # noqa: BLE001 —— 编码器异常归为合成失败
        raise VoiceSynthError("http_error", f"Gemini 音频转码失败：{exc}") from exc


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    chosen_model = (model or "").strip() or DEFAULT_MODEL
    body = {
        "contents": [{"role": "user", "parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {"voice": voice_id or DEFAULT_VOICE},
            },
            "responseFormat": {"audio": {"mimeType": "AUDIO_WAV"}},
        },
    }
    resp = await post_json_auth(
        client, f"{base_of(base_url)}/v1beta/models/{chosen_model}:generateContent",
        body=body, auth_scheme="api-key", credentials=credentials, params=PLACEMENT,
    )
    secrets = secret_values(API_KEY_SCHEME, credentials)
    if resp.status_code != 200:
        raise _error(resp, secrets)
    try:
        payload = resp.json()
    except ValueError as exc:
        raise VoiceSynthError("http_error", f"Gemini 返回的不是 JSON：{exc}") from exc
    if isinstance(payload, dict) and payload.get("error"):
        raise _error(resp, secrets)
    audio, mime = _extract_audio(payload, secrets)
    return require_audio(_to_mp3(audio, mime), "Gemini ")


ADAPTER = SpeechAdapter(
    key="gemini-tts",
    family="gemini-tts",
    branch="gemini",
    branch_label="Google Gemini",
    branch_summary="x-goog-api-key 鉴权；模型写在 URL 路径；接口返回 WAV，由平台转为 mp3。",
    auth_scheme="api-key",
    auth_params=PLACEMENT,
    synthesize=synthesize,
)

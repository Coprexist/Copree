"""通义语音合成族（dashscope-tts）：POST /api/v1/services/audio/tts/SpeechSynthesizer。

请求体含 model、input.text、input.voice，input.format=mp3 时直接输出 mp3；
指令控制字段 instruction 在顶层，接收自由风格描述。
接口地址带业务空间子域名，由厂商行的 Base URL 提供；鉴权为 Authorization: Bearer。
"""
from __future__ import annotations

import base64
import json
from typing import Mapping

import httpx

from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, header_placement
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, http_error, post_json_auth, redact, require_audio, secret_values,
)

DEFAULT_MODEL = "qwen-audio-3.1-tts-flash"
PLACEMENT = header_placement()


def _check_error(payload: dict, secrets: tuple[str, ...]) -> None:
    code = str(payload.get("code") or "")
    if not code:
        return
    message = str(payload.get("message") or "")
    lowered = code.lower()
    if "auth" in lowered or "key" in lowered or "unauthorized" in lowered or "denied" in lowered:
        kind = "auth"
    elif "throttl" in lowered or "ratelimit" in lowered:
        kind = "rate_limited"
    else:
        kind = "http_error"
    raise VoiceSynthError(kind, f"通义语音合成失败（{code}）：{redact(message, secrets)}")


def _audio_from_sse(text: str, secrets: tuple[str, ...]) -> bytes:
    chunks: list[bytes] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("data:"):
            continue
        raw = stripped[5:].strip()
        if not raw or raw == "[DONE]":
            continue
        try:
            payload = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(payload, dict):
            continue
        _check_error(payload, secrets)
        output = payload.get("output") or {}
        audio = output.get("audio") or {}
        encoded = audio.get("data")
        if isinstance(encoded, str) and encoded:
            try:
                chunks.append(base64.b64decode(encoded))
            except (ValueError, TypeError) as exc:
                raise VoiceSynthError("http_error", f"通义音频解码失败：{exc}") from exc
    if not chunks:
        raise VoiceSynthError("http_error", "通义没有返回音频")
    return b"".join(chunks)


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    body: dict = {
        "model": (model or "").strip() or DEFAULT_MODEL,
        "input": {
            "text": text,
            "voice": voice_id,
            "format": "mp3",
            "sample_rate": 24000,
        },
    }
    if style.strip():
        body["instruction"] = style.strip()
    resp = await post_json_auth(
        client,
        f"{base_of(base_url)}/api/v1/services/audio/tts/SpeechSynthesizer",
        body=body, auth_scheme="api-key", credentials=credentials, params=PLACEMENT,
        headers={"X-DashScope-SSE": "enable", "Accept": "text/event-stream"},
    )
    secrets = secret_values(API_KEY_SCHEME, credentials)
    if resp.status_code != 200:
        raise http_error(resp, secrets, "通义语音合成失败")
    return require_audio(_audio_from_sse(resp.text, secrets), "通义 ")


ADAPTER = SpeechAdapter(
    key="dashscope-tts",
    family="dashscope-tts",
    branch="dashscope",
    branch_label="阿里云百炼",
    branch_summary="Bearer 鉴权；input.format=mp3，instruction 控制风格；Base URL 填业务空间子域名。",
    auth_scheme="api-key",
    auth_params=PLACEMENT,
    synthesize=synthesize,
)

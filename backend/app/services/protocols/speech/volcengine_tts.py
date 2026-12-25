"""火山引擎语音合成族（volcengine-tts）：V3 单向流式 SSE。

POST /api/v3/tts/unidirectional/sse，X-Api-Key 鉴权，X-Api-Resource-Id 选择模型版本；
音频在 SSE 的 data 字段里以 Base64 分片返回，按序解码拼接。
"""
from __future__ import annotations

import base64
import json
import uuid
from typing import Mapping

import httpx

from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, header_placement
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, http_error, post_json_auth, redact, require_audio, secret_values,
)

DEFAULT_RESOURCE = "seed-tts-2.0"
PLACEMENT = header_placement("X-Api-Key", "")


def _check_code(code, message: str, secrets: tuple[str, ...]) -> None:
    try:
        numeric = int(code)
    except (TypeError, ValueError):
        numeric = 0
    if numeric in (0, 20000000):
        return
    if numeric in (401, 403, 45000000):
        kind = "permission"
    elif numeric in (429,):
        kind = "rate_limited"
    elif numeric >= 55000000:
        kind = "server_error"
    elif numeric == 40402003 or 40000000 <= numeric < 45000000:
        kind = "bad_request"
    else:
        kind = "http_error"
    raise VoiceSynthError(kind, f"火山语音合成失败（{numeric}）：{redact(message, secrets)}")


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
        _check_code(payload.get("code"), str(payload.get("message") or ""), secrets)
        encoded = payload.get("data")
        if isinstance(encoded, str) and encoded:
            try:
                chunks.append(base64.b64decode(encoded))
            except (ValueError, TypeError) as exc:
                raise VoiceSynthError("http_error", f"火山音频解码失败：{exc}") from exc
    if not chunks:
        raise VoiceSynthError("http_error", "火山没有返回音频")
    return b"".join(chunks)


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    body = {
        "user": {"uid": "aischat"},
        "namespace": "BidirectionalTTS",
        "req_params": {
            "text": text,
            "speaker": voice_id,
            "audio_params": {"format": "mp3", "sample_rate": 24000},
        },
    }
    resource = (model or "").strip() or DEFAULT_RESOURCE
    resp = await post_json_auth(
        client,
        f"{base_of(base_url)}/api/v3/tts/unidirectional/sse",
        body=body, auth_scheme="api-key", credentials=credentials, params=PLACEMENT,
        headers={
            "X-Api-Resource-Id": resource,
            "X-Api-Request-Id": str(uuid.uuid4()),
            "Accept": "text/event-stream",
        },
    )
    secrets = secret_values(API_KEY_SCHEME, credentials)
    if resp.status_code != 200:
        raise http_error(resp, secrets, "火山语音合成失败")
    return require_audio(_audio_from_sse(resp.text, secrets), "火山 ")


ADAPTER = SpeechAdapter(
    key="volcengine-tts",
    family="volcengine-tts",
    branch="volcengine",
    branch_label="火山引擎",
    branch_summary="X-Api-Key 鉴权；X-Api-Resource-Id 取合成模型（默认 seed-tts-2.0）；SSE 返回 mp3 分片。",
    auth_scheme="api-key",
    auth_params=PLACEMENT,
    synthesize=synthesize,
)

"""Amazon Polly 语音合成族（polly-tts）：POST /v1/speech。

AWS SigV4 鉴权（aws-sigv4 认证方案）；engine 由合成模型字段指定（默认 neural），
OutputFormat=mp3；响应体直接是 mp3 字节。端点区域取自凭据字段 region。
"""
from __future__ import annotations

from typing import Mapping

import httpx

from app.services.protocols.auth import scheme_for
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, post_json_auth, redact, require_audio, secret_values,
)

DEFAULT_ENGINE = "neural"
AUTH_SCHEME = "aws-sigv4"


def _endpoint(base_url: str, region: str) -> str:
    base = base_of(base_url) or "https://polly.<region>.amazonaws.com"
    base = base.replace("<region>", region).replace("{region}", region).rstrip("/")
    if base.endswith("/v1/speech"):
        return base
    return f"{base}/v1/speech"


def _error(resp: httpx.Response, secrets: tuple[str, ...]) -> VoiceSynthError:
    message = ""
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            message = str(payload.get("message") or payload.get("Message") or payload.get("__type") or "")
    except ValueError:
        message = resp.text
    status = resp.status_code
    kind = "auth" if status in (401, 403) else (
        "rate_limited" if status == 429 else (
            "server_error" if status >= 500 else "bad_request"))
    return VoiceSynthError(kind, f"Amazon Polly 语音合成失败（HTTP {status}）：{redact(message, secrets)}")


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    region = str(credentials.get("region") or "us-east-1")
    body = {
        "Text": text,
        "TextType": "text",
        "OutputFormat": "mp3",
        "VoiceId": voice_id,
        "Engine": (model or "").strip() or DEFAULT_ENGINE,
    }
    resp = await post_json_auth(
        client, _endpoint(base_url, region),
        body=body, auth_scheme=AUTH_SCHEME, credentials=credentials,
        params={"service": "polly"},
    )
    secrets = secret_values(scheme_for(AUTH_SCHEME), credentials)
    if resp.status_code != 200:
        raise _error(resp, secrets)
    return require_audio(resp.content, "Amazon Polly ")


ADAPTER = SpeechAdapter(
    key="polly-tts",
    family="polly-tts",
    branch="polly",
    branch_label="Amazon Polly",
    branch_summary="SigV4 鉴权；引擎由合成模型字段选择（默认 neural）；OutputFormat=mp3。",
    auth_scheme=AUTH_SCHEME,
    synthesize=synthesize,
)

"""腾讯云语音合成族（tencent-tts）：POST /，Action=TextToVoice。

鉴权走 TC3-HMAC-SHA256（tencent-tc3 认证方案）；业务错误在 HTTP 200 的 Response.Error 里；
Codec=mp3 时 Response.Audio 是 Base64 编码的 mp3。
"""
from __future__ import annotations

import base64
import uuid
from typing import Mapping

import httpx

from app.services.protocols.auth import scheme_for
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, http_error, post_json_auth, redact, require_audio, secret_values,
)
from app.utils.pure.voice_speed import ProtocolSpeed

DEFAULT_BASE_URL = "https://tts.tencentcloudapi.com"


def _raise_response_error(error: dict, secrets: tuple[str, ...]) -> None:
    code = str(error.get("Code") or "")
    message = str(error.get("Message") or "")
    lowered = code.lower()
    if "authfailure" in lowered or "unauthorized" in lowered:
        kind = "auth"
    elif "limitexceeded" in lowered or "requestlimit" in lowered:
        kind = "rate_limited"
    elif "resourceinsufficient" in lowered or "arrears" in lowered:
        kind = "quota"
    elif "invalidparameter" in lowered or "unsupportedoperation" in lowered:
        kind = "bad_request"
    else:
        kind = "http_error"
    raise VoiceSynthError(kind, f"腾讯云语音合成失败（{code}）：{redact(message, secrets)}")


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    try:
        voice_type = int(str(voice_id).strip())
    except ValueError as exc:
        raise VoiceSynthError("bad_request", "腾讯云音色 VoiceType 须为整数，例如 101001") from exc
    body = {
        "Text": text,
        "SessionId": str(uuid.uuid4()),
        "VoiceType": voice_type,
        "Codec": "mp3",
        "ModelType": 1,
        "SampleRate": 24000,
    }
    if speed is not None:
        body["Speed"] = speed
    base = base_of(base_url) or DEFAULT_BASE_URL
    resp = await post_json_auth(
        client, f"{base}/",
        body=body, auth_scheme="tencent-tc3", credentials=credentials,
        params={"service": "tts", "action": "TextToVoice", "version": "2019-08-23"},
    )
    secrets = secret_values(scheme_for("tencent-tc3"), credentials)
    if resp.status_code != 200:
        raise http_error(resp, secrets, "腾讯云语音合成失败")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise VoiceSynthError("http_error", f"腾讯云返回的不是 JSON：{exc}") from exc
    response = payload.get("Response") or {}
    if response.get("Error"):
        _raise_response_error(response["Error"], secrets)
    encoded = str(response.get("Audio") or "")
    if not encoded:
        raise VoiceSynthError("http_error", "腾讯云没有返回音频")
    try:
        audio = base64.b64decode(encoded)
    except (ValueError, TypeError) as exc:
        raise VoiceSynthError("http_error", f"腾讯云音频解码失败：{exc}") from exc
    return require_audio(audio, "腾讯云 ")


ADAPTER = SpeechAdapter(
    key="tencent-tts",
    family="tencent-tts",
    branch="tencent",
    branch_label="腾讯云",
    branch_summary="TC3-HMAC-SHA256 签名；Action=TextToVoice，Codec=mp3；业务错误在 HTTP 200 的 Response.Error 里。",
    auth_scheme="tencent-tc3",
    synthesize=synthesize,
    speed=ProtocolSpeed(field="Speed", minimum=0.6, maximum=2.5),
)

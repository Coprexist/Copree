"""百度短文本语音合成族（baidu-tts）：POST /text2audio。

表单参数，Authorization: Bearer <API Key> 鉴权；成功时响应体直接是 mp3 字节，
失败时返回 JSON（err_no、err_msg）。是否成功按 Content-Type 判定。
"""
from __future__ import annotations

import json
from typing import Mapping

import httpx

from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, header_placement
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, http_error, post_form_auth, redact, require_audio, secret_values,
)
from app.utils.pure.voice_speed import ProtocolSpeed

PLACEMENT = header_placement()
_KIND_BY_ERR_NO = {
    6: "permission", 13: "rate_limited", 15: "rate_limited", 18: "rate_limited",
    16: "bad_request", 501: "bad_request", 502: "auth", 503: "server_error",
    513: "bad_request",
}


def _error_from_payload(payload, secrets: tuple[str, ...]) -> VoiceSynthError:
    if not isinstance(payload, dict):
        return VoiceSynthError("http_error", "百度语音合成失败：返回内容无法解析")
    try:
        code = int(payload.get("err_no") or 0)
    except (TypeError, ValueError):
        code = 0
    message = str(payload.get("err_msg") or "")
    kind = _KIND_BY_ERR_NO.get(code, "http_error")
    return VoiceSynthError(kind, f"百度语音合成失败（{code}）：{redact(message, secrets)}")


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    form = {
        "tex": text,
        "cuid": "aischat",
        "ctp": "1",
        "lan": "zh",
        "per": str(voice_id).strip(),
        "aue": "3",
        "pit": "5",
        "vol": "5",
    }
    if speed is not None:
        form["spd"] = str(int(speed))
    resp = await post_form_auth(
        client, f"{base_of(base_url)}/text2audio",
        form=form, auth_scheme="api-key", credentials=credentials, params=PLACEMENT,
    )
    secrets = secret_values(API_KEY_SCHEME, credentials)
    content_type = (resp.headers.get("content-type") or "").lower()
    if resp.status_code != 200:
        if "json" in content_type:
            try:
                raise _error_from_payload(resp.json(), secrets) from None
            except ValueError:
                pass
        raise http_error(resp, secrets, "百度语音合成失败")
    if content_type.startswith("audio"):
        return require_audio(resp.content, "百度 ")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise VoiceSynthError("http_error", f"百度返回的不是音频：{exc}") from exc
    raise _error_from_payload(payload, secrets)


ADAPTER = SpeechAdapter(
    key="baidu-tts",
    family="baidu-tts",
    branch="baidu",
    branch_label="百度智能云",
    branch_summary="Bearer 鉴权；表单参数含 tex、per、aue=3；成功直接返回 mp3，失败按 Content-Type 识别 JSON 错误。",
    auth_scheme="api-key",
    auth_params=PLACEMENT,
    synthesize=synthesize,
    speed=ProtocolSpeed(field="spd", minimum=0, maximum=15, integer=True),
)

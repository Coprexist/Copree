"""Azure AI Speech 语音合成族（azure-speech）：POST /cognitiveservices/v1。

SSML 请求体；凭据为订阅密钥与区域。X-Microsoft-OutputFormat 选择 mp3 输出，
响应体直接是 mp3 字节。区域同时决定 {region}.tts.speech.microsoft.com 端点。
"""
from __future__ import annotations

from typing import Mapping
from xml.sax.saxutils import escape

import httpx

from app.services.protocols.auth import scheme_for
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, http_error, post_bytes_auth, secret_values,
)

OUTPUT_FORMAT = "audio-24khz-48kbitrate-mono-mp3"
AUTH_SCHEME = "azure-speech"


def _endpoint(base_url: str, region: str) -> str:
    base = base_of(base_url) or "https://<region>.tts.speech.microsoft.com"
    base = base.replace("<region>", region).replace("{region}", region).rstrip("/")
    if base.endswith("/cognitiveservices/v1"):
        return base
    return f"{base}/cognitiveservices/v1"


def _ssml(voice_id: str, text: str) -> tuple[str, str]:
    parts = voice_id.split("-")
    lang = "-".join(parts[:2]) if len(parts) >= 2 else "zh-CN"
    body = (
        "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' "
        "xmlns:mstts='https://www.w3.org/2001/mstts' "
        f"xml:lang='{escape(lang, {chr(39): '&apos;'})}'>"
        f"<voice name='{escape(voice_id, {chr(39): '&apos;'})}'>"
        f"{escape(text)}</voice></speak>"
    )
    return lang, body


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    region = str(credentials.get("region") or "").strip()
    if not region:
        raise VoiceSynthError("bad_request", "Azure Speech 需要填写区域（region）")
    _, body = _ssml(voice_id, text)
    resp = await post_bytes_auth(
        client, _endpoint(base_url, region),
        body=body.encode("utf-8"), content_type="application/ssml+xml",
        auth_scheme=AUTH_SCHEME, credentials=credentials,
        headers={
            "X-Microsoft-OutputFormat": OUTPUT_FORMAT,
            "User-Agent": "aischat-tts",
        },
    )
    secrets = secret_values(scheme_for(AUTH_SCHEME), credentials)
    if resp.status_code != 200:
        raise http_error(resp, secrets, "Azure Speech 语音合成失败")
    if len(resp.content) < 512:
        raise VoiceSynthError(
            "http_error", f"Azure Speech 只返回了 {len(resp.content)} 字节，不足 512 字节，不是有效音频",
        )
    return resp.content


ADAPTER = SpeechAdapter(
    key="azure-speech",
    family="azure-speech",
    branch="azure",
    branch_label="Azure AI Speech",
    branch_summary="订阅密钥与区域鉴权；SSML 传音色与文本；X-Microsoft-OutputFormat 指定 mp3。",
    auth_scheme=AUTH_SCHEME,
    synthesize=synthesize,
)

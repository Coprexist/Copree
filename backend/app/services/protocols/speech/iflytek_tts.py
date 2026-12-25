"""讯飞在线语音合成族（iflytek-tts）：WebSocket /v2/tts。

握手地址由 app_id、api_key、api_secret 生成授权参数（iflytek-ws 认证方案）；
连接后发送一条 JSON，音频在 data.audio 中以 Base64 分片返回，aue=lame 输出 mp3。
服务端可能把一条 JSON 拆成多个 WS 帧，这里按流式 JSON 累积解析。
"""
from __future__ import annotations

import asyncio
import base64
import json
from typing import Mapping

import httpx

from app.services.protocols.auth import apply_auth_sync, scheme_for
from app.services.protocols.auth.base import AuthRequest
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    SYNTH_TIMEOUT, VoiceSynthError, base_of, redact, require_audio, secret_values,
)
from app.utils.pure.voice_speed import ProtocolSpeed

AUTH_SCHEME = "iflytek-ws"

# 业务错误码 → 失败分类；未列出的归 http_error
_CODE_KINDS = {
    10005: "auth", 10006: "bad_request", 10007: "bad_request", 10008: "bad_request",
    11200: "permission", 11201: "permission", 11202: "permission",
    10110: "auth", 10160: "quota", 10161: "quota",
}


def _raise_code(code: int, message: str, secrets: tuple[str, ...]) -> None:
    kind = _CODE_KINDS.get(code, "http_error")
    raise VoiceSynthError(kind, f"讯飞语音合成失败（{code}）：{redact(message, secrets)}")


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus

    scheme = scheme_for(AUTH_SCHEME)
    base = base_of(base_url)
    # 厂商行的 Base URL 统一按根地址填写（https），连接时换成 WebSocket 协议
    if base.startswith("https://"):
        base = "wss://" + base[len("https://"):]
    elif base.startswith("http://"):
        base = "ws://" + base[len("http://"):]
    url = f"{base}/v2/tts"
    req = apply_auth_sync(scheme, AuthRequest("GET", url), credentials or {}, {})
    secrets = secret_values(scheme, credentials)
    business = {
        "aue": "lame",
        "sfl": 1,
        "vcn": voice_id,
        "tte": "UTF8",
        "auf": "audio/L16;rate=16000",
    }
    if speed is not None:
        business["speed"] = int(speed)
    payload = {
        "common": {"app_id": str(credentials.get("app_id") or "")},
        "business": business,
        "data": {
            "text": base64.b64encode(text.encode("utf-8")).decode("ascii"),
            "status": 2,
        },
    }
    audio = bytearray()
    decoder = json.JSONDecoder()
    buffer = ""
    finished = False
    try:
        async with connect(
            req.url,
            open_timeout=SYNTH_TIMEOUT,
            close_timeout=5.0,
            max_size=None,
        ) as ws:
            await ws.send(json.dumps(payload, ensure_ascii=False))
            while not finished:
                message = await asyncio.wait_for(ws.recv(), timeout=SYNTH_TIMEOUT)
                if isinstance(message, bytes):
                    message = message.decode("utf-8", "ignore")
                buffer += message
                while buffer:
                    stripped = buffer.lstrip()
                    try:
                        frame, index = decoder.raw_decode(stripped)
                    except ValueError:
                        buffer = stripped
                        break
                    buffer = stripped[index:]
                    if not isinstance(frame, dict):
                        continue
                    code = int(frame.get("code") or 0)
                    if code != 0:
                        _raise_code(code, str(frame.get("message") or ""), secrets)
                    data = frame.get("data") or {}
                    encoded = data.get("audio")
                    if isinstance(encoded, str) and encoded:
                        try:
                            audio.extend(base64.b64decode(encoded))
                        except (ValueError, TypeError) as exc:
                            raise VoiceSynthError("http_error", f"讯飞音频解码失败：{exc}") from exc
                    if int(data.get("status") or 0) == 2:
                        finished = True
                        break
    except asyncio.TimeoutError as exc:
        raise VoiceSynthError("timeout", "讯飞语音合成超时") from exc
    except InvalidStatus as exc:
        status = getattr(getattr(exc, "response", None), "status_code", 0)
        kind = "auth" if status in (401, 403) else "network"
        raise VoiceSynthError(kind, f"讯飞语音合成握手失败（HTTP {status}）") from exc
    except (InvalidHandshake, ConnectionClosed, OSError) as exc:
        raise VoiceSynthError("network", f"讯飞语音合成连接失败：{exc}") from exc
    if not audio:
        raise VoiceSynthError("http_error", "讯飞没有返回音频")
    return require_audio(bytes(audio), "讯飞 ")


ADAPTER = SpeechAdapter(
    key="iflytek-tts",
    family="iflytek-tts",
    branch="iflytek",
    branch_label="讯飞开放平台",
    branch_summary="WebSocket /v2/tts；URL 签名鉴权；aue=lame 输出 mp3，音频为 Base64 分片。",
    auth_scheme=AUTH_SCHEME,
    synthesize=synthesize,
    speed=ProtocolSpeed(field="business.speed", minimum=0, maximum=100, integer=True),
)

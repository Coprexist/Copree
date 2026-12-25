"""MiniMax 语音合成族（minimax-tts）：t2a_v2。

两个与别家不同的地方，都收在这个文件里：
- 音频在 JSON 的 data.audio 里，是 hex 字符串，不在 HTTP body；
- 业务错误也是 HTTP 200，必须解 base_resp。
"""
from __future__ import annotations

from typing import Mapping

import httpx

from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, header_placement
from app.services.protocols.base import SpeechAdapter
from app.services.protocols.speech.common import (
    VoiceSynthError, base_of, http_error, post_json_auth, redact, secret_values,
)
from app.utils.pure.voice_speed import ProtocolSpeed

MINIMAX_DEFAULT_MODEL = "speech-02-hd"
PLACEMENT = header_placement()


def _check_body(payload, secret: str | tuple[str, ...] | None) -> None:
    if not isinstance(payload, dict):
        raise VoiceSynthError("http_error", "MiniMax 返回的不是 JSON")
    base = payload.get("base_resp") or {}
    try:
        code = int(base.get("status_code") or 0)
    except (TypeError, ValueError):
        code = 0
    if code == 0:
        return
    msg = str(base.get("status_msg") or "")
    kind = "quota" if code in (1008, 2053, 2056, 2067) else (
        "auth" if code in (1004, 2049) else (
            "rate_limited" if code in (1002, 2045, 2046, 2047) else "http_error"))
    raise VoiceSynthError(kind, f"MiniMax 合成失败（{code}）：{redact(msg, secret)}")


async def synthesize(
    client: httpx.AsyncClient, *,
    base_url: str, credentials: Mapping[str, str], voice_id: str, text: str,
    style: str = "", model: str = "", speed: float | None = None,
) -> bytes:
    voice_setting: dict = {"voice_id": voice_id, "vol": 1, "pitch": 0}
    if speed is not None:
        voice_setting["speed"] = speed
    resp = await post_json_auth(
        client, f"{base_of(base_url)}/t2a_v2",
        body={
            "model": (model or "").strip() or MINIMAX_DEFAULT_MODEL,
            "text": text,
            "stream": False,
            "voice_setting": voice_setting,
            "audio_setting": {"sample_rate": 24000, "bitrate": 128000,
                              "format": "mp3", "channel": 1},
        },
        auth_scheme="api-key", credentials=credentials, params=PLACEMENT,
    )
    secrets = secret_values(API_KEY_SCHEME, credentials)
    if resp.status_code != 200:
        raise http_error(resp, secrets, "MiniMax 合成失败")
    try:
        payload = resp.json()
    except ValueError as e:
        raise VoiceSynthError("http_error", f"MiniMax 返回的不是 JSON：{e}") from e
    _check_body(payload, secrets)
    hex_audio = str(((payload.get("data") or {}) or {}).get("audio") or "")
    if not hex_audio:
        raise VoiceSynthError("http_error", "MiniMax 没有返回音频")
    try:
        return bytes.fromhex(hex_audio)
    except ValueError as e:
        raise VoiceSynthError("http_error", f"MiniMax 音频解码失败：{e}") from e


ADAPTER = SpeechAdapter(
    key="minimax-tts",
    family="minimax-tts",
    branch="minimax",
    branch_label="MiniMax",
    branch_summary="音频为 data.audio 的 hex 字符串；先解 base_resp.status_code 判业务错误。",
    auth_scheme="api-key",
    auth_params=PLACEMENT,
    synthesize=synthesize,
    speed=ProtocolSpeed(field="voice_setting.speed", minimum=0.5, maximum=2.0),
)

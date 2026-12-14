"""讯飞超拟人交互（SparkOS）的事件映射。

协议是讯飞自家的 header / parameter / payload JSON：第一帧发送完整配置并带
header.status=0、payload.audio.status=0；后续音频帧只带关键 header 与音频字段。
回复文本在 payload.nlp.text（Base64），合成音频在 payload.tts.audio（Base64），
输出为 16 kHz 16-bit 单声道 PCM。
"""
from __future__ import annotations

import base64
import json

from app.services.realtime.session import (
    EV_AUDIO,
    EV_CLOSED,
    EV_ERROR,
    EV_READY,
    EV_TRANSCRIPT,
    EV_USER_TRANSCRIPT,
    ProviderAdapter,
    ServerEvent,
    SessionConfig,
    SessionItem,
)

UID = "aischat"
STMID = "0"
SCENE = "sos_app"
INPUT_SAMPLE_RATE = 16000
DEFAULT_VOICE = "x5_lingfeiyi_flow"


def _app_id(config: SessionConfig | None) -> str:
    if config is None:
        return ""
    return str((config.credentials or {}).get("app_id") or "")


def _audio_format(status: int, *, sample_rate: int = INPUT_SAMPLE_RATE) -> dict:
    return {
        "status": status,
        "encoding": "raw",
        "sample_rate": sample_rate,
        "channels": 1,
        "bit_depth": 16,
    }


def session_update(config: SessionConfig) -> dict:
    nlp: dict = {"encoding": "utf8", "compress": "raw", "format": "json"}
    if config.instructions:
        nlp["prompt"] = config.instructions
    nlp["new_session"] = "true"
    voice = config.voice or DEFAULT_VOICE
    return {
        "header": {
            "app_id": _app_id(config),
            "uid": UID,
            "status": 0,
            "stmid": STMID,
            "scene": SCENE,
            "interact_mode": "continuous",
        },
        "parameter": {
            "iat": {
                "iat": {"encoding": "utf8", "compress": "raw", "format": "json"},
                "vgap": 50,
            },
            "nlp": {"nlp": nlp},
            "tts": {
                "vcn": voice,
                "speed": 50,
                "volume": 50,
                "pitch": 50,
                "tts": {
                    "encoding": "raw",
                    "sample_rate": INPUT_SAMPLE_RATE,
                    "channels": 1,
                    "bit_depth": 16,
                    "frame_size": 0,
                },
            },
        },
        "payload": {
            "audio": {**_audio_format(0), "audio": ""},
        },
    }


def audio_append(pcm: bytes, config: SessionConfig | None = None) -> dict:
    return {
        "header": {
            "app_id": _app_id(config),
            "uid": UID,
            "status": 1,
            "stmid": STMID,
            "scene": SCENE,
        },
        "payload": {
            "audio": {
                **_audio_format(1),
                "audio": base64.b64encode(pcm).decode("ascii"),
            },
        },
    }


def item_event(item: SessionItem) -> dict:
    """讯飞超拟人交互以音频为输入：文字项不在协议内，返回空对象避免打断音频流。"""
    return {}


def close_event(config: SessionConfig | None = None) -> dict:
    return {
        "header": {
            "app_id": _app_id(config),
            "uid": UID,
            "status": 2,
            "stmid": STMID,
            "scene": SCENE,
        },
        "payload": {"audio": {**_audio_format(2), "audio": ""}},
    }


def _decode_text(value: str) -> str:
    """讯飞文本字段可能是 Base64 编码的 UTF-8：解不出来时按原样返回。"""
    if not value:
        return ""
    try:
        decoded = base64.b64decode(value, validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return value
    return decoded


def _user_text(raw: str) -> str:
    try:
        data = json.loads(base64.b64decode(raw, validate=True).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return ""
    if not isinstance(data, dict) or not data.get("ls"):
        return ""
    words = [
        str(word.get("w") or "")
        for segment in data.get("ws") or []
        for word in (segment.get("cw") or [])
    ]
    return "".join(words)


def parse_event(payload: dict) -> ServerEvent | list[ServerEvent] | None:
    header = payload.get("header") or {}
    try:
        code = int(header.get("code") or 0)
    except (TypeError, ValueError):
        code = 0
    if code != 0:
        message = str(header.get("message") or "")
        return ServerEvent(
            type=EV_ERROR, detail=f"讯飞实时语音错误（{code}）：{message}",
        )
    body = payload.get("payload")
    if not body:
        return ServerEvent(type=EV_READY)

    events: list[ServerEvent] = []
    event = body.get("event") or {}
    raw_event = event.get("text")
    if isinstance(raw_event, str) and raw_event:
        try:
            data = json.loads(_decode_text(raw_event))
        except (ValueError, TypeError):
            data = {}
        if isinstance(data, dict) and data.get("key") == "Silence":
            events.append(ServerEvent(type=EV_CLOSED))

    iat = body.get("iat") or {}
    user_text = _user_text(str(iat.get("text") or ""))
    if user_text:
        events.append(ServerEvent(type=EV_USER_TRANSCRIPT, text=user_text))

    nlp = body.get("nlp") or {}
    transcript = _decode_text(str(nlp.get("text") or ""))
    if transcript:
        events.append(ServerEvent(type=EV_TRANSCRIPT, text=transcript))

    tts = body.get("tts") or {}
    encoded = tts.get("audio")
    if isinstance(encoded, str) and encoded:
        try:
            audio = base64.b64decode(encoded)
        except (ValueError, TypeError):
            audio = b""
        if audio:
            try:
                rate = int(tts.get("sample_rate") or INPUT_SAMPLE_RATE)
            except (TypeError, ValueError):
                rate = INPUT_SAMPLE_RATE
            events.append(ServerEvent(type=EV_AUDIO, audio=audio, sample_rate=rate))

    if not events:
        return None
    return events[0] if len(events) == 1 else events


ADAPTER = ProviderAdapter(
    name="iflytek-realtime",
    session_update=session_update,
    audio_append=audio_append,
    item_event=item_event,
    parse_event=parse_event,
    close_event=close_event,
)

__all__ = [
    "ADAPTER", "INPUT_SAMPLE_RATE", "audio_append", "close_event", "item_event",
    "parse_event", "session_update",
]

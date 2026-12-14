"""火山引擎豆包实时语音（Seeduplex）的事件映射。

协议为 Realtime 风格的自研 JSON 事件：建会话用 session.create，会话配置生效发
session.created / session.updated；下行音频是 response.output_audio.delta 里的 Base64，
按 session.audio.output.format 声明的 pcm_s16le 24 kHz 解码。
"""
from __future__ import annotations

import base64
import uuid

from app.services.realtime.session import (
    EV_AUDIO,
    EV_CLOSED,
    EV_DELEGATION,
    EV_ERROR,
    EV_READY,
    EV_TRANSCRIPT,
    EV_USER_TRANSCRIPT,
    ITEM_FUNCTION_OUTPUT,
    ProviderAdapter,
    ServerEvent,
    SessionConfig,
    SessionItem,
)

OUTPUT_SAMPLE_RATE = 24000


def _event_id() -> str:
    return uuid.uuid4().hex


def session_update(config: SessionConfig) -> dict:
    audio: dict = {
        "input": {"format": {"type": "pcm", "rate": 16000}},
        "output": {"format": {"type": "pcm_s16le", "rate": OUTPUT_SAMPLE_RATE}},
    }
    if config.voice:
        audio["output"]["voice"] = config.voice
    session: dict = {"model": config.model or "1.2.6.1", "audio": audio}
    if config.instructions:
        session["instructions"] = config.instructions
    if config.tools:
        session["tools"] = list(config.tools)
    return {"type": "session.create", "event_id": _event_id(), "session": session}


def audio_append(pcm: bytes, config: SessionConfig | None = None) -> dict:
    return {
        "type": "input_audio_buffer.append",
        "event_id": _event_id(),
        "audio": base64.b64encode(pcm).decode("ascii"),
    }


def item_event(item: SessionItem) -> dict:
    if item.kind == ITEM_FUNCTION_OUTPUT:
        return {
            "type": "conversation.item.create",
            "event_id": _event_id(),
            "item": {
                "type": "function_call_output",
                "call_id": item.call_id,
                "output": item.output,
            },
        }
    return {
        "type": "conversation.item.create",
        "event_id": _event_id(),
        "item": {
            "type": "message",
            "role": item.role or "user",
            "content": [{"type": "input_text", "text": item.text}],
        },
    }


def _audio(payload: dict) -> bytes:
    try:
        return base64.b64decode(payload.get("delta", "") or "")
    except (ValueError, TypeError):
        return b""


def _error_detail(error) -> str:
    if isinstance(error, dict):
        return str(error.get("message") or error)
    return str(error or "实时语音错误")


def _usage_seconds(payload: dict) -> float:
    for key in ("session_duration_seconds", "duration_seconds"):
        try:
            value = float(payload.get(key) or 0)
        except (TypeError, ValueError):
            value = 0.0
        if value:
            return value
    usage = payload.get("usage") or {}
    if isinstance(usage, dict):
        try:
            return float(usage.get("seconds") or usage.get("duration") or 0)
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def parse_event(payload: dict) -> ServerEvent | None:
    kind = payload.get("type", "")
    if kind in ("session.created", "session.updated"):
        return ServerEvent(type=EV_READY)
    if kind == "response.output_audio.delta":
        return ServerEvent(
            type=EV_AUDIO, audio=_audio(payload), sample_rate=OUTPUT_SAMPLE_RATE,
        )
    if kind in ("response.output_audio_transcript.delta", "response.output_text.delta"):
        return ServerEvent(
            type=EV_TRANSCRIPT, text=str(payload.get("delta") or payload.get("text") or ""),
        )
    if kind == "conversation.item.input_audio_transcription.completed":
        return ServerEvent(type=EV_USER_TRANSCRIPT, text=str(payload.get("transcript") or ""))
    if kind == "response.function_call_arguments.done":
        return ServerEvent(
            type=EV_DELEGATION,
            call_id=str(payload.get("call_id") or ""),
            summary=str(payload.get("name") or ""),
        )
    if kind == "session.closed":
        return ServerEvent(type=EV_CLOSED, usage_seconds=_usage_seconds(payload))
    if kind == "error":
        return ServerEvent(type=EV_ERROR, detail=_error_detail(payload.get("error")))
    return None


def close_event(config: SessionConfig | None = None) -> dict:
    return {"type": "session.close", "event_id": _event_id()}


ADAPTER = ProviderAdapter(
    name="volcengine-seeduplex",
    session_update=session_update,
    audio_append=audio_append,
    item_event=item_event,
    parse_event=parse_event,
    close_event=close_event,
)

__all__ = [
    "ADAPTER", "OUTPUT_SAMPLE_RATE", "audio_append", "close_event", "item_event",
    "parse_event", "session_update",
]

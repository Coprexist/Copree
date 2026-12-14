"""智谱 GLM-Realtime 的事件映射。

事件名与 OpenAI Realtime 近似：session.update、input_audio_buffer.append、
response.audio.delta、response.done、error；输出固定为 PCM 24 kHz 单声道 16-bit。
智谱默认使用 client_vad，本平台不发送 commit 与 response.create，因此显式改为 server_vad。
"""
from __future__ import annotations

import base64
import uuid

from app.services.realtime.session import (
    EV_AUDIO,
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
    session: dict = {
        "model": config.model,
        "modalities": ["text", "audio"],
        "input_audio_format": "pcm16",
        "output_audio_format": "pcm",
        "turn_detection": {"type": "server_vad"},
    }
    if config.instructions:
        session["instructions"] = config.instructions
    if config.voice:
        session["voice"] = config.voice
    if config.tools:
        session["tools"] = list(config.tools)
    return {"type": "session.update", "event_id": _event_id(), "session": session}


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


def parse_event(payload: dict) -> ServerEvent | None:
    kind = payload.get("type", "")
    if kind == "session.created":
        return None
    if kind == "session.updated":
        return ServerEvent(type=EV_READY)
    if kind == "response.audio.delta":
        return ServerEvent(
            type=EV_AUDIO, audio=_audio(payload), sample_rate=OUTPUT_SAMPLE_RATE,
        )
    if kind == "response.audio_transcript.delta":
        return ServerEvent(type=EV_TRANSCRIPT, text=str(payload.get("delta") or ""))
    if kind == "response.text.delta":
        return ServerEvent(type=EV_TRANSCRIPT, text=str(payload.get("delta") or ""))
    if kind == "conversation.item.input_audio_transcription.completed":
        return ServerEvent(type=EV_USER_TRANSCRIPT, text=str(payload.get("transcript") or ""))
    if kind == "response.function_call_arguments.done":
        return ServerEvent(
            type=EV_DELEGATION,
            call_id=str(payload.get("call_id") or ""),
            summary=str(payload.get("name") or ""),
        )
    if kind == "error":
        return ServerEvent(type=EV_ERROR, detail=_error_detail(payload.get("error")))
    return None


def close_event(config: SessionConfig | None = None) -> None:
    """智谱没有会话关闭事件：断开连接即结束。"""
    return None


ADAPTER = ProviderAdapter(
    name="zhipu-realtime",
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

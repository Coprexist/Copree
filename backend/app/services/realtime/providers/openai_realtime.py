"""OpenAI Realtime 的事件映射。

与 Qwen 适配器同构：只翻译事件名与载荷，不负责连接与分帧。
两家字段对照见 docs/dev/realtime_voice.md §4；差异集中在这个文件与 qwen_live.py 两处。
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


def _event_id() -> str:
    return uuid.uuid4().hex


def session_update(config: SessionConfig) -> dict:
    session: dict = {
        "type": "realtime",
        "model": config.model,
        "modalities": ["text", "audio"],
        "input_audio_format": "pcm16",
        "output_audio_format": "pcm16",
    }
    if config.instructions:
        session["instructions"] = config.instructions
    if config.voice:
        session["voice"] = config.voice
    if config.duplex:
        session["turn_detection"] = None          # 全双工：不做服务端 VAD 断句
    else:
        session["turn_detection"] = {"type": "server_vad"}
    if config.tools:
        session["tools"] = list(config.tools)
    return {"type": "session.update", "event_id": _event_id(), "session": session}


def audio_append(pcm: bytes) -> dict:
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


def parse_event(payload: dict) -> ServerEvent | None:
    kind = payload.get("type", "")
    if kind == "session.updated":
        return ServerEvent(type=EV_READY)
    if kind == "response.audio.delta":
        return ServerEvent(type=EV_AUDIO, audio=_audio(payload))
    if kind == "response.audio_transcript.delta":
        return ServerEvent(type=EV_TRANSCRIPT, text=payload.get("delta", ""))
    if kind == "conversation.item.input_audio_transcription.completed":
        return ServerEvent(type=EV_USER_TRANSCRIPT, text=payload.get("transcript", ""))
    if kind == "response.function_call_arguments.done":
        return ServerEvent(
            type=EV_DELEGATION,
            call_id=payload.get("call_id", ""),
            summary=payload.get("name", ""),
        )
    if kind == "error":
        error = payload.get("error") or {}
        return ServerEvent(type=EV_ERROR, detail=str(error.get("message") or error))
    return None


def close_event() -> None:
    """OpenAI 没有会话关闭事件：断开连接即结束。"""
    return None


def auth_headers(api_key: str) -> dict[str, str]:
    """OpenAI 除 Bearer 外还要声明 Realtime 的 beta 能力（预览模型必需，正式模型忽略）。"""
    return {"Authorization": f"Bearer {api_key}", "OpenAI-Beta": "realtime=v1"}


ADAPTER = ProviderAdapter(
    name="openai-realtime",
    session_update=session_update,
    audio_append=audio_append,
    item_event=item_event,
    parse_event=parse_event,
    close_event=close_event,
    auth_headers=auth_headers,
)

__all__ = [
    "ADAPTER", "audio_append", "auth_headers", "close_event", "item_event",
    "parse_event", "session_update",
]

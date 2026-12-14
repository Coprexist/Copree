"""Qwen-Audio-Live 的事件映射。

只管「翻译」：把厂商无关的 `SessionItem` / `SessionConfig` 翻成它的事件名，把它的
服务端事件翻成 `ServerEvent`。连接、分帧与重连在会话实现里，不在这里。

事件对照见 docs/dev/realtime_voice.md §4。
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
    EV_USAGE,
    EV_USER_TRANSCRIPT,
    ITEM_FUNCTION_OUTPUT,
    ITEM_MESSAGE,
    ProviderAdapter,
    ServerEvent,
    SessionConfig,
    SessionItem,
)


def _event_id() -> str:
    return uuid.uuid4().hex


def session_update(config: SessionConfig) -> dict:
    """开场配置：Qwen 的 instructions 会整体替换内置提示词，必须写完整。"""
    session: dict = {
        "model": config.model,
        "modalities": ["text", "audio"],
        "delegation": {"type": config.delegation},
    }
    if config.instructions:
        session["instructions"] = config.instructions
    if config.voice:
        session["voice"] = config.voice
    if config.duplex:
        session["turn_detection"] = {"type": "duplex"}
    if config.delegation == "responses" and config.response_model:
        session["delegation"]["responses"] = {"model": config.response_model}
    if config.tools:
        session["tools"] = list(config.tools)
    return {"type": "session.update", "event_id": _event_id(), "session": session}


def audio_append(pcm: bytes, config: SessionConfig | None = None) -> dict:
    return {
        "type": "session.input_audio.append",
        "event_id": _event_id(),
        "audio": base64.b64encode(pcm).decode("ascii"),
    }


def item_event(item: SessionItem) -> dict:
    if item.kind == ITEM_FUNCTION_OUTPUT:
        return {
            "type": "session.item.create",
            "event_id": _event_id(),
            "item": {
                "type": "function_call_output",
                "call_id": item.call_id,
                "output": item.output,
            },
        }
    return {
        "type": "session.item.create",
        "event_id": _event_id(),
        "item": {
            "role": item.role or "user",
            "type": "message",
            "content": [{"type": "input_text", "text": item.text}],
        },
    }


def _audio(payload: dict) -> bytes:
    try:
        return base64.b64decode(payload.get("delta", "") or "")
    except (ValueError, TypeError):
        return b""


def parse_event(payload: dict) -> ServerEvent | None:
    """服务端事件 → 归一事件；本模块不认识的事件返回 None。"""
    kind = payload.get("type", "")
    if kind == "session.updated":
        return ServerEvent(type=EV_READY)
    if kind == "session.output_audio.delta":
        return ServerEvent(type=EV_AUDIO, audio=_audio(payload))
    if kind == "session.output_transcript.delta":
        return ServerEvent(type=EV_TRANSCRIPT, text=payload.get("delta", ""))
    if kind == "session.input_transcript.delta":
        return ServerEvent(type=EV_USER_TRANSCRIPT, text=payload.get("delta", ""))
    if kind == "session.delegation.created":
        return ServerEvent(
            type=EV_DELEGATION,
            call_id=payload.get("delegation_id", ""),
            summary=payload.get("summary", ""),
        )
    if kind == "session.usage.updated":
        usage = payload.get("usage") or {}
        return ServerEvent(type=EV_USAGE, usage_seconds=float(usage.get("seconds", 0) or 0))
    if kind == "session.closed":
        usage = payload.get("usage") or {}
        return ServerEvent(type=EV_CLOSED, usage_seconds=float(usage.get("seconds", 0) or 0))
    if kind == "error":
        error = payload.get("error") or {}
        return ServerEvent(type=EV_ERROR, detail=str(error.get("message") or error))
    return None


def close_event(config: SessionConfig | None = None) -> dict:
    """Qwen 需要显式的 session.close，并等 session.closed。"""
    return {"type": "session.close", "event_id": _event_id()}


ADAPTER = ProviderAdapter(
    name="qwen-live",
    session_update=session_update,
    audio_append=audio_append,
    item_event=item_event,
    parse_event=parse_event,
    close_event=close_event,
)

__all__ = ["ADAPTER", "audio_append", "close_event", "item_event", "parse_event", "session_update"]

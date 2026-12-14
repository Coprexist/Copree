"""Gemini Live（BidiGenerateContent）的事件映射。

所有帧为 JSON：首帧 setup 声明模型、音色、系统指令与输出转写；之后 realtimeInput 上传
16 kHz PCM，服务端在 serverContent.modelTurn.parts[].inlineData 返回 Base64 的 24 kHz PCM。
"""
from __future__ import annotations

import base64
import re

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

DEFAULT_MODEL = "gemini-4-live"
DEFAULT_VOICE = "Kore"
OUTPUT_SAMPLE_RATE = 24000
_RATE = re.compile(r"rate=(\d+)")


def session_update(config: SessionConfig) -> dict:
    generation_config = {
        "responseModalities": ["AUDIO"],
        "speechConfig": {
            "voiceConfig": {
                "prebuiltVoiceConfig": {"voiceName": config.voice or DEFAULT_VOICE},
            },
        },
    }
    setup: dict = {
        "model": f"models/{config.model or DEFAULT_MODEL}",
        "generationConfig": generation_config,
        "realtimeInputConfig": {"automaticActivityDetection": {"disabled": False}},
        "outputAudioTranscription": {},
    }
    if config.instructions:
        setup["systemInstruction"] = {"parts": [{"text": config.instructions}]}
    return {"setup": setup}


def audio_append(pcm: bytes, config: SessionConfig | None = None) -> dict:
    return {
        "realtimeInput": {
            "audio": {
                "data": base64.b64encode(pcm).decode("ascii"),
                "mimeType": "audio/pcm;rate=16000",
            },
        },
    }


def item_event(item: SessionItem) -> dict:
    if item.kind == ITEM_FUNCTION_OUTPUT:
        return {
            "toolResponse": {
                "functionResponses": [{
                    "id": item.call_id,
                    "name": item.call_id,
                    "response": {"result": item.output},
                }],
            },
        }
    return {
        "clientContent": {
            "turns": [{"role": "user", "parts": [{"text": item.text}]}],
            "turnComplete": True,
        },
    }


def _audio_rate(mime: str) -> int:
    match = _RATE.search(str(mime or ""))
    return int(match.group(1)) if match else OUTPUT_SAMPLE_RATE


def parse_event(payload: dict) -> ServerEvent | list[ServerEvent] | None:
    if "setupComplete" in payload:
        return ServerEvent(type=EV_READY)
    events: list[ServerEvent] = []
    server = payload.get("serverContent")
    if isinstance(server, dict):
        turn = server.get("modelTurn") or {}
        for part in turn.get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data") or {}
            mime = str(inline.get("mimeType") or inline.get("mime_type") or "")
            data = inline.get("data")
            if "audio" in mime and isinstance(data, str) and data:
                try:
                    audio = base64.b64decode(data)
                except (ValueError, TypeError):
                    audio = b""
                if audio:
                    events.append(ServerEvent(
                        type=EV_AUDIO, audio=audio, sample_rate=_audio_rate(mime),
                    ))
        output = server.get("outputTranscription") or {}
        if output.get("text"):
            events.append(ServerEvent(type=EV_TRANSCRIPT, text=str(output["text"])))
        user = server.get("inputTranscription") or {}
        if user.get("text"):
            events.append(ServerEvent(type=EV_USER_TRANSCRIPT, text=str(user["text"])))
    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict):
        for call in tool_call.get("functionCalls") or []:
            events.append(ServerEvent(
                type=EV_DELEGATION,
                call_id=str(call.get("id") or ""),
                summary=str(call.get("name") or ""),
            ))
    if "error" in payload:
        error = payload.get("error") or {}
        detail = error.get("message") if isinstance(error, dict) else error
        events.append(ServerEvent(type=EV_ERROR, detail=str(detail or "Gemini 实时语音错误")))
    if not events:
        return None
    return events[0] if len(events) == 1 else events


def close_event(config: SessionConfig | None = None) -> None:
    return None


ADAPTER = ProviderAdapter(
    name="gemini-live",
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

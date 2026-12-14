"""ElevenLabs ConvAI WebSocket 的事件映射。

事件为扁平 JSON：audio_event.audio_base_64 是下行音频，ping 需要回 pong。
首帧 conversation_initiation_metadata 给出 Agent 的输入/输出音频格式，映射器按连接读取它，
音频事件据此带上采样率；Agent 配置决定音色与提示词。
"""
from __future__ import annotations

import base64
import re

from app.services.realtime.session import (
    EV_AUDIO,
    EV_ERROR,
    EV_READY,
    EV_TRANSCRIPT,
    EV_USER_TRANSCRIPT,
    ProviderAdapter,
    ServerEvent,
    SessionConfig,
    SessionItem,
)
from app.utils.audio_pcm import resample_pcm16

DEFAULT_SAMPLE_RATE = 16000
_PCM_FORMAT = re.compile(r"^pcm_(\d+)$")


def _rate_of(fmt, default: int = DEFAULT_SAMPLE_RATE) -> int:
    match = _PCM_FORMAT.match(str(fmt or ""))
    return int(match.group(1)) if match else default


def build_adapter() -> ProviderAdapter:
    """每次连接生成一份映射：采样率在会话元数据到达后写入闭包。"""
    rates = {"output": DEFAULT_SAMPLE_RATE, "input": DEFAULT_SAMPLE_RATE}

    def session_update(config: SessionConfig) -> dict | None:
        # Agent 自带提示词、音色与轮次检测；不发送覆盖配置，避免未开启 Override 时握手失败
        return None

    def audio_append(pcm: bytes, config: SessionConfig | None = None) -> dict:
        payload = pcm
        if rates["input"] != DEFAULT_SAMPLE_RATE:
            payload = resample_pcm16(pcm, DEFAULT_SAMPLE_RATE, rates["input"])
        return {"user_audio_chunk": base64.b64encode(payload).decode("ascii")}

    def item_event(item: SessionItem) -> dict:
        return {"type": "user_message", "text": item.text}

    def reply_event(payload: dict) -> dict | None:
        if payload.get("type") != "ping":
            return None
        event = payload.get("ping_event") or {}
        return {"type": "pong", "event_id": event.get("event_id")}

    def parse_event(payload: dict) -> ServerEvent | None:
        kind = payload.get("type", "")
        if kind == "conversation_initiation_metadata":
            meta = payload.get("conversation_initiation_metadata_event") or {}
            rates["output"] = _rate_of(meta.get("agent_output_audio_format"))
            rates["input"] = _rate_of(meta.get("user_input_audio_format"))
            return ServerEvent(type=EV_READY)
        if kind == "audio":
            event = payload.get("audio_event") or {}
            encoded = event.get("audio_base_64") or ""
            try:
                audio = base64.b64decode(encoded)
            except (ValueError, TypeError):
                audio = b""
            if not audio:
                return None
            return ServerEvent(type=EV_AUDIO, audio=audio, sample_rate=rates["output"])
        if kind == "user_transcript":
            event = payload.get("user_transcript_event") or {}
            text = str(event.get("user_transcript") or event.get("text") or "")
            return ServerEvent(type=EV_USER_TRANSCRIPT, text=text) if text else None
        if kind == "agent_response":
            event = payload.get("agent_response_event") or {}
            text = str(event.get("agent_response") or "")
            return ServerEvent(type=EV_TRANSCRIPT, text=text) if text else None
        if kind == "client_error":
            error = payload.get("error_event") or {}
            return ServerEvent(
                type=EV_ERROR,
                detail=f"ElevenLabs 实时语音错误（{error.get('code', '')}）："
                       f"{error.get('message', '')}",
            )
        return None

    def close_event(config: SessionConfig | None = None) -> None:
        return None

    return ProviderAdapter(
        name="elevenlabs-convai",
        session_update=session_update,
        audio_append=audio_append,
        item_event=item_event,
        parse_event=parse_event,
        close_event=close_event,
        reply_event=reply_event,
    )


ADAPTER = build_adapter()

__all__ = ["ADAPTER", "build_adapter"]

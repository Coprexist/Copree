"""协议注册表：按 key 取实现，按类别列清单。

登记即生效：前端「选择协议」与后端校验都读这里，不在别处再维护一份协议名字表。
"""
from __future__ import annotations

from app.services.protocols.base import (
    ChatAdapter, ProtocolAdapter, RealtimeAdapter, SpeechAdapter,
)
from app.services.protocols.chat import openai_chat
from app.services.protocols.realtime import openai_realtime, qwen_live
from app.services.protocols.speech import breeze_tts, minimax_tts, openai_speech

ADAPTERS: dict[str, ProtocolAdapter] = {
    adapter.ADAPTER.key: adapter.ADAPTER
    for adapter in (
        openai_chat,
        breeze_tts,
        minimax_tts,
        openai_speech,
        qwen_live,
        openai_realtime,
    )
}


def adapter_for(key: str) -> ProtocolAdapter:
    adapter = ADAPTERS.get(key)
    if adapter is None:
        raise KeyError(f"未知的接入协议：{key}（可用：{', '.join(sorted(ADAPTERS))}）")
    return adapter


def chat_adapter(key: str) -> ChatAdapter:
    adapter = adapter_for(key)
    if not isinstance(adapter, ChatAdapter):
        raise KeyError(f"协议 {key} 不是文字协议")
    return adapter


def speech_adapter(key: str) -> SpeechAdapter:
    adapter = adapter_for(key)
    if not isinstance(adapter, SpeechAdapter):
        raise KeyError(f"协议 {key} 不是语音条协议")
    return adapter


def realtime_adapter(key: str) -> RealtimeAdapter:
    adapter = adapter_for(key)
    if not isinstance(adapter, RealtimeAdapter):
        raise KeyError(f"协议 {key} 不是通话协议")
    return adapter


def protocols_for_kind(kind: str) -> list[dict]:
    """某类别的协议清单（前端选择器用）：顺序按登记顺序，常见的在前。"""
    order = {"openai-chat": 0, "breeze-tts": 1, "openai-speech": 2, "minimax-tts": 3,
             "qwen-live": 4, "openai-realtime": 5}
    rows = [
        {"key": a.key, "label": a.label, "summary": a.summary}
        for a in ADAPTERS.values()
        if protocol_kind(a.key) == kind
    ]
    return sorted(rows, key=lambda r: order.get(r["key"], 99))


def protocol_kind(key: str | None) -> str | None:
    from app.utils.pure.protocols import protocol_kind as kind_of

    return kind_of(key)


def protocol_label(key: str | None) -> str:
    """显示名：报错与界面都用这一份，不另写一张名字表。"""
    adapter = ADAPTERS.get(key or "")
    return adapter.label if adapter else ""


__all__ = [
    "ADAPTERS",
    "adapter_for",
    "chat_adapter",
    "protocol_kind",
    "protocols_for_kind",
    "realtime_adapter",
    "speech_adapter",
]

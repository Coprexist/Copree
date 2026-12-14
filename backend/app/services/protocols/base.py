"""协议适配器的共同形状。

一条协议 = 请求怎么发、回包怎么读。这里只定义三类适配器的数据结构，
实现散在 chat/、speech/、realtime/ 下，一个协议一个文件。

为什么用三个 dataclass 而不是一个带 None 字段的大类：三类动作的签名完全不同
（聊天要 URL+头，合成要音频字节，通话要事件映射）。用联合类型换来的
「if kind == ...」比一个万能对象更清楚，也避免调用方拿到用不了的回调。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable

# 事件映射的接口定义在 realtime/session.py，这里只是引用类型：session 不 import 协议注册表，
# providers 也不 import，依赖是单向的（协议层 → realtime 层的接口，不是反向）。
from app.services.realtime.session import ProviderAdapter


@dataclass(frozen=True)
class ChatAdapter:
    """文字协议：给一次请求的 URL 与鉴权头。"""

    key: str
    label: str
    summary: str
    request_url_and_headers: Callable[[str, str | None], tuple[str, dict[str, str]]]


@dataclass(frozen=True)
class SpeechAdapter:
    """语音条协议：把一段文字合成 mp3 字节。"""

    key: str
    label: str
    summary: str
    synthesize: Callable[..., Awaitable[bytes]]


@dataclass(frozen=True)
class RealtimeAdapter:
    """通话协议：事件名与载荷的映射（实现仍在 services/realtime/providers/）。"""

    key: str
    label: str
    summary: str
    adapter: ProviderAdapter


ProtocolAdapter = ChatAdapter | SpeechAdapter | RealtimeAdapter

__all__ = ["ChatAdapter", "ProtocolAdapter", "RealtimeAdapter", "SpeechAdapter"]

"""协议适配器的共同形状。

结构分两层：
- **协议族**（`ProtocolFamily`）：同一套接口形状、请求策略与响应处理的协议归为一族，
  共性由族写一次；
- **协议分支**（三个 `*Adapter`）：族内对外的一个协议 key，只声明与族不同的点。

厂商与配置档是数据层，不进这里（厂商写地址/模型/音色，配置档写 Key 与模型覆盖）。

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
class ProtocolFamily:
    """协议族：一类接口形状、请求策略与响应处理的共同定义。

    族记录显示名、说明与所属类别；共性实现（鉴权骨架、地址规则、请求体、
    响应/事件解析、错误形状与转码）在实现模块里，由同族分支共用。
    """

    key: str
    label: str
    summary: str
    kind: str


@dataclass(frozen=True)
class ChatAdapter:
    """文字协议分支：给一次请求的 URL 与鉴权头。"""

    key: str
    family: str
    branch: str
    branch_label: str
    branch_summary: str
    request_url_and_headers: Callable[[str, str | None], tuple[str, dict[str, str]]]


@dataclass(frozen=True)
class SpeechAdapter:
    """语音条协议分支：把一段文字合成 mp3 字节。"""

    key: str
    family: str
    branch: str
    branch_label: str
    branch_summary: str
    synthesize: Callable[..., Awaitable[bytes]]


@dataclass(frozen=True)
class RealtimeAdapter:
    """通话协议分支：事件名与载荷的映射（实现仍在 services/realtime/providers/）。"""

    key: str
    family: str
    branch: str
    branch_label: str
    branch_summary: str
    adapter: ProviderAdapter


ProtocolAdapter = ChatAdapter | SpeechAdapter | RealtimeAdapter

__all__ = [
    "ChatAdapter",
    "ProtocolAdapter",
    "ProtocolFamily",
    "RealtimeAdapter",
    "SpeechAdapter",
]

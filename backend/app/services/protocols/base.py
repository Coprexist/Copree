"""协议适配器的共同形状。

结构分三层：
- **协议族**（`ProtocolFamily`）：同一套接口形状、请求策略与响应处理的协议归为一族，共性由族写一次；
- **协议分支**（三个 `*Adapter`）：族内对外的一个协议 key，只声明与族不同的点；
- **认证方案**（`auth_scheme`，见 auth/）：凭据字段与鉴权实现，分支引用方案并声明放置参数。
  一个分支当前只引用一种方案；多认证方式（例如 API Key 与 OAuth 二选一）未建选择层，
  原因与扩展方式见 docs/dev/api_config_chain.md §2.3。

厂商与配置档是数据层，不进这里（厂商写地址/模型/音色与默认凭据，配置档写凭据覆盖与模型覆盖）。

为什么用三个 dataclass 而不是一个带 None 字段的大类：三类动作的签名完全不同
（聊天要 URL+头，合成要音频字节，通话要事件映射）。用联合类型换来的
「if kind == ...」比一个万能对象更清楚，也避免调用方拿到用不了的回调。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Awaitable, Callable, Mapping

# 事件映射的接口定义在 realtime/session.py，这里只是引用类型：session 不 import 协议注册表，
# providers 也不 import，依赖是单向的（协议层 → realtime 层的接口，不是反向）。
from app.services.realtime.session import ProviderAdapter
from app.utils.pure.voice_speed import ProtocolSpeed


@dataclass(frozen=True)
class ProtocolFamily:
    """协议族：一类接口形状、请求策略与响应处理的共同定义。

    族记录显示名、说明与所属类别；共性实现（地址规则、请求体、响应/事件解析、
    错误形状与转码）在实现模块里，由同族分支共用。鉴权按认证方案拆出，见 auth/。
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
    auth_scheme: str
    request_url_and_headers: Callable[[str, Mapping[str, str]], tuple[str, dict[str, str]]]
    auth_params: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class SpeechAdapter:
    """语音条协议分支：把一段文字合成 mp3 字节。"""

    key: str
    family: str
    branch: str
    branch_label: str
    branch_summary: str
    auth_scheme: str
    synthesize: Callable[..., Awaitable[bytes]]
    auth_params: Mapping[str, str] = field(default_factory=dict)
    # speed 的协议声明：字段位置、数值类型与兜底范围；None 表示该协议不对外暴露 speed
    speed: ProtocolSpeed | None = None


@dataclass(frozen=True)
class RealtimeAdapter:
    """通话协议分支：事件名与载荷的映射（实现仍在 services/realtime/providers/）。"""

    key: str
    family: str
    branch: str
    branch_label: str
    branch_summary: str
    auth_scheme: str
    adapter: ProviderAdapter
    auth_params: Mapping[str, str] = field(default_factory=dict)
    fixed_headers: Mapping[str, str] = field(default_factory=dict)
    # 模型是否以 ?model= 拼到连接地址；Gemini Live 等协议在首帧里传模型，不拼查询参数
    model_in_query: bool = True
    # 预设在未提供模型时是否拒绝连接；讯飞超拟人与 ElevenLabs ConvAI 不使用模型字段
    requires_model: bool = True
    # 需要按连接单独持有状态的映射（例如读取首帧的音频格式）在这里提供工厂
    make_adapter: Callable[[], ProviderAdapter] | None = None


ProtocolAdapter = ChatAdapter | SpeechAdapter | RealtimeAdapter

__all__ = [
    "ChatAdapter",
    "ProtocolAdapter",
    "ProtocolFamily",
    "RealtimeAdapter",
    "SpeechAdapter",
]

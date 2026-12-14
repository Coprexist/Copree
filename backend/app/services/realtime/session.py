"""实时语音会话契约：厂商无关。

一次通话只有五个动作：建立、发音频、写会话项、读服务端事件、关闭。
厂商差异全部在 `realtime/providers/` 下，一个文件一家；本文件不出现任何厂商名。

与入站事件的关系：
    InboundEvent ──render/session.py──▶ SessionItem ──适配器──▶ 厂商事件

为什么把「会话项」与「服务端事件」都做成纯数据：
- 渲染器与适配器都能用纯函数测试，不连网、不需要 Key；
- 换一家模型只换适配器，调用方与渲染器不动。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import AsyncIterator, Callable, Mapping, Protocol

# ── 会话项：写进会话的东西 ──

ITEM_MESSAGE = "message"                  # 用户消息（role=user）
ITEM_FUNCTION_OUTPUT = "function_output"  # 工具结果（call_id + output）
ITEM_INSTRUCTION = "instruction"          # 指令（role=system，开场或唤醒）

# ── 服务端事件：归一后的形状 ──

EV_READY = "ready"                    # 会话配置已生效，可以发音频
EV_AUDIO = "audio"                    # 下行音频分片
EV_TRANSCRIPT = "transcript"          # 模型字幕增量
EV_USER_TRANSCRIPT = "user_transcript"  # 用户字幕增量
EV_DELEGATION = "delegation"          # 模型派了一个任务（call_id 或 delegation_id）
EV_USAGE = "usage"                    # 用量上报
EV_CLOSED = "closed"                  # 会话已关闭
EV_ERROR = "error"


@dataclass(frozen=True)
class SessionItem:
    """一条要写进会话的内容，与厂商的事件名无关。"""

    kind: str
    role: str = "user"
    text: str = ""
    call_id: str = ""
    output: str = ""


@dataclass(frozen=True)
class ServerEvent:
    """服务端事件归一后的样子：调用方只认 type 与这里的字段。"""

    type: str
    text: str = ""
    audio: bytes = b""
    call_id: str = ""
    summary: str = ""
    usage_seconds: float = 0.0
    detail: str = ""
    # 下行音频采样率（Hz）；0 表示协议未声明，浏览器按 16000 处理
    sample_rate: int = 0



@dataclass(frozen=True)
class SessionConfig:
    """一次通话的开场配置：与厂商无关，适配器负责翻译成自家的 session.update。"""

    model: str
    instructions: str = ""
    voice: str = ""
    duplex: bool = True
    delegation: str = "client"          # client（应用执行）| responses（服务端后台模型）
    response_model: str = ""            # delegation=responses 时必填
    tools: tuple[dict, ...] = ()
    # 认证方案声明的字段值（已解密）；协议在首帧里需要 AppID 等字段时读取
    credentials: Mapping[str, str] = field(default_factory=dict)



@dataclass(frozen=True)
class ProviderAdapter:
    """一家的完整映射：纯函数，供会话实现调用。

    形状相同是「只换适配器」的前提：调用方永远只碰这几个入口，
    不会因为换了一家模型而出现第二种分支。鉴权由协议适配器声明的认证方案与
    放置参数决定，见 services/protocols/ 与 realtime/catalog.py。
    """

    name: str
    session_update: Callable[[SessionConfig], "dict | None"]
    audio_append: Callable[..., dict]
    item_event: Callable[[SessionItem], dict]
    parse_event: Callable[[dict], "ServerEvent | list[ServerEvent] | None"]
    close_event: Callable[..., "dict | None"]
    # 收到特定服务端帧时需要回包的协议（例如 ElevenLabs 的 ping → pong）
    reply_event: Callable[[dict], "dict | None"] | None = None


class RealtimeSession(Protocol):
    """一家实时语音模型的连接。

    状态机三态：connecting（已建连、等配置确认）→ ready（可发音频）→ closed。
    收到 `EV_READY` 之前不得发送音频，这是各家共同的约束。
    """

    async def connect(self) -> None:
        """建立连接并完成会话配置。"""

    async def send_audio(self, pcm: bytes) -> None:
        """上行一帧 16 kHz / 16-bit / 单声道 PCM16LE。"""

    async def send_item(self, item: SessionItem) -> None:
        """写入一条会话项（消息 / 工具结果）。"""

    def events(self) -> AsyncIterator[ServerEvent]:
        """异步迭代服务端事件。"""

    async def close(self) -> None:
        """结束会话，等确认后释放资源。"""


__all__ = [
    "EV_AUDIO", "EV_CLOSED", "EV_DELEGATION", "EV_ERROR", "EV_READY",
    "EV_TRANSCRIPT", "EV_USAGE", "EV_USER_TRANSCRIPT",
    "ITEM_FUNCTION_OUTPUT", "ITEM_INSTRUCTION", "ITEM_MESSAGE",
    "RealtimeSession", "ServerEvent", "SessionItem",
]

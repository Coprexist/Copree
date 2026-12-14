"""浏览器与实时会话之间的翻译层。

方向只有两条：

- 上行：浏览器送来的 JSON 帧（音频分片 / 文字）→ 会话动作；
- 下行：会话归一事件（ServerEvent）→ 浏览器看得懂的 JSON 帧。

为什么单独一层：端点里若直接写 JSON 字段，断线与非法帧处理会和连接生命周期搅在
一起，两边都没法单独测。这里对「浏览器说什么」与「前端听什么」各自只有一份定义。
"""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from typing import Awaitable, Callable

from app.services.realtime.session import (
    EV_AUDIO,
    EV_CLOSED,
    EV_DELEGATION,
    EV_ERROR,
    EV_READY,
    EV_TRANSCRIPT,
    EV_USAGE,
    EV_USER_TRANSCRIPT,
    ITEM_INSTRUCTION,
    ITEM_MESSAGE,
    RealtimeSession,
    ServerEvent,
    SessionItem,
)

# 一帧上行音频的上限：16 kHz / 16-bit 单声道，半天一秒 32 KB。
# 网关与浏览器都按更小的块推（100~250 ms），给到 32 KB 只是留余量；
# 超过就拒，避免一条连接把内存撑爆。
MAX_AUDIO_BYTES = 32 * 1024

CMD_AUDIO = "audio"
CMD_TEXT = "text"
CMD_HANGUP = "hangup"


class BridgeProtocolError(RuntimeError):
    """浏览器发来的帧不合约定（非法 JSON、缺字段、音频过大）。"""


@dataclass(frozen=True)
class ClientFrame:
    """一帧上行内容：音频分片、一段文字，或挂断。"""

    kind: str
    audio: bytes = b""
    text: str = ""


def parse_client_frame(raw: str) -> ClientFrame:
    """浏览器 JSON → 上行帧。

    只认三种帧，其余一律显式报错：未知类型静默忽略会让「麦克风没声」这类问题
    在两端都留不下痕迹。
    """
    import json

    try:
        payload = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise BridgeProtocolError("上行帧不是合法 JSON") from exc
    if not isinstance(payload, dict):
        raise BridgeProtocolError("上行帧必须是 JSON 对象")

    kind = payload.get("type")
    if kind == CMD_AUDIO:
        try:
            audio = base64.b64decode(payload.get("data") or "", validate=True)
        except (binascii.Error, ValueError, TypeError) as exc:
            raise BridgeProtocolError("音频分片不是合法的 Base64") from exc
        if not audio:
            raise BridgeProtocolError("音频分片为空")
        if len(audio) > MAX_AUDIO_BYTES:
            raise BridgeProtocolError(f"音频分片过大（{len(audio)} 字节，上限 {MAX_AUDIO_BYTES}）")
        return ClientFrame(kind=CMD_AUDIO, audio=audio)

    if kind == CMD_TEXT:
        text = (payload.get("text") or "").strip()
        if not text:
            raise BridgeProtocolError("文字内容为空")
        return ClientFrame(kind=CMD_TEXT, text=text)

    if kind == CMD_HANGUP:
        return ClientFrame(kind=CMD_HANGUP)

    raise BridgeProtocolError(f"未知的上行帧类型：{kind}")


def server_frame(event: ServerEvent) -> dict | None:
    """归一事件 → 浏览器帧；调用方不需要的事件返回 None。"""
    if event.type == EV_READY:
        return {"type": "ready"}
    if event.type == EV_AUDIO:
        if not event.audio:
            return None
        frame = {"type": "audio", "data": base64.b64encode(event.audio).decode("ascii")}
        if event.sample_rate > 0:
            frame["sample_rate"] = event.sample_rate
        return frame
    if event.type in (EV_TRANSCRIPT, EV_USER_TRANSCRIPT):
        return {"type": event.type, "text": event.text}
    if event.type == EV_DELEGATION:
        return {"type": "delegation", "call_id": event.call_id, "summary": event.summary}
    if event.type == EV_USAGE:
        return {"type": "usage", "seconds": event.usage_seconds}
    if event.type == EV_CLOSED:
        return {"type": "closed", "seconds": event.usage_seconds}
    if event.type == EV_ERROR:
        return {"type": "error", "detail": event.detail}
    return None


Send = Callable[[dict], Awaitable[None]]


class VoiceBridge:
    """一条实时会话的浏览器侧门面。

    端点负责建立会话、鉴权与关连接；这里只负责两件事：
    把上行帧交给会话，把下行事件交给浏览器。会话状态机仍由 LiveRealtimeSession 把关。
    """

    def __init__(self, session: RealtimeSession, send: Send):
        self._session = session
        self._send = send

    async def forward_client(self, raw: str) -> bool:
        """处理一帧上行内容；返回 False 表示客户端请求挂断。"""
        frame = parse_client_frame(raw)
        if frame.kind == CMD_HANGUP:
            return False
        if frame.kind == CMD_AUDIO:
            await self._session.send_audio(frame.audio)
            return True
        await self._session.send_item(SessionItem(kind=ITEM_MESSAGE, text=frame.text))
        return True

    async def forward_server(self) -> None:
        """把会话事件持续写给浏览器，直到会话结束或出错。"""
        async for event in self._session.events():
            frame = server_frame(event)
            if frame is not None:
                await self._send(frame)
            if event.type in (EV_CLOSED, EV_ERROR):
                return

    async def instruct(self, text: str) -> None:
        """写一条指令（开场设定或唤起）。"""
        await self._session.send_item(SessionItem(kind=ITEM_INSTRUCTION, role="system", text=text))


__all__ = [
    "BridgeProtocolError",
    "ClientFrame",
    "MAX_AUDIO_BYTES",
    "VoiceBridge",
    "parse_client_frame",
    "server_frame",
]

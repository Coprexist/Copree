"""会话实现：把传输、适配器与配置拼成一次通话。

调用方只看到 `RealtimeSession` 的五个动作；这一层负责状态机、开场等待与关闭语义。
状态机三态：connecting → ready → closed。收到 `EV_READY` 之前不发送音频，
这是 Qwen 与 OpenAI 共同的约束（见 docs/dev/realtime_voice.md §3.2）。
"""
from __future__ import annotations

import asyncio
from typing import AsyncIterator

from app.services.realtime.session import (
    EV_CLOSED,
    EV_ERROR,
    EV_READY,
    ProviderAdapter,
    RealtimeSession,
    ServerEvent,
    SessionConfig,
    SessionItem,
)
from app.services.realtime.transport import Transport

STATE_CONNECTING = "connecting"
STATE_READY = "ready"
STATE_CLOSED = "closed"


class SessionStateError(RuntimeError):
    """在错误的状态上做了动作（例如还没 ready 就发音频）。"""


class LiveRealtimeSession(RealtimeSession):
    def __init__(
        self, transport: Transport, adapter: ProviderAdapter, config: SessionConfig,
        *, ready_timeout: float = 15.0,
    ):
        self._transport = transport
        self._adapter = adapter
        self._config = config
        self._ready_timeout = ready_timeout
        self.state = STATE_CONNECTING

    async def connect(self) -> None:
        await self._transport.connect()
        await self._transport.send(self._adapter.session_update(self._config))
        deadline = asyncio.get_running_loop().time() + self._ready_timeout
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError("实时会话未在超时时间内就绪")
            payload = await asyncio.wait_for(self._transport.recv(), timeout=remaining)
            event = self._adapter.parse_event(payload)
            if event is None:
                continue
            if event.type == EV_ERROR:
                raise RuntimeError(f"实时会话建立失败：{event.detail}")
            if event.type == EV_READY:
                self.state = STATE_READY
                return

    async def send_audio(self, pcm: bytes) -> None:
        self._require_ready()
        await self._transport.send(self._adapter.audio_append(pcm))

    async def send_item(self, item: SessionItem) -> None:
        self._require_ready()
        await self._transport.send(self._adapter.item_event(item))

    async def events(self) -> AsyncIterator[ServerEvent]:
        while self.state != STATE_CLOSED:
            payload = await self._transport.recv()
            event = self._adapter.parse_event(payload)
            if event is None:
                continue
            if event.type == EV_CLOSED:
                self.state = STATE_CLOSED
            yield event

    async def close(self) -> None:
        if self.state == STATE_CLOSED:
            return
        event = self._adapter.close_event()
        if event is not None:
            await self._transport.send(event)
        await self._transport.close()
        self.state = STATE_CLOSED

    def _require_ready(self) -> None:
        if self.state != STATE_READY:
            raise SessionStateError(f"会话状态为 {self.state}，还不能发送内容")


__all__ = ["LiveRealtimeSession", "SessionStateError"]

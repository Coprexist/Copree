"""会话实现：状态机、开场等待与关闭语义。

用内存传输跑完整流程，不需要网络与 Key；两家适配器各跑一遍关闭路径。
"""
import asyncio

import pytest

from app.services.realtime.live_session import LiveRealtimeSession, SessionStateError
from app.services.realtime.providers import openai_realtime as oai
from app.services.realtime.providers import qwen_live as qwen
from app.services.realtime.session import EV_AUDIO, EV_READY, EV_TRANSCRIPT, SessionConfig


class FakeTransport:
    def __init__(self, incoming=None):
        self.sent: list[dict] = []
        self.connected = False
        self.closed = False
        self._queue: asyncio.Queue = asyncio.Queue()
        for item in incoming or []:
            self._queue.put_nowait(item)

    def push(self, payload: dict) -> None:
        self._queue.put_nowait(payload)

    async def connect(self) -> None:
        self.connected = True

    async def send(self, payload: dict) -> None:
        self.sent.append(payload)

    async def recv(self) -> dict:
        return await self._queue.get()

    async def close(self) -> None:
        self.closed = True


CONFIG = SessionConfig(model="qwen-audio-4.0-realtime-preview", instructions="你是助手")


async def test_connect_waits_for_ready_and_sends_the_session_update():
    transport = FakeTransport([{"type": "session.created"}, {"type": "session.updated"}])
    session = LiveRealtimeSession(transport, qwen.ADAPTER, CONFIG)

    await session.connect()

    assert session.state == "ready"
    assert transport.sent[0]["type"] == "session.update"


async def test_sending_before_ready_is_rejected():
    transport = FakeTransport()
    session = LiveRealtimeSession(transport, qwen.ADAPTER, CONFIG)

    with pytest.raises(SessionStateError):
        await session.send_audio(b"\x00\x01")


async def test_audio_and_items_use_the_adapter_events():
    transport = FakeTransport([{"type": "session.updated"}])
    session = LiveRealtimeSession(transport, qwen.ADAPTER, CONFIG)
    await session.connect()

    await session.send_audio(b"\x00\x01")
    assert transport.sent[-1]["type"] == "session.input_audio.append"


async def test_events_are_normalised_until_closed():
    transport = FakeTransport([{"type": "session.updated"}])
    session = LiveRealtimeSession(transport, oai.ADAPTER, CONFIG)
    await session.connect()

    transport.push({"type": "response.audio.delta", "delta": ""})
    transport.push({"type": "response.audio_transcript.delta", "delta": "你好"})

    seen = []
    async for event in session.events():
        seen.append(event.type)
        if len(seen) == 2:
            break

    assert seen == [EV_AUDIO, EV_TRANSCRIPT]


async def test_close_sends_the_vendor_close_event_only_when_it_exists():
    q_transport = FakeTransport([{"type": "session.updated"}])
    q_session = LiveRealtimeSession(q_transport, qwen.ADAPTER, CONFIG)
    await q_session.connect()
    await q_session.close()
    assert q_transport.sent[-1]["type"] == "session.close"
    assert q_transport.closed is True

    o_transport = FakeTransport([{"type": "session.updated"}])
    o_session = LiveRealtimeSession(o_transport, oai.ADAPTER, CONFIG)
    await o_session.connect()
    await o_session.close()
    assert all(e["type"] != "session.close" for e in o_transport.sent)
    assert o_transport.closed is True


async def test_connect_times_out_without_ready():
    transport = FakeTransport()
    session = LiveRealtimeSession(transport, qwen.ADAPTER, CONFIG, ready_timeout=0.01)

    with pytest.raises(TimeoutError):
        await session.connect()

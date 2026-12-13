"""桥接层：上行帧与会话动作一一对应，下行事件一条不丢也不多。

守四件事：

1. 音频分片原样交给会话，文字帧写成用户消息；
2. 非法帧（坏 JSON、未知类型、空内容、超大分片）显式报错，不静默丢；
3. 下行事件翻成浏览器帧，音频是 Base64，空音频不出帧；
4. 会话结束或出错后不再继续转发。
"""
import base64

import pytest

from app.services.realtime.bridge import (
    MAX_AUDIO_BYTES,
    BridgeProtocolError,
    VoiceBridge,
    parse_client_frame,
    server_frame,
)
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
    ServerEvent,
    SessionItem,
)


class FakeSession:
    def __init__(self, events=()):
        self.audio: list[bytes] = []
        self.items: list[SessionItem] = []
        self._events = list(events)
        self.closed = False

    async def connect(self):
        return None

    async def send_audio(self, pcm: bytes):
        self.audio.append(pcm)

    async def send_item(self, item: SessionItem):
        self.items.append(item)

    async def events(self):
        for event in self._events:
            yield event

    async def close(self):
        self.closed = True


async def test_audio_frame_reaches_session_unchanged():
    session = FakeSession()
    bridge = VoiceBridge(session, send=_never)
    frame = base64.b64encode(b"\x01\x02\x03").decode("ascii")

    assert await bridge.forward_client(f'{{"type": "audio", "data": "{frame}"}}') is True
    assert session.audio == [b"\x01\x02\x03"]


async def test_text_frame_becomes_user_message():
    session = FakeSession()
    bridge = VoiceBridge(session, send=_never)

    await bridge.forward_client('{"type": "text", "text": "  你好  "}')

    assert session.items == [SessionItem(kind=ITEM_MESSAGE, text="你好")]


async def test_hangup_asks_the_endpoint_to_stop():
    bridge = VoiceBridge(FakeSession(), send=_never)

    assert await bridge.forward_client('{"type": "hangup"}') is False


async def test_instruct_writes_a_system_instruction():
    session = FakeSession()
    bridge = VoiceBridge(session, send=_never)

    await bridge.instruct("你是栖木")

    assert session.items == [SessionItem(kind=ITEM_INSTRUCTION, role="system", text="你是栖木")]


@pytest.mark.parametrize(
    "raw, message",
    [
        ("not json", "不是合法 JSON"),
        ("[1, 2]", "必须是 JSON 对象"),
        ('{"type": "wat"}', "未知的上行帧类型"),
        ('{"type": "text", "text": "   "}', "文字内容为空"),
        ('{"type": "audio", "data": ""}', "音频分片为空"),
        ('{"type": "audio", "data": "@@@"}', "不是合法的 Base64"),
    ],
)
def test_bad_frames_are_rejected(raw, message):
    with pytest.raises(BridgeProtocolError, match=message):
        parse_client_frame(raw)


def test_oversized_audio_is_rejected():
    payload = base64.b64encode(b"\x00" * (MAX_AUDIO_BYTES + 1)).decode("ascii")

    with pytest.raises(BridgeProtocolError, match="音频分片过大"):
        parse_client_frame(f'{{"type": "audio", "data": "{payload}"}}')


def test_server_frames_cover_every_event():
    assert server_frame(ServerEvent(type=EV_READY)) == {"type": "ready"}
    assert server_frame(ServerEvent(type=EV_AUDIO, audio=b"\x7f")) == {
        "type": "audio",
        "data": base64.b64encode(b"\x7f").decode("ascii"),
    }
    assert server_frame(ServerEvent(type=EV_TRANSCRIPT, text="你")) == {
        "type": "transcript", "text": "你"}
    assert server_frame(ServerEvent(type=EV_USER_TRANSCRIPT, text="我")) == {
        "type": "user_transcript", "text": "我"}
    assert server_frame(ServerEvent(type=EV_DELEGATION, call_id="c1", summary="查天气")) == {
        "type": "delegation", "call_id": "c1", "summary": "查天气"}
    assert server_frame(ServerEvent(type=EV_USAGE, usage_seconds=5.0)) == {
        "type": "usage", "seconds": 5.0}
    assert server_frame(ServerEvent(type=EV_CLOSED, usage_seconds=9.0)) == {
        "type": "closed", "seconds": 9.0}
    assert server_frame(ServerEvent(type=EV_ERROR, detail="断了")) == {
        "type": "error", "detail": "断了"}


def test_empty_audio_and_unknown_events_produce_no_frame():
    assert server_frame(ServerEvent(type=EV_AUDIO, audio=b"")) is None
    assert server_frame(ServerEvent(type="something-else")) is None


async def test_forward_server_stops_after_closed():
    events = [
        ServerEvent(type=EV_READY),
        ServerEvent(type=EV_TRANSCRIPT, text="你好"),
        ServerEvent(type=EV_CLOSED, usage_seconds=3.0),
        ServerEvent(type=EV_TRANSCRIPT, text="这条不该到"),
    ]
    sent: list[dict] = []
    bridge = VoiceBridge(FakeSession(events), send=_collect(sent))

    await bridge.forward_server()

    assert [frame["type"] for frame in sent] == ["ready", "transcript", "closed"]


async def _never(_frame):
    return None


def _collect(sink):
    async def send(frame):
        sink.append(frame)
    return send

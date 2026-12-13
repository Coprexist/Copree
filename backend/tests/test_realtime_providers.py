"""两家适配器的事件映射：同一语义，不同事件名。

守三件事：

1. 上行音频是一帧一事件，载荷为 Base64；
2. 用户消息与工具结果走各自的事件名，但字段语义一致（text / call_id+output）；
3. 服务端事件归一到同一种 `ServerEvent`，调用方不判厂商。
"""
import base64

from app.services.realtime.providers import openai_realtime as oai
from app.services.realtime.providers import qwen_live as qwen
from app.services.realtime.session import (
    EV_AUDIO,
    EV_DELEGATION,
    EV_READY,
    EV_TRANSCRIPT,
    EV_USER_TRANSCRIPT,
    ITEM_FUNCTION_OUTPUT,
    SessionConfig,
    SessionItem,
)


def test_audio_appends_use_different_event_names():
    frame = b"\x01\x02"
    assert qwen.audio_append(frame)["type"] == "session.input_audio.append"
    assert oai.audio_append(frame)["type"] == "input_audio_buffer.append"
    for event in (qwen.audio_append(frame), oai.audio_append(frame)):
        assert base64.b64decode(event["audio"]) == frame


def test_user_message_keeps_the_same_semantics():
    item = SessionItem(kind="message", role="user", text="你好")
    q = qwen.item_event(item)
    o = oai.item_event(item)

    assert q["item"]["content"][0]["text"] == "你好"
    assert o["item"]["content"][0]["text"] == "你好"
    assert q["item"]["role"] == "user" and o["item"]["role"] == "user"


def test_function_output_carries_call_id():
    item = SessionItem(kind=ITEM_FUNCTION_OUTPUT, call_id="call_1", output='{"ok":true}')
    for event in (qwen.item_event(item), oai.item_event(item)):
        assert event["item"]["type"] == "function_call_output"
        assert event["item"]["call_id"] == "call_1"


def test_server_events_normalise_to_one_shape():
    assert qwen.parse_event({"type": "session.updated"}).type == EV_READY
    assert oai.parse_event({"type": "session.updated"}).type == EV_READY

    audio = base64.b64encode(b"\x00\x01").decode()
    assert qwen.parse_event({"type": "session.output_audio.delta", "delta": audio}).audio == b"\x00\x01"
    assert oai.parse_event({"type": "response.audio.delta", "delta": audio}).audio == b"\x00\x01"

    assert qwen.parse_event(
        {"type": "session.output_transcript.delta", "delta": "好"}
    ).type == EV_TRANSCRIPT
    assert oai.parse_event(
        {"type": "response.audio_transcript.delta", "delta": "好"}
    ).type == EV_TRANSCRIPT

    assert qwen.parse_event({"type": "session.input_transcript.delta", "delta": "嗯"}).type == EV_USER_TRANSCRIPT
    assert oai.parse_event(
        {"type": "conversation.item.input_audio_transcription.completed", "transcript": "嗯"}
    ).type == EV_USER_TRANSCRIPT


def test_delegation_maps_to_the_same_event():
    q = qwen.parse_event({"type": "session.delegation.created", "delegation_id": "d1", "summary": "查库存"})
    o = oai.parse_event({"type": "response.function_call_arguments.done", "call_id": "c1", "name": "查询"})

    assert q.type == EV_DELEGATION and q.call_id == "d1"
    assert o.type == EV_DELEGATION and o.call_id == "c1"


def test_session_update_omits_empty_fields():
    config = SessionConfig(model="qwen-audio-4.0-realtime-preview", instructions="你是助手")
    q = qwen.session_update(config)
    assert q["session"]["model"] == config.model
    assert q["session"]["instructions"] == "你是助手"
    assert "voice" not in q["session"], "没填就不写，使用服务端默认"

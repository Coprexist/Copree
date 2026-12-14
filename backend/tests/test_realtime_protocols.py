"""新增实时语音协议：会话帧、事件归一、应答帧与下行采样率。

只验证纯映射与桥接层，不建立真实连接。
"""
import base64
import json

import pytest

from app.services.realtime.bridge import server_frame
from app.services.realtime.providers import (
    elevenlabs_convai, gemini_live, iflytek_realtime, tencent_mps_realtime,
    volcengine_seeduplex, zhipu_realtime,
)
from app.services.realtime.session import (
    EV_AUDIO, EV_CLOSED, EV_DELEGATION, EV_ERROR, EV_READY, EV_TRANSCRIPT,
    EV_USER_TRANSCRIPT, ServerEvent, SessionConfig, SessionItem,
)
from app.utils.audio_pcm import resample_pcm16

AUDIO = b"\x00\x01" * 16


def _joined(events):
    return events if isinstance(events, list) else ([] if events is None else [events])


def test_tencent_mps_frames_and_events():
    config = SessionConfig(model="audio-og-realtime-2.1", instructions="你是助手", voice="v1")
    update = tencent_mps_realtime.session_update(config)
    assert update["type"] == "session.update"
    assert update["session"]["audio"]["input"]["format"] == {"type": "audio/pcm", "rate": 16000}
    assert update["session"]["audio"]["output"]["format"]["rate"] == 24000
    assert update["session"]["audio"]["output"]["voice"] == "v1"
    assert "turn_detection" not in update["session"]
    appended = tencent_mps_realtime.audio_append(b"\x01\x02")
    assert base64.b64decode(appended["audio"]) == b"\x01\x02"

    assert tencent_mps_realtime.parse_event({"type": "session.updated"}).type == EV_READY
    audio = tencent_mps_realtime.parse_event({
        "type": "response.output_audio.delta",
        "delta": base64.b64encode(AUDIO).decode(),
    })
    assert audio.type == EV_AUDIO and audio.audio == AUDIO and audio.sample_rate == 24000
    transcript = tencent_mps_realtime.parse_event({
        "type": "response.output_audio_transcript.delta", "delta": "你",
    })
    assert transcript.type == EV_TRANSCRIPT and transcript.text == "你"
    user = tencent_mps_realtime.parse_event({
        "type": "conversation.item.input_audio_transcription.completed",
        "transcript": "嗯",
    })
    assert user.type == EV_USER_TRANSCRIPT and user.text == "嗯"
    delegation = tencent_mps_realtime.parse_event({
        "type": "response.function_call_arguments.done", "call_id": "c1", "name": "查天气",
    })
    assert delegation.type == EV_DELEGATION and delegation.call_id == "c1"
    error = tencent_mps_realtime.parse_event({
        "type": "error", "error": {"message": "bad audio"},
    })
    assert error.type == EV_ERROR and "bad audio" in error.detail
    closed = tencent_mps_realtime.parse_event({
        "type": "session.closed", "session_duration_seconds": 12.5,
    })
    assert closed.type == EV_CLOSED and closed.usage_seconds == 12.5
    assert tencent_mps_realtime.close_event()["type"] == "session.close"


def test_zhipu_realtime_frames_and_events():
    config = SessionConfig(model="glm-realtime-flash", instructions="你是助手", voice="tongtong")
    update = zhipu_realtime.session_update(config)
    assert update["type"] == "session.update"
    assert update["session"]["model"] == "glm-realtime-flash"
    assert update["session"]["input_audio_format"] == "pcm16"
    assert update["session"]["output_audio_format"] == "pcm"
    assert update["session"]["turn_detection"] == {"type": "server_vad"}
    assert update["session"]["instructions"] == "你是助手"

    assert zhipu_realtime.parse_event({"type": "session.created"}) is None
    assert zhipu_realtime.parse_event({"type": "session.updated"}).type == EV_READY
    audio = zhipu_realtime.parse_event({
        "type": "response.audio.delta", "delta": base64.b64encode(AUDIO).decode(),
    })
    assert audio.type == EV_AUDIO and audio.sample_rate == 24000
    assert zhipu_realtime.parse_event(
        {"type": "response.audio_transcript.delta", "delta": "好"}
    ).text == "好"
    assert zhipu_realtime.parse_event(
        {"type": "conversation.item.input_audio_transcription.completed", "transcript": "嗯"}
    ).type == EV_USER_TRANSCRIPT
    error = zhipu_realtime.parse_event({"type": "error", "error": {"message": "bad"}})
    assert error.type == EV_ERROR and error.detail == "bad"
    assert zhipu_realtime.close_event() is None
    assert zhipu_realtime.audio_append(b"\x00\x01", config)["type"] == "input_audio_buffer.append"


def test_volcengine_seeduplex_frames_and_events():
    config = SessionConfig(model="1.2.6.1", instructions="你是助手", voice="zh_female_vv_jupiter_bigtts")
    update = volcengine_seeduplex.session_update(config)
    assert update["type"] == "session.create"
    assert update["session"]["model"] == "1.2.6.1"
    assert update["session"]["audio"]["input"]["format"] == {"type": "pcm", "rate": 16000}
    assert update["session"]["audio"]["output"]["format"] == {"type": "pcm_s16le", "rate": 24000}
    assert update["session"]["audio"]["output"]["voice"] == "zh_female_vv_jupiter_bigtts"
    assert update["session"]["instructions"] == "你是助手"

    assert volcengine_seeduplex.parse_event({"type": "session.created"}).type == EV_READY
    assert volcengine_seeduplex.parse_event({"type": "session.updated"}).type == EV_READY
    audio = volcengine_seeduplex.parse_event({
        "type": "response.output_audio.delta",
        "delta": base64.b64encode(AUDIO).decode(),
    })
    assert audio.type == EV_AUDIO and audio.sample_rate == 24000
    assert volcengine_seeduplex.parse_event({
        "type": "response.output_audio_transcript.delta", "delta": "好",
    }).type == EV_TRANSCRIPT
    assert volcengine_seeduplex.parse_event({
        "type": "conversation.item.input_audio_transcription.completed", "transcript": "嗯",
    }).type == EV_USER_TRANSCRIPT
    closed = volcengine_seeduplex.parse_event({
        "type": "session.closed", "session_duration_seconds": 7.0,
    })
    assert closed.type == EV_CLOSED and closed.usage_seconds == 7.0
    error = volcengine_seeduplex.parse_event({
        "type": "error", "error": {"message": "quota"},
    })
    assert error.type == EV_ERROR and error.detail == "quota"
    assert volcengine_seeduplex.close_event()["type"] == "session.close"


def test_iflytek_interactive_frames_and_events():
    config = SessionConfig(
        model="sparkos", instructions="你是助手", voice="x5_lingfeiyi_flow",
        credentials={"app_id": "appid"},
    )
    update = iflytek_realtime.session_update(config)
    assert update["header"]["app_id"] == "appid"
    assert update["header"]["status"] == 0 and update["header"]["interact_mode"] == "continuous"
    assert update["parameter"]["nlp"]["nlp"]["prompt"] == "你是助手"
    assert update["parameter"]["tts"]["vcn"] == "x5_lingfeiyi_flow"
    assert update["payload"]["audio"]["status"] == 0

    appended = iflytek_realtime.audio_append(b"\x01\x02", config)
    assert appended["header"]["app_id"] == "appid" and appended["header"]["status"] == 1
    assert appended["payload"]["audio"]["status"] == 1
    assert base64.b64decode(appended["payload"]["audio"]["audio"]) == b"\x01\x02"

    assert iflytek_realtime.parse_event({"header": {"code": 0}}).type == EV_READY
    text_b64 = base64.b64encode("你好".encode()).decode()
    frames = _joined(iflytek_realtime.parse_event({
        "header": {"code": 0, "status": 1},
        "payload": {
            "nlp": {"text": text_b64},
            "tts": {"audio": base64.b64encode(AUDIO).decode(), "sample_rate": 24000},
        },
    }))
    types = {event.type for event in frames}
    assert types == {EV_TRANSCRIPT, EV_AUDIO}
    transcript = next(event for event in frames if event.type == EV_TRANSCRIPT)
    audio = next(event for event in frames if event.type == EV_AUDIO)
    assert transcript.text == "你好" and audio.sample_rate == 24000 and audio.audio == AUDIO
    error = iflytek_realtime.parse_event({
        "header": {"code": 10110, "message": "server licence error"},
    })
    assert error.type == EV_ERROR and "10110" in error.detail
    assert iflytek_realtime.close_event(config)["header"]["status"] == 2
    iat = base64.b64encode(json.dumps({
        "ls": True, "ws": [{"cw": [{"w": "你"}, {"w": "好"}]}],
    }).encode()).decode()
    user = _joined(iflytek_realtime.parse_event({
        "header": {"code": 0}, "payload": {"iat": {"text": iat}},
    }))
    assert user[0].type == EV_USER_TRANSCRIPT and user[0].text == "你好"


def test_gemini_live_setup_messages_and_server_content():
    config = SessionConfig(model="gemini-4-live", instructions="你是助手", voice="Kore")
    update = gemini_live.session_update(config)
    setup = update["setup"]
    assert setup["model"] == "models/gemini-4-live"
    assert setup["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert setup["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Kore"
    assert setup["systemInstruction"]["parts"][0]["text"] == "你是助手"
    appended = gemini_live.audio_append(b"\x01\x02", config)
    assert appended["realtimeInput"]["audio"]["mimeType"] == "audio/pcm;rate=16000"
    assert base64.b64decode(appended["realtimeInput"]["audio"]["data"]) == b"\x01\x02"

    assert gemini_live.parse_event({"setupComplete": {}}).type == EV_READY
    events = _joined(gemini_live.parse_event({
        "serverContent": {
            "modelTurn": {"parts": [
                {"inlineData": {
                    "mimeType": "audio/pcm;rate=24000",
                    "data": base64.b64encode(AUDIO).decode(),
                }},
                {"text": "忽略的正文"},
            ]},
            "outputTranscription": {"text": "你好"},
            "inputTranscription": {"text": "嗨"},
        },
    }))
    assert [event.type for event in events] == [EV_AUDIO, EV_TRANSCRIPT, EV_USER_TRANSCRIPT]
    assert events[0].sample_rate == 24000 and events[0].audio == AUDIO
    delegation = gemini_live.parse_event({
        "toolCall": {"functionCalls": [{"id": "c1", "name": "查天气"}]},
    })
    assert delegation.type == EV_DELEGATION and delegation.call_id == "c1"
    assert gemini_live.close_event() is None


def test_elevenlabs_convai_metadata_audio_ping_and_transcripts():
    adapter = elevenlabs_convai.build_adapter()
    config = SessionConfig(model="", instructions="你是助手", voice="")
    assert adapter.session_update(config) is None

    ready = adapter.parse_event({
        "type": "conversation_initiation_metadata",
        "conversation_initiation_metadata_event": {
            "agent_output_audio_format": "pcm_24000",
            "user_input_audio_format": "pcm_16000",
        },
    })
    assert ready.type == EV_READY
    audio = adapter.parse_event({
        "type": "audio",
        "audio_event": {"audio_base_64": base64.b64encode(AUDIO).decode(), "event_id": 1},
    })
    assert audio.type == EV_AUDIO and audio.sample_rate == 24000 and audio.audio == AUDIO
    assert adapter.parse_event({
        "type": "user_transcript",
        "user_transcript_event": {"user_transcript": "你好"},
    }).type == EV_USER_TRANSCRIPT
    assert adapter.parse_event({
        "type": "agent_response",
        "agent_response_event": {"agent_response": "在的"},
    }).text == "在的"
    error = adapter.parse_event({
        "type": "client_error",
        "error_event": {"code": 100, "message": "bad"},
    })
    assert error.type == EV_ERROR and "bad" in error.detail
    reply = adapter.reply_event({"type": "ping", "ping_event": {"event_id": 42}})
    assert reply == {"type": "pong", "event_id": 42}
    assert adapter.reply_event({"type": "audio"}) is None
    chunk = adapter.audio_append(b"\x01\x02")
    assert base64.b64decode(chunk["user_audio_chunk"]) == b"\x01\x02"
    assert adapter.item_event(SessionItem(kind="message", text="嗨")).get("type") == "user_message"


def test_bridge_forwards_audio_sample_rate():
    frame = server_frame(ServerEvent(type=EV_AUDIO, audio=b"\x7f", sample_rate=24000))
    assert frame == {
        "type": "audio",
        "data": base64.b64encode(b"\x7f").decode("ascii"),
        "sample_rate": 24000,
    }
    default = server_frame(ServerEvent(type=EV_AUDIO, audio=b"\x7f"))
    assert "sample_rate" not in default


def test_resample_pcm16_halves_for_8k():
    pcm = b"\x00\x00" * 1600
    assert len(resample_pcm16(pcm, 16000, 8000)) == 1600
    assert resample_pcm16(pcm, 16000, 16000) is pcm

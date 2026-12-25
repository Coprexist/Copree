"""语音 speed：平台范围、执行校验、动态工具 schema 与目标参数解析。"""
from __future__ import annotations

import base64
import json
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest

from app.services.agent.voice_speed import resolve_voice_speed
from app.services.agent.voice_tts import VoiceSynthError, synthesize
from app.utils.pure.provider_presets import get_preset
from app.utils.pure.tool_spec import mcp_tool
from app.utils.pure.voice_speed import VoiceTooling, speed_parameter, validate_speed

pytestmark = pytest.mark.anyio

AUDIO = b"ID3" + b"\x00" * 2048


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


# ── 规格与预设 ─────────────────────────────────────────────────────


def test_speed_ranges_follow_vendor_presets_and_protocol_defaults():
    breeze = resolve_voice_speed("breeze", "breeze-tts")
    assert breeze is not None
    assert (breeze.platform, breeze.minimum, breeze.maximum) == ("BreezeBlue", 0.5, 2.0)
    assert breeze.field == "voice_settings.speed"

    eleven = resolve_voice_speed("elevenlabs", "elevenlabs-tts")
    assert eleven is not None and (eleven.minimum, eleven.maximum) == (0.7, 1.2)

    minimax = resolve_voice_speed("minimax-cn", "minimax-tts")
    assert minimax is not None and (minimax.minimum, minimax.maximum) == (0.5, 2.0)

    openai = resolve_voice_speed("openai-tts", "openai-speech")
    assert openai is not None and (openai.minimum, openai.maximum) == (0.25, 4.0)

    google = resolve_voice_speed("googlecloud-tts", "googlecloud-tts")
    assert google is not None and (google.minimum, google.maximum) == (0.25, 4.0)

    baidu = resolve_voice_speed("baidu-tts", "baidu-tts")
    assert baidu is not None and baidu.integer
    assert (baidu.minimum, baidu.maximum) == (0.0, 15.0)

    iflytek = resolve_voice_speed("iflytek-tts", "iflytek-tts")
    assert iflytek is not None and iflytek.integer
    assert (iflytek.minimum, iflytek.maximum) == (0.0, 100.0)

    tencent = resolve_voice_speed("tencent-tts", "tencent-tts")
    assert tencent is not None and (tencent.minimum, tencent.maximum) == (0.6, 2.5)


def test_vendor_preset_can_disable_speed_for_a_protocol_that_supports_it():
    assert get_preset("groq-tts")["speed"] is False
    assert get_preset("siliconflow-tts")["speed"] is False
    assert resolve_voice_speed("groq-tts", "openai-speech") is None
    assert resolve_voice_speed("siliconflow-tts", "openai-speech") is None
    assert resolve_voice_speed("openai-tts", "openai-speech") is not None


def test_protocols_without_speed_support_expose_nothing():
    for provider, protocol in (
        ("dashscope-tts", "dashscope-tts"),
        ("volcengine-tts", "volcengine-tts"),
        ("zhipu-tts", "zhipu-tts"),
        ("fish-tts", "fish-tts"),
        ("cartesia-tts", "cartesia-tts"),
        ("gemini-tts", "gemini-tts"),
        ("azure-speech", "azure-speech"),
        ("polly-tts", "polly-tts"),
    ):
        assert resolve_voice_speed(provider, protocol) is None, provider


# ── 校验与报错文案 ─────────────────────────────────────────────────


def test_validation_accepts_native_value_and_blank_means_default():
    breeze = resolve_voice_speed("breeze", "breeze-tts")
    assert validate_speed(None, breeze) == (None, None)
    assert validate_speed("", breeze) == (None, None)
    assert validate_speed(1.25, breeze) == (1.25, None)
    assert validate_speed(0.5, breeze) == (0.5, None)
    assert validate_speed(2.0, breeze) == (2.0, None)


def test_out_of_range_error_names_platform_range_and_default():
    breeze = resolve_voice_speed("breeze", "breeze-tts")
    value, error = validate_speed(3.0, breeze)
    assert value is None
    assert "超出允许范围" in error
    assert "BreezeBlue" in error and "0.5–2.0" in error
    assert "平台默认" in error


def test_type_integer_and_unsupported_errors_are_actionable():
    baidu = resolve_voice_speed("baidu-tts", "baidu-tts")
    _, error = validate_speed("快一点", baidu)
    assert "必须是数字" in error and "百度智能云语音合成" in error and "0–15（整数）" in error
    _, error = validate_speed(5.5, baidu)
    assert "必须是整数" in error and "0–15（整数）" in error
    _, error = validate_speed(1.0, None, "火山引擎")
    assert "不支持设置 speed" in error and "火山引擎" in error and "平台默认" in error


def test_integer_speed_is_normalized_to_int():
    baidu = resolve_voice_speed("baidu-tts", "baidu-tts")
    value, error = validate_speed(8.0, baidu)
    assert error is None and value == 8 and isinstance(value, int)


# ── 工具 schema 动态生成 ───────────────────────────────────────────


def _send_voice_fn(tools: list[dict]) -> dict | None:
    for tool in tools:
        fn = tool.get("function") or {}
        if fn.get("name") == "send_voice":
            return fn
    return None


def test_send_voice_speed_schema_is_generated_for_current_platform():
    from app.tools.base import ToolRegistry

    speed = resolve_voice_speed("breeze", "breeze-tts")
    voice = VoiceTooling(available=True, speed=speed, platform=speed.platform)
    fn = _send_voice_fn(ToolRegistry.get_allowed_tools("active", voice=voice))
    assert fn is not None
    param = fn["parameters"]["properties"]["speed"]
    assert param["type"] == "number"
    assert param["minimum"] == 0.5 and param["maximum"] == 2.0
    assert "BreezeBlue" in param["description"]
    assert "0.5–2.0" in param["description"] and "平台默认" in param["description"]
    assert "BreezeBlue" in fn["description"]
    assert "speed" not in fn["parameters"]["required"]


def test_send_voice_hides_speed_when_platform_does_not_support_it():
    from app.tools.base import ToolRegistry

    voice = VoiceTooling(available=True, speed=None, platform="火山引擎")
    fn = _send_voice_fn(ToolRegistry.get_allowed_tools("active", voice=voice))
    assert fn is not None
    assert "speed" not in fn["parameters"]["properties"]
    assert "speed 是语速" not in fn["description"]


def test_send_voice_is_removed_when_voice_capability_is_unavailable():
    from app.tools.base import ToolRegistry

    voice = VoiceTooling(available=False)
    tools = ToolRegistry.get_allowed_tools("active", voice=voice)
    assert _send_voice_fn(tools) is None
    assert _send_voice_fn(ToolRegistry.get_allowed_tools("active", tool_scope="minimal", voice=voice)) is None
    # 未传 voice 的目录与管理预览保持静态工具集，不裁剪也不注入 speed
    static = _send_voice_fn(ToolRegistry.get_allowed_tools("active"))
    assert static is not None and "speed" not in static["parameters"]["properties"]


def test_mcp_tool_list_gets_the_same_speed_schema():
    from app.tools.base import ToolRegistry

    speed = resolve_voice_speed("baidu-tts", "baidu-tts")
    voice = VoiceTooling(available=True, speed=speed, platform=speed.platform)
    specs = ToolRegistry.get_allowed_specs("active", voice=voice)
    spec = next(s for s in specs if s.name == "send_voice")
    schema = mcp_tool(spec)["inputSchema"]["properties"]["speed"]
    assert schema["type"] == "integer"
    assert schema["minimum"] == 0 and schema["maximum"] == 15
    assert "百度智能云语音合成" in schema["description"]
    assert speed_parameter(speed)["description"] == schema["description"]


# ── 协议请求体写入与省略 ───────────────────────────────────────────


async def test_breeze_and_elevenlabs_write_voice_settings_speed_and_omit_when_absent():
    seen: list[dict] = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, content=AUDIO)

    async with _client(handler) as client:
        await synthesize(
            provider="breeze", protocol="breeze-tts", base_url="https://api.breeze.blue/v1",
            credentials={"api_key": "k"}, voice_id="voc_1", text="早", speed=1.5, client=client,
        )
        await synthesize(
            provider="breeze", protocol="breeze-tts", base_url="https://api.breeze.blue/v1",
            credentials={"api_key": "k"}, voice_id="voc_1", text="早", client=client,
        )
        await synthesize(
            provider="elevenlabs", protocol="elevenlabs-tts", base_url="https://api.elevenlabs.io/v1",
            credentials={"api_key": "k"}, voice_id="voice_1", text="早", speed=1.0, client=client,
        )
    assert seen[0]["voice_settings"] == {"speed": 1.5}
    assert "voice_settings" not in seen[1]
    assert seen[2]["voice_settings"] == {"speed": 1.0}


async def test_minimax_writes_voice_setting_speed_only_when_supplied():
    seen: list[dict] = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={
            "base_resp": {"status_code": 0, "status_msg": "success"},
            "data": {"audio": AUDIO.hex(), "status": 2},
        })

    async with _client(handler) as client:
        await synthesize(
            provider="minimax-cn", protocol="minimax-tts", base_url="https://api.minimaxi.com/v1",
            credentials={"api_key": "k"}, voice_id="v", text="在的", client=client,
        )
        await synthesize(
            provider="minimax-cn", protocol="minimax-tts", base_url="https://api.minimaxi.com/v1",
            credentials={"api_key": "k"}, voice_id="v", text="在的", speed=1.5, client=client,
        )
    assert "speed" not in seen[0]["voice_setting"]
    assert seen[1]["voice_setting"]["speed"] == 1.5


async def test_openai_and_google_write_speed_to_native_fields():
    openai_bodies: list[dict] = []

    def openai_handler(request):
        openai_bodies.append(json.loads(request.content))
        return httpx.Response(200, content=AUDIO)

    async with _client(openai_handler) as client:
        await synthesize(
            provider="openai-tts", protocol="openai-speech", base_url="https://api.openai.com",
            credentials={"api_key": "k"}, voice_id="alloy", text="hi", speed=2.0, client=client,
        )
        await synthesize(
            provider="openai-tts", protocol="openai-speech", base_url="https://api.openai.com",
            credentials={"api_key": "k"}, voice_id="alloy", text="hi", client=client,
        )
    assert openai_bodies[0]["speed"] == 2.0
    assert "speed" not in openai_bodies[1]

    google_bodies: list[dict] = []

    def google_handler(request):
        google_bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"audioContent": base64.b64encode(AUDIO).decode()})

    async with _client(google_handler) as client:
        await synthesize(
            provider="googlecloud-tts", protocol="googlecloud-tts",
            base_url="https://texttospeech.googleapis.com", credentials={"api_key": "k"},
            voice_id="cmn-CN-Wavenet-A", text="你好", speed=1.25, client=client,
        )
        await synthesize(
            provider="googlecloud-tts", protocol="googlecloud-tts",
            base_url="https://texttospeech.googleapis.com", credentials={"api_key": "k"},
            voice_id="cmn-CN-Wavenet-A", text="你好", client=client,
        )
    assert google_bodies[0]["audioConfig"]["speakingRate"] == 1.25
    assert "speakingRate" not in google_bodies[1]["audioConfig"]


async def test_baidu_and_tencent_write_integer_and_decimal_speed():
    baidu_forms: list[dict] = []

    def baidu_handler(request):
        baidu_forms.append({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        return httpx.Response(200, content=AUDIO, headers={"content-type": "audio/mp3"})

    async with _client(baidu_handler) as client:
        await synthesize(
            provider="baidu-tts", protocol="baidu-tts", base_url="https://tsn.baidu.com",
            credentials={"api_key": "k"}, voice_id="5003", text="你好", speed=8, client=client,
        )
        await synthesize(
            provider="baidu-tts", protocol="baidu-tts", base_url="https://tsn.baidu.com",
            credentials={"api_key": "k"}, voice_id="5003", text="你好", client=client,
        )
    assert baidu_forms[0]["spd"] == "8"
    assert "spd" not in baidu_forms[1]

    tencent_bodies: list[dict] = []

    def tencent_handler(request):
        tencent_bodies.append(json.loads(request.content))
        return httpx.Response(200, json={
            "Response": {"Audio": base64.b64encode(AUDIO).decode(), "RequestId": "r1"},
        })

    async with _client(tencent_handler) as client:
        await synthesize(
            provider="tencent-tts", protocol="tencent-tts",
            base_url="https://tts.tencentcloudapi.com",
            credentials={"secret_id": "AKID", "secret_key": "skey"},
            voice_id="101001", text="你好", speed=1.5, client=client,
        )
        await synthesize(
            provider="tencent-tts", protocol="tencent-tts",
            base_url="https://tts.tencentcloudapi.com",
            credentials={"secret_id": "AKID", "secret_key": "skey"},
            voice_id="101001", text="你好", client=client,
        )
    assert tencent_bodies[0]["Speed"] == 1.5
    assert "Speed" not in tencent_bodies[1]


async def test_iflytek_writes_business_speed(monkeypatch):
    sent: list[str] = []

    class FakeWS:
        def __init__(self):
            self.frames = [
                json.dumps({"code": 0, "data": {"audio": base64.b64encode(AUDIO).decode(), "status": 2}}),
            ]

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def send(self, payload):
            sent.append(payload)

        async def recv(self):
            return self.frames.pop(0)

    import websockets.asyncio.client as ws_client
    monkeypatch.setattr(ws_client, "connect", lambda url, **kwargs: FakeWS())

    await synthesize(
        provider="iflytek-tts", protocol="iflytek-tts", base_url="https://tts-api.xfyun.cn",
        credentials={"app_id": "appid", "api_key": "key", "api_secret": "secret"},
        voice_id="x4_xiaoyan", text="你好", speed=80,
    )
    frame = json.loads(sent[0])
    assert frame["business"]["speed"] == 80


async def test_synthesize_rejects_out_of_range_speed_before_sending():
    def handler(request):  # pragma: no cover - 范围校验应在发请求前失败
        raise AssertionError("不应发请求")

    async with _client(handler) as client:
        with pytest.raises(VoiceSynthError) as err:
            await synthesize(
                provider="breeze", protocol="breeze-tts", base_url="https://api.breeze.blue/v1",
                credentials={"api_key": "k"}, voice_id="voc_1", text="早", speed=3.0, client=client,
            )
    assert err.value.kind == "bad_request"
    assert "BreezeBlue" in err.value.message and "0.5–2.0" in err.value.message
    assert "平台默认" in err.value.message


# ── send_voice 执行路径 ─────────────────────────────────────────────


class _DB:
    async def commit(self):
        return None


async def test_send_voice_rejects_out_of_range_speed_with_platform_message(monkeypatch):
    from app.tools.chat_social.send_voice import SendVoice

    eff = SimpleNamespace(
        provider="breeze", protocol="breeze-tts", base_url="https://api.breeze.blue/v1",
        credentials={"api_key": "k"}, voice_id="voc_1", model="",
    )
    cfg = SimpleNamespace(probe_ok=True)

    async def fake_voice_of(*_a, **_kw):
        return cfg, eff

    monkeypatch.setattr("app.services.agent.voice_config.voice_of", fake_voice_of)
    result = await SendVoice()._send(
        _DB(), 1, 64, {"text": "早", "group_id": 64, "speed": 9.0}, {},
    )
    assert result["error"] is True
    assert "超出允许范围" in result["message"]
    assert "BreezeBlue" in result["message"] and "0.5–2.0" in result["message"]
    assert "平台默认" in result["message"]


async def test_send_voice_forwards_speed_to_synthesizer(monkeypatch):
    from app.tools.chat_social.send_voice import SendVoice

    captured: dict = {}

    async def fake_synth(**kwargs):
        captured.update(kwargs)
        raise VoiceSynthError("bad_request", "停止测试")

    eff = SimpleNamespace(
        provider="breeze", protocol="breeze-tts", base_url="https://api.breeze.blue/v1",
        credentials={"api_key": "k"}, voice_id="voc_1", model="",
    )
    cfg = SimpleNamespace(probe_ok=True)

    async def fake_voice_of(*_a, **_kw):
        return cfg, eff

    monkeypatch.setattr("app.services.agent.voice_config.voice_of", fake_voice_of)
    monkeypatch.setattr("app.services.agent.voice_tts.synthesize", fake_synth)
    result = await SendVoice()._send(
        _DB(), 1, 64, {"text": "早", "group_id": 64, "speed": 1.5}, {},
    )
    assert result["error"] is True
    assert captured["speed"] == 1.5


async def test_send_voice_rejects_speed_on_unsupported_platform(monkeypatch):
    from app.tools.chat_social.send_voice import SendVoice

    eff = SimpleNamespace(
        provider="volcengine-tts", protocol="volcengine-tts",
        base_url="https://openspeech.bytedance.com", credentials={"api_key": "k"},
        voice_id="zh_female_vv_uranus_bigtts", model="",
    )
    cfg = SimpleNamespace(probe_ok=True)

    async def fake_voice_of(*_a, **_kw):
        return cfg, eff

    monkeypatch.setattr("app.services.agent.voice_config.voice_of", fake_voice_of)
    result = await SendVoice()._send(
        _DB(), 1, 64, {"text": "早", "group_id": 64, "speed": 1.0}, {},
    )
    assert result["error"] is True
    assert "不支持设置 speed" in result["message"]


# ── 目标参数：群聊与私信二选一 ─────────────────────────────────────


def test_resolve_target_treats_only_target_user_as_dm_even_in_group_context():
    from app.tools.chat_social.targets import resolve_target

    assert resolve_target({"target_user_id": 5}, 64) == (None, 5, None)
    assert resolve_target({"group_id": "", "target_user_id": 5}, 64) == (None, 5, None)
    assert resolve_target({"group_id": None, "target_user_id": "5"}, 64) == (None, 5, None)
    assert resolve_target({"group_id": 0, "target_user_id": 5}, 64) == (None, 5, None)
    assert resolve_target({}, 64) == (64, None, None)
    assert resolve_target({"group_id": 77}, 64) == (77, None, None)


def test_resolve_target_reports_conflict_and_missing_target():
    from app.tools.chat_social.targets import resolve_target

    group, user, error = resolve_target({"group_id": 77, "target_user_id": 5}, 64)
    assert group is None and user is None and "不能同时指定" in error
    group, user, error = resolve_target({}, None)
    assert "请指定" in error
    group, user, error = resolve_target({"target_user_id": "abc"}, 64)
    assert "正整数" in error


async def test_send_file_only_target_user_in_group_context_is_not_conflict(monkeypatch):
    from app.tools.chat_social import send_file as module

    async def fake_collect(*_a, **_kw):
        return [], ["测试占位"]

    monkeypatch.setattr(module, "_collect_attachments", fake_collect)
    result = await module.SendFile().execute(
        None, 1, 64, {"file_path": "a.md", "target_user_id": 5}, {},
    )
    assert result["error"] is True
    assert "同时指定" not in result["message"]


async def test_send_voice_only_target_user_in_group_context_is_not_conflict(monkeypatch):
    from app.tools.chat_social.send_voice import SendVoice

    async def fake_voice_of(*_a, **_kw):
        return None, None

    monkeypatch.setattr("app.services.agent.voice_config.voice_of", fake_voice_of)
    result = await SendVoice()._send(
        _DB(), 1, 64, {"text": "早", "target_user_id": 5}, {},
    )
    assert "同时指定" not in result["message"]
    assert "还没配语音" in result["message"]

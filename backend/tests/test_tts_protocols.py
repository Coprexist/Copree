"""语音合成协议：各家的请求形状、鉴权头、响应解析与错误归类。

全部走 httpx.MockTransport 或假 WebSocket，不连网、不依赖真实密钥。
"""
import base64
import io
import json
import wave
from urllib.parse import parse_qs

import httpx
import pytest

from app.services.agent.voice_tts import VoiceSynthError, synthesize

pytestmark = pytest.mark.anyio

AUDIO = b"ID3" + b"\x00" * 2048


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _wav(seconds: float = 0.5, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(b"\x00\x00" * int(rate * seconds))
    return buf.getvalue()


async def test_dashscope_tts_sse_and_instruction():
    seen: dict = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["auth"] = request.headers.get("authorization")
        seen["sse"] = request.headers.get("x-dashscope-sse")
        seen["body"] = json.loads(request.content)
        chunk = base64.b64encode(AUDIO).decode()
        lines = [
            "data: " + json.dumps({"output": {"audio": {"data": chunk}, "finish_reason": None}}),
            "data: " + json.dumps({"output": {"audio": {}, "finish_reason": "stop"}}),
        ]
        return httpx.Response(200, text="\n\n".join(lines))

    async with _client(handler) as client:
        audio = await synthesize(
            provider="", protocol="dashscope-tts",
            base_url="https://dashscope.aliyuncs.com",
            credentials={"api_key": "sk-dash"},
            voice_id="longanhuan_v3.1", text="你好", style="温柔一点",
            model="qwen-audio-3.1-tts-flash", client=client,
        )
    assert audio == AUDIO
    assert seen["path"] == "/api/v1/services/audio/tts/SpeechSynthesizer"
    assert seen["auth"] == "Bearer sk-dash"
    assert seen["sse"] == "enable"
    assert seen["body"]["input"]["format"] == "mp3"
    assert seen["body"]["input"]["voice"] == "longanhuan_v3.1"
    assert seen["body"]["instruction"] == "温柔一点"


async def test_dashscope_tts_error_event():
    def handler(request):
        return httpx.Response(200, text='data: {"code":"InvalidApiKey","message":"bad key"}')

    async with _client(handler) as client:
        with pytest.raises(VoiceSynthError) as err:
            await synthesize(
                provider="", protocol="dashscope-tts",
                base_url="https://dashscope.aliyuncs.com",
                credentials={"api_key": "sk"}, voice_id="v", text="hi", client=client,
            )
    assert err.value.kind == "auth"


async def test_volcengine_tts_sse():
    seen: dict = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["key"] = request.headers.get("x-api-key")
        seen["resource"] = request.headers.get("x-api-resource-id")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, text=(
            "data: " + json.dumps({"code": 20000000, "data": base64.b64encode(AUDIO).decode()})
            + "\n\ndata: " + json.dumps({"code": 20000000, "data": None, "message": "ok"})
        ))

    async with _client(handler) as client:
        audio = await synthesize(
            provider="", protocol="volcengine-tts",
            base_url="https://openspeech.bytedance.com",
            credentials={"api_key": "volc-key"},
            voice_id="zh_female_vv_uranus_bigtts", text="你好",
            model="seed-tts-2.0", client=client,
        )
    assert audio == AUDIO
    assert seen["path"] == "/api/v3/tts/unidirectional/sse"
    assert seen["key"] == "volc-key"
    assert seen["resource"] == "seed-tts-2.0"
    assert seen["body"]["req_params"]["speaker"] == "zh_female_vv_uranus_bigtts"
    assert seen["body"]["req_params"]["audio_params"]["format"] == "mp3"


async def test_volcengine_tts_error_code():
    def handler(request):
        return httpx.Response(200, text='data: {"code":45000000,"message":"voice not allowed"}')

    async with _client(handler) as client:
        with pytest.raises(VoiceSynthError) as err:
            await synthesize(
                provider="", protocol="volcengine-tts",
                base_url="https://openspeech.bytedance.com",
                credentials={"api_key": "k"}, voice_id="v", text="hi", client=client,
            )
    assert err.value.kind == "permission"


async def test_tencent_tts_tc3_and_base64_audio():
    seen: dict = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "Response": {"Audio": base64.b64encode(AUDIO).decode(), "RequestId": "r1"},
        })

    async with _client(handler) as client:
        audio = await synthesize(
            provider="", protocol="tencent-tts",
            base_url="https://tts.tencentcloudapi.com",
            credentials={"secret_id": "AKID", "secret_key": "skey"},
            voice_id="101001", text="你好", client=client,
        )
    assert audio == AUDIO
    assert seen["path"] == "/"
    assert seen["headers"]["x-tc-action"] == "TextToVoice"
    assert seen["headers"]["authorization"].startswith("TC3-HMAC-SHA256 Credential=AKID/")
    assert seen["body"]["Codec"] == "mp3" and seen["body"]["VoiceType"] == 101001
    assert "skey" not in str(seen["headers"])


async def test_tencent_tts_business_error_on_http_200():
    def handler(request):
        return httpx.Response(200, json={
            "Response": {"Error": {"Code": "AuthFailure.SignatureFailure", "Message": "bad sign"}},
        })

    async with _client(handler) as client:
        with pytest.raises(VoiceSynthError) as err:
            await synthesize(
                provider="", protocol="tencent-tts",
                base_url="https://tts.tencentcloudapi.com",
                credentials={"secret_id": "AKID", "secret_key": "skey"},
                voice_id="101001", text="你好", client=client,
            )
    assert err.value.kind == "auth"


async def test_tencent_tts_rejects_non_integer_voice():
    def handler(request):  # pragma: no cover - 参数校验应在发请求前失败
        raise AssertionError("不应发请求")

    async with _client(handler) as client:
        with pytest.raises(VoiceSynthError) as err:
            await synthesize(
                provider="", protocol="tencent-tts",
                base_url="https://tts.tencentcloudapi.com",
                credentials={"secret_id": "AKID", "secret_key": "skey"},
                voice_id="zh_female", text="你好", client=client,
            )
    assert err.value.kind == "bad_request"


async def test_iflytek_tts_websocket_signing_and_frames(monkeypatch):
    captured: dict = {}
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

    def fake_connect(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return FakeWS()

    import websockets.asyncio.client as ws_client
    monkeypatch.setattr(ws_client, "connect", fake_connect)

    audio = await synthesize(
        provider="", protocol="iflytek-tts",
        base_url="https://tts-api.xfyun.cn",
        credentials={"app_id": "appid", "api_key": "key", "api_secret": "secret"},
        voice_id="x4_xiaoyan", text="你好",
    )
    assert audio == AUDIO
    assert captured["url"].startswith("wss://tts-api.xfyun.cn/v2/tts?")
    assert "authorization=" in captured["url"] and "date=" in captured["url"]
    frame = json.loads(sent[0])
    assert frame["common"]["app_id"] == "appid"
    assert frame["business"]["aue"] == "lame" and frame["business"]["sfl"] == 1
    assert frame["business"]["vcn"] == "x4_xiaoyan"
    assert base64.b64decode(frame["data"]["text"]).decode() == "你好"
    assert frame["data"]["status"] == 2


async def test_baidu_tts_form_and_binary_audio():
    seen: dict = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["content_type"] = request.headers.get("content-type")
        seen["auth"] = request.headers.get("authorization")
        seen["form"] = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        return httpx.Response(200, content=AUDIO, headers={"content-type": "audio/mp3"})

    async with _client(handler) as client:
        audio = await synthesize(
            provider="", protocol="baidu-tts",
            base_url="https://tsn.baidu.com",
            credentials={"api_key": "bce-key"},
            voice_id="5003", text="你好", client=client,
        )
    assert audio == AUDIO
    assert seen["path"] == "/text2audio"
    assert seen["content_type"].startswith("application/x-www-form-urlencoded")
    assert seen["auth"] == "Bearer bce-key"
    assert seen["form"]["tex"] == "你好" and seen["form"]["per"] == "5003"
    assert seen["form"]["aue"] == "3" and "tok" not in seen["form"]


async def test_baidu_tts_error_json_on_http_200():
    def handler(request):
        return httpx.Response(200, json={"err_no": 502, "err_msg": "token invalid"},
                              headers={"content-type": "application/json"})

    async with _client(handler) as client:
        with pytest.raises(VoiceSynthError) as err:
            await synthesize(
                provider="", protocol="baidu-tts", base_url="https://tsn.baidu.com",
                credentials={"api_key": "k"}, voice_id="5003", text="hi", client=client,
            )
    assert err.value.kind == "auth"


async def test_zhipu_tts_converts_wav_to_mp3():
    seen: dict = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, content=_wav(), headers={"content-type": "audio/wav"})

    async with _client(handler) as client:
        audio = await synthesize(
            provider="", protocol="zhipu-tts",
            base_url="https://open.bigmodel.cn",
            credentials={"api_key": "z-key"},
            voice_id="tongtong", text="你好", client=client,
        )
    assert len(audio) > 512 and audio[:4] != b"RIFF"
    assert seen["path"] == "/api/paas/v4/audio/speech"
    assert seen["body"]["response_format"] == "wav"
    assert seen["body"]["voice"] == "tongtong"


async def test_fish_tts_headers_and_error_402():
    seen: dict = {}

    def handler(request):
        if request.headers.get("authorization") == "Bearer bad":
            return httpx.Response(402, json={"message": "no credit", "status": 402})
        seen["body"] = json.loads(request.content)
        seen["model"] = request.headers.get("model")
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, content=AUDIO)

    async with _client(handler) as client:
        audio = await synthesize(
            provider="", protocol="fish-tts", base_url="https://api.fish.audio",
            credentials={"api_key": "fish-key"}, voice_id="voice-uuid", text="你好",
            client=client,
        )
        assert audio == AUDIO
        assert seen["auth"] == "Bearer fish-key"
        assert seen["model"] == "s3-pro"
        assert seen["body"]["reference_id"] == "voice-uuid"
        assert seen["body"]["format"] == "mp3"
        with pytest.raises(VoiceSynthError) as err:
            await synthesize(
                provider="", protocol="fish-tts", base_url="https://api.fish.audio",
                credentials={"api_key": "bad"}, voice_id="voice-uuid", text="你好",
                client=client,
            )
        assert err.value.kind == "quota"


async def test_cartesia_tts_version_and_body():
    seen: dict = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["version"] = request.headers.get("cartesia-version")
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, content=AUDIO)

    async with _client(handler) as client:
        audio = await synthesize(
            provider="", protocol="cartesia-tts", base_url="https://api.cartesia.ai",
            credentials={"api_key": "cart-key"}, voice_id="voice-id", text="你好",
            model="sonic-3.6", client=client,
        )
    assert audio == AUDIO
    assert seen["path"] == "/tts/bytes"
    assert seen["version"] == "2026-08-14"
    assert seen["auth"] == "Bearer cart-key"
    assert seen["body"]["voice"] == {"id": "voice-id"}
    assert seen["body"]["output_format"] == {"container": "mp3", "sample_rate": 44100, "bit_rate": 128000}


async def test_gemini_tts_wav_response_converted_to_mp3():
    seen: dict = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["key"] = request.headers.get("x-goog-api-key")
        seen["body"] = json.loads(request.content)
        inline = {"mimeType": "audio/wav", "data": base64.b64encode(_wav()).decode()}
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"inlineData": inline}]}}],
        })

    async with _client(handler) as client:
        audio = await synthesize(
            provider="", protocol="gemini-tts",
            base_url="https://generativelanguage.googleapis.com",
            credentials={"api_key": "gem-key"}, voice_id="Kore", text="你好", client=client,
        )
    assert len(audio) > 512 and audio[:4] != b"RIFF"
    assert seen["path"] == "/v1beta/models/gemini-3.8-flash-tts:generateContent"
    assert seen["key"] == "gem-key"
    assert seen["body"]["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert seen["body"]["generationConfig"]["responseFormat"]["audio"]["mimeType"] == "AUDIO_WAV"


async def test_azure_speech_ssml_headers_and_region_endpoint():
    seen: dict = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["host"] = request.headers.get("host")
        seen["key"] = request.headers.get("ocp-apim-subscription-key")
        seen["format"] = request.headers.get("x-microsoft-outputformat")
        seen["content_type"] = request.headers.get("content-type")
        seen["body"] = request.content.decode()
        return httpx.Response(200, content=AUDIO)

    async with _client(handler) as client:
        audio = await synthesize(
            provider="", protocol="azure-speech",
            base_url="https://<region>.tts.speech.microsoft.com",
            credentials={"subscription_key": "sub-key", "region": "eastus"},
            voice_id="zh-CN-XiaoxiaoNeural", text="1 < 2 & 3", client=client,
        )
    assert audio == AUDIO
    assert seen["path"] == "/cognitiveservices/v1"
    assert seen["host"] == "eastus.tts.speech.microsoft.com"
    assert seen["key"] == "sub-key"
    assert seen["format"] == "audio-24khz-48kbitrate-mono-mp3"
    assert seen["content_type"] == "application/ssml+xml"
    assert "voice name='zh-CN-XiaoxiaoNeural'" in seen["body"]
    assert "1 &lt; 2 &amp; 3" in seen["body"]


async def test_azure_speech_auth_failure():
    def handler(request):
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    async with _client(handler) as client:
        with pytest.raises(VoiceSynthError) as err:
            await synthesize(
                provider="", protocol="azure-speech",
                base_url="https://<region>.tts.speech.microsoft.com",
                credentials={"subscription_key": "bad", "region": "eastus"},
                voice_id="zh-CN-XiaoxiaoNeural", text="hi", client=client,
            )
    assert err.value.kind == "auth"


async def test_googlecloud_tts_query_key_and_base64_audio():
    seen: dict = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["key"] = request.url.params.get("key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"audioContent": base64.b64encode(AUDIO).decode()})

    async with _client(handler) as client:
        audio = await synthesize(
            provider="", protocol="googlecloud-tts",
            base_url="https://texttospeech.googleapis.com",
            credentials={"api_key": "g-key"},
            voice_id="cmn-CN-Wavenet-A", text="你好", client=client,
        )
    assert audio == AUDIO
    assert seen["path"] == "/v1/text:synthesize"
    assert seen["key"] == "g-key"
    assert seen["body"]["voice"] == {"languageCode": "cmn-CN", "name": "cmn-CN-Wavenet-A"}
    assert seen["body"]["audioConfig"]["audioEncoding"] == "MP3"


async def test_polly_tts_sigv4_endpoint_and_body():
    seen: dict = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["host"] = request.headers.get("host")
        seen["auth"] = request.headers.get("authorization")
        seen["date"] = request.headers.get("x-amz-date")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, content=AUDIO)

    async with _client(handler) as client:
        audio = await synthesize(
            provider="", protocol="polly-tts",
            base_url="https://polly.<region>.amazonaws.com",
            credentials={"access_key_id": "AKID", "secret_access_key": "SK", "region": "us-east-1"},
            voice_id="Joanna", text="hello", model="neural", client=client,
        )
    assert audio == AUDIO
    assert seen["path"] == "/v1/speech"
    assert seen["host"] == "polly.us-east-1.amazonaws.com"
    assert seen["auth"].startswith("AWS4-HMAC-SHA256 Credential=AKID/")
    assert "polly/aws4_request" in seen["auth"]
    assert seen["date"] and seen["body"]["OutputFormat"] == "mp3"
    assert seen["body"]["VoiceId"] == "Joanna" and seen["body"]["Engine"] == "neural"

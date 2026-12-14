"""端点装配：预设 + 凭据 + 模型/音色 → 可连接的地址与鉴权头。

守四件事：

1. 模型走查询参数拼进地址（Gemini Live 等首帧传模型的协议除外）；
2. 鉴权头或签名由协议分支声明的认证方案与放置参数决定；
3. 模型与音色可由调用方覆盖，未给时用预设默认；
4. 选错类别或未知预设立刻报错，不静默回落——错误的类别连上去只是 4xx。
"""
import pytest

from app.services.realtime.catalog import realtime_endpoint
from app.services.realtime.providers import ADAPTERS, adapter_for

pytestmark = pytest.mark.anyio


async def test_qwen_endpoint_appends_model_and_bearer():
    endpoint = await realtime_endpoint("qwen-audio-live", credentials={"api_key": "sk-test"})

    assert endpoint.adapter.name == "qwen-live"
    assert endpoint.url == (
        "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"
        "?model=qwen-audio-4.0-realtime-preview"
    )
    assert endpoint.headers == {"Authorization": "Bearer sk-test"}
    assert endpoint.model == "qwen-audio-4.0-realtime-preview"
    # 预设默认音色取官方推荐的 zhixia（Qwen 的 voice id 是小写英文）
    assert endpoint.voice == "zhixia"


async def test_openai_endpoint_declares_beta_header():
    endpoint = await realtime_endpoint("openai-realtime", credentials={"api_key": "sk-test"})

    assert endpoint.adapter.name == "openai-realtime"
    assert endpoint.url == "wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1"
    assert endpoint.headers["OpenAI-Beta"] == "realtime=v1"
    assert endpoint.headers["Authorization"] == "Bearer sk-test"
    assert endpoint.voice == "alloy"


async def test_model_and_voice_can_be_overridden():
    endpoint = await realtime_endpoint(
        "openai-realtime", credentials={"api_key": "k"},
        model="gpt-4o-mini-realtime-preview", voice="echo",
    )

    assert endpoint.url.endswith("?model=gpt-4o-mini-realtime-preview")
    assert endpoint.voice == "echo"


async def test_model_is_url_encoded():
    endpoint = await realtime_endpoint(
        "qwen-audio-live", credentials={"api_key": "k"}, model="a b/c",
    )

    assert endpoint.url.endswith("model=a%20b%2Fc")


async def test_non_realtime_preset_is_rejected():
    with pytest.raises(ValueError, match="不是实时语音类别"):
        await realtime_endpoint("breeze", credentials={"api_key": "k"})


async def test_missing_protocol_and_endpoint_are_rejected():
    with pytest.raises(ValueError, match="没有协议"):
        await realtime_endpoint("", credentials={"api_key": "k"})
    with pytest.raises(ValueError, match="没有通话端点"):
        await realtime_endpoint(
            "", credentials={"api_key": "k"}, protocol="qwen-live", model="m",
        )


async def test_tencent_mps_endpoint_signs_query():
    endpoint = await realtime_endpoint(
        "tencent-mps-realtime",
        credentials={"secret_id": "sid", "secret_key": "skey", "appid": "1250000000"},
        model="audio-og-realtime-2.1",
    )

    assert endpoint.adapter.name == "tencent-mps-realtime"
    assert endpoint.url.startswith("wss://mps.tencentcloud.com/ete/v1/1250000000?")
    assert "model=audio-og-realtime-2.1" in endpoint.url
    assert "secretId=sid" in endpoint.url
    assert "timeoutSec=120" in endpoint.url
    assert "signature=" in endpoint.url
    assert "skey" not in endpoint.url, "SecretKey 只参与本地签名，不写进 URL"
    assert endpoint.headers == {}


async def test_gemini_endpoint_uses_header_and_no_model_query():
    endpoint = await realtime_endpoint(
        "gemini-live", credentials={"api_key": "gem-key"},
    )

    assert endpoint.adapter.name == "gemini-live"
    assert endpoint.url == (
        "wss://generativelanguage.googleapis.com/ws/"
        "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
    )
    assert endpoint.headers == {"x-goog-api-key": "gem-key"}
    assert endpoint.model == "gemini-4-live"
    assert endpoint.voice == "Kore"


async def test_iflytek_endpoint_signs_url_query():
    endpoint = await realtime_endpoint(
        "iflytek-realtime",
        credentials={"app_id": "appid", "api_key": "key", "api_secret": "secret"},
    )

    assert endpoint.adapter.name == "iflytek-realtime"
    assert endpoint.url.startswith("wss://sparkos.xfyun.cn/v1/openapi/chat?")
    assert "authorization=" in endpoint.url and "date=" in endpoint.url and "host=" in endpoint.url
    assert "model=" not in endpoint.url
    assert endpoint.headers == {}


async def test_zhipu_and_volcengine_headers():
    zhipu = await realtime_endpoint("zhipu-realtime", credentials={"api_key": "z-key"})
    assert zhipu.url == "wss://open.bigmodel.cn/api/paas/v4/realtime?model=glm-realtime-flash"
    assert zhipu.headers["Authorization"] == "Bearer z-key"

    volc = await realtime_endpoint("volcengine-realtime", credentials={"api_key": "v-key"})
    assert volc.url == "wss://openspeech.bytedance.com/api/v3/duplex/realtime/dialogue"
    assert volc.headers["X-Api-Key"] == "v-key"
    assert set(volc.headers) == {"X-Api-Key"}


def test_adapter_registry_covers_known_mappings():
    assert set(ADAPTERS) == {
        "qwen-live", "openai-realtime", "tencent-mps-realtime", "zhipu-realtime",
        "volcengine-seeduplex", "iflytek-realtime", "gemini-live", "elevenlabs-convai",
    }
    assert adapter_for("qwen-live") is ADAPTERS["qwen-live"]
    with pytest.raises(KeyError, match="未知的实时语音适配器"):
        adapter_for("some-vendor")

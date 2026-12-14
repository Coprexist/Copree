"""端点装配：预设 + Key + 模型/音色 → 可连接的地址与鉴权头。

守四件事：

1. 模型走查询参数拼进地址，两家形状一致；
2. 鉴权头来自适配器，OpenAI 额外声明 beta 能力；
3. 模型与音色可由调用方覆盖，未给时用预设默认；
4. 选错类别或未知预设立刻报错，不静默回落——错误的类别连上去只是 4xx。
"""
import pytest

from app.services.realtime.catalog import realtime_endpoint
from app.services.realtime.providers import ADAPTERS, adapter_for


def test_qwen_endpoint_appends_model_and_bearer():
    endpoint = realtime_endpoint("qwen-audio-live", api_key="sk-test")

    assert endpoint.adapter.name == "qwen-live"
    assert endpoint.url == (
        "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"
        "?model=qwen-audio-4.0-realtime-preview"
    )
    assert endpoint.headers == {"Authorization": "Bearer sk-test"}
    assert endpoint.model == "qwen-audio-4.0-realtime-preview"
    # 预设默认音色取官方推荐的 zhixia（Qwen 的 voice id 是小写英文）
    assert endpoint.voice == "zhixia"


def test_openai_endpoint_declares_beta_header():
    endpoint = realtime_endpoint("openai-realtime", api_key="sk-test")

    assert endpoint.adapter.name == "openai-realtime"
    assert endpoint.url == "wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1"
    assert endpoint.headers["OpenAI-Beta"] == "realtime=v1"
    assert endpoint.headers["Authorization"] == "Bearer sk-test"
    assert endpoint.voice == "alloy"


def test_model_and_voice_can_be_overridden():
    endpoint = realtime_endpoint(
        "openai-realtime", api_key="k", model="gpt-4o-mini-realtime-preview", voice="echo"
    )

    assert endpoint.url.endswith("?model=gpt-4o-mini-realtime-preview")
    assert endpoint.voice == "echo"


def test_model_is_url_encoded():
    endpoint = realtime_endpoint("qwen-audio-live", api_key="k", model="a b/c")

    assert endpoint.url.endswith("model=a%20b%2Fc")


def test_non_realtime_preset_is_rejected():
    with pytest.raises(ValueError, match="不是实时语音类别"):
        realtime_endpoint("breeze", api_key="k")


def test_missing_protocol_and_endpoint_are_rejected():
    with pytest.raises(ValueError, match="没有协议"):
        realtime_endpoint("", api_key="k")
    with pytest.raises(ValueError, match="没有通话端点"):
        realtime_endpoint("", api_key="k", protocol="qwen-live", model="m")


def test_adapter_registry_covers_both_families():
    assert set(ADAPTERS) == {"qwen-live", "openai-realtime"}
    assert adapter_for("qwen-live") is ADAPTERS["qwen-live"]
    with pytest.raises(KeyError, match="未知的实时语音适配器"):
        adapter_for("some-vendor")

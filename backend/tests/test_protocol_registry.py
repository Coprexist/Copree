"""协议注册表的一致性：纯数据表、协议族与实现表必须相互对应。

这张测试替代「目录自动发现」的便利：新增协议仍要显式登记，但漏登记会立刻红，
而不是等到某个厂商在前端出现、点下去报 404 才发现。

守这些事：

1. utils/pure/protocols.PROTOCOL_KINDS 与 services/protocols.ADAPTERS 是同一组 key；
2. 每个协议分支属于一个已登记的协议族，族类别与协议类别一致，族内分支 key 不重复；
3. 每条协议分支的显示名与说明非空（前端选择器直接用）；
4. 协议显示名由族与分支组合：多分支拼「族 · 分支」，单分支只用族名；
5. chat 协议能给出端点与鉴权头，且不重复版本段；
6. 按类别取协议时类别正确、按族归拢、每类至少一条；
7. voice 与 realtime 预设显式声明协议，不依赖类别兜底。
"""
import pytest

from app.services.protocols.auth import AUTH_SCHEMES
from app.services.protocols.base import ChatAdapter, RealtimeAdapter, SpeechAdapter
from app.services.protocols.registry import (
    ADAPTERS, FAMILIES, chat_adapter, protocol_info, protocol_label, protocols_for_kind,
    realtime_adapter, speech_adapter,
)
from app.utils.pure.protocols import PROTOCOL_KINDS
from app.utils.pure.provider_presets import get_all_presets

KINDS = ("llm", "voice", "realtime")


def test_registry_and_kind_table_match():
    assert set(ADAPTERS) == set(PROTOCOL_KINDS), (
        "协议实现表与类别表必须一一对应：新增协议两处都要登记"
    )


def test_every_adapter_has_display_fields():
    for key, adapter in ADAPTERS.items():
        assert adapter.key == key
        assert adapter.branch.strip(), f"{key} 缺少分支 key"
        assert adapter.branch_label.strip(), f"{key} 缺少分支显示名"
        assert adapter.branch_summary.strip(), f"{key} 缺少分支说明"


def test_every_adapter_references_a_registered_auth_scheme():
    for key, adapter in ADAPTERS.items():
        scheme = AUTH_SCHEMES.get(adapter.auth_scheme)
        assert scheme is not None, f"{key} 引用了未登记的认证方案 {adapter.auth_scheme}"
        fields = [field.key for field in scheme.fields]
        assert fields and len(fields) == len(set(fields)), f"{scheme.key} 的字段为空或重名"
        info = protocol_info(key)
        assert info["auth_scheme"]["key"] == scheme.key
        assert [f["key"] for f in info["auth_scheme"]["fields"]] == fields
        assert info["auth_scheme"]["label"] and info["auth_scheme"]["summary"]


def test_every_adapter_belongs_to_a_registered_family():
    for key, adapter in ADAPTERS.items():
        family = FAMILIES.get(adapter.family)
        assert family is not None, f"{key} 的协议族 {adapter.family} 未登记"
        assert family.kind == PROTOCOL_KINDS[key], (
            f"{key} 的类别与协议族 {family.key} 的类别不一致"
        )
        assert family.label.strip() and family.summary.strip()


def test_family_branches_are_unique_and_non_empty():
    pairs = {(a.family, a.branch) for a in ADAPTERS.values()}
    assert len(pairs) == len(ADAPTERS), "同一族下的分支 key 不能重复"
    assert {a.family for a in ADAPTERS.values()} == set(FAMILIES), (
        "登记的族没有分支，或分支引用了未登记的族"
    )


def test_protocol_label_combines_family_and_branch():
    assert protocol_label("minimax-tts") == FAMILIES["minimax-tts"].label
    assert protocol_label("openai-chat") == (
        f"{FAMILIES['openai-chat'].label} · {ADAPTERS['openai-chat'].branch_label}"
    )
    assert protocol_label("azure-openai-chat") == (
        f"{FAMILIES['openai-chat'].label} · {ADAPTERS['azure-openai-chat'].branch_label}"
    )
    assert protocol_label("nope") == ""


def test_chat_adapter_builds_endpoint_and_auth():
    adapter = chat_adapter("openai-chat")
    assert isinstance(adapter, ChatAdapter)

    url, headers = adapter.request_url_and_headers("https://api.deepseek.com", {"api_key": "sk-x"})
    assert url == "https://api.deepseek.com/v1/chat/completions"
    assert headers["Authorization"] == "Bearer sk-x"

    # 已有版本段的地址不再补 /v1（dashscope 的 compatible-mode 就是这种）
    url, _ = adapter.request_url_and_headers(
        "https://dashscope.aliyuncs.com/compatible-mode/v1", {})
    assert url == "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    assert "Authorization" not in adapter.request_url_and_headers("https://x.test", {})[1]


def test_azure_chat_uses_api_key_header():
    """Azure 的 v1 端点与 OpenAI 同路径，差别只在鉴权头：api-key，不是 Bearer。"""
    adapter = chat_adapter("azure-openai-chat")
    url, headers = adapter.request_url_and_headers(
        "https://r.openai.azure.com/openai/v1", {"api_key": "k"})
    assert url == "https://r.openai.azure.com/openai/v1/chat/completions"
    assert headers["api-key"] == "k"
    assert "Authorization" not in headers


def test_speech_adapters_cover_the_known_shapes():
    keys = {adapter.key for adapter in ADAPTERS.values() if isinstance(adapter, SpeechAdapter)}
    assert keys >= {"breeze-tts", "elevenlabs-tts", "minimax-tts",
                    "openai-speech", "azure-openai-speech"}
    for key in keys:
        assert callable(speech_adapter(key).synthesize)


def test_realtime_adapters_expose_event_mapping():
    for key in ("qwen-live", "openai-realtime"):
        adapter = realtime_adapter(key)
        assert isinstance(adapter, RealtimeAdapter)
        assert adapter.adapter.name  # 事件映射对象自带名字
        assert callable(adapter.adapter.parse_event)


def test_wrong_kind_is_rejected():
    with pytest.raises(KeyError):
        chat_adapter("breeze-tts")
    with pytest.raises(KeyError):
        speech_adapter("openai-chat")
    with pytest.raises(KeyError):
        realtime_adapter("openai-chat")


def test_voice_and_realtime_presets_declare_protocol():
    """voice / realtime 的协议随厂商而变：预设必须显式写，兜底只服务存量与第三方。"""
    for preset in get_all_presets("*"):
        if preset["kind"] not in ("voice", "realtime"):
            continue
        assert preset["protocol"], f"预设 {preset['key']} 没有显式声明接入协议"
        assert preset["protocol"] in PROTOCOL_KINDS, (
            f"预设 {preset['key']} 的协议 {preset['protocol']} 未在 PROTOCOL_KINDS 登记"
        )


def test_protocols_for_kind_is_complete():
    for kind in KINDS:
        rows = protocols_for_kind(kind)
        assert rows, f"{kind} 一条协议都没有"
        for row in rows:
            assert PROTOCOL_KINDS[row["key"]] == kind
            assert row["label"] and row["summary"]
            assert row["family"] in FAMILIES and row["family_label"]
            assert row["family_summary"] and row["branch"] and row["branch_label"]
            assert row["auth_scheme"]["key"] in AUTH_SCHEMES
            assert row["auth_scheme"]["fields"]
        # 同族分支必须连续出现，前端把相邻行归到同一个族标题下
        families = [row["family"] for row in rows]
        collapsed = [f for i, f in enumerate(families) if i == 0 or families[i - 1] != f]
        assert collapsed == list(dict.fromkeys(families)), "同族分支必须连续排列"

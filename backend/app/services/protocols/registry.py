"""协议注册表：按 key 取实现，按类别与协议族列清单。

结构分两层：协议族（families.py）记录一类接口形状、请求策略与响应处理的共性；
协议分支（各协议文件）只声明与族不同的点。登记即生效：前端「选择协议」与后端校验
都读这里，不在别处再维护一份协议名字表。
"""
from __future__ import annotations

from app.services.protocols.auth import scheme_for, scheme_info
from app.services.protocols.base import (
    ChatAdapter, ProtocolAdapter, ProtocolFamily, RealtimeAdapter, SpeechAdapter,
)
from app.services.protocols.chat import azure_openai_chat, openai_chat
from app.services.protocols.families import FAMILIES as _FAMILY_ROWS
from app.services.protocols.realtime import (
    azure_openai_realtime, elevenlabs_convai, gemini_live, iflytek_realtime,
    openai_realtime, qwen_live, tencent_mps_realtime, volcengine_realtime,
    zhipu_realtime,
)
from app.services.protocols.speech import (
    azure_openai_speech, azure_speech, baidu_tts, breeze_tts, cartesia_tts,
    dashscope_tts, elevenlabs_tts, fish_tts, gemini_tts, googlecloud_tts,
    iflytek_tts, minimax_tts, openai_speech, polly_tts, tencent_tts,
    volcengine_tts, zhipu_tts,
)

# 元组顺序就是前端选择器的顺序（常见、通用的排在前面），族内分支的顺序也按这里。
# 加协议只改这个元组与 protocols/families.py：族已存在就只加分支，新族才加族记录。
ADAPTERS: dict[str, ProtocolAdapter] = {
    adapter.ADAPTER.key: adapter.ADAPTER
    for adapter in (
        openai_chat,
        azure_openai_chat,
        openai_speech,
        azure_openai_speech,
        openai_realtime,
        azure_openai_realtime,
        elevenlabs_tts,
        breeze_tts,
        minimax_tts,
        qwen_live,
        dashscope_tts,
        volcengine_tts,
        tencent_tts,
        iflytek_tts,
        baidu_tts,
        zhipu_tts,
        fish_tts,
        cartesia_tts,
        gemini_tts,
        azure_speech,
        googlecloud_tts,
        polly_tts,
        tencent_mps_realtime,
        zhipu_realtime,
        volcengine_realtime,
        iflytek_realtime,
        gemini_live,
        elevenlabs_convai,
    )
}

# 族：key → 族记录；BRANCHES：族 key → 该族已登记的分支（按 ADAPTERS 的登记顺序）
FAMILIES: dict[str, ProtocolFamily] = {family.key: family for family in _FAMILY_ROWS}


def _group_branches() -> dict[str, list[ProtocolAdapter]]:
    grouped: dict[str, list[ProtocolAdapter]] = {key: [] for key in FAMILIES}
    for adapter in ADAPTERS.values():
        grouped.setdefault(adapter.family, []).append(adapter)
    return grouped


BRANCHES: dict[str, list[ProtocolAdapter]] = _group_branches()


def adapter_for(key: str) -> ProtocolAdapter:
    adapter = ADAPTERS.get(key)
    if adapter is None:
        raise KeyError(f"未知的接入协议：{key}（可用：{', '.join(sorted(ADAPTERS))}）")
    return adapter


def chat_adapter(key: str) -> ChatAdapter:
    adapter = adapter_for(key)
    if not isinstance(adapter, ChatAdapter):
        raise KeyError(f"协议 {key} 不是文字协议")
    return adapter


def speech_adapter(key: str) -> SpeechAdapter:
    adapter = adapter_for(key)
    if not isinstance(adapter, SpeechAdapter):
        raise KeyError(f"协议 {key} 不是语音条协议")
    return adapter


def realtime_adapter(key: str) -> RealtimeAdapter:
    adapter = adapter_for(key)
    if not isinstance(adapter, RealtimeAdapter):
        raise KeyError(f"协议 {key} 不是通话协议")
    return adapter


def family_of(key: str | None) -> ProtocolFamily | None:
    """协议所属的族；未知协议返回 None。"""
    adapter = ADAPTERS.get(key or "")
    if adapter is None:
        return None
    return FAMILIES.get(adapter.family)


def _protocol_label(adapter: ProtocolAdapter) -> str:
    """协议的显示名：族内多分支时拼「族 · 分支」，单分支只用族名。

    单分支族的分支名与族名说的是同一件事（如「MiniMax 语音合成」与「MiniMax」），
    拼起来只会显得重复，所以不拼。
    """
    family = FAMILIES.get(adapter.family)
    if family is None:
        return adapter.branch_label
    if len(BRANCHES.get(family.key, ())) > 1:
        return f"{family.label} · {adapter.branch_label}"
    return family.label


def protocol_info(key: str | None) -> dict | None:
    """一个协议分支的结构化展示信息：协议 key、显示名、说明与所属族/分支。

    前端按 family / branch 两级展示；未知 key 返回 None，由调用方决定显示什么。
    """
    adapter = ADAPTERS.get(key or "")
    if adapter is None:
        return None
    family = FAMILIES.get(adapter.family)
    return {
        "key": adapter.key,
        "label": _protocol_label(adapter),
        "summary": adapter.branch_summary,
        "family": adapter.family,
        "family_label": family.label if family else "",
        "family_summary": family.summary if family else "",
        "branch": adapter.branch,
        "branch_label": adapter.branch_label,
        # 凭据字段声明：前端按它渲染表单，后端按同一份字段表校验与回显
        "auth_scheme": scheme_info(scheme_for(adapter.auth_scheme)),
    }


def protocols_for_kind(kind: str) -> list[dict]:
    """某类别的协议分支清单（前端选择器的数据源），按族顺序、再按族内分支顺序。

    只列已实现的协议：没写客户端的协议选了也发不出请求，列出来只会制造一次错误的配置。
    """
    rows: list[dict] = []
    for family in FAMILIES.values():
        if family.kind != kind:
            continue
        for adapter in BRANCHES.get(family.key, ()):
            info = protocol_info(adapter.key)
            if info is not None:
                rows.append(info)
    return rows


def protocol_kind(key: str | None) -> str | None:
    from app.utils.pure.protocols import protocol_kind as kind_of

    return kind_of(key)


def protocol_label(key: str | None) -> str:
    """显示名：报错与界面都用这一份，不另写一张名字表。"""
    info = protocol_info(key)
    return info["label"] if info else ""


__all__ = [
    "ADAPTERS",
    "BRANCHES",
    "FAMILIES",
    "adapter_for",
    "chat_adapter",
    "family_of",
    "protocol_info",
    "protocol_kind",
    "protocol_label",
    "protocols_for_kind",
    "realtime_adapter",
    "speech_adapter",
]

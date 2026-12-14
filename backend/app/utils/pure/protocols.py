"""协议的纯数据：key、类别与推断规则（零 IO，不依赖服务层）。

这里只回答「这个 key 属于哪一类」「预设没写协议时该推断成哪个」。
协议的显示名、说明与实现都在 services/protocols/（那边是唯一注册表）。
两层分开是为了让 utils 保持不依赖 services：预设表与解析层只做判断，
展示与请求实现留给服务层。
"""
from __future__ import annotations

KIND_LLM = "llm"
KIND_VOICE = "voice"
KIND_REALTIME = "realtime"

# 协议 key → 类别。新增协议时这里与 services/protocols/registry.py 各记一处，
# 测试会核对两张表是否一致（缺一处就红）。
PROTOCOL_KINDS: dict[str, str] = {
    "openai-chat": KIND_LLM,
    "breeze-tts": KIND_VOICE,
    "minimax-tts": KIND_VOICE,
    "openai-speech": KIND_VOICE,
    "qwen-live": KIND_REALTIME,
    "openai-realtime": KIND_REALTIME,
}


def protocol_kind(key: str | None) -> str | None:
    return PROTOCOL_KINDS.get(key or "")


def protocol_keys_of(kind: str) -> list[str]:
    return [key for key, value in PROTOCOL_KINDS.items() if value == kind]


def tts_protocol_of_provider(name: str | None) -> str:
    """旧数据只有厂商名：按名字推断语音协议（新数据直接读 protocol 列）。"""
    key = str(name or "").strip().lower()
    if key == "breeze":
        return "breeze-tts"
    if key.startswith("minimax"):
        return "minimax-tts"
    return "openai-speech"


def protocol_for_preset(preset: dict) -> str:
    """预设没写协议时，按类别与厂商条目推断。

    只作为兼容与「少写一行」的兜底；新增预设应当显式写 protocol，
    推断规则改一次就会影响所有没写的条目。
    """
    explicit = preset.get("protocol")
    if explicit:
        return str(explicit)
    kind = preset.get("kind") or KIND_LLM
    if kind == KIND_LLM:
        return "openai-chat"
    key = str(preset.get("key") or "")
    if kind == KIND_VOICE:
        if key == "breeze":
            return "breeze-tts"
        if key.startswith("minimax"):
            return "minimax-tts"
        return "openai-speech"
    if kind == KIND_REALTIME:
        adapter = preset.get("adapter")
        if adapter in ("qwen-live", "openai-realtime"):
            return str(adapter)
        return "openai-realtime"
    return "openai-chat"


__all__ = [
    "KIND_LLM",
    "KIND_REALTIME",
    "KIND_VOICE",
    "PROTOCOL_KINDS",
    "protocol_for_preset",
    "protocol_kind",
    "protocol_keys_of",
    "tts_protocol_of_provider",
]

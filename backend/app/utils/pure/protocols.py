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
    "azure-openai-chat": KIND_LLM,
    "breeze-tts": KIND_VOICE,
    "elevenlabs-tts": KIND_VOICE,
    "minimax-tts": KIND_VOICE,
    "openai-speech": KIND_VOICE,
    "azure-openai-speech": KIND_VOICE,
    "qwen-live": KIND_REALTIME,
    "openai-realtime": KIND_REALTIME,
    "azure-openai-realtime": KIND_REALTIME,
    "dashscope-tts": KIND_VOICE,
    "volcengine-tts": KIND_VOICE,
    "tencent-tts": KIND_VOICE,
    "iflytek-tts": KIND_VOICE,
    "baidu-tts": KIND_VOICE,
    "zhipu-tts": KIND_VOICE,
    "fish-tts": KIND_VOICE,
    "cartesia-tts": KIND_VOICE,
    "gemini-tts": KIND_VOICE,
    "azure-speech": KIND_VOICE,
    "googlecloud-tts": KIND_VOICE,
    "polly-tts": KIND_VOICE,
    "tencent-mps-realtime": KIND_REALTIME,
    "zhipu-realtime": KIND_REALTIME,
    "volcengine-realtime": KIND_REALTIME,
    "iflytek-realtime": KIND_REALTIME,
    "gemini-live": KIND_REALTIME,
    "elevenlabs-convai": KIND_REALTIME,
}


def protocol_kind(key: str | None) -> str | None:
    return PROTOCOL_KINDS.get(key or "")


def tts_protocol_of_provider(name: str | None) -> str:
    """旧数据只有厂商名：按名字推断语音协议（新数据直接读 protocol 列）。"""
    key = str(name or "").strip().lower()
    if key == "breeze":
        return "breeze-tts"
    if key.startswith("minimax"):
        return "minimax-tts"
    return "openai-speech"


def protocol_for_preset(preset: dict) -> str:
    """预设的接入协议：显式写的优先，没写的按类别兜底。

    voice 与 realtime 的协议随厂商而变，预设必须显式写（tests/test_protocol_registry.py
    有守卫）；兜底只服务存量与第三方预设，值是各类别的通用请求形状。
    """
    explicit = preset.get("protocol")
    if explicit:
        return str(explicit)
    kind = preset.get("kind") or KIND_LLM
    if kind == KIND_VOICE:
        return "openai-speech"
    if kind == KIND_REALTIME:
        return "openai-realtime"
    return "openai-chat"


__all__ = [
    "KIND_LLM",
    "KIND_REALTIME",
    "KIND_VOICE",
    "PROTOCOL_KINDS",
    "protocol_for_preset",
    "protocol_kind",
    "tts_protocol_of_provider",
]

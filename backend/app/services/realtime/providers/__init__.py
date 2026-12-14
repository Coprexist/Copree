"""实时语音的事件映射：一家一个文件。

协议注册在 services/protocols/realtime/，那边引用这里的 ADAPTER；
本模块不反向依赖协议注册表（否则 providers → registry → providers 成环）。
"""
from __future__ import annotations

from app.services.realtime.providers import (
    elevenlabs_convai, gemini_live, iflytek_realtime, openai_realtime, qwen_live,
    tencent_mps_realtime, volcengine_seeduplex, zhipu_realtime,
)
from app.services.realtime.session import ProviderAdapter

ADAPTERS: dict[str, ProviderAdapter] = {
    qwen_live.ADAPTER.name: qwen_live.ADAPTER,
    openai_realtime.ADAPTER.name: openai_realtime.ADAPTER,
    tencent_mps_realtime.ADAPTER.name: tencent_mps_realtime.ADAPTER,
    zhipu_realtime.ADAPTER.name: zhipu_realtime.ADAPTER,
    volcengine_seeduplex.ADAPTER.name: volcengine_seeduplex.ADAPTER,
    iflytek_realtime.ADAPTER.name: iflytek_realtime.ADAPTER,
    gemini_live.ADAPTER.name: gemini_live.ADAPTER,
    elevenlabs_convai.ADAPTER.name: elevenlabs_convai.ADAPTER,
}


def adapter_for(name: str) -> ProviderAdapter:
    """按事件映射名取适配器；不认识就显式失败，不静默回落。"""
    adapter = ADAPTERS.get(name)
    if adapter is None:
        raise KeyError(f"未知的实时语音适配器：{name}（可用：{', '.join(sorted(ADAPTERS))}）")
    return adapter


__all__ = ["ADAPTERS", "adapter_for"]

"""实时语音的事件映射：一家一个文件。

协议注册在 services/protocols/realtime/，那边引用这里的 ADAPTER；
本模块不反向依赖协议注册表（否则 providers → registry → providers 成环）。
"""
from __future__ import annotations

from app.services.realtime.providers import openai_realtime, qwen_live
from app.services.realtime.session import ProviderAdapter

ADAPTERS: dict[str, ProviderAdapter] = {
    qwen_live.ADAPTER.name: qwen_live.ADAPTER,
    openai_realtime.ADAPTER.name: openai_realtime.ADAPTER,
}


def adapter_for(name: str) -> ProviderAdapter:
    """按事件映射名取适配器；不认识就显式失败，不静默回落。"""
    adapter = ADAPTERS.get(name)
    if adapter is None:
        raise KeyError(f"未知的实时语音适配器：{name}（可用：{', '.join(sorted(ADAPTERS))}）")
    return adapter


__all__ = ["ADAPTERS", "adapter_for"]

"""实时语音适配器：一家一个文件，只做事件映射。

调用方按预设里声明的 adapter 名取适配器，不靠厂商名去猜——猜名字的写法
在厂商改名、或新增一家只支持实时语音的厂商时必然漏。

新增一家要做三件事：在 providers/ 下加一个文件、导出一份 ADAPTER、
在 provider_presets 的 kind="realtime" 预设里写它的 adapter 名。调用方不用改。
"""
from __future__ import annotations

from app.services.realtime.providers import openai_realtime, qwen_live
from app.services.realtime.session import ProviderAdapter

ADAPTERS: dict[str, ProviderAdapter] = {
    qwen_live.ADAPTER.name: qwen_live.ADAPTER,
    openai_realtime.ADAPTER.name: openai_realtime.ADAPTER,
}


def adapter_for(name: str) -> ProviderAdapter:
    """按预设声明的名字取适配器；不认识就显式失败，不静默回落。"""
    adapter = ADAPTERS.get(name)
    if adapter is None:
        raise KeyError(f"未知的实时语音适配器：{name}（可用：{', '.join(sorted(ADAPTERS))}）")
    return adapter


__all__ = ["ADAPTERS", "adapter_for"]

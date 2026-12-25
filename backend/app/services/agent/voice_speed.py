"""语音速度规格的解析：协议默认范围与厂商预设覆盖合成一份当前平台规格。

优先级为「厂商预设覆盖 → 协议分支默认」：
- 协议分支声明 speed 的字段位置、数值类型与默认范围；未声明的协议不暴露 speed；
- 厂商预设在 `speed` 写 `{"minimum": ..., "maximum": ...}` 覆盖范围，写 `False` 表示该厂商不支持；
- 预设未写时使用协议默认范围；两者都没有时不暴露 speed。

范围取平台原生刻度。`model` 参数预留给按模型覆盖范围的分支，当前所有厂商都不依赖模型。
"""
from __future__ import annotations

from typing import Any

from app.utils.pure.voice_speed import VoiceSpeed, VoiceTooling


def _preset_of(provider: str) -> dict | None:
    from app.utils.pure.provider_presets import get_preset

    preset = get_preset(provider) if provider else None
    if preset is None or preset.get("kind") != "voice":
        return None
    return preset


def _protocol_speed(protocol: str) -> Any:
    from app.services.protocols.base import SpeechAdapter
    from app.services.protocols.registry import ADAPTERS

    adapter = ADAPTERS.get(protocol)
    if not isinstance(adapter, SpeechAdapter):
        return None
    return adapter.speed


def platform_name(provider: str, protocol: str) -> str:
    """当前语音平台的显示名：优先厂商预设的显示名，自建厂商回退协议显示名。"""
    preset = _preset_of(provider)
    if preset is not None:
        return str(preset.get("label") or "")
    from app.services.protocols.registry import protocol_label

    return protocol_label(protocol) or protocol


def resolve_voice_speed(
    provider: str, protocol: str, model: str = "",
) -> VoiceSpeed | None:
    """解析当前厂商 + 协议的 speed 规格；返回 None 表示平台不支持设置 speed。"""
    from app.utils.pure.protocols import tts_protocol_of_provider

    key = str(protocol or "").strip().lower() or tts_protocol_of_provider(provider)
    declaration = _protocol_speed(key)
    if declaration is None:
        return None
    preset = _preset_of(provider)
    override = preset.get("speed") if preset is not None else None
    if override is False:
        return None

    minimum = declaration.minimum
    maximum = declaration.maximum
    # model 预留：需要按模型分支范围时在这里读取 model 并覆盖 minimum/maximum。
    _ = model
    if isinstance(override, dict):
        if override.get("minimum") is not None:
            minimum = override["minimum"]
        if override.get("maximum") is not None:
            maximum = override["maximum"]
    if minimum is None or maximum is None:
        return None
    if float(minimum) > float(maximum):
        return None
    name = platform_name(provider, key)
    return VoiceSpeed(
        platform=name,
        minimum=float(minimum),
        maximum=float(maximum),
        integer=bool(declaration.integer),
        step=declaration.step,
        field=declaration.field,
    )


async def voice_tooling(db, agent_id: int) -> VoiceTooling:
    """一次查询同时回答「能不能发语音」与「send_voice 的 speed 规格是什么」。

    门控判据与 voice_config.has_voice_capability 相同：配置存在、检测通过、地址与音色齐全。
    """
    from app.services.agent.voice_config import voice_of, voice_usable

    cfg, eff = await voice_of(db, agent_id)
    if not voice_usable(cfg, eff):
        return VoiceTooling(available=False)
    platform = platform_name(eff.provider, eff.protocol)
    speed = resolve_voice_speed(eff.provider, eff.protocol, model=eff.model or "")
    return VoiceTooling(available=True, speed=speed, platform=platform)


__all__ = ["platform_name", "resolve_voice_speed", "voice_tooling"]

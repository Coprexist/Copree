"""把一段文字合成语音（TTS）——按协议分派，产出统一成 mp3 字节。

协议实现一个文件一条，在 services/protocols/speech/：
    breeze_tts.py     /text-to-speech/{voice}
    minimax_tts.py    /t2a_v2（音频在 JSON hex 里）
    openai_speech.py  /audio/speech

这里只做三件事：入参校验、按协议取适配器、统一超时与客户端生命周期。
同一个协议下的多家厂商只换地址与 Key，这一层不出现任何厂商名。

为什么统一要 mp3：QQ 语音消息实测 mp3 直发就能播（2026-11-14 私聊验证），
平台侧不必背 silk 编码器；站内播放器也吃 mp3。哪家默认吐别的格式，就在协议实现里要求它吐 mp3。

只做"文字 → 音频"这一件事：配置读写在 voice_config.py，连通性在 voice_probe.py，
发到哪个渠道由工具（chat_social/send_voice.py）决定。
"""
from __future__ import annotations

from typing import Mapping

import httpx

from app.services.protocols.registry import speech_adapter
from app.services.protocols.speech.common import (  # noqa: F401 —— 调用方从这里取错误类型
    VoiceSynthError,
    base_of,
)
from app.utils.pure.protocols import tts_protocol_of_provider

SYNTH_TIMEOUT = 300.0


async def synthesize(
    *,
    provider: str,
    base_url: str,
    credentials: Mapping[str, str],
    voice_id: str,
    text: str,
    style: str = "",
    model: str = "",
    protocol: str = "",
    speed: float | None = None,
    client: httpx.AsyncClient | None = None,
) -> bytes:
    """合成一段语音，返回 mp3 字节；失败抛 VoiceSynthError（kind 与探针同口径）

    credentials 是认证方案声明的字段值（已解密）：单 Key 方案为 {"api_key": ...}。
    """
    body_text = (text or "").strip()
    if not body_text:
        raise VoiceSynthError("bad_request", "没有要念的内容")
    if not base_of(base_url):
        raise VoiceSynthError("bad_url", "这套语音配置没有 Base URL")
    if not voice_id.strip():
        raise VoiceSynthError("bad_request", "这套语音配置没有填音色（voice_id）")

    # 协议优先，没写时按厂商名推断（历史数据）。分派只看协议：
    # 同一协议下的多家厂商只换地址与 Key，不换这一串判断。
    chosen = str(protocol or "").strip().lower() or tts_protocol_of_provider(provider)
    adapter = speech_adapter(chosen)

    # speed 的校验与工具 schema 共用同一份规格；直接调用 synthesize 的路径也受同一范围约束。
    checked_speed: int | float | None = None
    if speed is not None:
        from app.services.agent.voice_speed import platform_name, resolve_voice_speed
        from app.utils.pure.voice_speed import validate_speed

        spec = resolve_voice_speed(provider, chosen, model=model)
        checked_speed, speed_error = validate_speed(speed, spec, platform_name(provider, chosen))
        if speed_error:
            raise VoiceSynthError("bad_request", speed_error)

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient(timeout=SYNTH_TIMEOUT)
    try:
        return await adapter.synthesize(
            client, base_url=base_url, credentials=credentials, voice_id=voice_id,
            text=body_text, style=style, model=model, speed=checked_speed,
        )
    finally:
        if owns_client and client is not None:
            await client.aclose()


__all__ = ["SYNTH_TIMEOUT", "VoiceSynthError", "synthesize"]

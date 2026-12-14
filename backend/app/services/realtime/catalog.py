"""实时语音的端点装配：预设 + Key + 模型/音色 → 一条可连接的端点。

只做拼装，不连网、不读库：连接与状态机在 live_session.py，配置从哪来由调用方决定。
这样「端点怎么拼」能纯函数测，也和「这次用哪条配置」解耦。
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

from app.services.protocols.registry import realtime_adapter
from app.services.realtime.session import ProviderAdapter
from app.utils.pure.provider_presets import ProviderPreset, get_preset

REALTIME_KIND = "realtime"


@dataclass(frozen=True)
class RealtimeEndpoint:
    """一次通话要连的地方：适配器、地址、鉴权头，以及模型与音色。"""

    adapter: ProviderAdapter
    url: str
    headers: dict[str, str]
    model: str
    voice: str


def realtime_endpoint(
    preset_key: str = "", *, api_key: str, model: str = "", voice: str = "",
    protocol: str = "", ws_url: str = "",
) -> RealtimeEndpoint:
    """拼一条通话端点：内置预设或自定义厂商，两路都走这里。

    模型、音色、协议与端点都允许覆盖：预设给的是「这家默认用哪个」，厂商行上的值优先。
    自定义厂商没有预设，协议与 wss 地址由厂商行提供；两者缺一就显式报错——
    地址拼对了但模型为空，连上去也是 4xx。
    """
    preset = get_preset(preset_key) if preset_key else None
    if preset is not None and preset["kind"] != REALTIME_KIND:
        raise ValueError(
            f"预设 {preset_key} 不是实时语音类别（kind={preset['kind']}），"
            "实时语音请选 kind=realtime 的预设"
        )

    chosen_protocol = (protocol or (preset.get("protocol") if preset else "")
                       or (preset.get("adapter") if preset else "") or "")
    if not chosen_protocol:
        raise ValueError("这条实时语音配置没有协议，无法确定事件格式")
    adapter = realtime_adapter(str(chosen_protocol)).adapter

    resolved_model = (model or (preset["chat_model"] if preset else "") or "").strip()
    if not resolved_model:
        raise ValueError("这条实时语音配置没有模型名，请先填写模型")

    endpoint_url = (ws_url or (preset.get("ws_url") if preset else "") or "").strip()
    if not endpoint_url:
        raise ValueError("这条实时语音配置没有通话端点（wss_url），无法建立连接")

    resolved_voice = (voice or (preset["voice_id"] if preset else "")
                      or (_first_voice(preset) if preset else "")).strip()
    return RealtimeEndpoint(
        adapter=adapter,
        url=_with_model(endpoint_url, resolved_model),
        headers=adapter.auth_headers(api_key),
        model=resolved_model,
        voice=resolved_voice,
    )


def _with_model(base_url: str, model: str) -> str:
    """模型走查询参数：两家实时语音都是这个形状（地址本身不含模型）。"""
    separator = "&" if "?" in base_url else "?"
    return f"{base_url}{separator}model={quote(model, safe='')}"


def _first_voice(preset: ProviderPreset) -> str:
    voices = preset.get("voices") or []
    return voices[0]["value"] if voices else ""


__all__ = ["REALTIME_KIND", "RealtimeEndpoint", "realtime_endpoint"]

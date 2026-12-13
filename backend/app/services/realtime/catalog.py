"""实时语音的端点装配：预设 + Key + 模型/音色 → 一条可连接的端点。

只做拼装，不连网、不读库：连接与状态机在 live_session.py，配置从哪来由调用方决定。
这样「端点怎么拼」能纯函数测，也和「这次用哪条配置」解耦。
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

from app.services.realtime.providers import adapter_for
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
    preset_key: str, *, api_key: str, model: str = "", voice: str = ""
) -> RealtimeEndpoint:
    """按预设拼一条端点。

    模型与音色都允许覆盖：预设给的是「这家默认用哪个」，用户填了就以用户的为准。
    没给模型又没默认值时显式报错——地址拼对了但模型为空，连上去也是 4xx。
    """
    preset = get_preset(preset_key)
    if preset is None:
        raise ValueError(f"未知的供应商预设：{preset_key}")
    if preset["kind"] != REALTIME_KIND:
        raise ValueError(
            f"预设 {preset_key} 不是实时语音类别（kind={preset['kind']}），"
            "实时语音请选 kind=realtime 的预设"
        )
    adapter = adapter_for(preset["adapter"])
    resolved_model = (model or preset["chat_model"] or "").strip()
    if not resolved_model:
        raise ValueError(f"预设 {preset_key} 没有默认实时模型，请指定模型名")
    if not preset["ws_url"]:
        raise ValueError(f"预设 {preset_key} 没有通话端点（ws_url），无法建立连接")
    return RealtimeEndpoint(
        adapter=adapter,
        url=_with_model(preset["ws_url"], resolved_model),
        headers=adapter.auth_headers(api_key),
        model=resolved_model,
        voice=(voice or preset["voice_id"] or _first_voice(preset)).strip(),
    )


def _with_model(base_url: str, model: str) -> str:
    """模型走查询参数：两家实时语音都是这个形状（地址本身不含模型）。"""
    separator = "&" if "?" in base_url else "?"
    return f"{base_url}{separator}model={quote(model, safe='')}"


def _first_voice(preset: ProviderPreset) -> str:
    voices = preset.get("voices") or []
    return voices[0]["value"] if voices else ""


__all__ = ["REALTIME_KIND", "RealtimeEndpoint", "realtime_endpoint"]

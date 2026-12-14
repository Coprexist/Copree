"""语音条协议的共用件：错误类型、出站 POST、错误归类。

放在这里而不是各协议文件里，是因为「哪种失败算什么」是三个协议共同的对外语义，
各写一份迟早出现同一个 401 在 Breeze 被判成网络错误。
"""
from __future__ import annotations

import httpx

from app.utils.outbound_http import BLOCKED_TIMEOUT, BlockedFetch, request_pinned

# 免费档（无会员）合成一段常要一两分钟：给到 300s 才能让「转后台继续合成」真正跑完。
# 工具层先等 60s——那是用户愿意看着等的上限，不是这次合成允许的上限。
SYNTH_TIMEOUT = 300.0
DETAIL_LIMIT = 200


class VoiceSynthError(RuntimeError):
    """合成失败：kind 与 voice_probe 的归类同口径，message 是给人看的一句话"""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


def redact(text: str, secret: str | None) -> str:
    out = (text or "").strip()
    if secret:
        out = out.replace(secret, "***")
    return out[:DETAIL_LIMIT]


def base_of(base_url: str) -> str:
    return (base_url or "").strip().rstrip("/")


async def post(client, url: str, *, headers: dict, json: dict):
    """出站 POST 的统一入口：把网络层异常翻译成 VoiceSynthError。

    出站层超时抛的是 BlockedFetch（不是 httpx 异常），工具只认 VoiceSynthError——
    以前它会一路裸奔到执行器，AI 只看到一句「执行超时」，没有任何可操作信息。
    """
    try:
        return await request_pinned(client, "POST", url, headers=headers, json=json)
    except BlockedFetch as e:
        kind = "timeout" if e.kind == BLOCKED_TIMEOUT else "network"
        raise VoiceSynthError(kind, f"语音服务没有响应（{e}）") from e


def http_error(resp: httpx.Response, secret: str | None, what: str) -> VoiceSynthError:
    if resp.status_code in (401, 403):
        return VoiceSynthError("auth", f"{what}：认证失败（API Key 无效或已撤销）")
    if resp.status_code == 429:
        return VoiceSynthError("rate_limited", f"{what}：触发限流，稍后再试")
    if resp.status_code >= 500:
        return VoiceSynthError("server_error", f"{what}：供应商内部错误（HTTP {resp.status_code}）")
    return VoiceSynthError(
        "http_error", f"{what}：HTTP {resp.status_code} {redact(resp.text, secret)}",
    )


def openai_speech_body(*, text: str, voice_id: str, model: str) -> dict:
    """OpenAI /audio/speech 的请求体：Azure 与 OpenAI 同形，只有鉴权头不同。"""
    return {
        "model": (model or "").strip() or "tts-1",
        "input": text,
        "voice": voice_id,
        "response_format": "mp3",
    }


def require_audio(data: bytes, what: str) -> bytes:
    """音频至少 512 字节：更短的多半是错误页或空响应"""
    if len(data) < 512:
        raise VoiceSynthError("http_error", f"{what}只返回了 {len(data)} 字节，不足 512 字节，不是有效音频")
    return data


__all__ = [
    "DETAIL_LIMIT",
    "SYNTH_TIMEOUT",
    "VoiceSynthError",
    "base_of",
    "http_error",
    "openai_speech_body",
    "post",
    "redact",
    "require_audio",
]

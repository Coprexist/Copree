"""Qwen-Audio-Live 协议的登记。

事件映射实现仍在 services/realtime/providers/qwen_live.py（那一层只认事件名），
这里把它接进统一的协议注册表，调用方按协议取，不再按厂商名猜。
"""
from __future__ import annotations

from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.qwen_live import ADAPTER as _MAPPING

ADAPTER = RealtimeAdapter(
    key="qwen-live",
    label="Qwen-Audio-Live 实时会话",
    summary="WebSocket 事件名形如 session.*，开场由 session.update 下发。",
    adapter=_MAPPING,
)

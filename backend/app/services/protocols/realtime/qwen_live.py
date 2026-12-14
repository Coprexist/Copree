"""Qwen-Audio-Live 实时会话族（qwen-live）的默认分支。

事件映射实现仍在 services/realtime/providers/qwen_live.py（那一层只认事件名），
这里把它接进统一的协议注册表，调用方按协议取，不再按厂商名猜。
"""
from __future__ import annotations

from app.services.protocols.auth.api_key import header_placement
from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.qwen_live import ADAPTER as _MAPPING

ADAPTER = RealtimeAdapter(
    key="qwen-live",
    family="qwen-live",
    branch="qwen",
    branch_label="通义千问",
    branch_summary="WebSocket 长连接，事件名以 session.* 开头。",
    auth_scheme="api-key",
    auth_params=header_placement(),
    adapter=_MAPPING,
)

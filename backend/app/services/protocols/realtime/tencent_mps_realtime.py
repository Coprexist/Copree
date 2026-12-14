"""腾讯云 MPS 实时语音分支：WebSocket 音频端到端，鉴权为 URL 查询参数 TC3 签名。

ws_url 中的 <appid> 占位符由凭据字段 appid 替换；协议参数 timeoutSec=120 写入签名查询串，
避免默认 30 秒空闲超时在用户停顿期间断开连接。
"""
from __future__ import annotations

from app.services.protocols.base import RealtimeAdapter
from app.services.realtime.providers.tencent_mps_realtime import ADAPTER as _MAPPING

ADAPTER = RealtimeAdapter(
    key="tencent-mps-realtime",
    family="tencent-mps-realtime",
    branch="tencent",
    branch_label="腾讯云 MPS",
    branch_summary="查询参数 TC3 签名；事件对齐 OpenAI Realtime GA，输出 24 kHz PCM。",
    auth_scheme="tencent-mps",
    auth_params={"timeoutSec": "120"},
    adapter=_MAPPING,
)

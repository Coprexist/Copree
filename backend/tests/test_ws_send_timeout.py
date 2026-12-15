"""WebSocket 广播的发送超时：一个不读数据的连接不能卡住调用方。"""
from __future__ import annotations

import asyncio

from app.services.connection_manager import ConnectionManager


class _SlowSocket:
    async def send_json(self, payload):
        await asyncio.sleep(1)


class _GoodSocket:
    def __init__(self):
        self.sent = []

    async def send_json(self, payload):
        self.sent.append(payload)


def test_send_times_out_on_stalled_socket():
    manager = ConnectionManager()
    manager.SEND_TIMEOUT_SECONDS = 0.01
    assert asyncio.run(manager._send(_SlowSocket(), {"type": "message"})) is False


def test_send_returns_true_on_healthy_socket():
    manager = ConnectionManager()
    manager.SEND_TIMEOUT_SECONDS = 0.01
    ws = _GoodSocket()
    assert asyncio.run(manager._send(ws, {"type": "message"})) is True
    assert ws.sent == [{"type": "message"}]

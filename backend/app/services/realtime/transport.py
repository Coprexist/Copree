"""传输层：一条能收发 JSON 事件的连接。

会话实现只依赖这个 Protocol，所以测试可以用内存队列跑完「建连 → 发音频 → 收事件」，
不需要网络也不需要 Key；真实实现是 `WebsocketTransport`。
"""
from __future__ import annotations

import json
from typing import Any, Protocol


class Transport(Protocol):
    async def connect(self) -> None: ...
    async def send(self, payload: dict) -> None: ...
    async def recv(self) -> dict: ...
    async def close(self) -> None: ...


class WebsocketTransport:
    """真实连接：`websockets` 客户端，鉴权头在建连时带一次。"""

    def __init__(self, url: str, headers: dict[str, str] | None = None):
        self._url = url
        self._headers = headers or {}
        self._ws: Any = None

    async def connect(self) -> None:
        from websockets.asyncio.client import connect

        self._ws = await connect(self._url, additional_headers=self._headers)

    async def send(self, payload: dict) -> None:
        await self._ws.send(json.dumps(payload, ensure_ascii=False))

    async def recv(self) -> dict:
        return json.loads(await self._ws.recv())

    async def close(self) -> None:
        if self._ws is not None:
            await self._ws.close()
            self._ws = None


__all__ = ["Transport", "WebsocketTransport"]

"""外驻连接注册表：一条长连接可以同时服务多个外驻。

只做一件事——「往哪条连接写一帧」。鉴权、注册、清理都在路由层（routers/agent_endpoint.py）；
写失败就是那条连接已经死了，顺手摘掉、不重试（送达即终局，见 docs/dev/agent_endpoint.md §3.2）。

**单进程假设**：uvicorn 单 worker 时连接就在本进程里。多副本部署需要把存储换成
Redis pub/sub，替换点只有 `deliver()` 一处——调用方不需要知道连接存在哪个进程。
"""
from __future__ import annotations

import asyncio
import logging

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class EndpointConnections:
    """外驻的活跃连接：endpoint_id -> 连接集合。

    用 endpoint_id 而不是 user_id 作键：连接是按用户建立的（一个运行时进程接多个 AI），
    但投递必须落到「哪个外驻」——响铃帧里带着它，运行时据此分派。
    """

    def __init__(self) -> None:
        self._sockets: dict[int, set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def add(self, endpoint_id: int, ws: WebSocket) -> None:
        async with self._lock:
            self._sockets.setdefault(int(endpoint_id), set()).add(ws)

    async def remove(self, endpoint_id: int, ws: WebSocket) -> None:
        async with self._lock:
            sockets = self._sockets.get(int(endpoint_id))
            if not sockets:
                return
            sockets.discard(ws)
            if not sockets:
                self._sockets.pop(int(endpoint_id), None)

    def connected(self, endpoint_id: int) -> bool:
        """这个外驻当前有没有活的响铃连接。只给界面显示「在线」，不参与投递判定。

        不加锁：单进程下一次字典读是原子的，而这里读错一次（刚断开）也只影响一个徽标。
        """
        return bool(self._sockets.get(int(endpoint_id)))

    async def close(self, endpoint_id: int, *, code: int = 4401,
                    reason: str = "令牌已撤销") -> int:
        """关掉这个外驻的全部响铃连接，返回关掉了几条。

        撤销必须主动断：HTTP 侧每次请求都会查库、立刻 401，但长连接在握手后就不再
        校验票据了——不主动关，「撤销后正在运行的外驻会断开」这句界面文案就是假的。
        先 pop 出注册表再逐个关：关的过程中若有新连接进来，它属于下一次授权。
        """
        async with self._lock:
            sockets = list(self._sockets.pop(int(endpoint_id), ()))
        closed = 0
        for ws in sockets:
            try:
                await ws.close(code=code, reason=reason)
                closed += 1
            except Exception as e:
                logger.debug(f"外驻 #{endpoint_id} 的连接关闭失败（可能已断）: {e}")
        return closed

    async def deliver(self, endpoint_id: int, frame: dict) -> int:
        """向这个外驻的所有连接写一帧，返回成功写出的条数。

        写失败不重试：连接断了说明对面不在，它下次连上时按自己的游标补内容
        （响铃是加速器，不是投递保证）。
        """
        async with self._lock:
            sockets = list(self._sockets.get(int(endpoint_id), ()))
        if not sockets:
            return 0
        sent = 0
        for ws in sockets:
            try:
                await ws.send_json(frame)
                sent += 1
            except Exception as e:
                logger.debug(f"外驻 #{endpoint_id} 的连接写入失败，摘掉: {e}")
                await self.remove(endpoint_id, ws)
        return sent


endpoint_connections = EndpointConnections()

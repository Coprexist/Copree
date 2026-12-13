"""语音会话注册表：一个 AI 同时最多一条通话，空闲超时自动关闭。

为什么需要这一层：实时语音按会话时长计费，浏览器关掉页面不等于会话结束。
后端如果没有超时回收，一条被遗忘的连接会一直计费（Qwen 至少 3 秒、按实际时长累计）。

它与 `LiveRealtimeSession` 分开：会话只懂「怎么通话」，注册表只懂「谁在通话、多久没动」。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable, Protocol

logger = logging.getLogger(__name__)


class ClosableSession(Protocol):
    async def close(self) -> None: ...


@dataclass
class _Entry:
    session: ClosableSession
    last_seen: float


class SessionRegistry:
    def __init__(
        self,
        idle_seconds: float = 120.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._idle = idle_seconds
        self._clock = clock
        self._entries: dict[int, _Entry] = {}

    async def open(self, agent_id: int, session: ClosableSession) -> None:
        """登记一条会话；同一 AI 已有会话时先关掉旧的，连接不会叠着计费。"""
        old = self._entries.pop(agent_id, None)
        if old is not None:
            logger.info("AI %s 已有语音会话，先关闭旧的", agent_id)
            await old.session.close()
        self._entries[agent_id] = _Entry(session=session, last_seen=self._clock())

    def get(self, agent_id: int) -> ClosableSession | None:
        entry = self._entries.get(agent_id)
        return entry.session if entry else None

    def touch(self, agent_id: int) -> None:
        """有上行音频或服务端事件时调用；不存在的会话忽略。"""
        entry = self._entries.get(agent_id)
        if entry is not None:
            entry.last_seen = self._clock()

    def idle_agents(self) -> list[int]:
        now = self._clock()
        return [a for a, e in self._entries.items() if now - e.last_seen >= self._idle]

    async def close(self, agent_id: int) -> None:
        entry = self._entries.pop(agent_id, None)
        if entry is not None:
            await entry.session.close()

    async def reap(self) -> list[int]:
        """关闭所有空闲超时的会话，返回被关掉的 AI id（定时任务调用）。"""
        expired = self.idle_agents()
        for agent_id in expired:
            await self.close(agent_id)
        if expired:
            logger.info("语音会话空闲超时已关闭：%s", expired)
        return expired


_shared: SessionRegistry | None = None


def get_session_registry() -> SessionRegistry:
    """进程内唯一的一份注册表。

    端点与后台回收任务必须看到同一份——各建一份时，回收任务永远看不见正在通话的会话。
    空闲时长从配置读一次：改成别的值要重启，这个量级不值得做热加载。
    """
    global _shared
    if _shared is None:
        from app.config import settings

        _shared = SessionRegistry(idle_seconds=float(settings.realtime_voice_idle_seconds))
    return _shared


__all__ = ["SessionRegistry", "get_session_registry"]

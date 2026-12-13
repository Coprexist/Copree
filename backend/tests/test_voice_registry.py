"""会话注册表：一个 AI 一条通话，空闲超时关闭。

守三件事：

1. 同一 AI 再次开会话时，旧会话先被关掉（不叠着计费）；
2. 活动时间只在有上行/事件时刷新，超时按这个时间算；
3. reap 关掉超时会话并返回被关掉的 id。
"""
from app.services.realtime.registry import SessionRegistry


class FakeSession:
    def __init__(self):
        self.closed = False

    async def close(self) -> None:
        self.closed = True


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


async def test_open_replaces_the_previous_session():
    clock = FakeClock()
    registry = SessionRegistry(idle_seconds=60, clock=clock)
    first, second = FakeSession(), FakeSession()

    await registry.open(1, first)
    await registry.open(1, second)

    assert first.closed is True, "同一 AI 只保留一条会话"
    assert registry.get(1) is second


async def test_idle_is_measured_from_the_last_activity():
    clock = FakeClock()
    registry = SessionRegistry(idle_seconds=60, clock=clock)
    await registry.open(1, FakeSession())

    clock.now = 30
    registry.touch(1)
    clock.now = 80
    assert registry.idle_agents() == [], "活动后重新计时"

    clock.now = 91
    assert registry.idle_agents() == [1]


async def test_reap_closes_idle_sessions():
    clock = FakeClock()
    registry = SessionRegistry(idle_seconds=60, clock=clock)
    session = FakeSession()
    await registry.open(1, session)

    clock.now = 61
    expired = await registry.reap()

    assert expired == [1]
    assert session.closed is True
    assert registry.get(1) is None

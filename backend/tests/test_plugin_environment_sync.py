"""会话环境落点：帧上的基线 / 判定 / 通知，以及插件取值的容错。"""
from contextlib import contextmanager

import pytest

pytestmark = pytest.mark.anyio

REF = "group:7"


async def _seed(db):
    from sqlalchemy import text

    from db_reset import clear

    await clear(db, "agent_history_entries", "agents", "users")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(1, '主人', 'x', 'human'), (2, 'AI账号', 'x', 'ai')"))
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id) VALUES (47, 1, '古河渚', 2)"))
    await db.commit()


async def _open_frame(db):
    from app.services.agent.state_stack_service import ensure_active_frame
    await ensure_active_frame(db, 47, "group_chat", REF, title="群7", actor_name="某人")
    await db.commit()


async def _agent(db):
    from app.models.agent import Agent
    return await db.get(Agent, 47)


@contextmanager
def _stub_current(fn):
    """替换取值口，把判定与落点单独隔出来测（真实取值依赖活着的插件实例）。"""
    from app.services.plugin import environment as env_mod
    old = env_mod.current_environment
    env_mod.current_environment = fn
    try:
        yield
    finally:
        env_mod.current_environment = old


async def test_first_read_establishes_baseline_without_notice(migrated_db):
    from app.database import async_session
    from app.services.agent.state_stack_service import read_frame_env
    from app.services.history import history_service
    from app.services.plugin import environment as env_mod

    seen = {"channel": "qq", "origin_name": "泰拉都市", "member_num": 27}

    async def _fake(db_, group_id, *, served=None):
        return dict(seen)

    async with async_session() as db:
        await _seed(db)
        await _open_frame(db)
        agent = await _agent(db)
        with _stub_current(_fake):
            assert (await env_mod.environment_turn(db, agent, 7))[1] is None, "建立基线不发通知"
            await db.commit()
        have, locked, notified = await read_frame_env(db, 47, REF)
        assert have, "首次取值要把基线写进会话帧"
        from app.config import settings
        # 平台键 timezone 由 environment_snapshot 无条件并入，基线里必然带它
        assert locked == notified == {**seen, "timezone": settings.display_timezone or "UTC"}
        assert await history_service.read(db, 47, REF) == [], "建立基线不该发通知"


async def test_change_lands_a_notice_and_keeps_the_locked_copy(migrated_db):
    from app.database import async_session
    from app.services.agent.state_stack_service import read_frame_env
    from app.services.history import history_service
    from app.services.plugin import environment as env_mod

    box = {"value": {"channel": "qq", "member_num": 27}}

    async def _fake(db_, group_id, *, served=None):
        return box["value"]

    async with async_session() as db:
        await _seed(db)
        await _open_frame(db)
        agent = await _agent(db)
        with _stub_current(_fake):
            await env_mod.environment_turn(db, agent, 7)
            await db.commit()
            box["value"] = {"channel": "qq", "member_num": 28}
            _locked, entry = await env_mod.environment_turn(db, agent, 7)
            await db.commit()
            assert entry and entry["kind"] == "notice", entry
            assert entry["content"].startswith("【环境变化】"), entry
            assert "28" in entry["content"]
            assert (await env_mod.environment_turn(db, agent, 7))[1] is None, "同一份值不再重复投递"
            await db.commit()
        have, locked, notified = await read_frame_env(db, 47, REF)
        from app.config import settings
        tz = settings.display_timezone or "UTC"
        assert notified == {"channel": "qq", "member_num": 28, "timezone": tz}, "已告知值要推进（去重依据）"
        assert locked == {"channel": "qq", "member_num": 27, "timezone": tz}, "锁定那份要等解锁点才换"


async def test_environment_disappearing_is_a_change(migrated_db):
    from app.database import async_session
    from app.services.plugin import environment as env_mod

    box = {"value": {"channel": "qq"}}

    async def _fake(db_, group_id, *, served=None):
        return box["value"]

    async with async_session() as db:
        await _seed(db)
        await _open_frame(db)
        agent = await _agent(db)
        with _stub_current(_fake):
            await env_mod.environment_turn(db, agent, 7)
            await db.commit()
            box["value"] = None
            assert (await env_mod.environment_turn(db, agent, 7))[1], "环境消失也算变更"
            await db.commit()


async def test_plugin_failure_is_dropped_not_treated_as_no_environment():
    from app.services.infrastructure.plugin_registry import PluginRegistry
    from app.services.plugin import channel as channel_mod
    from app.services.plugin import environment as env_mod

    class _Boom:
        async def environment(self, *, origin):
            raise RuntimeError("通道断线")

    class _Illegal:
        async def environment(self, *, origin):
            return ["not", "a", "dict"]

    async def _served(db, group_id):
        return [("qq-channel", "agent-47", {"kind": "qq"})]

    old_get, old_served = PluginRegistry.get, channel_mod.served_instances
    channel_mod.served_instances = _served
    try:
        PluginRegistry.get = staticmethod(lambda key: _Boom())
        assert await env_mod.current_environment(None, 7) is None, "取值异常要丢弃，不能当成无环境"
        PluginRegistry.get = staticmethod(lambda key: _Illegal())
        assert await env_mod.current_environment(None, 7) is None, "违约同样丢弃"
    finally:
        PluginRegistry.get, channel_mod.served_instances = old_get, old_served


async def test_each_instance_is_asked_once_per_turn():
    """"每实例每轮只问一次"是契约的廉价要求之一：渲染或判定处再问一遍会成倍放慢链路。"""
    from app.services.infrastructure.plugin_registry import PluginRegistry
    from app.services.plugin import channel as channel_mod
    from app.services.plugin import environment as env_mod

    calls: list[str] = []

    class _P:
        async def environment(self, *, origin):
            calls.append(str(origin))
            return {"channel": "qq"}

    async def _served(db, group_id):
        return [("a", "i1", {}), ("b", "i2", {})]

    old_get, old_served = PluginRegistry.get, channel_mod.served_instances
    PluginRegistry.get = staticmethod(lambda key: _P())
    channel_mod.served_instances = _served
    try:
        assert await env_mod.current_environment(None, 7) == {"channel": "qq"}
        assert calls == ["group:7", "group:7"], calls
    finally:
        PluginRegistry.get, channel_mod.served_instances = old_get, old_served


async def test_slow_plugin_is_cut_off_by_the_time_gate():
    """"廉价"不靠作者自觉：超过时间闸就丢弃本次，绝不拖住整条消息链路。"""
    import asyncio
    import time

    from app.services.infrastructure.plugin_registry import PluginRegistry
    from app.services.plugin import channel as channel_mod
    from app.services.plugin import environment as env_mod

    class _Slow:
        async def environment(self, *, origin):
            await asyncio.sleep(5)
            return {"channel": "qq"}

    async def _served(db, group_id):
        return [("qq-channel", "agent-47", {})]

    old_get, old_served = PluginRegistry.get, channel_mod.served_instances
    PluginRegistry.get = staticmethod(lambda key: _Slow())
    channel_mod.served_instances = _served
    try:
        started = time.monotonic()
        assert await env_mod.current_environment(None, 7) is None
        assert time.monotonic() - started < 2.5, "超时闸没生效"
    finally:
        PluginRegistry.get, channel_mod.served_instances = old_get, old_served


async def test_environment_is_read_from_the_conversation_frame_only(migrated_db):
    """环境只挂在会话那一帧上：读路径不往历史帧里找。

    旧版本每轮给会话新建一条帧（agent 1 的 group:66 攒了 167 条），锁留在更早那条上。那种
    形状由迁移 0109 一次性并到现帧；读的时候再扫一遍历史，等于为已经修好的形状常年付费，
    还让"这段会话有没有基线"永远说不清。当前帧没有锁就是没建基线。
    """
    import json

    from sqlalchemy import text

    from app.database import async_session
    from app.services.agent.state_stack_service import read_frame_env

    locked = {"channel": "qq", "origin_name": "Poem", "member_num": 21}
    stack = [
        {"id": "legacy000001", "type": "group_chat", "context_ref": REF, "status": "ended",
         "created_at": "2026-11-01T00:00:00+00:00", "last_active_at": "2026-11-01T00:00:00+00:00",
         "env_locked": locked, "env_notified": locked},
        {"id": "legacy000002", "type": "group_chat", "context_ref": REF, "status": "active",
         "created_at": "2026-11-09T00:00:00+00:00", "last_active_at": "2026-11-09T00:00:00+00:00"},
    ]

    async with async_session() as db:
        await _seed(db)
        await db.execute(
            text("UPDATE agents SET state_stack = CAST(:s AS jsonb) WHERE id = 47"),
            {"s": json.dumps(stack)},
        )
        await db.commit()

        have, locked_now, _notified = await read_frame_env(db, 47, REF)
        assert not have, "当前帧没有锁就是没建基线，不认历史帧上的锁"
        assert locked_now is None


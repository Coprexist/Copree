"""通道实例的生命周期：所有者消失时实例跟着消失。

对应 2026-12-12 的线上问题：一条废弃通道挂在某个 AI 名下，而"删掉它"没有任何路径——
`delete_agent` 不碰插件配置，管理台那份"列表即真相"又刻意跳过 `agent-*` 实例。
结果是每次启动按配置重建一条连不上的通道，每 60 秒刷两条重连日志，空转 26 天。
"""
import pytest

pytestmark = pytest.mark.anyio


async def _seed(db, *, agent_ids=(1,)):
    """建用户、AI 与插件行；返回时都还没提交，调用方决定提交时机。"""
    from sqlalchemy import text
    from db_reset import clear

    await clear(db, "plugin_configs", "plugin_service_states", "plugins", "agents", "users")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(1, '主人', 'x', 'human'), (2, 'AI账号', 'x', 'ai')"
    ))
    for aid in agent_ids:
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, name, user_id, discoverable, api_credit_cost) "
            "VALUES (:id, 1, :name, 2, true, 0)"
        ), {"id": aid, "name": f"AI{aid}"})
    await db.execute(text(
        "INSERT INTO plugins (id, name, enabled) VALUES ('qq-napcat', 'QQ 通道（NapCat）', true)"
    ))
    await db.flush()


async def _channel(db, instance: str, *, desired: bool = True):
    from sqlalchemy import text

    await db.execute(text(
        "INSERT INTO plugin_configs (plugin_id, instance, key, value, is_secret) "
        "VALUES ('qq-napcat', :i, 'ws_url', 'ws://napcat:3000', false)"
    ), {"i": instance})
    await db.execute(text(
        "INSERT INTO plugin_service_states (plugin_id, instance, desired_running) "
        "VALUES ('qq-napcat', :i, :d)"
    ), {"i": instance, "d": desired})
    await db.flush()


async def _instances(db) -> set[str]:
    from sqlalchemy import text

    rows = (await db.execute(text("SELECT DISTINCT instance FROM plugin_configs"))).all()
    return {r[0] for r in rows}


def test_instance_name_is_the_single_parser():
    """实例名解析只有一处实现：channel 与 plugin/config 都从它取。"""
    from app.utils.pure.instance_name import agent_id_of, instance_of_agent, is_agent_instance

    assert instance_of_agent(7) == "agent-7"
    assert agent_id_of("agent-7") == 7
    assert agent_id_of("agent-007") == 7          # 补零也指向同一个 AI
    assert agent_id_of("agent-") is None          # 没有 id
    assert agent_id_of("agent-abc") is None
    assert agent_id_of("admin-x") is None
    assert agent_id_of("") is None
    assert is_agent_instance("agent-1") is True
    assert is_agent_instance("agent-abc") is False


async def test_delete_agent_purges_only_its_own_instances(migrated_db):
    """删 AI 时清掉它名下的实例；别的实例一个都不能动。"""
    from app.services.agent.agent_service import delete_agent

    from app.database import async_session

    async with async_session() as db:
        await _seed(db, agent_ids=(1,))
        await _channel(db, "agent-1")
        await _channel(db, "agent-999")            # 另一个 AI 的，必须留着
        await db.commit()

        await delete_agent(db, agent_id=1, operator_id=1)
        await db.commit()

        assert await _instances(db) == {"agent-999"}


async def test_reconcile_orphans_clears_instances_without_owner(migrated_db):
    """启动巡检：所有者已不存在的实例清掉，所有者还在的保留。"""
    from app.services.plugin.lifecycle import reconcile_orphans

    from app.database import async_session

    async with async_session() as db:
        await _seed(db, agent_ids=(1,))
        await _channel(db, "agent-1")              # 有主
        await _channel(db, "agent-999")            # 孤儿
        await db.commit()

        result = await reconcile_orphans(db)
        await db.commit()

        assert result["purged"] == 1
        assert await _instances(db) == {"agent-1"}


async def test_reconcile_orphans_is_idempotent(migrated_db):
    """再跑一次什么都不动——启动每次都跑，不能有副作用。"""
    from app.services.plugin.lifecycle import reconcile_orphans

    from app.database import async_session

    async with async_session() as db:
        await _seed(db, agent_ids=(1,))
        await _channel(db, "agent-1")
        await db.commit()

        first = await reconcile_orphans(db)
        second = await reconcile_orphans(db)
        await db.commit()

        assert first["purged"] == 0 and second["purged"] == 0
        assert await _instances(db) == {"agent-1"}


async def test_delete_instance_removes_config_and_desired_state(migrated_db):
    """删实例要连"期望运行态"一起删——否则重启后会按它把实例再拉起来。"""
    from sqlalchemy import text

    from app.services.plugin import config as plugin_config

    from app.database import async_session

    async with async_session() as db:
        await _seed(db, agent_ids=(1,))
        await _channel(db, "agent-1")
        await db.commit()

        assert await plugin_config.delete_instance(db, "qq-napcat", "agent-1") is True
        await db.commit()

        left = (await db.execute(text(
            "SELECT count(*) FROM plugin_service_states WHERE instance='agent-1'"
        ))).scalar()
        assert left == 0
        assert await plugin_config.delete_instance(db, "qq-napcat", "agent-1") is False
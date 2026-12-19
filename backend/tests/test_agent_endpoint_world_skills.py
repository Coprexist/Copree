"""外驻工具面接入世界技能：绑定、类型过滤、工具档位与执行名单。"""
import shutil

import pytest

pytestmark = pytest.mark.anyio

OWNER = 1
AI_USER = 40
AGENT_ID = 24
WORLD_ID = 987650002
_OK_CODE = 'async def run(args, ctx):\n    return {"success": True, "result": "ok"}\n'


async def _seed(db):
    from sqlalchemy import text

    from db_reset import clear

    await clear(db, "users", "agents", "worlds")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(1, '主人', 'x', 'human'), (40, '十一', 'x', 'ai')"
    ))
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, discoverable) VALUES "
        "(24, 1, '十一', 40, true)"
    ))
    await db.execute(text(
        "INSERT INTO worlds (id, name, owner_id) VALUES (:wid, '测试世界', 1)"
    ), {"wid": WORLD_ID})
    await db.execute(text(
        "INSERT INTO world_bindings (world_id, entity_type, entity_id, group_type_slug) VALUES "
        "(:wid, 'agent', 40, 'knight')"
    ), {"wid": WORLD_ID})
    await db.commit()


async def _write_skills():
    from app.services.world.world_skill_runtime import write_world_skill

    assert write_world_skill(
        WORLD_ID, name="probe_knight", description="骑士入场",
        arguments={
            "type": "object",
            "properties": {"place": {"type": "string"}},
            "required": ["place"],
        },
        code=_OK_CODE, types=["knight"],
    )["success"] is True
    assert write_world_skill(
        WORLD_ID, name="probe_study", description="研学专用", code=_OK_CODE, types=["study"],
    )["success"] is True
    assert write_world_skill(
        WORLD_ID, name="probe_common", description="通用技能", code=_OK_CODE, types=["*"],
    )["success"] is True


async def test_endpoint_tool_surface_includes_bound_world_skills(migrated_db, monkeypatch):
    """外驻工具面应列出绑定世界的技能，并在 execute_tool 名单校验中放行。"""
    from app.database import async_session
    from app.services.agent_endpoint import service

    try:
        await _write_skills()
        async with async_session() as db:
            await _seed(db)
            endpoint, _ = await service.create_endpoint(db, agent_id=AGENT_ID, name="我的 DSH")
            specs = await service.allowed_specs(db, endpoint)
            names = {s.name for s in specs}
            assert {"probe_knight", "probe_common"} <= names
            assert "probe_study" not in names
            knight = next(s for s in specs if s.name == "probe_knight")
            assert knight.required == ("place",)
            assert "world_id" in knight.parameters

            called = []
            async def fake_dispatch(db, agent_id, group_id, tool_name, arguments, context, *, call_id=None):
                called.append((agent_id, group_id, tool_name, arguments))
                return {"success": True, "result": "ok"}
            monkeypatch.setattr(service, "dispatch_tool_call", fake_dispatch)

            result = await service.execute_tool(db, endpoint, "probe_knight", {"place": "大厅"})
            assert result == {"success": True, "result": "ok"}
            assert called == [(AGENT_ID, None, "probe_knight", {"place": "大厅"})]

            rejected = await service.execute_tool(db, endpoint, "not_a_tool", {})
            assert rejected["error"] is True

            endpoint.tool_scope = "none"
            names_none = {s.name for s in await service.allowed_specs(db, endpoint)}
            assert "probe_knight" not in names_none and "probe_common" not in names_none
    finally:
        from app.paths import world_dir
        shutil.rmtree(world_dir(WORLD_ID), ignore_errors=True)


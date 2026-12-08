"""后台任务：超时转后台的槽位、淘汰、保留与恢复

规则见 app/models/background_task.py 文件头。这里把最容易被改坏的三条钉住：
- 同一个 AI 最多 3 个「系统接管」的任务，第 4 个把最早的挤掉；
- 被保留（keep）的任务升格成自己的，不再占槽位、不被挤；
- 进程重启时 running 标 interrupted，不重放。
"""
from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

AGENT = 25


async def _seed():
    from app.database import async_session

    async with async_session() as db:
        from db_reset import clear
        await clear(db, "background_tasks", "agents", "users")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, is_active) VALUES "
            "(1, '人类', 'x', 'human', true), (41, '某 AI', 'x', 'ai', true)"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, name, user_id, discoverable, state) VALUES "
            "(:a, 1, '某 AI', 41, true, 'active')"
        ), {"a": AGENT})
        await db.commit()


async def _create(db, tool_name: str):
    from app.services.background import task_service
    return await task_service.create_auto(
        db, agent_id=AGENT, tool_name=tool_name, arguments={}, context_ref="group:90")


async def test_fourth_auto_task_evicts_the_oldest(migrated_db):
    from app.database import async_session
    from app.models.background_task import STATUS_EVICTED, BackgroundTask

    await _seed()
    async with async_session() as db:
        ids = []
        for i in range(3):
            task_id, evicted = await _create(db, f"slow_{i}")
            assert evicted == [], "前三个不该挤人"
            ids.append(task_id)
        fourth, evicted = await _create(db, "slow_3")
        assert evicted == [ids[0]], "第 4 个必须挤掉最早的那个"
        old = await db.get(BackgroundTask, ids[0])
        assert old.status == STATUS_EVICTED
        new = await db.get(BackgroundTask, fourth)
        assert new.status == "running"


async def test_kept_task_does_not_occupy_slots(migrated_db):
    from app.database import async_session
    from app.models.background_task import BackgroundTask
    from app.services.background import task_service

    await _seed()
    async with async_session() as db:
        ids = [(await _create(db, f"slow_{i}"))[0] for i in range(3)]
        kept = await task_service.keep(db, agent_id=AGENT, task_id=ids[0])
        assert kept is not None and kept.kept is True and kept.origin == "submit"
        # 已保留的那个不占槽位：再转一个后台，不该有东西被挤掉
        _, evicted = await _create(db, "slow_after_keep")
        assert evicted == []
        old = await db.get(BackgroundTask, ids[1])
        assert old.status == "running"


async def test_keep_rejects_other_agents_task(migrated_db):
    from app.database import async_session
    from app.services.background import task_service

    await _seed()
    async with async_session() as db:
        task_id, _ = await _create(db, "slow")
        assert await task_service.keep(db, agent_id=999, task_id=task_id) is None


async def test_restart_marks_running_as_interrupted(migrated_db):
    from app.database import async_session
    from app.models.background_task import STATUS_INTERRUPTED, BackgroundTask
    from app.services.background import task_service

    await _seed()
    async with async_session() as db:
        task_id, _ = await _create(db, "slow")
        count = await task_service.mark_interrupted(db)
        assert count == 1
        row = await db.get(BackgroundTask, task_id)
        assert row.status == STATUS_INTERRUPTED


async def test_dispatch_hands_timeout_over_to_background(migrated_db):
    """声明 background 的工具超时后不再判失败：返回 running，并真的在后台跑完"""
    from app.database import async_session
    from app.models.background_task import BackgroundTask
    from app.tools.base import ToolRegistry
    from app.services.background.registry import registry

    await _seed()

    class _SlowButResumable:
        name = "test_slow_but_resumable"
        owner = ""
        states = ["active"]
        timeout_seconds = 0.05
        background = True
        parameters = {"type": "object", "properties": {}}
        required: list[str] = []

        async def execute(self, db, agent_id, group_id, arguments, context):
            await asyncio.sleep(0.3)
            return {"success": True, "message": "后台跑完了"}

    plugin = _SlowButResumable()
    ToolRegistry._plugins[plugin.name] = plugin
    try:
        async with async_session() as db:
            result = await ToolRegistry.dispatch(
                db, agent_id=AGENT, group_id=90, tool_name=plugin.name,
                arguments={}, context={"group_id": 90},
            )
            assert result["status"] == "running", result
            task_id = result["task_id"]
            assert task_id.startswith("bg_")

            # 等后台收尾（runner 自己开 session 写终态）
            await asyncio.sleep(0.6)
            async with async_session() as check:
                row = await check.get(BackgroundTask, task_id)
                assert row is not None
                assert row.status == "succeeded", row.status
                assert row.result["message"] == "后台跑完了"
                assert row.context_ref == "group:90"
    finally:
        ToolRegistry._plugins.pop(plugin.name, None)
        registry._tasks.clear()


async def test_cancelled_runner_writes_interrupted(migrated_db):
    """停机时协程被取消：终态由 runner 自己补，不能把任务留在 running。

    停机路径没有人写终态（registry.drain 没被调用），旧实现捕获 CancelledError 后直接
    return，任务会一直显示 running，直到下次启动 mark_interrupted() 才收得回来。
    """
    from app.database import async_session
    from app.models.background_task import STATUS_INTERRUPTED, BackgroundTask
    from app.services.background import runner

    await _seed()
    async with async_session() as db:
        task_id, _ = await _create(db, "slow_cancel")

    job = asyncio.create_task(asyncio.sleep(30))
    run_task = asyncio.create_task(runner.run(
        job, task_id=task_id, agent_id=AGENT, tool_name="slow_cancel", started_at=0.0,
    ))
    await asyncio.sleep(0.05)  # 让它进入 await job
    run_task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run_task

    async with async_session() as db:
        row = await db.get(BackgroundTask, task_id)
        assert row.status == STATUS_INTERRUPTED


async def test_cancelled_runner_does_not_overwrite_evicted(migrated_db):
    """被挤掉的任务已经写过 evicted：取消时补终态不能把它翻成 interrupted。"""
    from app.database import async_session
    from app.models.background_task import STATUS_EVICTED, BackgroundTask
    from app.services.background import runner

    await _seed()
    async with async_session() as db:
        evicted_id = None
        for i in range(4):
            _, evicted = await _create(db, f"slow_{i}")
            if evicted:
                evicted_id = evicted[0]
        assert evicted_id is not None, "第 4 个应该挤掉最早的那个"

    job = asyncio.create_task(asyncio.sleep(30))
    run_task = asyncio.create_task(runner.run(
        job, task_id=evicted_id, agent_id=AGENT, tool_name="slow_0", started_at=0.0,
    ))
    await asyncio.sleep(0.05)
    run_task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run_task

    async with async_session() as db:
        row = await db.get(BackgroundTask, evicted_id)
        assert row.status == STATUS_EVICTED

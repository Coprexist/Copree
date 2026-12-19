"""服务插件状态快照：采集、失败隔离、锁互斥与列表只读。

覆盖四条不变量：
- 列表接口只读数据库与快照，不调用插件 get_status()，也不写库；
- 采集有单实例超时，超时或异常保留上一次成功的 payload 并记录错误；
- 采集失败只影响该实例，其它实例照常写入；
- PostgreSQL 部署下咨询锁保证同一时刻只有一个采集者。
"""
import asyncio

from sqlalchemy import text

from app.config import settings
from app.database import async_session, engine
from app.models.plugin import Plugin
from app.services.infrastructure.plugin_registry import PluginRegistry, ServicePlugin


class _FakeService(ServicePlugin):
    def __init__(self, plugin_id: str, instance: str, behavior, *, multi: bool = True, schema=None):
        self.id = plugin_id
        self.instance = instance
        self.name = "状态测试插件"
        self.description = ""
        self.owner = plugin_id
        self.multi_instance = multi
        self.config_schema = schema or {"token": {"type": "string", "required": True}}
        self.calls = 0
        self._behavior = behavior

    async def get_status(self):
        self.calls += 1
        return await self._behavior(self)

    async def start(self):
        return True

    async def stop(self):
        return True


async def _seed(db, plugin_id: str):
    from _seed import reset_and_seed_users
    from db_reset import clear

    await clear(db, "plugin_status_snapshots", "plugin_configs", "plugin_service_states",
                "plugins", "user_plugin_prefs")
    await reset_and_seed_users(db, [(987654, "状态测试用户"), (987655, "管理员")])
    db.add(Plugin(id=plugin_id, name="状态测试插件", category="service", enabled=True, builtin=True))
    db.add(Plugin(id="skin-status-demo", name="外观测试样式", category="skin", enabled=True, builtin=True))
    await db.commit()


def _register(plugin: _FakeService):
    PluginRegistry.register(plugin)


async def _cleanup(plugins: list[_FakeService], *defs: str):
    from app.services.plugin import api

    for plugin in plugins:
        PluginRegistry.unregister(plugin.key)
    for name in defs:
        api.drop_service_def(name)


async def test_snapshots_isolate_timeout_and_failure(migrated_db):
    from app.services.plugin import api, status, service_view
    from app.services.plugin.config import set_config

    plugin_id = "status-demo"
    async with async_session() as db:
        await _seed(db, plugin_id)
        api._service_defs[plugin_id] = api.ServiceDef(
            plugin_id=plugin_id, cls=_FakeService, name="状态测试插件", description="",
            config_schema={"token": {"type": "string", "required": True}}, multi_instance=True,
        )
        await set_config(plugin_id, {"token": "ok"}, instance="good", db=db)
        await set_config(plugin_id, {"token": "slow"}, instance="flaky", db=db)

    state = {"mode": "ok"}

    async def good(_plugin):
        return {"installed": True, "running": True, "detail": "ready"}

    async def flaky(_plugin):
        if state["mode"] == "sleep":
            await asyncio.sleep(0.5)
        if state["mode"] == "fail":
            raise RuntimeError("boom")
        return {"installed": True, "running": True, "detail": "flaky-ok"}

    good_plugin = _FakeService(plugin_id, "good", good)
    flaky_plugin = _FakeService(plugin_id, "flaky", flaky)
    _register(good_plugin)
    _register(flaky_plugin)
    old_timeout = settings.plugin_status_timeout_seconds
    old_interval = settings.plugin_status_interval_seconds
    settings.plugin_status_timeout_seconds = 0.05
    try:
        # 首次采集：两个实例都写入快照
        assert await status.collect_all() >= 2
        async with async_session() as db:
            snap = await status.snapshot(db, plugin_id, "flaky")
            assert snap is not None and snap.payload["detail"] == "flaky-ok" and snap.error == ""
            view = await service_view.service_view(plugin_id, db)
            instances = {item["instance"]: item for item in view["instances"]}
            assert instances["good"]["running"] is True
            assert instances["flaky"]["detail"]["detail"] == "flaky-ok"
            assert instances["flaky"]["collected_at"]
            assert set(instances) == {"good", "flaky"}
            assert flaky_plugin.calls == 1 and good_plugin.calls == 1

            # 读取视图不调用插件
            await service_view.service_view(plugin_id, db)
            assert flaky_plugin.calls == 1 and good_plugin.calls == 1

        # 超时：保留上一次成功的 payload，记录错误；另一个实例继续写入
        state["mode"] = "sleep"
        await status.collect_all()
        async with async_session() as db:
            snap = await status.snapshot(db, plugin_id, "flaky")
            assert snap is not None
            assert snap.payload["detail"] == "flaky-ok" and snap.payload["running"] is True
            assert "超时" in snap.error
            view = await service_view.service_view(plugin_id, db)
            instances = {item["instance"]: item for item in view["instances"]}
            assert instances["flaky"]["running"] is True
            assert "超时" in instances["flaky"]["detail"]["error"]
            assert instances["good"]["detail"]["detail"] == "ready"

        # 异常：保留上一次成功的 payload，记录异常类型与消息
        state["mode"] = "fail"
        await status.collect_all()
        async with async_session() as db:
            snap = await status.snapshot(db, plugin_id, "flaky")
            assert snap is not None and "RuntimeError: boom" in snap.error
            assert snap.payload["detail"] == "flaky-ok"
            assert good_plugin.calls == 3

        # GET /plugins 不调用插件、不写快照；category 过滤只返回请求的类别
        from app.routers import plugins as router

        async with async_session() as db:
            probe = _FakeService(plugin_id, "probe", good)
            _register(probe)
            try:
                user = {"user_id": 987654}
                calls_before = flaky_plugin.calls
                listed = (await router.list_plugins(current_user=user, db=db, category="skin"))["plugins"]
                assert [item["id"] for item in listed] == ["skin-status-demo"]
                assert all("service" not in item for item in listed)
                assert flaky_plugin.calls == calls_before
                full = (await router.list_plugins(current_user=user, db=db))["plugins"]
                service_view_item = next(item for item in full if item["id"] == plugin_id)
                assert "service" not in service_view_item
                assert flaky_plugin.calls == calls_before
            finally:
                PluginRegistry.unregister(probe.key)
    finally:
        settings.plugin_status_timeout_seconds = old_timeout
        settings.plugin_status_interval_seconds = old_interval
        await _cleanup([good_plugin, flaky_plugin], plugin_id)


async def test_advisory_lock_lets_only_one_collector(migrated_db):
    from app.services.plugin import api, status

    plugin_id = "status-lock-demo"
    async with async_session() as db:
        await _seed(db, plugin_id)
        api._service_defs[plugin_id] = api.ServiceDef(
            plugin_id=plugin_id, cls=_FakeService, name="状态测试插件", description="",
            config_schema={}, multi_instance=False,
        )

    async def ready(_plugin):
        return {"installed": True, "running": True}

    plugin = _FakeService(plugin_id, "", ready, multi=False, schema={})
    # 单实例插件固定实例名为空串；服务定义存在时视图按默认实例读取
    _register(plugin)
    try:
        if engine.dialect.name == "postgresql":
            async with engine.begin() as conn:
                acquired = bool(await conn.scalar(
                    text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": status._ADVISORY_LOCK_KEY}
                ))
                assert acquired is True
                assert await status.collect_all() == 0
                assert plugin.calls == 0
        # 释放事务锁后恢复采集
        assert await status.collect_all() >= 1
        assert plugin.calls == 1
    finally:
        await _cleanup([plugin], plugin_id)


async def test_snapshot_size_limit_discards_detail(migrated_db):
    from app.services.plugin import api, status

    plugin_id = "status-size-demo"
    async with async_session() as db:
        await _seed(db, plugin_id)
        api._service_defs[plugin_id] = api.ServiceDef(
            plugin_id=plugin_id, cls=_FakeService, name="状态测试插件", description="",
            config_schema={}, multi_instance=False,
        )

    async def huge(_plugin):
        return {"installed": True, "running": True, "blob": "x" * 5000}

    plugin = _FakeService(plugin_id, "", huge, multi=False, schema={})
    _register(plugin)
    old_size = settings.plugin_status_max_bytes
    settings.plugin_status_max_bytes = 1024
    try:
        await status.collect_all()
        async with async_session() as db:
            snap = await status.snapshot(db, plugin_id, "")
            assert snap is not None
            assert "上限" in snap.error
            assert snap.payload == {"running": True}
    finally:
        settings.plugin_status_max_bytes = old_size
        await _cleanup([plugin], plugin_id)
async def test_service_status_endpoints_read_snapshots(migrated_db):
    from app.routers import plugins as router
    from app.services.plugin import api, status
    from app.services.plugin.config import set_config

    plugin_id = "status-endpoint-demo"
    async with async_session() as db:
        await _seed(db, plugin_id)
        api._service_defs[plugin_id] = api.ServiceDef(
            plugin_id=plugin_id, cls=_FakeService, name="状态测试插件", description="",
            config_schema={"token": {"type": "string", "required": True}}, multi_instance=True,
        )
        await set_config(plugin_id, {"token": "ok"}, instance="main", db=db)

    async def ready(_plugin):
        return {"installed": True, "running": True, "port": None}

    plugin = _FakeService(plugin_id, "main", ready)
    _register(plugin)
    try:
        await status.collect_all()
        async with async_session() as db:
            data = await router.list_plugin_service_status(_admin={}, db=db)
            view = data["services"][plugin_id]
            assert view["instances"][0]["running"] is True
            assert view["instances"][0]["collected_at"]
            calls = plugin.calls
            await router.list_plugin_service_status(_admin={}, db=db)
            assert plugin.calls == calls
        result = await router.refresh_plugin_service_status(_admin={})
        assert "message" in result
    finally:
        await _cleanup([plugin], plugin_id)

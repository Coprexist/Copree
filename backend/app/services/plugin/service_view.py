"""
服务插件视图 — 配置与运行态合并的唯一入口。

配置从 plugin_configs 读取，运行态从 plugin_status_snapshots 读取。
本模块不调用插件的 get_status()；后台采集与显式刷新由 app.services.plugin.status 负责。
"""
from __future__ import annotations

from typing import Any, Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.infrastructure.plugin_registry import PluginRegistry, registry_key
from app.services.plugin import api, status
from app.services.plugin import config as plugin_config


async def _build(
    plugin_id: str,
    db: AsyncSession,
    snaps: dict[tuple[str, str], status.Snapshot],
) -> dict[str, Any]:
    definition = api.get_service_def(plugin_id)
    schema = dict(definition.config_schema) if definition else {}
    states = await plugin_config.desired_states(db=db)
    instances: list[dict[str, Any]] = []
    for instance in await plugin_config.list_instances(plugin_id, db=db):
        masked = await plugin_config.mask_config(plugin_id, instance, db=db)
        plugin = PluginRegistry.get(registry_key(plugin_id, instance))
        snap = snaps.get((plugin_id, instance))
        running = False
        detail: dict[str, Any] = {}
        if plugin is not None and snap is not None:
            detail = dict(snap.payload)
            running = bool(detail.pop("running", False))
            detail.pop("installed", None)
            if snap.error:
                detail["error"] = snap.error
        missing = [
            key for key, spec in schema.items()
            if spec.get("required") and not (
                masked["secrets"].get(key, False) if spec.get("secret") else bool(masked["values"].get(key))
            )
        ]
        instances.append({
            "instance": instance,
            "values": masked["values"],
            "secrets": masked["secrets"],
            "running": running,
            "missing_required": missing,
            "detail": detail,
            "desired_running": states.get((plugin_id, instance), True),
            "collected_at": status.snapshot_time(snap) if plugin is not None else None,
        })
    return {
        "multi_instance": bool(definition and definition.multi_instance),
        "config_schema": schema,
        "instances": instances,
    }


async def service_views(plugin_ids: Iterable[str], db: AsyncSession) -> dict[str, dict[str, Any]]:
    """批量构造服务插件视图；快照只查询一次。"""
    ids = sorted(set(plugin_ids))
    snaps = await status.snapshots(db) if ids else {}
    return {plugin_id: await _build(plugin_id, db, snaps) for plugin_id in ids}


async def service_view(plugin_id: str, db: AsyncSession) -> dict[str, Any]:
    """构造一个服务插件的视图。"""
    return (await service_views([plugin_id], db))[plugin_id]


async def runtime_views() -> list[dict[str, Any]]:
    """管理台服务列表：注册表元数据与快照合并，不调用插件 get_status()。"""
    from app.database import async_session

    plugins = list(PluginRegistry.get_all())
    async with async_session() as db:
        snaps = await status.snapshots(db)
    results: list[dict[str, Any]] = []
    for plugin in plugins:
        snap = snaps.get((plugin.id, plugin.instance))
        if snap is None:
            payload: dict[str, Any] = {"installed": False, "running": False}
        else:
            payload = dict(snap.payload)
            payload.setdefault("installed", True)
            payload.setdefault("running", False)
            if snap.error:
                payload["status_error"] = snap.error
        results.append({
            "id": plugin.key,
            "plugin_id": plugin.id,
            "instance": plugin.instance,
            "name": plugin.display_name(),
            "description": plugin.description,
            "category": plugin.category,
            "owner": plugin.owner,
            "config_schema": plugin.config_schema or {},
            **payload,
            "collected_at": status.snapshot_time(snap),
        })
    return results

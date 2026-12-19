"""
服务插件运行态快照 — 采集、存储与读取的唯一入口。

读取路径不调用插件代码：目录、外观、管理台与通道卡片读取 plugin_status_snapshots。
后台采集任务按配置周期刷新快照；显式刷新入口按需触发。PostgreSQL 部署下使用事务级
咨询锁，保证同一时刻只有一个实例执行采集；SQLite 部署使用进程内互斥锁。

采集失败时保留上一次成功的 payload，并记录 error 与采集时间。读取方据此区分
"状态未采集"与"插件主动报告失败"。
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import weakref
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import async_session, engine
from app.models.plugin import PluginStatusSnapshot
from app.utils.pure.timeutil import utc_now

logger = logging.getLogger(__name__)

# 事务级咨询锁的固定键（"plug"）：同一数据库内所有后端实例共用这一个锁。
_ADVISORY_LOCK_KEY = 0x706C7567
# 托管状态快照的实例名前缀；实例名不允许冒号（见 plugin/config.py 的 INSTANCE_RE）。
HOSTED_PREFIX = "hosted:"
# 托管状态在用户关闭页面后的保留时间；超时后由采集任务清理。
_HOSTED_RETENTION = timedelta(hours=1)

_process_lock = asyncio.Lock()
_wake_event: asyncio.Event | None = None
_channel_locks: weakref.WeakValueDictionary[tuple[str, int], asyncio.Lock] = weakref.WeakValueDictionary()
_background_tasks: set[asyncio.Task] = set()


@dataclass(frozen=True)
class Snapshot:
    """某个服务实例的一次状态快照。"""

    plugin_id: str
    instance: str
    payload: dict[str, Any]
    error: str
    collected_at: datetime


def hosted_key(agent_id: int) -> str:
    """未建实例时的托管状态在快照表中的实例键。"""
    return f"{HOSTED_PREFIX}{int(agent_id)}"


def _decode_payload(raw: str) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _encode_payload(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)


def _to_snapshot(row: PluginStatusSnapshot) -> Snapshot:
    return Snapshot(
        plugin_id=row.plugin_id,
        instance=row.instance,
        payload=_decode_payload(row.payload),
        error=row.error or "",
        collected_at=row.collected_at,
    )


def _iso(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat()


def snapshot_time(snapshot: Snapshot | None) -> str | None:
    """供接口输出使用的 UTC ISO 时间；没有快照时返回 None。"""
    return _iso(snapshot.collected_at) if snapshot is not None else None


async def snapshots(db: AsyncSession, *, plugin_id: str | None = None) -> dict[tuple[str, str], Snapshot]:
    """读取全部快照，可按插件过滤；键为 (plugin_id, instance)。"""
    stmt = select(PluginStatusSnapshot)
    if plugin_id:
        stmt = stmt.where(PluginStatusSnapshot.plugin_id == plugin_id)
    result = await db.execute(stmt)
    return {
        (row.plugin_id, row.instance): _to_snapshot(row)
        for row in result.scalars().all()
    }


async def snapshot(db: AsyncSession, plugin_id: str, instance: str) -> Snapshot | None:
    """读取一个实例的快照；没有采集记录时返回 None。"""
    row = (await db.execute(
        select(PluginStatusSnapshot).where(
            PluginStatusSnapshot.plugin_id == plugin_id,
            PluginStatusSnapshot.instance == instance,
        )
    )).scalar_one_or_none()
    return _to_snapshot(row) if row is not None else None


async def _write(
    plugin_id: str,
    instance: str,
    *,
    payload: dict[str, Any] | None,
    error: str,
) -> Snapshot:
    """写入一次采集结果。

    payload 为 None 表示本次采集失败：保留上一次成功的 payload，只更新 error 与时间。
    没有历史 payload 时写入 {"running": false}，让读取方得到确定的未运行状态。
    """
    max_bytes = max(1024, int(settings.plugin_status_max_bytes))
    async with async_session() as db:
        row = (await db.execute(
            select(PluginStatusSnapshot).where(
                PluginStatusSnapshot.plugin_id == plugin_id,
                PluginStatusSnapshot.instance == instance,
            )
        )).scalar_one_or_none()
        previous = _decode_payload(row.payload) if row is not None else {}
        if payload is None:
            next_payload = previous or {"running": False}
        else:
            encoded = _encode_payload(payload)
            if len(encoded.encode("utf-8")) > max_bytes:
                next_payload = {"running": bool(payload.get("running", False))}
                error = f"状态数据超过 {max_bytes // 1024} KB 上限，详情已丢弃"
            else:
                next_payload = payload
        encoded = _encode_payload(next_payload)
        if row is None:
            row = PluginStatusSnapshot(
                plugin_id=plugin_id,
                instance=instance,
                payload=encoded,
                error=error,
                collected_at=utc_now(),
            )
            db.add(row)
        else:
            row.payload = encoded
            row.error = error
            row.collected_at = utc_now()
        await db.commit()
        return Snapshot(
            plugin_id=plugin_id,
            instance=instance,
            payload=next_payload,
            error=error,
            collected_at=row.collected_at,
        )


async def _capture(plugin: Any, *, timeout: float | None = None) -> Snapshot:
    """调用一次插件 get_status() 并写入快照；超时与异常转为 error，不向外抛出。"""
    limit = float(settings.plugin_status_timeout_seconds if timeout is None else timeout)
    status: dict[str, Any] | None = None
    error = ""
    try:
        raw = await asyncio.wait_for(plugin.get_status(), timeout=limit)
        if isinstance(raw, dict):
            status = dict(raw)
        else:
            error = "插件 get_status() 未返回对象"
    except asyncio.TimeoutError:
        error = f"状态采集超时（超过 {limit:g} 秒）"
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # 插件自身错误不应中断其它实例的采集
        error = f"状态采集失败：{type(exc).__name__}: {exc}"
    if error:
        logger.warning("插件 %s 状态采集失败: %s", getattr(plugin, "key", plugin), error)
    return await _write(plugin.id, plugin.instance, payload=status, error=error)


async def capture_plugin(plugin: Any, *, timeout: float | None = None) -> Snapshot:
    """采集一个已注册的插件实例。供后台任务与显式刷新入口使用。"""
    return await _capture(plugin, timeout=timeout)


def schedule_channel_capture(plugin_id: str, agent_id: int, instance: str) -> None:
    """在后台采集一次通道状态；请求返回不等待外部网络。

    用于用户保存配置、启动通道、重新登录之后：操作结果已经返回，状态快照随后更新，
    卡片通过显式刷新或轮询读取。任务失败只记日志，不影响已经完成的用户操作。
    """
    task = asyncio.create_task(capture_channel(plugin_id, agent_id, instance))

    def _done(finished: asyncio.Task) -> None:
        _background_tasks.discard(finished)
        if finished.cancelled():
            return
        error = finished.exception()
        if error is not None:
            logger.warning("后台采集通道状态失败（%s / agent %s）: %s", plugin_id, agent_id, error)

    _background_tasks.add(task)
    task.add_done_callback(_done)


def _channel_lock(plugin_id: str, agent_id: int) -> asyncio.Lock:
    key = (plugin_id, int(agent_id))
    lock = _channel_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _channel_locks[key] = lock
    return lock


async def capture_channel(
    plugin_id: str,
    agent_id: int,
    instance: str,
    *,
    timeout: float | None = None,
) -> Snapshot | None:
    """采集一个通道实例或它的托管状态。

    已建实例时调用实例的 get_status()，写入实例快照；未建实例时调用插件声明的
    hosted_status(agent_id)，写入 hosted:<agentId> 快照。同一通道的并发采集串行执行，
    后到的请求等待前一次完成后读取同一份结果。
    """
    from app.services.infrastructure.plugin_registry import get_by_owner
    from app.services.plugin import api as plugin_api

    limit = float(settings.plugin_status_timeout_seconds if timeout is None else timeout)
    async with _channel_lock(plugin_id, agent_id):
        plugin = get_by_owner(plugin_id, instance)
        if plugin is not None:
            return await _capture(plugin, timeout=limit)
        definition = plugin_api.get_service_def(plugin_id)
        if definition is None:
            return None
        hosted: dict[str, Any] | None = None
        error = ""
        try:
            raw = await asyncio.wait_for(definition.cls.hosted_status(agent_id=agent_id), timeout=limit)
            if isinstance(raw, dict):
                hosted = dict(raw)
            elif raw is not None:
                error = "插件 hosted_status() 未返回对象"
        except asyncio.TimeoutError:
            error = f"状态采集超时（超过 {limit:g} 秒）"
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            error = f"状态采集失败：{type(exc).__name__}: {exc}"
        if error:
            logger.warning("通道插件 %s 托管状态采集失败（agent %s）: %s", plugin_id, agent_id, error)
        payload = {"hosted_endpoint": hosted} if hosted is not None else None
        return await _write(plugin_id, hosted_key(agent_id), payload=payload, error=error)


async def set_running(plugin_id: str, instance: str, running: bool) -> None:
    """启动或停止实例后立即更新快照中的 running，不等下一次周期采集。

    其余 detail 字段保持不变；下一次采集会用插件返回的完整状态覆盖。
    """
    async with async_session() as db:
        row = (await db.execute(
            select(PluginStatusSnapshot).where(
                PluginStatusSnapshot.plugin_id == plugin_id,
                PluginStatusSnapshot.instance == instance,
            )
        )).scalar_one_or_none()
        payload = _decode_payload(row.payload) if row is not None else {}
        payload["running"] = bool(running)
        if row is None:
            row = PluginStatusSnapshot(
                plugin_id=plugin_id,
                instance=instance,
                payload=_encode_payload(payload),
                error="",
                collected_at=utc_now(),
            )
            db.add(row)
        else:
            row.payload = _encode_payload(payload)
            row.error = ""
            row.collected_at = utc_now()
        await db.commit()


async def delete_channel(plugin_id: str, agent_id: int, instance: str) -> None:
    """删除通道实例与其托管状态的快照；通道被删除后不再保留旧状态。"""
    async with async_session() as db:
        await db.execute(delete(PluginStatusSnapshot).where(
            PluginStatusSnapshot.plugin_id == plugin_id,
            PluginStatusSnapshot.instance.in_((instance, hosted_key(agent_id))),
        ))
        await db.commit()


@asynccontextmanager
async def _collection_guard():
    """跨实例采集互斥。yield True 表示本调用获得采集权。"""
    if engine.dialect.name == "postgresql":
        async with engine.begin() as conn:
            acquired = bool(await conn.scalar(
                text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": _ADVISORY_LOCK_KEY}
            ))
            yield acquired
        return
    if _process_lock.locked():
        yield False
        return
    async with _process_lock:
        yield True


async def _prune(active: set[tuple[str, str]]) -> None:
    """清理已不在注册表中的实例快照与过期的托管状态快照。"""
    cutoff = utc_now() - _HOSTED_RETENTION
    async with async_session() as db:
        rows = (await db.execute(
            select(
                PluginStatusSnapshot.plugin_id,
                PluginStatusSnapshot.instance,
                PluginStatusSnapshot.collected_at,
            )
        )).all()
        stale = [
            (plugin_id, instance)
            for plugin_id, instance, collected_at in rows
            if (
                (instance.startswith(HOSTED_PREFIX) and collected_at is not None and collected_at < cutoff)
                or (not instance.startswith(HOSTED_PREFIX) and (plugin_id, instance) not in active)
            )
        ]
        for plugin_id, instance in stale:
            await db.execute(delete(PluginStatusSnapshot).where(
                PluginStatusSnapshot.plugin_id == plugin_id,
                PluginStatusSnapshot.instance == instance,
            ))
        if stale:
            await db.commit()


async def collect_all() -> int:
    """采集全部已注册实例的状态，并清理过期快照；未获得采集权时返回 0。"""
    from app.services.infrastructure.plugin_registry import PluginRegistry

    async with _collection_guard() as acquired:
        if not acquired:
            return 0
        plugins = list(PluginRegistry.get_all())
        active = {(plugin.id, plugin.instance) for plugin in plugins}
        for plugin in plugins:
            await _capture(plugin)
        await _prune(active)
        return len(plugins)


def request_refresh() -> None:
    """唤醒本进程的采集循环；没有运行中的循环时无操作。"""
    event = _wake_event
    if event is not None:
        event.set()


async def worker_loop() -> None:
    """后台采集循环：每轮采集后等待配置周期或刷新信号。"""
    global _wake_event
    _wake_event = asyncio.Event()
    while True:
        started = time.monotonic()
        try:
            await collect_all()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("插件状态采集失败: %s", exc, exc_info=True)
        elapsed = time.monotonic() - started
        wait = max(1.0, float(settings.plugin_status_interval_seconds) - elapsed)
        try:
            await asyncio.wait_for(_wake_event.wait(), timeout=wait)
            _wake_event.clear()
        except asyncio.TimeoutError:
            continue

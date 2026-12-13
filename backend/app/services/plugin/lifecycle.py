"""通道实例的生命周期 —— 谁该被清、怎么清。

一条 owner-scoped 实例（`agent-<id>`）自创建起只由三件事决定生死：
所有者还在、用户没停用、通道还该连。这里收口第一件。

之前没有任何路径收口它：`agent_service.delete_agent` 不碰插件配置，而管理台那份
"列表即真相"的删除逻辑又刻意跳过 `agent-*` 实例（见 plugin/config.py 的护栏）——
两条合起来等于"删掉的 AI 留下永久孤儿，每次启动都按配置重建连接"。
2026-12-12 线上：一条废弃 26 天的通道每 60 秒刷两条重连日志，没有任何一处告警。

清理三段，顺序不能换：**先停运行时、再让插件清自有数据、最后删库里的配置**。
反过来会留下"配置没了、实例还在跑"的窗口，那个实例之后再没有任何人管得到。

插件自有数据（例如 NapCat 的账号绑定）走**可选钩子** `purge_owner(instance)`，
而不是平台硬编码插件表名：通道插件是可热插拔的外部包，它有哪些表平台不该知道。
钩子缺席等于"没有自有数据"；钩子抛错只记警告、不阻断——否则一条坏钩子会让孤儿
永远清不掉，那正是这里要修的病。
"""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.plugin import PluginConfig, PluginServiceState
from app.services.plugin import config as plugin_config
from app.services.plugin import runtime_control
from app.utils.pure import instance_name

logger = logging.getLogger(__name__)

PURGE_HOOK = "purge_owner"


async def purge_instance(db: AsyncSession, plugin_id: str, instance: str) -> bool:
    """清掉一条实例。返回是否真的删到了配置（幂等：重复调用无事发生）。"""
    await _stop_quietly(db, plugin_id, instance)
    await _purge_plugin_data(plugin_id, instance)
    removed = await plugin_config.delete_instance(db, plugin_id, instance)
    if removed:
        logger.info(f"通道实例已清理: {plugin_id}/{instance}")
    return removed


async def purge_agent_instances(db: AsyncSession, agent_id: int) -> dict[str, int]:
    """清掉某个 AI 的全部通道实例（它被删除时调）。"""
    instance = instance_name.instance_of_agent(agent_id)
    plugin_ids = await _plugin_ids_of(db, instance)
    purged = 0
    for plugin_id in plugin_ids:
        if await purge_instance(db, plugin_id, instance):
            purged += 1
    return {"instances": len(plugin_ids), "purged": purged}


async def reconcile_orphans(db: AsyncSession) -> dict[str, int]:
    """启动兜底：owner-scoped 实例指向的 AI 已经不在了，就清掉。

    删除 AI 时已经即时清过一次；这里再扫一遍，覆盖"上次清理没跑完就崩了"
    （旧版本删的 AI 也一并补上）。幂等，所以每次启动跑都安全。
    """
    from app.models.agent import Agent

    instances = sorted(await _owner_instances(db))
    if not instances:
        return {"instances": 0, "purged": 0}
    agent_ids = {aid for aid in (instance_name.agent_id_of(i) for i in instances) if aid is not None}
    alive = set((await db.execute(
        select(Agent.id).where(Agent.id.in_(agent_ids))
    )).scalars().all()) if agent_ids else set()

    purged = 0
    for instance in instances:
        agent_id = instance_name.agent_id_of(instance)
        if agent_id is None or agent_id in alive:
            continue
        for plugin_id in await _plugin_ids_of(db, instance):
            if await purge_instance(db, plugin_id, instance):
                purged += 1
    if purged:
        await db.commit()
        logger.warning(f"启动巡检：清掉 {purged} 条孤儿通道实例（所有者已不存在）")
    return {"instances": len(instances), "purged": purged}


# ── 内部 ────────────────────────────────────────────────────────
async def _stop_quietly(db: AsyncSession, plugin_id: str, instance: str) -> None:
    """停运行时。实例没起、注册表里没有、插件被全局关掉，都只是"不用停"。"""
    from app.services.infrastructure.plugin_registry import get_by_owner, registry_key

    if get_by_owner(plugin_id, instance) is None:
        return
    try:
        await runtime_control.stop_instance(db, registry_key(plugin_id, instance))
    except Exception as e:  # noqa: BLE001 —— 停不下来也要继续清理，否则配置永远删不掉
        logger.warning(f"停止通道实例失败（继续清理）: {plugin_id}/{instance}: {e}")


async def _purge_plugin_data(plugin_id: str, instance: str) -> None:
    from app.services.infrastructure.plugin_registry import get_by_owner

    plugin = get_by_owner(plugin_id, instance)
    hook = getattr(plugin, PURGE_HOOK, None) if plugin is not None else None
    if not callable(hook):
        return
    try:
        await hook(instance)
    except Exception as e:  # noqa: BLE001 —— 插件数据没清掉不该拦住配置清理
        logger.warning(f"插件没清掉自有数据: {plugin_id}/{instance}: {e}")


async def _plugin_ids_of(db: AsyncSession, instance: str) -> list[str]:
    """这个实例名出现在哪些插件下（配置与期望运行态都可能留下记录）。"""
    ids: set[str] = set()
    for model in (PluginConfig, PluginServiceState):
        rows = (await db.execute(
            select(model.plugin_id).where(model.instance == instance).distinct()
        )).scalars().all()
        ids.update(r for r in rows if r)
    return sorted(ids)


async def _owner_instances(db: AsyncSession) -> set[str]:
    """库里所有 owner-scoped 实例名（两处记录取并集）。"""
    names: set[str] = set()
    for model in (PluginConfig, PluginServiceState):
        rows = (await db.execute(
            select(model.instance).distinct()
        )).scalars().all()
        names.update(r for r in rows if r and instance_name.is_agent_instance(r))
    return names

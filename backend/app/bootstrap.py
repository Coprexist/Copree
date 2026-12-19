"""
应用生命周期引导 — 从 main.py 拆出的启动/关闭流程。

原则：
- 启动按职责拆分为多个 _startup_xxx()，关闭为 _shutdown_xxx()，lifespan 统一编排
- 后台任务统一走 spawn_task：带异常日志与可选的退避自动重启（循环型任务挂掉自动拉起）
- 定时任务用 sleep_until 对齐到固定时刻，而不是固定 24h sleep
- 核心依赖（数据库）快速失败，非核心步骤降级 warning 不阻塞启动
"""
import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import FastAPI
from sqlalchemy import text

from app.config import mask_dsn, settings
from app.database import async_session, engine
from app.services.infrastructure.maintenance import maintenance

logger = logging.getLogger("app.bootstrap")


# ══════════════════════════════════════════════════════════════
# 后台任务管理（异常日志 + 自动重启）
# ══════════════════════════════════════════════════════════════

_BACKGROUND_TASKS: dict[str, asyncio.Task] = {}
_DELAYED_RESTART_TASKS: set[asyncio.Task] = set()

# 重启计数重置阈值（秒）：任务稳定运行超过此时间后，重启计数归零
_RESTART_COUNT_RESET_SECONDS = 600

# 语音会话空闲回收的巡检间隔：空闲阈值是分钟级，30 秒扫一次足够，也不必更密
VOICE_REAP_INTERVAL_SECONDS = 30


def spawn_task(factory, name: str, *, restart: bool = False, max_restarts: int = 10) -> asyncio.Task:
    """创建后台任务。

    factory 是协程工厂（每次启动/重启时调用，避免协程对象不可复用），例如传
    ai_response_worker 而非 ai_response_worker()。

    restart=True 时，任务异常退出按指数退避自动重启（1,2,4...封顶 60s），
    连续超过 max_restarts 次放弃并记 CRITICAL，避免死循环狂重启。
    正常结束（return）不重启。
    任务稳定运行超过 _RESTART_COUNT_RESET_SECONDS 后重启计数归零。
    """
    state = {"restarts": 0, "task": None, "last_restart_time": 0.0}

    def _done(t: asyncio.Task) -> None:
        if t.cancelled():
            return
        exc = t.exception()
        if exc is None:
            return

        now = time.monotonic()
        # 稳定运行超过阈值，重置重启计数（偶发故障恢复后允许重新重启）
        if state["last_restart_time"] > 0 and now - state["last_restart_time"] > _RESTART_COUNT_RESET_SECONDS:
            state["restarts"] = 0

        if restart and state["restarts"] < max_restarts:
            state["restarts"] += 1
            state["last_restart_time"] = now
            delay = min(60, 2 ** state["restarts"])
            logger.error(
                f"[RESTART] 后台任务 {name} 异常退出，{delay}s 后自动重启"
                f"（第 {state['restarts']}/{max_restarts} 次）: {exc!r}",
                exc_info=(type(exc), exc, exc.__traceback__),
            )

            async def _restart_later():
                await asyncio.sleep(delay)
                _launch()

            delay_task = asyncio.create_task(_restart_later())
            _DELAYED_RESTART_TASKS.add(delay_task)
            delay_task.add_done_callback(_DELAYED_RESTART_TASKS.discard)
        else:
            logger.critical(
                f"[CRITICAL] 后台任务 {name} 异常退出且放弃重启: {exc!r}",
                exc_info=(type(exc), exc, exc.__traceback__),
            )

    def _launch() -> asyncio.Task:
        task = asyncio.create_task(factory())
        state["task"] = task
        task.add_done_callback(_done)
        _BACKGROUND_TASKS[name] = task
        return task

    return _launch()


async def cancel_all_tasks() -> None:
    """关闭时统一取消所有后台任务（含延迟重启任务）"""
    # 先取消延迟重启任务（防止应用关闭后任务复活）
    for t in list(_DELAYED_RESTART_TASKS):
        t.cancel()
    for t in list(_DELAYED_RESTART_TASKS):
        try:
            await t
        except asyncio.CancelledError:
            pass
    _DELAYED_RESTART_TASKS.clear()

    # 再取消主任务
    tasks = list(_BACKGROUND_TASKS.values())
    for t in tasks:
        t.cancel()
    for t in tasks:
        try:
            await t
        except asyncio.CancelledError:
            pass
    _BACKGROUND_TASKS.clear()


# ══════════════════════════════════════════════════════════════
# 通用工具
# ══════════════════════════════════════════════════════════════

def sleep_until(hour: int, minute: int = 0) -> float:
    """计算到下一个 hour:minute 的秒数（今天已过则顺延到明天）"""
    now = datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


async def wait_for_db(timeout: float = 30.0) -> None:
    """等待数据库就绪：0.5s 轮询，超时抛 RuntimeError 快速失败（核心依赖不降级运行）"""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    warned = False
    last: Exception | None = None
    while True:
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return
        except Exception as e:
            last = e
            if not warned:
                # 只报"未就绪"会把根因（认证失败、连接被重置、扩展缺失）吞掉，
                # 用户拿到的链上没有任何可查的信息，所以首次失败就带上目标与异常类型。
                logger.warning(
                    f"[WAIT] 等待数据库就绪（最多 {timeout:.0f}s，超时将中止启动）："
                    f"{type(e).__name__}: {e}；目标 {mask_dsn(settings.database_url)}"
                )
                warned = True
            if loop.time() >= deadline:
                raise RuntimeError(
                    f"数据库在 {timeout:.0f}s 内未就绪，启动中止："
                    f"{mask_dsn(settings.database_url)} 最后一次错误 {type(last).__name__}: {last}"
                ) from last
            await asyncio.sleep(0.5)


# ══════════════════════════════════════════════════════════════
# 启动步骤
# ══════════════════════════════════════════════════════════════

async def _startup_db() -> None:
    """数据库就绪 + 迁移 + DB 配置覆盖 + 在线用户活跃时间重置"""
    await wait_for_db()
    logger.info("[OK] 数据库连接正常")

    from app.database import engine
    from app.db_migrate import prepare_database
    await prepare_database(engine)
    logger.info("[OK] 数据库初始化完成")

    # 加载 DB 覆盖配置（管理员前端图形化修改的配置组，覆盖 env）
    try:
        from app.services.infrastructure.app_config_service import load_all_configs
        async with async_session() as cfg_db:
            await load_all_configs(cfg_db)
    except Exception as e:
        logger.warning(f"[WARN] 加载 DB 配置覆盖失败（使用 env 配置）: {e}")

    # 旧版 SMTP 授权码用 JWT_SECRET_KEY 加密；升级到独立 ENCRYPTION_KEY 后启动时自动迁移
    try:
        from app.services.infrastructure.email_service import migrate_legacy_smtp_passwords
        migrated = await migrate_legacy_smtp_passwords()
        if migrated:
            logger.info("[OK] SMTP 授权码已迁移到当前加密密钥（%s 条）", migrated)
    except Exception as e:
        logger.warning(f"[WARN] SMTP 授权码迁移失败（发送时会回退旧密钥）: {e}")

    # 启动时将 last_active_at=NULL 标记为当前时间（服务器重启前在线的用户）
    from sqlalchemy import update as sa_update, func
    from app.models.user import User as UserModel
    try:
        async with async_session() as startup_db:
            await startup_db.execute(
                sa_update(UserModel).where(UserModel.last_active_at.is_(None)).values(last_active_at=func.now())
            )
            await startup_db.commit()
        logger.info("[OK] 已重置在线用户的上次活跃时间")
    except Exception as e:
        logger.warning(f"[WARN] 重置在线用户活跃时间失败: {e}", exc_info=True)


async def _record_boot_version() -> None:
    """记录本次启动的版本，并推导「待看更新说明」的起点（失败只 WARN）。

    必须紧跟在数据库就绪之后：升级后 last_boot_version 会立刻被改成当前版本，旧值
    只有这一刻读得到，而更新说明的弹窗要靠它算 from。等待执行而不是 spawn_task：
    接口在 lifespan 结束后才开始服务，若记账还没写完，管理员升级后立刻刷新会看到
    pending=null，弹窗要等下一次刷新才出现。
    """
    from app.services.infrastructure import release_notes

    try:
        async with async_session() as db:
            state = await release_notes.record_boot_version(db)
            await db.commit()
        if state["pending_from"]:
            logger.info("[OK] 更新说明待看：%s → %s", state["pending_from"], state["current"])
        else:
            logger.info("[OK] 启动版本 %s（上次 %s）", state["current"],
                        state["previous"] or "无")
    except Exception as e:  # noqa: BLE001 —— 记账失败不影响服务，最坏是这次不弹窗
        logger.warning("[WARN] 记录启动版本失败（不影响启动）: %s", e, exc_info=True)


async def _startup_plugins() -> None:
    """统一插件：磁盘扫描同步 + 技能插件注册 + 平台能力版本化"""
    try:
        from app.services.plugin.catalog import sync_plugins_to_db
        from app.services.plugin.skill_bridge import apply_skill_plugins
        async with async_session() as plugin_db:
            changed = await sync_plugins_to_db(plugin_db)
            await apply_skill_plugins(plugin_db)
        logger.info(f"[OK] 插件目录同步完成（{changed} 项变更）")
    except Exception as e:
        logger.warning(f"[WARN] 插件目录同步失败（不影响启动）: {e}", exc_info=True)

    # 平台能力版本化（skills/tools 懒加载）：对比内置工具定义、变更则写新版本。
    # 纯 DB 记账，不挡启动关键路径（2026-09-25：实测这一步要 ~1.5s）
    spawn_task(_ensure_platform_version_once, "_ensure_platform_version_once")
    # 孤儿通道实例巡检：所有者已不存在的 agent-* 实例直接清掉（幂等，纯 DB 读写）。
    # 删除 AI 时已即时清过一次，这里覆盖"上次没跑完就崩了"与旧版本留下的孤儿。
    spawn_task(_reconcile_orphan_channels, "_reconcile_orphan_channels")


async def _startup_plugin_status() -> None:
    """启动服务插件状态采集任务。

    采集任务独立于请求处理：它按配置周期刷新 plugin_status_snapshots，
    并用咨询锁保证多实例中同一时刻只有一个采集者。
    """
    from app.services.plugin import status

    spawn_task(status.worker_loop, "plugin_status_worker", restart=True)


async def _reconcile_orphan_channels() -> None:
    """启动巡检：清掉所有者已不存在的通道实例。

    为什么放在后台任务：它是只读+幂等的数据修正，慢一点没关系，不该挡住启动。
    失败只告警——巡检没跑成不等于服务不能用，下次启动还会再跑。
    """
    from app.database import async_session
    from app.services.plugin.lifecycle import reconcile_orphans

    try:
        async with async_session() as db:
            result = await reconcile_orphans(db)
        if result.get("purged"):
            logger.info(f"[OK] 孤儿通道巡检完成: {result}")
    except Exception as e:  # noqa: BLE001 —— 巡检失败不挡启动
        logger.warning(f"[WARN] 孤儿通道巡检失败（不影响启动）: {e}", exc_info=True)


async def _ensure_platform_version_once() -> None:
    try:
        async with async_session() as cap_db:
            from app.repositories.capability_repo import SQLAlchemyCapabilityRepository
            from app.services.capability_versioning import ensure_platform_version
            v = await ensure_platform_version(SQLAlchemyCapabilityRepository(cap_db))
            logger.info(f"[OK] 平台能力版本: v{v}")
    except Exception as e:
        logger.warning(f"[WARN] 平台能力版本化失败（不影响启动）: {e}", exc_info=True)


async def _upgrade_stored_model_names() -> None:
    """库里的旧模型名平升成现名（别名表住在 provider_presets，见 services/agent/model_upgrade）

    与 _ensure_platform_version_once 同一类活：一次性的数据修正。区别是这步在关键路径上——
    名字没平升完就有人来发消息的话，那条请求会打到一个可能已经下线的 model id 上。
    """
    from app.database import async_session
    from app.services.agent.model_upgrade import upgrade_stored_model_names

    try:
        async with async_session() as db:
            changed = await upgrade_stored_model_names(db)
            await db.commit()
        if changed:
            detail = "、".join(f"{key} {count} 条" for key, count in changed.items())
            logger.info(f"[OK] 旧模型名已平升: {detail}")
    except Exception as e:
        logger.warning(f"[WARN] 旧模型名平升失败（不影响启动）: {e}", exc_info=True)


async def _ensure_auto_providers() -> None:
    """标了 auto_config 的预设直接补成一条配置项（管理员删过的不补，见 provider_bootstrap）"""
    from app.database import async_session
    from app.services.agent.provider_bootstrap import ensure_auto_providers

    try:
        async with async_session() as db:
            added = await ensure_auto_providers(db)
        if added:
            logger.info(f"[OK] 自动加入的配置项: {'、'.join(added)}")
    except Exception as e:
        logger.warning(f"[WARN] 自动加入配置项失败（不影响启动）: {e}", exc_info=True)


async def _shutdown_step(name: str, factory, budget: float = 2.0) -> None:
    """关闭流程的一步：限时、计时、失败只告警。

    关闭时任何一步卡住都会把整体拖到被 SIGKILL（等于硬杀：正在跑的回合丢、缓冲丢），
    所以每步给一个预算，超时就跳过——把剩余时间留给后面的步骤，保证进程一定能自己退出来。
    `factory` 是"返回协程的可调用对象"：import 也放在里面，导入失败同样不阻塞。
    """
    started = time.perf_counter()
    try:
        await asyncio.wait_for(factory(), timeout=budget)
    except asyncio.TimeoutError:
        logger.warning("[STOP] %s 超过 %.1fs，跳过（不阻塞关闭）", name, budget)
    except Exception as e:  # noqa: BLE001 —— 关闭阶段的单步失败不该阻止进程退出
        logger.warning("[STOP] %s 失败（继续关闭）: %s", name, e)
    else:
        logger.info("[STOP] %s 完成（%.2fs）", name, time.perf_counter() - started)


async def _api_config_selfcheck() -> None:
    """API 配置卫生自检（docs/dev/api_config_chain.md §7）：只 WARN，不阻塞启动。

    静态检查（不联网）：裸 Key 列残留、默认档缺失/重复、配置档指向的厂商不对、
    池分配悬空。连通性不在启动时测——那是管理台「测试连接」的事。
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.database import engine
    from app.services.agent.config_selfcheck import (
        INFO_SYSTEM_PRESETS, collect_api_config_problems,
    )

    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as db:
            problems = await collect_api_config_problems(db)
    except Exception as e:  # noqa: BLE001 —— 自检失败不阻塞启动
        logger.info("[INFO] API 配置自检跳过: %s", e)
        return

    for problem in problems:
        logger.warning("[API 配置自检] %s", problem)
    if problems:
        logger.warning(
            "[API 配置自检] 共 %d 项，按 docs/dev/api_config_chain.md §7 处理", len(problems))
    logger.info("[API 配置自检] %s", INFO_SYSTEM_PRESETS)


async def _embedding_dimension_selfcheck() -> None:
    """向量维度自检（原在 prestart 里阻塞启动）。

    三者不一致时记忆写入会静默失败（2026-09-25 事故），所以必须响；但"检查本身"失败
    不该拦启动——它挪到后台跑完打日志，启动路径上省掉一次建引擎 + 连接（约 0.5s）。
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.database import engine
    from app.services.infrastructure.embedding_config_service import check_dimension_consistency

    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as db:
            problems = await check_dimension_consistency(db)
    except Exception as e:  # noqa: BLE001 —— 自检失败不阻塞启动
        logger.info("[INFO] 向量维度自检跳过: %s", e)
        return
    if problems:
        logger.error("[ERROR] 向量维度不一致，记忆写入会失败：%s", "；".join(problems))
        logger.error("        修法：EMBEDDING_DIMENSION 必须等于表列维度与模型输出维度"
                     "（本地 nomic-embed-text = 768）")
    else:
        logger.info("[OK] 向量维度自检通过")


async def _purge_expired_context_segments() -> None:
    """启动时清一次过期的上下文压缩段（保留 7 天）。

    段是低频数据，不值得为它开定时任务；清不掉也只是多占几十 MB。
    """
    try:
        from app.database import async_session
        from app.services.history import context_segment_service
        async with async_session() as db:
            removed = await context_segment_service.purge_expired(db)
        if removed:
            logger.info("[OK] 清理过期上下文压缩段 %s 段", removed)
    except Exception as e:  # noqa: BLE001 —— 旁路，清不掉不影响启动
        logger.warning("清理过期压缩段失败（非致命）: %s", e)


async def _recover_background_tasks() -> None:
    """上次进程留下的 running 后台任务标成 interrupted。

    不重放：语音合成、生图这类重放会重复扣费 / 重复发送。状态留着，AI 看得到「那次断了」。
    """
    try:
        from app.database import async_session
        from app.services.background import task_service
        async with async_session() as db:
            count = await task_service.mark_interrupted(db)
        if count:
            logger.info("[OK] 后台任务恢复：%s 条 running → interrupted", count)
    except Exception as e:  # noqa: BLE001 —— 旁路，恢复失败不影响启动
        logger.warning("后台任务恢复失败（非致命）: %s", e)


async def _startup_workers() -> None:
    """核心循环型后台 worker（异常退出自动重启）"""
    await _recover_background_tasks()
    # 容量准入先装配再起 worker：从启动第一刻就有一个总闸，而不是等采样任务跑起来才有
    from app.services.infrastructure import capacity
    capacity.configure_from_settings()
    spawn_task(capacity.capacity_worker, "capacity_worker", restart=True)

    from app.ai.response_worker import ai_response_worker
    spawn_task(ai_response_worker, "ai_response_worker", restart=True)

    from app.services.memory.vector_pipeline import vector_pipeline_worker
    spawn_task(vector_pipeline_worker, "vector_pipeline_worker", restart=True)

    from app.ai.alarm import alarm_scheduler
    spawn_task(alarm_scheduler, "alarm_scheduler", restart=True)

    # 审计日志清理（每天凌晨 3 点检查）
    async def audit_cleanup_loop():
        from app.services.audit_service import cleanup_old_logs
        while True:
            await asyncio.sleep(sleep_until(3, 0))
            try:
                async with async_session() as clean_db:
                    from app.repositories.audit_repo import SQLAlchemyAuditRepository
                    result = await cleanup_old_logs(SQLAlchemyAuditRepository(clean_db))
                    if result["deleted"]:
                        logger.info(f"[OK] 审计日志清理: 删除 {result['deleted']} 条")
            except Exception as e:
                logger.warning(f"[WARN] 审计日志清理失败: {e}", exc_info=True)
    spawn_task(audit_cleanup_loop, "audit_cleanup_loop", restart=True)

    # 每日数据库备份（管理员开关 daily_backup_enabled；保留份数 daily_backup_keep）
    async def daily_backup_loop():
        from app.services.infrastructure.backup_service import create_backup, save_backup, prune_backups
        from app.services.infrastructure.system_settings_service import get_settings
        while True:
            await asyncio.sleep(sleep_until(3, 0))
            try:
                async with async_session() as backup_db:
                    s = await get_settings(backup_db)
                if not s.get("daily_backup_enabled"):
                    continue
                sql_bytes = await create_backup()
                await save_backup(sql_bytes)
                deleted = prune_backups(int(s.get("daily_backup_keep", 7) or 7))
                logger.info(f"[OK] 每日备份完成（清理 {deleted} 份过期）")
            except Exception as e:
                logger.warning(f"[WARN] 每日备份失败: {e}", exc_info=True)
    spawn_task(daily_backup_loop, "daily_backup_loop", restart=True)

    from app.services.world.world_scheduler import world_scheduler
    spawn_task(world_scheduler, "world_scheduler", restart=True)

    from app.services.memory.memory_buffer import memory_flush_worker
    spawn_task(memory_flush_worker, "memory_flush_worker", restart=True)

    # 记忆整理（每日）：低权值流水物理删除、待归档条目去重（services/memory/tidy_service.py）
    from app.services.memory.tidy_service import memory_tidy_worker
    spawn_task(memory_tidy_worker, "memory_tidy_worker", restart=True)

    from app.services.content.file_service import file_cleanup_worker
    spawn_task(file_cleanup_worker, "file_cleanup_worker", restart=True)

    from app.services.infrastructure.metrics_collector import metrics_flush_worker
    spawn_task(metrics_flush_worker, "metrics_flush_worker", restart=True)

    # 实时语音的空闲回收：浏览器关掉页面不等于通话结束，没人挂断就会一直计费。
    # 总开关关着时不注册——没有通话可回收，也就不该有这条循环。
    if settings.realtime_voice_enabled:
        from app.services.realtime.registry import get_session_registry

        async def voice_idle_reaper():
            registry = get_session_registry()
            while True:
                await asyncio.sleep(VOICE_REAP_INTERVAL_SECONDS)
                try:
                    await registry.reap()
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"[WARN] 语音会话空闲回收失败: {e}", exc_info=True)

        spawn_task(voice_idle_reaper, "voice_idle_reaper", restart=True)


async def _startup_world() -> None:
    """常驻世界恢复 + 世界商城 GitHub 自动同步（均非致命）"""
    # 恢复常驻世界（config.resident=true）——后端重启后常驻进程继续跑
    try:
        async with async_session() as restore_db:
            from app.services.world.world_resident import manager
            await manager.restore_all(restore_db)
    except Exception as e:
        logger.warning(f"[WARN] 常驻世界恢复异常: {e}")

    # 禁用后缀兜底扫描：手动拷进目录/历史遗留/解压夹带的可执行文件一律强删
    try:
        from sqlalchemy import select as sa_select
        from app.services.world.world_file_service import sweep_banned_files
        from app.models.world import World as _W
        async with async_session() as _sdb:
            _wids = list((await _sdb.execute(sa_select(_W.id))).scalars().all())
        _removed = [f"#{wid}:{p}" for wid in _wids for p in sweep_banned_files(wid)]
        if _removed:
            logger.warning(f"[WARN] 启动扫描强制删除禁用后缀文件 {len(_removed)} 个: {_removed[:10]}")
    except Exception as e:
        logger.warning(f"[WARN] 禁用后缀扫描失败（不影响启动）: {e}")

    # 世界商城 GitHub 自动同步：要打外网，绝不能挡在启动路径上（网络一慢就拖长启动）
    spawn_task(_sync_market_once, "_sync_market_once")


async def _sync_market_once() -> None:
    """启动后拉一次商城索引（后台跑）"""
    try:
        from app.services.world.market_github import get_market_config, refresh_from_github
        async with async_session() as mdb:
            cfg = await get_market_config(mdb)
        if not (cfg.get("auto_sync_enabled") and cfg.get("github_repo") and cfg.get("github_token")):
            return
        async with async_session() as mdb:
            r = await refresh_from_github(mdb)
        logger.info(f"[OK] 商城 GitHub 启动同步完成: +{r.get('added', 0)} 新增")
    except Exception as e:
        logger.warning(f"[WARN] 商城 GitHub 启动同步失败（不影响启动）: {e}")


async def _startup_federation() -> None:
    """联邦通信（v0.1.2 跨实例直连）：注册本实例 + 4 个后台任务"""
    from app.services.federation.federation_service import initialize_instance
    from app.services.federation.federation_manager import (
        federation_manager,
        federation_heartbeat,
        federation_reconnect,
        federation_profile_sync,
    )
    async with async_session() as db:
        await initialize_instance(db)
    # 连接所有已启用的对等端（在后台执行，不阻塞启动）
    spawn_task(federation_manager.connect_all_enabled_peers, "federation_manager", restart=True)
    spawn_task(federation_heartbeat, "federation_heartbeat", restart=True)
    spawn_task(federation_reconnect, "federation_reconnect", restart=True)
    spawn_task(federation_profile_sync, "federation_profile_sync", restart=True)


async def _start_service_plugins() -> None:
    """按期望状态启动所有服务插件（browser 也是其中之一，不再单独硬编码）

    期望状态存在 plugins.service_desired_running：管理员停掉的服务不会在下次重启时
    自己跑起来。内置服务插件（browser）没有 DB 行 → 缺省启动，保持原有行为。
    """
    from app.services.infrastructure.plugin_registry import PluginRegistry

    desired: dict[tuple[str, str], bool] = {}
    try:
        from app.services.plugin.config import desired_states

        desired = await desired_states()
    except Exception as e:
        # 读不到就按"都该启动"处理：宁可多启一个服务，也不要因为一张表读失败把功能全停了
        logger.warning(f"[WARN] 读取服务插件期望状态失败，按默认启动处理: {e}")

    for plugin in PluginRegistry.get_all():
        if not desired.get((plugin.id, plugin.instance), True):
            logger.info(f"[OK] 服务插件 {plugin.key} 处于停止状态，跳过启动")
            continue
        try:
            status = await plugin.get_status()
            if status.get("running"):
                logger.info(f"[OK] 服务插件已在运行: {plugin.key}")
                continue
            ok = await plugin.start()
            if ok:
                logger.info(f"[OK] 服务插件已启动: {plugin.key}")
            else:
                logger.warning(f"[WARN] 服务插件启动失败: {plugin.key}（相关功能不可用）")
        except Exception as e:
            logger.warning(f"[WARN] 服务插件启动异常: {plugin.key}: {e}", exc_info=True)
    # 服务启动完成后立即刷新一次快照，控制台无需等待下一个采集周期
    from app.services.plugin import status as plugin_status

    plugin_status.request_refresh()


async def _stop_service_plugins() -> None:
    """停止所有服务插件（进程退出前）"""
    from app.services.infrastructure.plugin_registry import PluginRegistry

    for plugin in PluginRegistry.get_all():
        try:
            await plugin.stop()
        except Exception as e:
            logger.warning(f"[WARN] 停止服务插件失败: {plugin.id}: {e}", exc_info=True)


async def _startup_brain_and_skills() -> None:
    """薄大脑 + 技能运行时 + 时间触发器（一次性初始化）"""
    from app.services.brain.brain_controller import brain_controller
    # 大脑初始化是关键步骤，失败则中止启动
    try:
        await brain_controller.initialize()
        logger.info("[OK] 大脑控制器初始化完成")
    except Exception as e:
        logger.critical(
            f"[CRITICAL] 大脑控制器初始化失败，启动中止: {e}",
            exc_info=(type(e), e, e.__traceback__),
        )
        raise

    # 技能运行时：注册为 Skill 事件总线的派发器（自治 Skill 执行引擎）
    from app.services.skill.skill_runtime import skill_runtime
    await skill_runtime.init_dispatcher()

    # 启动时间触发器周期扫描（time 维度的执行引擎）
    from app.services.skill.trigger_sweep import trigger_sweep_worker
    spawn_task(trigger_sweep_worker, "trigger_sweep_worker", restart=True)


# ══════════════════════════════════════════════════════════════
# 生命周期
# ══════════════════════════════════════════════════════════════

async def _startup_plugin_schemas() -> None:
    """把已安装插件自带的迁移跑到最新（只跑没跑过的；改过旧迁移会拒绝并留错误）

    必须在插件代码加载之前：插件的第一个查询就发生在启动阶段（状态轮询），
    表不在会直接炸。单个插件失败不拦整个站的启动，原因留给管理台看。
    """
    from app.services.plugin import storage

    try:
        result = await storage.sync_all()
    except Exception as e:  # noqa: BLE001 —— 插件表坏了不许拦住整个站的启动
        logger.error("插件表迁移收敛失败: %s", e, exc_info=True)
        return
    applied = {pid: r["applied"] for pid, r in result.items() if r.get("applied")}
    if applied:
        logger.info("插件表迁移已应用: %s", applied)
    for pid, r in result.items():
        if r.get("error"):
            logger.error("插件 %s 的迁移失败，它的数据表可能落后: %s", pid, r["error"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    started_at = time.perf_counter()   # 启动耗时：以后"为什么重启这么久"看这一行就够
    logger.info("[START] AI群聊社交网络系统启动中...")
    logger.info(f"  默认聊天模型: {settings.default_chat_model}")
    logger.info(f"  默认工作模型: {settings.default_work_model}")

    # 启动时进入自动维护模式
    maintenance.set_auto()

    await _startup_db()
    # 更新说明的启动记账：赶在开始服务之前（见 _record_boot_version 的说明）
    await _record_boot_version()
    # 自检不挡启动：跑完自己打日志
    spawn_task(_embedding_dimension_selfcheck, "_embedding_dimension_selfcheck")
    spawn_task(_api_config_selfcheck, "_api_config_selfcheck")
    # 压缩段过期清理（同上，旁路）
    spawn_task(_purge_expired_context_segments, "_purge_expired_context_segments")
    await _upgrade_stored_model_names()
    await _ensure_auto_providers()
    # 插件自带的表要在插件代码加载前就位（插件的首次查询发生在启动阶段）
    await _startup_plugin_schemas()
    await _startup_plugins()
    await _startup_plugin_status()
    await _startup_workers()
    await _startup_world()
    await _startup_federation()

    # 按期望状态启动服务插件（含共享 Chromium CDP，所有 AI 共用）
    spawn_task(_start_service_plugins, "_start_service_plugins")

    await _startup_brain_and_skills()

    logger.info("[OK] 后台 worker 已全部启动（含联邦通信）")

    # 发出系统启动完成事件
    from app.services.brain.event_bus import event_bus, EventType
    spawn_task(lambda: event_bus.emit(EventType.SYSTEM_STARTUP), "event_bus")

    # 启动完成，退出自动维护（但手动维护仍生效）
    elapsed = time.perf_counter() - started_at
    soft = maintenance.is_soft()
    maintenance.clear_auto()
    # 无条件打一条：以前只在 maintenance 状态切换时打，正常重启根本看不到启动耗时
    logger.info("[OK] 服务就绪（启动耗时 %.1fs）%s", elapsed,
                "，软维护仍开启" if soft else "")

    yield

    # 进入关闭流程，自动维护
    logger.info("[STOP] 系统关闭，正在停止后台 worker...")
    maintenance.set_auto()
    shutdown_started = time.perf_counter()

    async def _emit_shutdown():
        from app.services.brain.event_bus import event_bus, EventType
        await event_bus.emit(EventType.SYSTEM_SHUTDOWN)

    async def _drain_memory():
        from app.services.memory.memory_buffer import drain_buffer_on_shutdown
        await drain_buffer_on_shutdown()

    async def _drop_federation():
        from app.services.federation.federation_manager import federation_manager
        await federation_manager.disconnect_all()

    # 预算总和 ≤ uvicorn 的 --timeout-graceful-shutdown(5s)：某一步卡住时把时间留给后面的
    # 步骤，而不是整体被 SIGKILL（那等于硬杀，正在跑的回合全丢）。
    await _shutdown_step("关闭事件", _emit_shutdown, budget=0.5)
    await _shutdown_step("记忆缓冲排空", _drain_memory, budget=1.5)
    await _shutdown_step("联邦连接断开", _drop_federation, budget=0.5)
    await _shutdown_step("取消后台任务", cancel_all_tasks, budget=1.2)
    await _shutdown_step("停止服务插件", _stop_service_plugins, budget=1.2)

    # 释放数据库连接池
    await _shutdown_step("释放连接池", engine.dispose, budget=1.0)
    logger.info("[OK] 关闭完成（%.2fs）", time.perf_counter() - shutdown_started)

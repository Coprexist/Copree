"""后台任务的持久化与槽位规则——「超时转后台」的唯一写入口

为什么槽位只数 auto：submit 是 AI 自己声明要后台跑的（生图、世界运行），
它本来就打算等；auto 是系统替它接管的，不设水位就会攒一堆它根本没打算等的任务。
规则写在 app/models/background_task.py 文件头。
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.background_task import (
    ORIGIN_AUTO, ORIGIN_SUBMIT, STATUS_EVICTED, STATUS_INTERRUPTED, STATUS_RUNNING,
    TASK_ID_PREFIX, BackgroundTask,
)
from app.utils.pure.timeutil import utc_now

logger = logging.getLogger(__name__)

# 同一个 AI 同时能有的「系统接管」任务数：第 N+1 个把最早的挤出去
MAX_AUTO_PER_AGENT = 3
# evicted / interrupted 这类终态的原因，写进 error 字段，AI 看得到
EVICTED_REASON = "超出后台任务上限（同一个 AI 最多 3 个系统接管的任务），最早的那个被挤掉了"


def new_task_id() -> str:
    return TASK_ID_PREFIX + uuid.uuid4().hex[:8]


async def create_auto(
    db: AsyncSession,
    *,
    agent_id: int,
    tool_name: str,
    arguments: dict | None,
    context_ref: str | None,
) -> tuple[str, list[str]]:
    """登记一个系统接管的后台任务，返回 (task_id, 被挤掉的 task_id 列表)。

    锁 agents 行：两个工具同时超时转后台时，不锁会各自看到「还有空位」而超发，
    3 个槽位就变成 5 个。淘汰在同一事务里完成，调用方不必自己判。
    """
    await db.execute(select(Agent.id).where(Agent.id == agent_id).with_for_update())
    alive = list((await db.execute(
        select(BackgroundTask).where(
            BackgroundTask.agent_id == agent_id,
            BackgroundTask.origin == ORIGIN_AUTO,
            BackgroundTask.status == STATUS_RUNNING,
            BackgroundTask.kept.is_(False),
        ).order_by(BackgroundTask.created_at.asc(), BackgroundTask.id.asc())
    )).scalars().all())

    evicted: list[str] = []
    # 先腾位置再登记：留出 1 个给即将创建的这条
    for old in alive[: max(0, len(alive) - (MAX_AUTO_PER_AGENT - 1))]:
        old.status = STATUS_EVICTED
        old.error = EVICTED_REASON
        old.finished_at = utc_now()
        evicted.append(old.id)
        logger.info(
            "后台任务被挤出：agent=%s task=%s tool=%s（上限 %s）",
            agent_id, old.id, old.tool_name, MAX_AUTO_PER_AGENT,
        )

    task = BackgroundTask(
        id=new_task_id(),
        agent_id=agent_id,
        tool_name=tool_name,
        origin=ORIGIN_AUTO,
        status=STATUS_RUNNING,
        kept=False,
        arguments=arguments,
        context_ref=context_ref,
    )
    db.add(task)
    await db.commit()
    logger.info("工具超时转后台：agent=%s task=%s tool=%s", agent_id, task.id, tool_name)
    return task.id, evicted


async def finish(
    db: AsyncSession,
    task_id: str,
    *,
    result: dict | None = None,
    error: str | None = None,
    status: str,
) -> None:
    """写终态。只改 still-running 的行：被 evicted 的任务晚到的结果不能再翻案。"""
    row = await db.get(BackgroundTask, task_id)
    if row is None or row.status != STATUS_RUNNING:
        return
    row.status = status
    row.result = result
    row.error = error
    row.finished_at = utc_now()
    await db.commit()


async def keep(db: AsyncSession, *, agent_id: int, task_id: str) -> BackgroundTask | None:
    """AI 选择保留：升格成它自己的后台任务，从此不占 auto 槽位、不被 FIFO 清。"""
    row = await db.get(BackgroundTask, task_id)
    if row is None or row.agent_id != agent_id:
        return None
    if row.status != STATUS_RUNNING:
        return row
    row.kept = True
    row.origin = ORIGIN_SUBMIT
    await db.commit()
    logger.info("后台任务被保留：agent=%s task=%s", agent_id, task_id)
    return row


async def get(db: AsyncSession, *, agent_id: int, task_id: str) -> BackgroundTask | None:
    row = await db.get(BackgroundTask, task_id)
    return row if row is not None and row.agent_id == agent_id else None


async def list_running(db: AsyncSession, agent_id: int) -> list[BackgroundTask]:
    return list((await db.execute(
        select(BackgroundTask).where(
            BackgroundTask.agent_id == agent_id,
            BackgroundTask.status == STATUS_RUNNING,
        ).order_by(BackgroundTask.created_at.asc())
    )).scalars().all())


async def mark_interrupted(db: AsyncSession) -> int:
    """启动时把上次进程留下的 running 标成 interrupted。

    不重放：语音、生图重放会重复扣费/重复发送。宁可让 AI 知道「那次断了」。
    """
    rows = list((await db.execute(
        select(BackgroundTask).where(BackgroundTask.status == STATUS_RUNNING)
    )).scalars().all())
    for row in rows:
        row.status = STATUS_INTERRUPTED
        row.error = "服务重启，任务已中断（不重放，避免重复发送）"
        row.finished_at = utc_now()
    if rows:
        await db.commit()
        logger.info("启动时清理后台任务：%s 条 running → interrupted", len(rows))
    return len(rows)

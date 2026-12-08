"""后台协程跑完之后：写终态 + 把结果交给 AI

为什么不在 base.py 里写：执行器只负责「不再等」，收尾是后台任务自己的生命周期。
这也是唯一一个必须**自己开 session**的地方——转后台时本轮 session 已经交还，
用它落库会炸（这是「超时转后台」最容易踩的坑）。
"""
from __future__ import annotations

import asyncio
import logging
import time

from app.models.background_task import STATUS_FAILED, STATUS_INTERRUPTED, STATUS_SUCCEEDED
from app.services.background import task_service

logger = logging.getLogger(__name__)

# 完成通知的长度上限：结果可能是长文本，进上下文只留一句摘要
SUMMARY_LIMIT = 300


def _summary(result: dict | None) -> str:
    if not isinstance(result, dict):
        return str(result)[:SUMMARY_LIMIT]
    text = result.get("message") or result.get("summary") or ""
    return str(text)[:SUMMARY_LIMIT]


async def _mark_interrupted(task_id: str) -> None:
    """被取消时补终态。行已经不在 running（被挤掉）就什么都不做。"""
    from app.database import async_session

    try:
        async with async_session() as db:
            await task_service.finish(
                db, task_id,
                status=STATUS_INTERRUPTED,
                error="任务被取消，结果不再返回（进程退出）",
            )
    except Exception as e:  # noqa: BLE001 —— 停机路径，写不进去也只能记一笔
        logger.warning("后台任务 %s 补终态失败: %s", task_id, e)


async def run(
    job: asyncio.Task,
    *,
    task_id: str,
    agent_id: int,
    tool_name: str,
    started_at: float,
    context_ref: str | None = None,
) -> None:
    """等 job 结束，落终态并通知 AI。

    取消有两种来源，行为不同：挤掉由调用方先写 evicted 再取消，停机没有任何人写。
    所以被取消时不能直接退出——补一条 interrupted 再抛出，否则进程不重启，
    这条任务会一直显示 running，等下次启动 mark_interrupted() 才收得回来。
    """
    try:
        result = await job
        ok = not (isinstance(result, dict) and result.get("error", False))
        status = STATUS_SUCCEEDED if ok else STATUS_FAILED
        error = None if ok else _summary(result) or "工具返回失败"
    except asyncio.CancelledError:
        # 挤掉的 evicted 由 create_auto 写过，finish() 只改 still-running 的行，晚到的终态翻不了案；
        # 停机没人写，只能在这里补。shield：外层正在取消本协程，写库要挡掉第二次取消才跑得完。
        await asyncio.shield(_mark_interrupted(task_id))
        raise
    except Exception as e:  # noqa: BLE001 —— 后台任务炸了不能静默
        logger.error("后台任务 %s 执行失败: %s", task_id, e, exc_info=True)
        result, status, error = {"error": True, "message": str(e)[:500]}, STATUS_FAILED, f"{type(e).__name__}: {e}"[:500]

    from app.database import async_session

    try:
        async with async_session() as db:
            await task_service.finish(db, task_id, result=result, error=error, status=status)
            # 记账在任务结束时，不在超时那一刻：否则同一次调用会先记失败、再记成功
            try:
                from app.tools.base import ToolRegistry
                await ToolRegistry._record_call(
                    db, agent_id, tool_name, time.monotonic() - started_at, status == STATUS_SUCCEEDED, None)
            except Exception as e:  # noqa: BLE001 —— 旁路，记账失败不影响结果
                logger.debug("后台任务记账失败 %s: %s", task_id, e)
    except Exception as e:  # noqa: BLE001
        logger.error("后台任务 %s 写终态失败: %s", task_id, e, exc_info=True)

    # 默认 notify：下一轮 AI 自然看得到，不白烧一轮（要主动叫醒就在工具里声明 wake）
    try:
        from app.ai.executor import add_pending_interrupt
        label = "成功" if status == STATUS_SUCCEEDED else "失败"
        detail = _summary(result) if status == STATUS_SUCCEEDED else (error or "")
        await add_pending_interrupt(agent_id, {
            "type": "notice",
            "content": (
                f"〔后台任务〕{task_id}（{tool_name}）已结束：{label}。"
                + (f"结果：{detail}。" if detail else "")
                + "它已经落地，不需要你再重做一遍。"
            ),
        })
    except Exception as e:  # noqa: BLE001
        logger.debug("后台任务完成通知失败 %s: %s", task_id, e)

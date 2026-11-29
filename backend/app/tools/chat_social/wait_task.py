"""wait_task —— 查/等一个后台任务的结果

超时转后台时，工具结果会带 task_id。这里可以「现在看到哪了」，也可以「再等一会儿」。
默认只查一眼：结果好了平台会自己告诉你，不需要一直占着轮次。
"""
import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.tools.base import ToolPlugin
from app.models.background_task import STATUS_RUNNING

logger = logging.getLogger(__name__)

# 一次最多再等 60 秒：再长就该让平台在完成时通知，不该占住这一轮
MAX_WAIT_SECONDS = 60


class WaitTask(ToolPlugin):
    name = "wait_task"
    description = (
        "查看后台任务的结果。工具超时转为后台时会给一个 task_id，用它可以现在看状态，"
        "或者再等一会儿（wait_seconds）。不传 wait_seconds 就只看一眼；"
        "结果好了平台会告诉你，不用一直等。"
    )
    segment = "self_management"
    parameters = {
        "task_id": {"type": "string", "description": "后台任务 id（bg_ 开头，超时结果里有）"},
        "wait_seconds": {
            "type": "integer", "nullable": True,
            "description": f"再等多久（0-{MAX_WAIT_SECONDS} 秒）。0 或省略 = 只看一眼",
        },
    }
    required = ["task_id"]
    states = ["active"]
    admin_description = "查看或短暂等待一个后台任务的结果。"
    trigger_condition = "有一个后台任务想确认结果"
    background = False

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        from app.services.background import task_service
        from app.services.background.registry import registry

        task_id = str(arguments.get("task_id") or "").strip()
        if not task_id:
            return {"error": True, "message": "要给一个 task_id（超时结果里那个 bg_ 开头的）"}
        row = await task_service.get(db, agent_id=agent_id, task_id=task_id)
        if row is None:
            return {"error": True, "message": f"找不到后台任务 {task_id}（可能不是你的，或已经过期）"}

        wait_s = arguments.get("wait_seconds")
        try:
            wait_s = min(MAX_WAIT_SECONDS, max(0, int(wait_s or 0)))
        except (TypeError, ValueError):
            wait_s = 0
        job = registry.get(task_id)
        if wait_s and row.status == STATUS_RUNNING and job is not None:
            # asyncio.wait 到点只是「不再等」，不会取消任务本身
            await asyncio.wait({job}, timeout=wait_s)
            await db.refresh(row)

        if row.status == STATUS_RUNNING:
            return {
                "status": "running",
                "task_id": task_id,
                "message": "还在跑。结果好了平台会告诉你，不用在这儿等。",
            }
        return {
            "status": row.status,
            "task_id": task_id,
            "result": row.result,
            "error": row.error,
        }


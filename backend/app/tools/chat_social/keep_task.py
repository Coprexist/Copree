"""keep_task —— 把系统接管的后台任务升格成自己的，避免被挤掉

同一个 AI 最多 3 个「系统代它超时转后台」的任务，第 4 个来的时候最早的会被清掉。
要保哪个，就在它还 running 时调这里：升格后的任务是 AI 自己提交的后台任务，
不占那 3 个槽位，也不会被 FIFO 清。
"""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.tools.base import ToolPlugin
from app.models.background_task import STATUS_RUNNING

logger = logging.getLogger(__name__)


class KeepTask(ToolPlugin):
    name = "keep_task"
    description = (
        "保留一个后台任务，避免它被挤掉。同一个 AI 最多 3 个系统接管的后台任务，"
        "第 4 个来的时候最早的会被清掉；调这个把某个任务升格成自己的后台任务，"
        "它就不再占那 3 个名额、也不会被清。改成之后要还给用户一个明确答复。"
    )
    segment = "self_management"
    parameters = {
        "task_id": {"type": "string", "description": "后台任务 id（超时结果里的 bg_ 开头）"},
    }
    required = ["task_id"]
    states = ["active"]
    admin_description = "保留一个后台任务，避免被后续任务挤出。"
    trigger_condition = "某个后台任务的结果还想留着"
    background = False

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        from app.services.background import task_service

        task_id = str(arguments.get("task_id") or "").strip()
        if not task_id:
            return {"error": True, "message": "要给一个 task_id（超时结果里那个 bg_ 开头的）"}
        row = await task_service.keep(db, agent_id=agent_id, task_id=task_id)
        if row is None:
            return {"error": True, "message": f"找不到后台任务 {task_id}（可能不是你的，或已经过期）"}
        if row.status != STATUS_RUNNING:
            return {
                "error": True,
                "message": f"{task_id} 已经结束了（{row.status}），不需要再保留。",
            }
        return {
            "success": True,
            "task_id": task_id,
            "message": f"{task_id} 已保留，不会再被后来的后台任务挤掉。",
        }


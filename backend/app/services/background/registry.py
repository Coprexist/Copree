"""进程内的后台任务句柄：强引用、取消、停机前 drain

asyncio 只对 task 持弱引用，转后台的协程必须留一个强引用——否则会被 GC 悄悄回收，
表现是「任务永远 running、没有任何日志」。这与 services/plugin/tasks.py 是同一个道理，
但那边绑在插件实例上（出站回复用），这里是工具执行层，生命周期跟进程走。
"""
from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)


class BackgroundRegistry:
    """task_id → asyncio.Task"""

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task] = {}

    def track(self, task_id: str, task: asyncio.Task) -> None:
        self._tasks[task_id] = task
        task.add_done_callback(lambda _t, tid=task_id: self._tasks.pop(tid, None))

    def cancel(self, task_id: str) -> bool:
        """挤掉 / 主动取消：取消协程本身（runner 会把 CancelledError 当正常终止）"""
        task = self._tasks.get(task_id)
        if task is None or task.done():
            return False
        task.cancel()
        return True

    def get(self, task_id: str) -> asyncio.Task | None:
        """给 wait_task 用：同一个进程内可以直接等它（超时只是不再等，不取消）"""
        return self._tasks.get(task_id)

    def running_ids(self) -> list[str]:
        return list(self._tasks)

    async def drain(self) -> None:
        """停机前等它们收尾：和 PluginTasks.drain 同口径，但这里不允许无限等"""
        pending = [t for t in self._tasks.values() if not t.done()]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    def __len__(self) -> int:
        return len(self._tasks)


registry = BackgroundRegistry()

"""后台任务结束后「怎么让 AI 知道」的口径。

只有一条路：add_pending_interrupt 排一条 notice，AI 下一轮自然看到（或此刻正在跑的工具
循环里就能看到它排在下一轮的上下文里），**不额外叫醒**。

为什么不再有 wake：那是给「工具自己发了消息、模型以为没发」这个畸形结构配的拐杖。
发送拆到受理/投递两层之后，消息已经落地，模型不需要为「确认发没发」白烧一轮
（2026-11-30 口径，见 docs/dev/outbound.md §十）。
"""
import asyncio

import pytest

pytestmark = pytest.mark.anyio


async def _noop(*_a, **_kw) -> None:
    return None


def _job(result: dict) -> asyncio.Future:
    async def _fn():
        return result

    return asyncio.ensure_future(_fn())


async def _run(result: dict, monkeypatch) -> list[dict]:
    from app.ai import executor
    from app.services.background import runner, task_service
    from app.tools import base as tool_base

    notices: list[dict] = []

    async def _capture(agent_id, payload):
        notices.append({"agent_id": agent_id, **payload})

    monkeypatch.setattr(task_service, "finish", _noop)
    monkeypatch.setattr(tool_base.ToolRegistry, "_record_call", _noop)
    monkeypatch.setattr(executor, "add_pending_interrupt", _capture)

    await runner.run(
        _job(result), task_id="bt-1", agent_id=42, tool_name="send_voice",
        started_at=0.0, context_ref="group:77",
    )
    return notices


async def test_success_notice_says_it_landed(monkeypatch):
    """成功：一条 notice，说清「成功了 / 结果 / 不需要重做」——AI 不会以为还要再发一次。"""
    notices = await _run({"success": True, "message": "语音发出去了"}, monkeypatch)

    assert len(notices) == 1
    notice = notices[0]
    assert notice["agent_id"] == 42
    assert notice["type"] == "notice"
    assert "成功" in notice["content"]
    assert "语音发出去了" in notice["content"]
    assert "不需要你再重做" in notice["content"]


async def test_failure_notice_carries_reason(monkeypatch):
    notices = await _run({"error": True, "message": "合成失败：额度用尽"}, monkeypatch)

    assert len(notices) == 1
    assert "失败" in notices[0]["content"]
    assert "额度用尽" in notices[0]["content"]


async def test_notice_does_not_depend_on_conversation_ref(monkeypatch):
    """会话键解析不出来（世界、脚本）也要留下通知：通知靠的是 agent_id，不是会话。"""
    from app.ai import executor
    from app.services.background import runner, task_service
    from app.tools import base as tool_base

    notices: list[dict] = []

    async def _capture(agent_id, payload):
        notices.append({"agent_id": agent_id, **payload})

    monkeypatch.setattr(task_service, "finish", _noop)
    monkeypatch.setattr(tool_base.ToolRegistry, "_record_call", _noop)
    monkeypatch.setattr(executor, "add_pending_interrupt", _capture)

    await runner.run(
        _job({"success": True, "message": "好了"}), task_id="bt-2", agent_id=7,
        tool_name="world_run", started_at=0.0, context_ref="world:3",
    )

    assert len(notices) == 1
    assert notices[0]["agent_id"] == 7

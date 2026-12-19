"""外驻事件流：发布、接管判定、按游标取。

三条判据：

1. 没有外驻就一条都不写——库不为没人用的功能长大；
2. 撤销即停写，与工具面同一条判据（不会出现"工具面没了、事件还在记"）；
3. 游标由运行时传：平台不记进度，`after` 之前的永远不再返回。
"""
from sqlalchemy import text

from app.services.inbound.event import InboundEvent


async def _seed_agent() -> int:
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "users", "agents")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '主人', 'x', 'human', 'user', true), "
            "(2, '阿寻', 'x', 'ai', 'user', true)"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, user_id, name, state) VALUES "
            "(1, 1, 2, '阿寻', 'active')"
        ))
        await db.commit()
    return 1


async def test_no_endpoint_means_no_events(migrated_db):
    agent_id = await _seed_agent()
    from app.database import async_session
    from app.services.agent_endpoint import events
    from app.services.inbound.event import InboundEvent

    async with async_session() as db:
        assert await events.has_active(db, agent_id) is False
        assert await events.publish(
            db, InboundEvent.message(group_id=1, content=""), agent_id=agent_id,
        ) is None
        await db.commit()
        assert (await events.fetch(db, agent_id))["events"] == []


async def test_publish_and_fetch_respect_the_cursor(migrated_db):
    agent_id = await _seed_agent()
    from app.database import async_session
    from app.services.agent_endpoint import events, service
    from app.services.inbound.event import InboundEvent

    async with async_session() as db:
        await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
        await events.publish(db, InboundEvent.message(
            group_id=7, message_id=100, content="早",
        ), agent_id=agent_id)
        await events.publish(db, InboundEvent.dm(
            session_id="1_2", content="在吗",
        ), agent_id=agent_id)
        await db.commit()

        first = await events.fetch(db, agent_id)
        assert [event["kind"] for event in first["events"]] == ["message", "dm"]
        assert first["next_cursor"] == first["events"][-1]["seq"]

        # 游标之后没有新的：原样返回 after，调用方可以无脑续用
        second = await events.fetch(db, agent_id, after=first["next_cursor"])
        assert second["events"] == []
        assert second["next_cursor"] == first["next_cursor"]


async def test_fetch_carries_profile_version(migrated_db):
    """批次带资料版本：前端改完人设/名字，宿主靠它在下一条事件时发现「我手里那份旧了」。

    版本挂在批次上（不是每条事件），并且只在该批有事件时算——空批次不需要。
    """
    agent_id = await _seed_agent()
    from sqlalchemy import text as sql_text

    from app.database import async_session
    from app.services.agent_endpoint import events, service
    from app.services.inbound.event import InboundEvent

    async with async_session() as db:
        await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
        await events.publish(db, InboundEvent.message(group_id=7, message_id=100, content="早"), agent_id=agent_id)
        await db.commit()

        first = await events.fetch(db, agent_id)
        version = first["profile_etag"]
        assert isinstance(version, str) and len(version) == 16

        # 空批次不兴师动众：版本是 None（没有事件就没有「顺带告诉你」的必要）
        empty = await events.fetch(db, agent_id, after=first["next_cursor"])
        assert empty["events"] == []
        assert empty.get("profile_etag") is None

        # 前端改了人设 → 版本必须变，否则宿主永远不会刷新
        await db.execute(sql_text(
            "UPDATE agents SET current_system_prompt = '新的性格' WHERE id = :id"
        ), {"id": agent_id})
        await events.publish(db, InboundEvent.dm(session_id="1_2", content="在吗"), agent_id=agent_id)
        await db.commit()

        second = await events.fetch(db, agent_id, after=first["next_cursor"])
        assert second["profile_etag"] != version

        # 没改东西时版本稳定：不能每批都不同，否则宿主每轮都重拉资料
        await events.publish(db, InboundEvent.dm(session_id="1_2", content="还在吗"), agent_id=agent_id)
        await db.commit()
        third = await events.fetch(db, agent_id, after=second["next_cursor"])
        assert third["profile_etag"] == second["profile_etag"]


async def test_fetch_splits_time_into_machine_and_prompt_forms(migrated_db):
    """时间给两样：`at` 是机器口径，`at_text` 是提示词素材。

    一个字段同时当这两种用，两头都不讨好：裸 UTC（无时区、带微秒）没有时区标签，模型得
    自己换算；而给人读的中文串机器解析不了。所以 `at` 走 `to_iso`（带偏移、可还原），
    另给一份展示时区的读数，宿主直接粘贴。
    """
    agent_id = await _seed_agent()
    from datetime import datetime

    from app.config import settings
    from app.database import async_session
    from app.models.agent_event import AgentEvent
    from app.services.agent_endpoint import events, service
    from app.services.agent_endpoint.events import _envelope
    from app.services.inbound.event import InboundEvent

    async with async_session() as db:
        await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
        await events.publish(
            db, InboundEvent.message(group_id=7, message_id=100, content="早"), agent_id=agent_id,
        )
        await db.commit()

        event = (await events.fetch(db, agent_id))["events"][0]

        # 机器口径：严格 ISO 8601 带偏移，能原样还原成同一个时刻
        assert event["at"].endswith("+00:00")
        restored = datetime.fromisoformat(event["at"])
        assert restored.tzinfo is not None

        # 提示词素材：展示时区的人读读数，且刚写下的事件必然落在「几小时前」里
        assert settings.display_timezone in event["at_text"]
        assert "小时前" in event["at_text"]

    # 信封压过载荷：payload 里混进同名键也不会假扮游标/种类
    row = AgentEvent(agent_id=agent_id, kind="message", payload={"seq": 999, "kind": "spoofed"})
    row.id = 5
    row.created_at = datetime(2026, 12, 13, 12, 46, 40)   # 库里就是这个形状：无时区 UTC
    envelope = _envelope(row)
    assert envelope["seq"] == 5 and envelope["kind"] == "message"


async def test_revoke_stops_recording(migrated_db):
    agent_id = await _seed_agent()
    from app.database import async_session
    from app.services.agent_endpoint import events, service
    from app.services.inbound.event import InboundEvent

    async with async_session() as db:
        endpoint, _ = await service.create_endpoint(db, agent_id=agent_id, name="临时")
        await service.revoke(db, endpoint_id=endpoint.id, agent_id=agent_id)
        assert await events.has_active(db, agent_id) is False
        assert await events.publish(
            db, InboundEvent.message(group_id=1, content=""), agent_id=agent_id,
        ) is None


async def _insert_group(db, group_id: int, name: str) -> None:
    """插一个最小群：模型里带 Python default 的 NOT NULL 列，裸 SQL 不会替你填。"""
    await db.execute(text(
        "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode,"
        " include_ai_in_avatar, searchable, auto_approve_join, approve_invites,"
        " proxy_announcement, name_from_channel) VALUES "
        "(:id, :name, 'human', 1, 'default', true, false, true, false, true, false)"
    ), {"id": group_id, "name": name})


async def _seed_remote_agent() -> tuple[int, int]:
    """一个已在群里的 AI + 一个外驻。返回 (agent_id, group_id)。"""
    from app.database import async_session
    from app.services.agent_endpoint import service
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "users", "agents", "groups")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '主人', 'x', 'human', 'user', true), "
            "(2, '阿寻', 'x', 'ai', 'user', true)"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, user_id, name, state) VALUES "
            "(1, 1, 2, '阿寻', 'active')"
        ))
        await _insert_group(db, 10, "它在的群")
        await db.execute(text(
            "INSERT INTO group_members (group_id, member_type, member_id) VALUES (10, 'ai', 2)"
        ))
        await db.commit()
        await service.create_endpoint(db, agent_id=1, name="我的 DSH")
    return 1, 10


async def test_active_agent_ids_answers_in_one_call(migrated_db):
    """批量判定与逐个判定必须同源：一次查出一批，不做 N+1。"""
    agent_id = await _seed_agent()
    from app.database import async_session
    from app.services.agent_endpoint import events, service

    async with async_session() as db:
        await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
        assert await events.active_agent_ids(db, [agent_id, 999]) == {agent_id}
        assert await events.active_agent_ids(db, []) == set()
        assert await events.active_agent_ids(db, [999]) == set()


async def test_group_message_is_diverted_when_agent_is_remote(migrated_db, monkeypatch):
    """有外驻时，平台只记账、不跑内置推理。

    这是接管最危险的一步（改在 worker 的唤醒路径里），所以直接调编排函数验证：
    内置推理一次都不该被调用，事件账本里必须恰好有一行。
    """
    import asyncio

    from sqlalchemy import select

    from app.ai import response_worker
    from app.database import async_session
    from app.models.agent_event import AgentEvent

    agent_id, group_id = await _seed_remote_agent()

    calls: list[tuple] = []

    async def fake_trigger(*args, **kwargs):
        calls.append(args)

    async def fake_skill_event(_event):
        return None

    monkeypatch.setattr(response_worker, "_maybe_trigger_ai_reply", fake_trigger)
    monkeypatch.setattr(response_worker, "_publish_skill_event", fake_skill_event)

    async with async_session() as db:
        await response_worker._process_group_event(db, InboundEvent.from_raw({
            "group_id": group_id,
            "message_id": 5,
            "content": "早",
            "sender_type": "human",
            "sender_id": 1,
        }))
        await db.commit()

    await asyncio.sleep(0.05)  # 放 fire-and-forget 的收尾任务跑完
    assert calls == [], "已接管：不该再唤醒内置推理"

    async with async_session() as db:
        rows = (await db.execute(select(AgentEvent))).scalars().all()
    assert len(rows) == 1
    assert rows[0].agent_id == agent_id
    assert rows[0].kind == "message"
    # 帧指针是唯一的会话定位（契约 §3）：扁平 group_id 已经收进 frame。
    assert rows[0].payload["frame"]["ref"] == f"group:{group_id}"
    assert rows[0].payload["message_id"] == 5
    assert rows[0].payload["content"] == "早"


async def test_alarm_wake_is_handed_off_when_agent_is_remote(migrated_db, monkeypatch):
    """闹钟也是平台主动发起的一轮：接管了就记账、不跑内置推理。

    只接管消息、不接管闹钟，等于「接管之后的 AI 还在后台按自己的计划醒来」。
    """
    from sqlalchemy import select

    from app.ai import response_worker
    from app.database import async_session
    from app.models.agent_event import AgentEvent
    from app.services.agent_endpoint import service

    agent_id = await _seed_agent()
    async with async_session() as db:
        await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
        await db.commit()

    calls: list[dict] = []

    async def fake_alarm(_db, event):
        calls.append(event)

    monkeypatch.setattr(response_worker, "_process_alarm_event", fake_alarm)

    async with async_session() as db:
        await response_worker._process_event(db, InboundEvent.from_raw({
            "type": "alarm", "agent_id": agent_id, "alarm_id": 3, "task": "半夜写诗",
        }))
        await db.commit()

    assert calls == [], "已接管：闹钟不该再唤醒平台内置推理"
    async with async_session() as db:
        rows = (await db.execute(select(AgentEvent))).scalars().all()
    assert len(rows) == 1
    assert rows[0].kind == "alarm"
    assert rows[0].payload["alarm_id"] == 3
    assert rows[0].payload["task"] == "半夜写诗"


async def test_trigger_wake_is_handed_off(migrated_db, monkeypatch):
    """触发器与闹钟同一条路（它本来就复用闹钟的执行链）。"""
    from sqlalchemy import select

    from app.ai import response_worker
    from app.database import async_session
    from app.models.agent_event import AgentEvent
    from app.services.agent_endpoint import service

    agent_id = await _seed_agent()
    async with async_session() as db:
        await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
        await db.commit()

    calls: list[dict] = []

    async def fake_trigger(_db, event):
        calls.append(event)

    monkeypatch.setattr(response_worker, "_process_trigger_event", fake_trigger)

    async with async_session() as db:
        await response_worker._process_event(db, InboundEvent.from_raw({
            "type": "trigger", "agent_id": agent_id, "trigger_id": 8, "task": "复盘今天",
        }))
        await db.commit()

    assert calls == []
    async with async_session() as db:
        rows = (await db.execute(select(AgentEvent))).scalars().all()
    assert [row.kind for row in rows] == ["trigger"]
    assert rows[0].payload["trigger_id"] == 8


async def test_resume_wake_is_skipped_but_not_relayed(migrated_db, monkeypatch):
    """窗口续跑是平台自己的上下文轮转：接管后不跑，也不转述（运行时自己管进度）。"""
    from sqlalchemy import select

    from app.ai import response_worker
    from app.database import async_session
    from app.models.agent_event import AgentEvent
    from app.services.agent_endpoint import service

    agent_id = await _seed_agent()
    async with async_session() as db:
        await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
        await db.commit()

    calls: list[dict] = []

    async def fake_resume(_db, event):
        calls.append(event)

    monkeypatch.setattr(response_worker, "_process_resume_event", fake_resume)

    async with async_session() as db:
        await response_worker._process_event(db, InboundEvent.from_raw({
            "type": "resume", "agent_id": agent_id,
            "conversation_type": "group", "group_id": 10, "content": "早",
        }))
        await db.commit()

    assert calls == []
    async with async_session() as db:
        rows = (await db.execute(select(AgentEvent))).scalars().all()
    assert rows == [], "平台内部的窗口轮转不是外部世界的事件"


async def test_wake_runs_normally_without_endpoint(migrated_db, monkeypatch):
    """反向：没有外驻时闹钟照常唤醒——接管判定不能误伤没接管的 AI。"""
    from app.ai import response_worker
    from app.database import async_session

    agent_id = await _seed_agent()
    calls: list[dict] = []

    async def fake_alarm(_db, event):
        calls.append(event)

    monkeypatch.setattr(response_worker, "_process_alarm_event", fake_alarm)

    async with async_session() as db:
        await response_worker._process_event(db, InboundEvent.from_raw({
            "type": "alarm", "agent_id": agent_id, "alarm_id": 4, "task": "起来",
        }))

    assert len(calls) == 1


async def test_friend_request_is_handed_off_when_agent_is_remote(migrated_db, monkeypatch):
    """好友申请要不要通过，判断权跟着执行位置走。

    这条不走队列（friend_service 同步调用），接管判定写在它自己的入口；
    即使目标 AI 的 auto_respond 关闭，外驻也必须收到事件，由外驻决定通过或拒绝。
    """
    from sqlalchemy import select

    from app.ai import alarm
    from app.database import async_session
    from app.models.agent_event import AgentEvent
    from app.services.agent_endpoint import service
    from app.services.inbound.event import InboundEvent

    agent_id = await _seed_agent()
    async with async_session() as db:
        await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
        await db.commit()

    turns: list[tuple] = []

    async def fake_turn(*args, **kwargs):
        turns.append(args)

    monkeypatch.setattr(alarm, "_standalone_agent_turn", fake_turn)

    async with async_session() as db:
        await alarm._process_friend_request_event(db, InboundEvent.friend_request(
            agent_id=agent_id, requester_id=5, requester_name="小王", message="想加你",
            request_id=58, requester_type="human",
        ))
        await db.commit()

    assert turns == [], "已接管：好友申请不该再唤醒平台内置推理"
    async with async_session() as db:
        rows = (await db.execute(select(AgentEvent))).scalars().all()
    assert [row.kind for row in rows] == ["friend_request"]
    assert rows[0].payload["request_id"] == 58
    assert rows[0].payload["requester"] == {"type": "human", "id": 5, "name": "小王"}


async def test_friend_request_stays_pending_without_auto_respond_or_endpoint(migrated_db, monkeypatch):
    """未外驻且 auto_respond=false：不写事件、不唤醒平台内置推理，申请保持待处理。"""
    from sqlalchemy import select, text

    from app.ai import alarm
    from app.database import async_session
    from app.models.agent_event import AgentEvent
    from app.services.inbound.event import InboundEvent

    agent_id = await _seed_agent()
    turns: list[tuple] = []

    async def fake_turn(*args, **kwargs):
        turns.append(args)

    monkeypatch.setattr(alarm, "_standalone_agent_turn", fake_turn)

    async with async_session() as db:
        await alarm._process_friend_request_event(db, InboundEvent.friend_request(
            agent_id=agent_id, requester_id=5, requester_name="小王", message="想加你",
            request_id=58, requester_type="human",
        ))
        await db.commit()
        rows = (await db.execute(select(AgentEvent))).scalars().all()

    assert turns == []
    assert rows == []

    async with async_session() as db:
        await db.execute(text(
            "UPDATE agents SET auto_respond_friend_request = true WHERE id = :id"
        ), {"id": agent_id})
        await db.commit()

    async with async_session() as db:
        await alarm._process_friend_request_event(db, InboundEvent.friend_request(
            agent_id=agent_id, requester_id=5, requester_name="小王", message="想加你",
            request_id=58, requester_type="human",
        ))
        await db.commit()

    assert len(turns) == 1, "开启自动响应后，未外驻 AI 才进入平台内置处理"


async def test_fetch_is_bounded(migrated_db):
    """limit 是运行时给的，但不能被用来一次拉空整张表（上限 200）。"""
    agent_id = await _seed_agent()
    from app.database import async_session
    from app.services.agent_endpoint import events, service
    from app.services.inbound.event import InboundEvent

    async with async_session() as db:
        await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
        for i in range(3):
            await events.publish(db, InboundEvent.message(group_id=i, content=""), agent_id=agent_id)
        await db.commit()
        assert len((await events.fetch(db, agent_id, limit=2))["events"]) == 2
        assert len((await events.fetch(db, agent_id, limit=10_000))["events"]) == 3

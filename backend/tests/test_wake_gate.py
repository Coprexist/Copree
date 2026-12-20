"""唤醒门与刺激记录分离：不唤醒的消息只记录，不占执行窗口。

2026-12-20 线上：群 81 在免打扰下收到一条非 @ 的消息，旧链路在决策前就唤醒并占用
group:81 帧，decision=none 后直接返回，帧停在 active + running；之后私信只挂帧记未读，
日志写着「窗口被占」，AI 不再回任何人。

口径：唤醒判定与回复决策共用 decide_action 的 DND / 提及 / 静音 / 屏蔽口径；
不唤醒时只调用 record_stimulus 记录有人找过，不占窗口；唤醒后未实际开跑必须回收。
"""
import pytest
from sqlalchemy import select, text

pytestmark = pytest.mark.anyio

AI_ID, AI_USER_ID, OWNER_ID, SENDER_ID = 24, 40, 1, 90


async def _seed(db, *, dnd: bool = True):
    from db_reset import clear

    await clear(db, "member_silences", "pending_messages", "group_members", "groups", "agents", "users")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(1, '主人', 'x', 'human'), (40, '甲AI', 'x', 'ai'), (90, '路人', 'x', 'human')"
    ))
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, discoverable, state, state_stack) VALUES "
        "(24, 1, '甲AI', 40, true, 'active', '[]'::jsonb)"
    ))
    await db.execute(text(
        "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar, "
        "searchable, auto_approve_join, approve_invites) VALUES "
        "(64, '测试群', 'human', 1, 'default', true, true, true, true)"
    ))
    await db.execute(text(
        "INSERT INTO group_members (group_id, member_type, member_id, role) VALUES "
        "(64, 'human', 1, 'owner'), (64, 'human', 90, 'member')"
    ))
    if dnd:
        await db.execute(text(
            "INSERT INTO group_members (group_id, member_type, member_id, role, dnd_until) VALUES "
            "(64, 'ai', 40, 'member', '2099-12-31 00:00:00')"
        ))
    else:
        await db.execute(text(
            "INSERT INTO group_members (group_id, member_type, member_id, role) VALUES "
            "(64, 'ai', 40, 'member')"
        ))
    await db.execute(text(
        "INSERT INTO messages (id, group_id, sender_type, sender_id, content) VALUES "
        "(100, 64, 'human', 90, '随便聊聊')"
    ))
    await db.commit()


async def _frames(db):
    from app.services.agent.state_stack_service import get_frames
    return await get_frames(db, AI_ID)


async def test_dnd_non_mention_records_without_waking_or_occupying_window(migrated_db):
    """免打扰下的非 @ 群消息不唤醒、不占窗口；随后的私信仍能唤醒。"""
    from app.ai.response_worker import _maybe_trigger_ai_reply
    from app.database import async_session
    from app.models.group import Group
    from app.services.agent.state_stack_service import attach_stimulus, due_frames

    async with async_session() as db:
        await _seed(db)
        group = await db.get(Group, 64)
        await _maybe_trigger_ai_reply(
            db, AI_USER_ID, 64, group, "随便聊聊", 100,
            sender_type="human", sender_id=SENDER_ID, message_type="normal",
            world_trigger_mode=None, decision_rules=[],
        )
        await db.commit()

        frames = await _frames(db)
        frame = next(f for f in frames if f.get("context_ref") == "group:64")
        assert frame.get("turn_state") != "running", "免打扰的非 @ 消息不该唤醒群帧或占执行窗口"
        assert int(frame.get("unread") or 0) == 0, "不唤醒的只记最后刺激，不挂未读给窗口泵"
        assert await due_frames(db, AI_ID) == []

        woken = await attach_stimulus(
            db, AI_ID, "dm", "1_40", "主人", "主人", summary="在吗",
        )
        await db.commit()
        assert woken["status"] == "active"
        assert woken["turn_state"] == "running", "群帧没占窗口，私信应该能直接唤醒"


async def test_dnd_mention_still_passes_unified_decision(migrated_db):
    """免打扰被 @ 大肥鱼本人穿透：同一个 decide_action 判定仍然返回需要行动。"""
    from app.ai.decider import ActionContext, decide_action
    from app.database import async_session
    from app.models.agent import Agent

    async with async_session() as db:
        await _seed(db)
        agent = (await db.execute(select(Agent).where(Agent.id == AI_ID))).scalar_one()
        decision = await decide_action(db, agent, ActionContext(
            event_type="message", agent_id=AI_ID, group_id=64,
            content="<@!40> 在吗", sender_type="human", sender_id=SENDER_ID,
            is_mentioned=True, message_id=100,
        ))
        assert decision.should_act is True, decision.reason


async def test_record_does_not_wake_and_release_returns_window(migrated_db):
    """记录不唤醒；未开跑的唤醒可回收；窗口轮转唤醒保留步数额度。"""
    from app.database import async_session
    from app.services.agent.state_stack_service import (
        attach_stimulus, due_frames, record_stimulus, release_wake, wake_parked_frame,
    )

    async with async_session() as db:
        await _seed(db, dnd=False)

        recorded = await record_stimulus(
            db, AI_ID, "group_chat", "group:64", "测试群", "路人", "在吗",
        )
        await db.commit()
        assert recorded.get("turn_state") != "running"
        assert int(recorded.get("unread") or 0) == 0
        assert await due_frames(db, AI_ID) == []

        woken = await attach_stimulus(
            db, AI_ID, "group_chat", "group:64", "测试群", "路人", "再问一句",
        )
        await db.commit()
        assert woken["status"] == "active"
        assert await release_wake(db, AI_ID, woken["id"], reason="预检失败") is True
        await db.commit()
        released = next(f for f in await _frames(db) if f.get("context_ref") == "group:64")
        assert released.get("turn_state") != "running"
        assert int(released.get("unread") or 0) == 0
        assert await due_frames(db, AI_ID) == []

        # 一帧在跑时另一段会话挂起，窗口腾出后轮转唤醒，步数沿用原刺激额度
        active = await attach_stimulus(
            db, AI_ID, "group_chat", "group:64", "测试群", "路人", "第三句",
        )
        await db.commit()
        parked = await attach_stimulus(
            db, AI_ID, "dm", "1_40", "主人", "主人", "在吗",
        )
        await db.commit()
        assert parked["status"] == "suspended" and parked["unread"] == 1
        steps_before = int(parked.get("steps_left") or 0)
        assert steps_before > 0
        await release_wake(db, AI_ID, active["id"], reason="测试腾出窗口")
        await db.commit()

        resumed = await wake_parked_frame(db, AI_ID, "1_40")
        await db.commit()
        assert resumed["status"] == "active"
        assert resumed.get("turn_state") == "running"
        assert int(resumed.get("unread") or 0) == 0
        assert int(resumed.get("steps_left") or 0) == steps_before, "轮转不重置步数额度"


async def test_resume_under_dnd_dismisses_parked_stimulus(migrated_db):
    """续跑时仍处于免打扰：撤销挂起的未读，窗口泵不会反复拉起同一帧。"""
    from app.ai.response_worker import _process_resume_event
    from app.database import async_session
    from app.services.agent.state_stack_service import (
        attach_stimulus, begin_turn, due_frames, end_turn_frame, get_frames,
    )
    from app.services.inbound.event import InboundEvent

    async with async_session() as db:
        await _seed(db)
        await attach_stimulus(db, AI_ID, "dm", "1_40", "主人", "主人", "在吗")
        await begin_turn(db, AI_ID, "1_40", "turn-dm")
        parked = await attach_stimulus(
            db, AI_ID, "group_chat", "group:64", "测试群", "路人", "在吗",
        )
        await db.commit()
        assert parked["status"] == "suspended" and parked["unread"] == 1, parked
        assert await end_turn_frame(db, AI_ID, turn_id="turn-dm") is True
        await db.commit()
        assert [f["context_ref"] for f in await due_frames(db, AI_ID)] == ["group:64"]

        await _process_resume_event(db, InboundEvent.resume(
            agent_id=AI_ID, ai_user_id=AI_USER_ID, conversation_type="group",
            group_id=64, content="在吗", actor_name="路人",
        ))
        await db.commit()

        frame = next(f for f in await get_frames(db, AI_ID) if f.get("context_ref") == "group:64")
        assert frame.get("turn_state") != "running", frame
        assert int(frame.get("unread") or 0) == 0, frame
        assert await due_frames(db, AI_ID) == []

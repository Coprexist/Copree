"""好友申请入口：目标通知、附言与目标 AI 的事件分发共用唯一入口。"""
import pytest

pytestmark = pytest.mark.anyio

OWNER = 1
REQUESTER = 3
AI_USER = 40
AGENT_ID = 24


async def _seed(db):
    from sqlalchemy import text

    from db_reset import clear

    await clear(
        db, "friendships", "friendship_requests", "agent_events", "agent_endpoints",
        "users", "agents",
    )
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(1, '主人', 'x', 'human'), (3, '申请人', 'x', 'human'), "
        "(40, '十一', 'x', 'ai')"
    ))
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, discoverable, "
        "allow_friend_requests, auto_respond_friend_request) VALUES "
        "(24, 1, '十一', 40, true, true, false)"
    ))
    await db.commit()


async def test_remote_ai_receives_request_even_when_auto_respond_is_off(migrated_db, monkeypatch):
    """外驻目标的申请一律写事件；auto_respond=false 只阻止未外驻 AI 的平台自答。"""
    from sqlalchemy import select

    from app.ai import alarm
    from app.database import async_session
    from app.models.agent_event import AgentEvent
    from app.repositories.friend_repo import SQLAlchemyFriendRepository
    from app.services.agent_endpoint import service as endpoint_service
    from app.services.social import friend_service

    notified = []

    async def fake_notify(event_type, data, target_user_id):
        notified.append((event_type, data, target_user_id))

    monkeypatch.setattr(friend_service, "notify_friend_request", fake_notify)

    turns = []

    async def fake_turn(*args, **kwargs):
        turns.append(args)

    monkeypatch.setattr(alarm, "_standalone_agent_turn", fake_turn)

    async with async_session() as db:
        await _seed(db)
        await endpoint_service.create_endpoint(db, agent_id=AGENT_ID, name="我的 DSH")
        result = await friend_service.send_friend_request(
            friend_repo=SQLAlchemyFriendRepository(db),
            requester_id=REQUESTER,
            target_type="ai",
            target_id=AI_USER,
            message="想加你",
        )
        await db.commit()

    assert result["status"] == "pending"
    assert result["request_id"]
    assert notified == [(
        "request_received",
        {
            "request_id": result["request_id"],
            "requester_id": REQUESTER,
            "requester_name": "申请人",
            "target_type": "ai",
            "target_id": AI_USER,
            "message": "想加你",
            "status": "pending",
            "auto_respond": False,
        },
        AI_USER,
    )]
    assert turns == [], "外驻接管后平台内置推理不再处理这条申请"

    async with async_session() as db:
        rows = (await db.execute(select(AgentEvent))).scalars().all()
    assert [row.kind for row in rows] == ["friend_request"]
    assert rows[0].agent_id == AGENT_ID
    assert rows[0].payload["request_id"] == result["request_id"]
    assert rows[0].payload["requester"] == {"type": "human", "id": REQUESTER, "name": "申请人"}


async def test_local_ai_without_auto_respond_gets_no_event(migrated_db, monkeypatch):
    """未外驻且 auto_respond=false：不写事件、不触发平台内置推理。"""
    from sqlalchemy import select

    from app.ai import alarm
    from app.database import async_session
    from app.models.agent_event import AgentEvent
    from app.repositories.friend_repo import SQLAlchemyFriendRepository
    from app.services.social import friend_service

    async def fake_notify(*args, **kwargs):
        return None

    monkeypatch.setattr(friend_service, "notify_friend_request", fake_notify)
    turns = []

    async def fake_turn(*args, **kwargs):
        turns.append(args)

    monkeypatch.setattr(alarm, "_standalone_agent_turn", fake_turn)

    async with async_session() as db:
        await _seed(db)
        result = await friend_service.send_friend_request(
            friend_repo=SQLAlchemyFriendRepository(db),
            requester_id=REQUESTER,
            target_type="ai",
            target_id=AI_USER,
            message="想加你",
        )
        await db.commit()
        rows = (await db.execute(select(AgentEvent))).scalars().all()

    assert result["status"] == "pending"
    assert turns == []
    assert rows == []

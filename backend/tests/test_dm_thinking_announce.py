"""私信入队即广播思考态：入队与提示解耦，提示按代次写入活动状态。"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import app.ai.response_worker as response_worker
import app.database as database
from app.ai import activity_state
from app.chat import chat_api, dm_delivery
from app.chat import dm as dm_api
from app.services.agent_endpoint import events as endpoint_events


class _Queue:
    def __init__(self):
        self.items = []

    def put_nowait(self, item):
        self.items.append(item)


class _SessionCtx:
    async def __aenter__(self):
        return object()

    async def __aexit__(self, *exc):
        return False


def _patch_announce(monkeypatch, broadcasts, *, agent_state="active"):
    async def fake_broadcast(sid, message, exclude_user_id=None):
        broadcasts.append((sid, message))

    async def fake_resolve(db, sid, sender_id):
        return (SimpleNamespace(id=42), SimpleNamespace(
            id=70, user_id=42, state=agent_state, name="D老师", avatar_url=None))

    async def fake_active_endpoint(db, agent_id):
        return None

    monkeypatch.setattr(database, "async_session", lambda: _SessionCtx())
    monkeypatch.setattr(dm_api, "resolve_dm_ai_target", fake_resolve)
    monkeypatch.setattr(endpoint_events, "active_endpoint", fake_active_endpoint)
    monkeypatch.setattr(chat_api, "broadcast_to_dm", fake_broadcast)


def test_wake_dm_ai_enqueues_then_announces(monkeypatch):
    q = _Queue()
    monkeypatch.setattr(response_worker, "message_queue", q)
    calls = []

    async def fake_announce(session_id, sender_id, message_id):
        calls.append((session_id, sender_id, message_id))

    monkeypatch.setattr(dm_delivery, "announce_dm_thinking", fake_announce)

    async def run():
        assert dm_delivery.wake_dm_ai(
            "9_9", {"id": 7, "content": "hi"}, sender_id=1) is True
        await asyncio.sleep(0)

    asyncio.run(run())
    assert len(q.items) == 1
    assert q.items[0].kind == "dm" and q.items[0].message_id == 7
    assert calls == [("9_9", 1, 7)]


def test_wake_dm_ai_ignores_ai_sender(monkeypatch):
    q = _Queue()
    monkeypatch.setattr(response_worker, "message_queue", q)
    assert dm_delivery.wake_dm_ai(
        "9_9", {"id": 7, "content": "hi"}, sender_id=1, sender_type="ai") is False
    assert q.items == []


def test_announce_dm_thinking_writes_state_and_broadcasts(monkeypatch):
    session_id = "9_9-announce"
    key = f"dm:{session_id}"
    broadcasts = []
    _patch_announce(monkeypatch, broadcasts)
    try:
        asyncio.run(dm_delivery.announce_dm_thinking(session_id, 1, 55))
        entry = activity_state.entry_of(key, 42)
        assert entry is not None
        assert entry["state"] == "thinking"
        assert entry["generation"] == "queue:55"
        assert broadcasts == [(session_id, {
            "type": "ai_thinking",
            "conversation_type": "dm",
            "data": {
                "user_id": 42, "agent_id": 70, "agent_name": "D老师",
                "agent_avatar_url": None, "session_id": session_id,
                "trigger": "user",
            },
        })]
    finally:
        activity_state.clear(key, 42)


def test_announce_dm_thinking_skips_blocked_agent(monkeypatch):
    session_id = "9_9-blocked"
    key = f"dm:{session_id}"
    broadcasts = []
    _patch_announce(monkeypatch, broadcasts, agent_state="blocked")
    try:
        asyncio.run(dm_delivery.announce_dm_thinking(session_id, 1, 56))
        assert activity_state.entry_of(key, 42) is None
        assert broadcasts == []
    finally:
        activity_state.clear(key, 42)


def test_announce_skips_when_own_turn_already_started(monkeypatch):
    session_id = "9_9-own-turn"
    key = f"dm:{session_id}"
    broadcasts = []
    activity_state.begin(
        key, 42, name="D老师", state="thinking", generation="turn:55:abcd1234")
    _patch_announce(monkeypatch, broadcasts)
    try:
        asyncio.run(dm_delivery.announce_dm_thinking(session_id, 1, 55))
        entry = activity_state.entry_of(key, 42)
        assert entry is not None
        assert entry["generation"] == "turn:55:abcd1234"
        assert broadcasts == []
    finally:
        activity_state.clear(key, 42)


def test_announce_takes_over_state_during_older_turn(monkeypatch):
    session_id = "9_9-older-turn"
    key = f"dm:{session_id}"
    broadcasts = []
    activity_state.begin(
        key, 42, name="D老师", state="speaking", generation="turn:54:deadbeef")
    _patch_announce(monkeypatch, broadcasts)
    try:
        asyncio.run(dm_delivery.announce_dm_thinking(session_id, 1, 55))
        entry = activity_state.entry_of(key, 42)
        assert entry is not None
        assert entry["generation"] == "queue:55"
        assert entry["state"] == "thinking"
        assert len(broadcasts) == 1
    finally:
        activity_state.clear(key, 42)

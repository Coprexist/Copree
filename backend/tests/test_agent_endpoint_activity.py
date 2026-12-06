"""外驻活动状态回传：把「我在处理」变成平台前端看得见的状态。

守四件事：

- **归属**：只有这个 AI 真的在里面的会话才允许显示状态。不校验的话，任何一把外驻
  令牌都能让别人的群转圈——状态是写进会话的，越权的后果直接落在别人的界面上。
- **形状**：广播出去的事件必须与内置推理同形。前端按同一套字段认人认会话，多一个键
  少一个键都可能让它漏判，而漏判的表现是「什么都不显示」，最难查。
- **幂等**：心跳重复报只续期、不重播。每 10 秒闪一下「重新开始思考」比不显示还糟。
- **兜底**：没人续报就到点收尾、补一条结束广播。外驻是别的进程，崩了不会自己收尾。
"""
import asyncio

import httpx
import pytest
from sqlalchemy import text


async def _seed(*, in_group: bool = True) -> None:
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "users", "agents", "groups", "dm_sessions")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '主人', 'x', 'human', 'user', true), "
            "(2, '阿寻', 'x', 'ai', 'user', true)"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, user_id, name, state) VALUES "
            "(1, 1, 2, '阿寻', 'active')"
        ))
        await db.execute(text(
            "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode,"
            " include_ai_in_avatar, searchable, auto_approve_join, approve_invites,"
            " proxy_announcement, name_from_channel) VALUES "
            "(10, '茶馆', 'human', 1, 'default', true, false, true, false, true, false)"
        ))
        if in_group:
            await db.execute(text(
                "INSERT INTO group_members (group_id, member_type, member_id) "
                "VALUES (10, 'ai', 2)"
            ))
        await db.execute(text(
            "INSERT INTO dm_sessions (session_id, user1_id, user2_id) VALUES ('1_2', 1, 2)"
        ))
        await db.commit()


def _client() -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 1)),
        base_url="http://test",
    )


def _user_headers() -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": 1, "username": "主人", "role": "user"})}


async def _endpoint_headers(client: httpx.AsyncClient) -> dict:
    resp = await client.post(
        "/agents/1/endpoints", json={"name": "我的 DSH"}, headers=_user_headers(),
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture(autouse=True)
async def clean_activity():
    """活动状态是进程内全局：每个用例从空的开始，结束后把在飞的到期任务收掉。"""
    from app.ai import activity_state
    from app.services.agent_endpoint import activity as endpoint_activity

    activity_state._thinking_state.clear()
    yield
    activity_state._thinking_state.clear()
    tasks = list(endpoint_activity._expiry_tasks)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    endpoint_activity._expiry_tasks.clear()


@pytest.fixture
def broadcasts(monkeypatch) -> list:
    """接住广播，不往真的 ConnectionManager 里发。"""
    from app.chat import chat_api

    seen: list = []

    async def to_group(group_id, event, exclude_user_id=None):
        seen.append(("group", group_id, event))

    async def to_dm(session_id, event, exclude_user_id=None):
        seen.append(("dm", session_id, event))

    monkeypatch.setattr(chat_api, "broadcast_to_group", to_group)
    monkeypatch.setattr(chat_api, "broadcast_to_dm", to_dm)
    return seen


async def _report(client, headers, **body) -> httpx.Response:
    return await client.post("/agent-endpoint/activity", json=body, headers=headers)


async def test_thinking_then_idle_mirrors_the_builtin_shape(migrated_db, broadcasts):
    """思考中 → 轮结束：两次广播，形状与内置推理一致，状态进出内存。"""
    from app.ai import activity_state

    await _seed()
    async with _client() as client:
        headers = await _endpoint_headers(client)

        started = await _report(
            client, headers, frame_ref="group:10", state="thinking")
        assert started.status_code == 200, started.text
        assert started.json()["expires_in"] > 0
        assert set(activity_state.get("group:10")) == {2}

        kind, target, event = broadcasts[0]
        assert (kind, target) == ("group", 10)
        assert event["type"] == "ai_thinking"
        assert "conversation_type" not in event       # 与内置群聊事件同形
        assert event["data"] == {
            "user_id": 2, "agent_name": "阿寻", "agent_avatar_url": None,
            "trigger": "endpoint", "group_id": 10,
        }

        ended = await _report(
            client, headers, frame_ref="group:10", state="idle", reason="completed")
        assert ended.status_code == 200, ended.text
        assert ended.json()["reason"] == "completed"
        assert activity_state.get("group:10") == {}

        assert broadcasts[1][2]["type"] == "ai_thinking_end"


async def test_repeated_thinking_renews_without_rebroadcasting(migrated_db, broadcasts):
    """心跳续期只延期、不重播：同一条状态报两次，前端只该收到一条开始。"""
    await _seed()
    async with _client() as client:
        headers = await _endpoint_headers(client)
        first = await _report(client, headers, frame_ref="group:10", state="thinking")
        second = await _report(client, headers, frame_ref="group:10", state="thinking")

    assert first.status_code == second.status_code == 200
    assert [e[2]["type"] for e in broadcasts] == ["ai_thinking"]


async def test_typing_moves_the_indicator(migrated_db, broadcasts):
    """thinking → typing：同一轮里换状态，广播带 state，前端据此转成「正在输入」。"""
    from app.ai import activity_state

    await _seed()
    async with _client() as client:
        headers = await _endpoint_headers(client)
        await _report(client, headers, frame_ref="group:10", state="thinking")
        resp = await _report(client, headers, frame_ref="group:10", state="typing")

    assert resp.status_code == 200, resp.text
    assert broadcasts[-1][2]["type"] == "ai_typing"
    assert broadcasts[-1][2]["data"]["state"] == "typing"
    assert activity_state.get("group:10")[2]["state"] == "typing"


async def test_typing_without_thinking_still_starts_the_round(migrated_db, broadcasts):
    """运行时漏报 thinking 也要能用：typing 自己会开一条，不依赖前一条。"""
    from app.ai import activity_state

    await _seed()
    async with _client() as client:
        headers = await _endpoint_headers(client)
        resp = await _report(client, headers, frame_ref="group:10", state="typing")

    assert resp.status_code == 200, resp.text
    assert activity_state.get("group:10")[2]["state"] == "typing"
    assert [e[2]["type"] for e in broadcasts] == ["ai_typing"]


async def test_dm_frame_is_supported(migrated_db, broadcasts):
    """私信会话同样要能显示：dm 事件带 conversation_type，字段与内置私信一致。"""
    await _seed()
    async with _client() as client:
        headers = await _endpoint_headers(client)
        resp = await _report(client, headers, frame_ref="dm:1_2", state="thinking")

    assert resp.status_code == 200, resp.text
    kind, target, event = broadcasts[0]
    assert (kind, target) == ("dm", "1_2")
    assert event["conversation_type"] == "dm"
    assert event["data"]["session_id"] == "1_2"
    assert event["data"]["agent_id"] == 1


async def test_group_the_ai_is_not_in_is_rejected(migrated_db, broadcasts):
    """不在那个群就不能在那里显示状态——否则任何外驻令牌都能让别人的群转圈。"""
    await _seed(in_group=False)
    async with _client() as client:
        headers = await _endpoint_headers(client)
        resp = await _report(client, headers, frame_ref="group:10", state="thinking")

    assert resp.status_code == 400
    assert "不在该群" in resp.json()["detail"]
    assert broadcasts == []


async def test_bad_frame_ref_and_state_are_rejected(migrated_db, broadcasts):
    """形状错误报 400，取值错误报 422：一个是解析不出来，一个是解析出来了但不合法。"""
    await _seed()
    async with _client() as client:
        headers = await _endpoint_headers(client)
        bad_ref = await _report(client, headers, frame_ref="nonsense", state="thinking")
        bad_state = await _report(client, headers, frame_ref="group:10", state="sleepy")
        bad_reason = await _report(
            client, headers, frame_ref="group:10", state="thinking", reason="completed")

    assert bad_ref.status_code == 400
    assert bad_state.status_code == 422
    assert bad_reason.status_code == 422
    assert broadcasts == []


async def test_missing_token_is_unauthorized(migrated_db):
    """认证失败发生在进业务之前：401，不是 422，也不是一次静默成功。"""
    await _seed()
    async with _client() as client:
        resp = await client.post(
            "/agent-endpoint/activity",
            json={"frame_ref": "group:10", "state": "thinking"},
        )
    assert resp.status_code == 401


async def test_heartbeat_renewal_actually_pushes_the_deadline(
    migrated_db, broadcasts, monkeypatch,
):
    """续报必须真的把收尾往后推。

    这是「思考中断断续续」的根因：过期任务按 begin 那刻算出的 30 秒睡一次，续报只改了
    过期时刻、它不看，于是每 30 秒强制收尾一次——界面就闪一次。这里把 TTL 缩到 0.12 秒、
    每 0.06 秒续一次：跨过两个 TTL 周期都不该出现收尾广播，停手之后才收。
    """
    from app.ai import activity_state
    from app.services.agent_endpoint import activity as endpoint_activity

    monkeypatch.setattr(endpoint_activity, "ACTIVITY_TTL_SECONDS", 0.12)
    await _seed()
    async with _client() as client:
        headers = await _endpoint_headers(client)
        assert (await _report(
            client, headers, frame_ref="group:10", state="thinking")).status_code == 200

        for _ in range(5):
            await asyncio.sleep(0.06)
            resp = await _report(client, headers, frame_ref="group:10", state="thinking")
            assert resp.status_code == 200
        assert activity_state.get("group:10") != {}
        assert [e[2]["type"] for e in broadcasts] == ["ai_thinking"], (
            f"续期期间不该出现收尾广播：{[e[2]['type'] for e in broadcasts]}")

        # 停手之后：超过一个 TTL 才该收尾
        await asyncio.sleep(0.3)
        assert activity_state.get("group:10") == {}
        assert [e[2]["type"] for e in broadcasts] == ["ai_thinking", "ai_thinking_end"]


async def test_ttl_expiry_clears_state_and_broadcasts_end(
    migrated_db, broadcasts, monkeypatch,
):
    """没人续报就到点收尾：状态清掉，并且补一条结束广播。

    补广播这一步是重点——只清内存的话，已经连着的页面永远收不到「结束了」，
    转圈会一直转下去，直到用户手动刷新。
    """
    from app.ai import activity_state
    from app.services.agent_endpoint import activity as endpoint_activity

    monkeypatch.setattr(endpoint_activity, "ACTIVITY_TTL_SECONDS", 0.05)
    await _seed()
    async with _client() as client:
        headers = await _endpoint_headers(client)
        resp = await _report(client, headers, frame_ref="group:10", state="thinking")
        assert resp.status_code == 200
        assert activity_state.get("group:10")

        await asyncio.sleep(0.2)

    assert activity_state.get("group:10") == {}
    types = [e[2]["type"] for e in broadcasts]
    assert types == ["ai_thinking", "ai_thinking_end"]

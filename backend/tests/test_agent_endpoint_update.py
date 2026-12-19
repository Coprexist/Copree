"""外驻配置修改：名称、作用群与工具范围。

修改操作不改变令牌本身：令牌哈希与展示前缀保持不变，已连接的运行时不需要重新配置。
已撤销的外驻是历史记录，修改返回 409；越权、跨 AI 与非法字段都在路由层拒绝。
"""
import httpx
from sqlalchemy import text


async def _seed() -> None:
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "users", "agents", "groups")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '主人', 'x', 'human', 'user', true), "
            "(2, '阿寻', 'x', 'ai', 'user', true), "
            "(3, '别人', 'x', 'human', 'user', true), "
            "(4, '第二只', 'x', 'ai', 'user', true)"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, user_id, name, state) VALUES "
            "(1, 1, 2, '阿寻', 'active'), "
            "(2, 1, 4, '第二只', 'active')"
        ))
        await db.commit()


async def _insert_group(db, group_id: int, name: str) -> None:
    """插一个最小群；模型里带 Python default 的 NOT NULL 列裸 SQL 不会自动补。"""
    await db.execute(text(
        "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode,"
        " include_ai_in_avatar, searchable, auto_approve_join, approve_invites,"
        " proxy_announcement, name_from_channel) VALUES "
        "(:id, :name, 'human', 1, 'default', true, false, true, false, true, false)"
    ), {"id": group_id, "name": name})


def _client() -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 1)),
        base_url="http://test",
    )


def _headers(user_id: int = 1, username: str = "主人") -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": user_id, "username": username, "role": "user"})}


async def _create_endpoint(
    client: httpx.AsyncClient,
    *,
    agent_id: int = 1,
    name: str = "我的 DSH",
    scope_group_id: int | None = None,
) -> dict:
    body = {"name": name, "tool_scope": "all"}
    if scope_group_id is not None:
        body["scope_group_id"] = scope_group_id
    resp = await client.post(
        f"/agents/{agent_id}/endpoints", json=body, headers=_headers())
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_update_changes_name_scope_and_tool_scope(migrated_db):
    """一次修改可同时更新三项配置，令牌保持有效且明文不再返回。"""
    await _seed()
    from app.database import async_session

    async with async_session() as db:
        await _insert_group(db, 10, "一群")
        await _insert_group(db, 11, "二群")
        await db.execute(text(
            "INSERT INTO group_members (group_id, member_type, member_id) VALUES "
            "(10, 'ai', 2), (11, 'ai', 2)"
        ))
        await db.commit()

    async with _client() as client:
        created = await _create_endpoint(client, scope_group_id=10)
        resp = await client.patch(
            f"/agents/1/endpoints/{created['id']}",
            json={"name": " 我的新 DSH ", "scope_group_id": 11, "tool_scope": "minimal"},
            headers=_headers(),
        )
        assert resp.status_code == 200, resp.text
        updated = resp.json()
        assert updated["name"] == "我的新 DSH"
        assert updated["scope_group_id"] == 11
        assert updated["scope_group_name"] == "二群"
        assert updated["tool_scope"] == "minimal"
        assert updated["token_prefix"] == created["token_prefix"]
        assert "token" not in updated

        listed = await client.get("/agents/1/endpoints", headers=_headers())
        row = listed.json()["endpoints"][0]
        assert row["name"] == "我的新 DSH"
        assert row["scope_group_name"] == "二群"
        assert row["tool_scope"] == "minimal"

        # 修改配置不换令牌：旧明文仍能通过 MCP 握手
        auth = {"Authorization": f"Bearer {created['token']}"}
        ping = await client.post("/agent-endpoint/mcp", headers=auth, json={
            "jsonrpc": "2.0", "id": 1, "method": "ping"})
        assert ping.status_code == 200, ping.text


async def test_update_can_clear_scope_group(migrated_db):
    """作用群传 null 即取消绑定；其余字段保持原值。"""
    await _seed()
    async with _client() as client:
        created = await _create_endpoint(client)  # 初始为不绑定
        resp = await client.patch(
            f"/agents/1/endpoints/{created['id']}",
            json={"scope_group_id": None},
            headers=_headers(),
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["scope_group_id"] is None
        assert body["scope_group_name"] is None
        assert body["name"] == "我的 DSH"
        assert body["tool_scope"] == "all"


async def test_update_rejects_group_the_ai_is_not_in(migrated_db):
    await _seed()
    from app.database import async_session

    async with async_session() as db:
        await _insert_group(db, 12, "别人家")
        await db.commit()

    async with _client() as client:
        created = await _create_endpoint(client)
        resp = await client.patch(
            f"/agents/1/endpoints/{created['id']}",
            json={"scope_group_id": 12},
            headers=_headers(),
        )
        assert resp.status_code == 400, resp.text

        listed = await client.get("/agents/1/endpoints", headers=_headers())
        assert listed.json()["endpoints"][0]["scope_group_id"] is None


async def test_update_rejects_unknown_group(migrated_db):
    await _seed()
    async with _client() as client:
        created = await _create_endpoint(client)
        resp = await client.patch(
            f"/agents/1/endpoints/{created['id']}",
            json={"scope_group_id": 999},
            headers=_headers(),
        )
        assert resp.status_code == 404, resp.text


async def test_update_rejects_invalid_fields(migrated_db):
    await _seed()
    async with _client() as client:
        created = await _create_endpoint(client)
        url = f"/agents/1/endpoints/{created['id']}"
        cases = [
            ({}, "空请求体"),
            ({"name": ""}, "空名称"),
            ({"name": "   "}, "纯空白名称"),
            ({"name": None}, "null 名称"),
            ({"tool_scope": "bogus"}, "非法工具范围"),
            ({"tool_scope": None}, "null 工具范围"),
            ({"unknown": "x"}, "未知字段"),
        ]
        for payload, label in cases:
            resp = await client.patch(url, json=payload, headers=_headers())
            assert resp.status_code == 422, f"{label}: {resp.status_code} {resp.text}"


async def test_update_rejects_revoked_endpoint(migrated_db):
    await _seed()
    async with _client() as client:
        created = await _create_endpoint(client)
        deleted = await client.delete(
            f"/agents/1/endpoints/{created['id']}", headers=_headers())
        assert deleted.status_code == 200, deleted.text

        resp = await client.patch(
            f"/agents/1/endpoints/{created['id']}",
            json={"name": "改不了"},
            headers=_headers(),
        )
        assert resp.status_code == 409, resp.text
        assert "已撤销" in resp.text


async def test_update_requires_owner(migrated_db):
    await _seed()
    async with _client() as client:
        created = await _create_endpoint(client)
        resp = await client.patch(
            f"/agents/1/endpoints/{created['id']}",
            json={"name": "越权"},
            headers=_headers(3, "别人"),
        )
        assert resp.status_code == 403, resp.text


async def test_update_is_scoped_to_agent(migrated_db):
    """endpoint_id 必须属于路径里的 AI：跨 AI 修改与不存在都回 404。"""
    await _seed()
    async with _client() as client:
        first = await _create_endpoint(client)
        second = await _create_endpoint(client, agent_id=2, name="第二只的外驻")

        cross = await client.patch(
            f"/agents/1/endpoints/{second['id']}",
            json={"name": "跨 AI"},
            headers=_headers(),
        )
        assert cross.status_code == 404, cross.text

        missing = await client.patch(
            "/agents/1/endpoints/999999",
            json={"name": "不存在"},
            headers=_headers(),
        )
        assert missing.status_code == 404, missing.text

        # 第二只的外驻没有被改到
        listed = await client.get("/agents/2/endpoints", headers=_headers())
        assert listed.json()["endpoints"][0]["name"] == "第二只的外驻"
        assert first["name"] == "我的 DSH"


async def test_create_rejects_blank_name(migrated_db):
    """创建与修改共用名称口径：纯空白名称不能创建。"""
    await _seed()
    async with _client() as client:
        resp = await client.post(
            "/agents/1/endpoints",
            json={"name": "   "},
            headers=_headers(),
        )
        assert resp.status_code == 422, resp.text

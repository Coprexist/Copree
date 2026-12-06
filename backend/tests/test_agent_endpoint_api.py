"""外部 AI 接入点：从发令牌到一次工具面的往返。

守的核心不是"MCP 能跑"，而是**同一条准入**：接入点看到的工具必须是平台内同一个 AI
看到的同一批（名字、顺序、参数都一致）。路由层若另拼一份名单，就会出现"外面能调、
里面调不了"或反过来的分叉。

另外守两条安全性质：
- 令牌明文只出现一次，列表里只有前缀；
- 撤销即失效，且鉴权失败发生在进协议之前（401，不是 JSON-RPC 错误）。
"""
import httpx
from sqlalchemy import select, text


async def _seed() -> None:
    from app.database import async_session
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


async def _create_endpoint(client: httpx.AsyncClient) -> tuple[dict, dict]:
    resp = await client.post(
        "/agents/1/endpoints",
        json={"name": "我的 DSH"},
        headers=_user_headers(),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return body, {"Authorization": f"Bearer {body['token']}"}


async def _insert_group(db, group_id: int, name: str) -> None:
    """插一个最小群。

    模型里那些带 Python default 的 NOT NULL 列（avatar_mode 等）裸 SQL 不会替你填，
    建群只有 ORM 路径时才自动补——测试里显式写出来，别让"默认值"变成隐藏前提。
    """
    await db.execute(text(
        "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode,"
        " include_ai_in_avatar, searchable, auto_approve_join, approve_invites,"
        " proxy_announcement, name_from_channel) VALUES "
        "(:id, :name, 'human', 1, 'default', true, false, true, false, true, false)"
    ), {"id": group_id, "name": name})


def _rpc(method: str, params: dict | None = None, *, rid: int = 1) -> dict:
    body = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params is not None:
        body["params"] = params
    return body


async def test_second_endpoint_is_rejected_until_the_first_is_revoked(migrated_db):
    """一个 AI 同一时刻只有一个生效外驻：谁在跑它必须唯一。

    两条生效授权意味着两个运行时同时驱动同一只 AI（事件账本没有 ack，两边都会取到
    同一批事件、各跑一遍）。应用层的 409 是可读的那半，正确性由条件唯一索引兜底。
    """
    await _seed()
    async with _client() as client:
        created, _ = await _create_endpoint(client)

        resp = await client.post(
            "/agents/1/endpoints",
            json={"name": "另一个运行时"},
            headers=_user_headers(),
        )
        assert resp.status_code == 409, resp.text

        # 撤销后可以换新的：历史行留着，生效的永远只有一条
        resp = await client.delete(
            f"/agents/1/endpoints/{created['id']}", headers=_user_headers(),
        )
        assert resp.status_code == 200, resp.text
        again, _ = await _create_endpoint(client)
        assert again["id"] != created["id"]

async def test_token_is_shown_once_and_only_the_prefix_is_listed(migrated_db):
    await _seed()
    async with _client() as client:
        created, _ = await _create_endpoint(client)
        assert created["token"].startswith("cpe_")

        listed = await client.get("/agents/1/endpoints", headers=_user_headers())
        assert listed.status_code == 200
        row = listed.json()["endpoints"][0]
        assert "token" not in row
        assert row["token_prefix"] == created["token"][:12]


async def test_mcp_tools_list_matches_platform_admission(migrated_db):
    await _seed()
    async with _client() as client:
        _, auth = await _create_endpoint(client)

        init = await client.post("/agent-endpoint/mcp", headers=auth, json=_rpc(
            "initialize",
            {"protocolVersion": "2025-11-25", "capabilities": {},
             "clientInfo": {"name": "test", "version": "0"}},
        ))
        assert init.status_code == 200
        assert init.json()["result"]["protocolVersion"] == "2025-11-25"

        listed = await client.post(
            "/agent-endpoint/mcp", headers=auth, json=_rpc("tools/list", rid=2))
        tools = listed.json()["result"]["tools"]
        assert tools[0]["name"] == "fetch_events", "取事件是协议工具，排在最前"
        assert all("inputSchema" in t and "function" not in t for t in tools)

        from app.database import async_session
        from app.models.agent_endpoint import AgentEndpoint
        from app.services.agent_endpoint import service

        async with async_session() as db:
            row = (await db.execute(select(AgentEndpoint))).scalars().first()
            expected = await service.allowed_specs(db, row)
        assert [t["name"] for t in tools[1:]] == [spec.name for spec in expected]


async def test_tools_call_returns_structured_and_text_content(migrated_db, monkeypatch):
    await _seed()
    from app.services.agent_endpoint import service as endpoint_service

    async def fake_execute(db, endpoint, tool_name, arguments):
        return {"ok": True, "tool": tool_name, "echo": arguments}

    monkeypatch.setattr(endpoint_service, "execute_tool", fake_execute)

    async with _client() as client:
        _, auth = await _create_endpoint(client)
        resp = await client.post("/agent-endpoint/mcp", headers=auth, json=_rpc(
            "tools/call",
            {"name": "send_gm", "arguments": {"content": "早"}},
            rid=3,
        ))
        result = resp.json()["result"]
        assert result["isError"] is False
        assert result["structuredContent"]["echo"] == {"content": "早"}
        assert result["content"][0]["type"] == "text"


async def test_tool_outside_admission_is_an_is_error(migrated_db):
    """不存在的工具走工具业务错误，不是协议错误：客户端要能把它回填给模型。"""
    await _seed()
    async with _client() as client:
        _, auth = await _create_endpoint(client)
        resp = await client.post("/agent-endpoint/mcp", headers=auth, json=_rpc(
            "tools/call",
            {"name": "definitely_not_a_tool", "arguments": {}},
            rid=4,
        ))
        result = resp.json()["result"]
        assert result["isError"] is True
        assert "不在当前可用范围内" in result["content"][0]["text"]


async def test_fetch_events_is_the_first_tool_and_takes_a_cursor(migrated_db):
    """取事件是协议工具：排在工具表最前，且不经过平台工具准入。"""
    await _seed()
    async with _client() as client:
        _, auth = await _create_endpoint(client)
        listed = await client.post(
            "/agent-endpoint/mcp", headers=auth, json=_rpc("tools/list", rid=2))
        tools = listed.json()["result"]["tools"]
        assert tools[0]["name"] == "fetch_events"

        from app.database import async_session
        from app.services.agent_endpoint import events
        from app.services.inbound.event import InboundEvent

        async with async_session() as db:
            await events.publish(db, InboundEvent.message(
                group_id=10, message_id=5, content="早",
            ), agent_id=1)
            await db.commit()

        call = await client.post("/agent-endpoint/mcp", headers=auth, json=_rpc(
            "tools/call",
            {"name": "fetch_events", "arguments": {"after": 0}},
            rid=5,
        ))
        result = call.json()["result"]
        assert result["isError"] is False
        payload = result["structuredContent"]
        assert payload["events"][0]["content"] == "早"
        assert payload["next_cursor"] == payload["events"][0]["seq"]


async def test_revoked_token_is_rejected_before_the_protocol(migrated_db):
    await _seed()
    async with _client() as client:
        created, auth = await _create_endpoint(client)
        revoked = await client.delete(
            f"/agents/1/endpoints/{created['id']}", headers=_user_headers())
        assert revoked.status_code == 200
        assert revoked.json() == {"revoked": True}

        resp = await client.post(
            "/agent-endpoint/mcp", headers=auth, json=_rpc("tools/list"))
        assert resp.status_code == 401


async def test_invalid_token_is_rejected(migrated_db):
    await _seed()
    async with _client() as client:
        resp = await client.post(
            "/agent-endpoint/mcp",
            headers={"Authorization": "Bearer cpe_wrong"},
            json=_rpc("tools/list"),
        )
        assert resp.status_code == 401


async def test_unknown_method_is_a_jsonrpc_error(migrated_db):
    await _seed()
    async with _client() as client:
        _, auth = await _create_endpoint(client)
        resp = await client.post(
            "/agent-endpoint/mcp", headers=auth, json=_rpc("tools/delete", rid=9))
        error = resp.json()["error"]
        assert error["code"] == -32601


async def test_scope_groups_only_lists_groups_the_ai_joined(migrated_db):
    """创建弹窗里的群下拉只能出现这个 AI 真在的群。

    判定口径在服务端（GroupMember.member_id = agent.user_id）；前端不再拉一次
    「用户所在群」——那会列出这个 AI 根本不在的群，用户选了只换来一次创建失败。
    """
    await _seed()
    from app.database import async_session

    async with async_session() as db:
        await _insert_group(db, 10, "它在的群")
        await _insert_group(db, 11, "它不在的群")
        await db.execute(text(
            "INSERT INTO group_members (group_id, member_type, member_id) VALUES "
            "(10, 'ai', 2)"
        ))
        await db.commit()

    async with _client() as client:
        await _create_endpoint(client)
        resp = await client.get("/agents/1/endpoints", headers=_user_headers())
        assert [group["name"] for group in resp.json()["groups"]] == ["它在的群"]


async def test_cannot_bind_a_group_the_ai_is_not_in(migrated_db):
    """绑定一个 AI 不在的群直接 400：与其建出来之后每次都失败，不如当场拒。"""
    await _seed()
    from app.database import async_session

    async with async_session() as db:
        await _insert_group(db, 12, "别人家")
        await db.commit()

    async with _client() as client:
        resp = await client.post(
            "/agents/1/endpoints",
            json={"name": "越权的", "scope_group_id": 12},
            headers=_user_headers(),
        )
        assert resp.status_code == 400


async def test_notification_gets_no_jsonrpc_body(migrated_db):
    await _seed()
    async with _client() as client:
        _, auth = await _create_endpoint(client)
        resp = await client.post("/agent-endpoint/mcp", headers=auth, json={
            "jsonrpc": "2.0", "method": "notifications/initialized"})
        assert resp.status_code == 202
        assert resp.content == b""

"""令牌列表与撤销：两类混排、keyset 翻页、撤销要票据并断长连接。

守的性质：

1. 两类令牌读成同一种形状（前端只认 `type`，不再按来源分叉）；
2. 翻页按排序键走，不像 offset 那样在「刚建了一把」时重复出同一条；
3. 撤销必须带确认票据，且只能撤自己名下的；
4. 撤销外驻令牌会主动关掉响铃长连接——不关的话界面那句「正在运行的外驻会断开」是假的。
"""
import httpx
from sqlalchemy import text

_ENDPOINT_ACTIVE = 11
_ENDPOINT_REVOKED = 12
_USER_TOKEN = 21


async def _seed() -> None:
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "users", "agents", "agent_endpoints", "user_tokens")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '主人', :pw, 'human', 'user', true), "
            "(2, '阿寻', 'x', 'ai', 'user', true), "
            "(3, '别人', 'x', 'human', 'user', true)"
        ), {"pw": _hash("correct-horse")})
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, user_id, name, state) VALUES "
            "(1, 1, 2, '阿寻', 'active'), "
            "(3, 3, 3, '别人的 AI', 'active')"
        ))
        # 三把令牌，created_at 拉开：列表必须按它倒序
        await db.execute(text(
            "INSERT INTO agent_endpoints "
            "(id, agent_id, name, token_hash, token_prefix, created_at) VALUES "
            "(11, 1, '栖木', 'h11', 'cpe_aaaa1111', '2026-12-01 10:00:00')"
        ))
        await db.execute(text(
            "INSERT INTO agent_endpoints "
            "(id, agent_id, name, token_hash, token_prefix, created_at, revoked_at) VALUES "
            "(12, 1, '旧外驻', 'h12', 'cpe_bbbb2222', '2026-12-02 10:00:00', '2026-12-03 10:00:00')"
        ))
        await db.execute(text(
            "INSERT INTO agent_endpoints "
            "(id, agent_id, name, token_hash, token_prefix, created_at) VALUES "
            "(13, 3, '别人的外驻', 'h13', 'cpe_cccc3333', '2026-12-05 10:00:00')"
        ))
        await db.execute(text(
            "INSERT INTO user_tokens "
            "(id, user_id, name, token_hash, token_prefix, scopes, created_at) VALUES "
            "(21, 1, 'CI 脚本', 'h21', 'cpt_dddd4444', '[\"profile:read\"]'::jsonb, '2026-12-04 10:00:00')"
        ))
        await db.commit()


def _hash(password: str) -> str:
    from app.utils.auth import hash_password

    return hash_password(password)


def _client() -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 1)),
        base_url="http://test",
    )


def _login_headers(user_id: int = 1, name: str = "主人") -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": user_id, "username": name, "role": "user"})}


def _reset_limits(*keys: str) -> None:
    from app.routers import access_tokens as tokens

    for key in keys or ("1",):
        tokens._REAUTH_WINDOW.clear(key)
        tokens._REAUTH_FAILURES.clear(key)


async def _ticket(client: httpx.AsyncClient, user_id: int = 1, name: str = "主人") -> str:
    resp = await client.post(
        "/tokens/reauth",
        json={"password": "correct-horse", "purpose": "token_write"},
        headers=_login_headers(user_id, name),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["confirm_ticket"]


async def test_list_mixes_both_kinds_in_created_desc_order(migrated_db):
    await _seed()
    async with _client() as client:
        resp = await client.get("/tokens", headers=_login_headers())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # 只看自己的：别人的外驻（id=13）不该出现
    assert [item["id"] for item in body["tokens"]] == [_USER_TOKEN, _ENDPOINT_REVOKED, _ENDPOINT_ACTIVE]
    assert [item["type"] for item in body["tokens"]] == ["user", "endpoint", "endpoint"]
    assert body["tokens"][0]["scopes"] == ["profile:read"]
    # 外驻没有 scope 列表：显式 null，界面显示「协议族固定」
    assert body["tokens"][1]["scopes"] is None
    assert body["tokens"][1]["status"] == "revoked"
    assert body["tokens"][2]["status"] == "active"
    assert body["next_cursor"] is None


async def test_list_filters_by_type_and_status(migrated_db):
    await _seed()
    async with _client() as client:
        only_user = await client.get("/tokens?type=user", headers=_login_headers())
        revoked = await client.get("/tokens?status=revoked", headers=_login_headers())
    assert [item["id"] for item in only_user.json()["tokens"]] == [_USER_TOKEN]
    assert [item["id"] for item in revoked.json()["tokens"]] == [_ENDPOINT_REVOKED]


async def test_cursor_pages_without_duplicates(migrated_db):
    await _seed()
    async with _client() as client:
        first = await client.get("/tokens?limit=2", headers=_login_headers())
        cursor = first.json()["next_cursor"]
        assert cursor, first.text
        second = await client.get(f"/tokens?limit=2&cursor={cursor}", headers=_login_headers())
    ids = [item["id"] for item in first.json()["tokens"]] + [
        item["id"] for item in second.json()["tokens"]]
    assert ids == [_USER_TOKEN, _ENDPOINT_REVOKED, _ENDPOINT_ACTIVE]
    assert len(ids) == len(set(ids))
    assert second.json()["next_cursor"] is None


async def test_tampered_cursor_is_rejected(migrated_db):
    await _seed()
    async with _client() as client:
        first = await client.get("/tokens?limit=1", headers=_login_headers())
        cursor = first.json()["next_cursor"]
        tampered = ("A" if cursor[0] != "A" else "B") + cursor[1:]
        resp = await client.get(f"/tokens?cursor={tampered}", headers=_login_headers())
    assert resp.status_code == 422, resp.text


async def test_revoke_requires_confirm_ticket(migrated_db):
    await _seed()
    async with _client() as client:
        resp = await client.delete(f"/tokens/endpoint/{_ENDPOINT_ACTIVE}", headers=_login_headers())
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"]["code"] == "confirm_required"


async def test_revoke_is_idempotent_and_soft(migrated_db):
    await _seed()
    _reset_limits()
    async with _client() as client:
        ticket = await _ticket(client)
        headers = {**_login_headers(), "X-Confirm-Ticket": ticket}
        first = await client.delete(f"/tokens/endpoint/{_ENDPOINT_ACTIVE}", headers=headers)
        again = await client.delete(f"/tokens/endpoint/{_ENDPOINT_ACTIVE}", headers=headers)
        listing = await client.get("/tokens?type=endpoint", headers=_login_headers())
    assert first.status_code == 200, first.text
    assert again.status_code == 200, again.text
    revoked = {item["id"]: item for item in listing.json()["tokens"]}
    # 软撤销：行还在、状态变了
    assert revoked[_ENDPOINT_ACTIVE]["status"] == "revoked"
    assert revoked[_ENDPOINT_ACTIVE]["revoked_at"] is not None


async def test_revoke_closes_ring_connections(migrated_db):
    await _seed()
    _reset_limits()
    from app.services.agent_endpoint.connections import endpoint_connections

    class _FakeSocket:
        def __init__(self) -> None:
            self.closed: tuple[int, str] | None = None

        async def close(self, code: int = 1000, reason: str = "") -> None:
            self.closed = (code, reason)

    socket = _FakeSocket()
    await endpoint_connections.add(_ENDPOINT_ACTIVE, socket)
    try:
        async with _client() as client:
            ticket = await _ticket(client)
            resp = await client.delete(
                f"/tokens/endpoint/{_ENDPOINT_ACTIVE}",
                headers={**_login_headers(), "X-Confirm-Ticket": ticket},
            )
        assert resp.status_code == 200, resp.text
        assert resp.json()["connections_closed"] == 1
        assert socket.closed is not None and socket.closed[0] == 4401
    finally:
        await endpoint_connections.close(_ENDPOINT_ACTIVE)


async def test_cannot_revoke_someone_elses_endpoint(migrated_db):
    await _seed()
    _reset_limits()
    async with _client() as client:
        ticket = await _ticket(client)
        resp = await client.delete(
            "/tokens/endpoint/13",        # 属于 user 3
            headers={**_login_headers(), "X-Confirm-Ticket": ticket},
        )
    assert resp.status_code == 404, resp.text

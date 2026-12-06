"""确认票据：把「刚验过密码」换成 5 分钟写权限，但绝不能换来登录态。

守四条性质：

1. 票据不是登录态——拿它调任何走 get_current_user 的接口都 401；
2. 用途不能跨用——token_write 的票换不了设备码确认；
3. 密码错与用户不存在回同一个响应，不给人枚举账号的探针；
4. 连点有频率闸，连错有锁定。

为什么单测这些而不是只测「reauth 能返回 200」：这张票一旦被误当成登录态，
或者跨用途可用，前面所有「写操作要二次确认」的设计就全空了。
"""
import httpx
from sqlalchemy import text


async def _seed() -> None:
    from app.database import async_session
    from db_reset import clear
    from app.utils.auth import hash_password

    async with async_session() as db:
        await clear(db, "users", "agents", "groups")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(:id, :name, :pw, 'human', 'admin', true)"
        ), {"id": 1, "name": "主人", "pw": hash_password("correct-horse")})
        await db.commit()


def _client() -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 1)),
        base_url="http://test",
    )


def _login_headers(user_id: int = 1, name: str = "主人") -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": user_id, "username": name, "role": "admin"})}


def _reset_limits(*keys: str) -> None:
    """限速是模块级状态：不清会串到别的测试里。"""
    from app.routers import access_tokens as tokens

    for key in keys or ("1",):
        tokens._REAUTH_WINDOW.clear(key)
        tokens._REAUTH_FAILURES.clear(key)


async def test_reauth_returns_a_short_lived_ticket(migrated_db):
    await _seed()
    _reset_limits()
    async with _client() as client:
        resp = await client.post(
            "/tokens/reauth",
            json={"password": "correct-horse", "purpose": "token_write"},
            headers=_login_headers(),
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["expires_in"] == 300
    assert body["confirm_ticket"].startswith("ey")      # JWT 的三段式


async def test_confirm_ticket_is_not_a_login_token(migrated_db):
    """票据被拿去当登录态用必须 401——否则 5 分钟的写权限就放大成全站权限。"""
    await _seed()
    _reset_limits()
    async with _client() as client:
        ticket = (await client.post(
            "/tokens/reauth",
            json={"password": "correct-horse", "purpose": "token_write"},
            headers=_login_headers(),
        )).json()["confirm_ticket"]
        resp = await client.post(
            "/tokens/reauth",
            json={"password": "correct-horse", "purpose": "token_write"},
            headers={"Authorization": "Bearer " + ticket},
        )
    assert resp.status_code == 401, resp.text
    assert "确认票据" in resp.json()["detail"]


def test_ticket_purpose_cannot_cross_use():
    from app.services.access_tokens import confirm
    from app.utils.auth import create_access_token

    ticket = confirm.issue(user_id=1, purpose="token_write")
    assert confirm.read(ticket, purpose="token_write") == 1
    assert confirm.read(ticket, purpose="device_approve") is None
    assert confirm.read(None, purpose="token_write") is None
    # 登录态 JWT 也不是确认票据：typ 不同
    login = create_access_token({"user_id": 1, "username": "主人", "role": "user"})
    assert confirm.read(login, purpose="token_write") is None


async def test_wrong_password_and_missing_user_are_indistinguishable(migrated_db):
    await _seed()
    _reset_limits("1", "999")
    async with _client() as client:
        wrong = await client.post(
            "/tokens/reauth",
            json={"password": "nope", "purpose": "token_write"},
            headers=_login_headers(),
        )
        missing = await client.post(
            "/tokens/reauth",
            json={"password": "nope", "purpose": "token_write"},
            headers=_login_headers(user_id=999, name="不存在"),
        )
    _reset_limits("1", "999")
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json()["detail"] == missing.json()["detail"]


async def test_reauth_is_rate_limited(migrated_db):
    """连点第 6 次就该被挡：5 次/分钟的窗口是「换票」这个动作的频率上限。"""
    await _seed()
    _reset_limits()
    codes = []
    async with _client() as client:
        for _ in range(6):
            resp = await client.post(
                "/tokens/reauth",
                json={"password": "correct-horse", "purpose": "token_write"},
                headers=_login_headers(),
            )
            codes.append(resp.status_code)
    _reset_limits()
    assert codes[:5] == [200] * 5, codes
    assert codes[5] == 429, codes

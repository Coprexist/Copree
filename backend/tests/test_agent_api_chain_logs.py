"""API 链路接口的日志入口权限。

`logs_available` 决定请求链路按钮是否出现：
- AI 主人始终可查看；
- 管理员始终为 true（前端跳控制台日志页）；
- 其他用户沿用 per-AI 开关与全局默认开关。
"""
import httpx
from sqlalchemy import text

OWNER, COLLAB, ADMIN, AI_USER, AGENT = 1, 2, 3, 120, 49


async def _seed(db):
    from db_reset import clear

    await clear(db, "agent_collaborators", "agents", "users")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
        "(1, '主人', 'x', 'human', 'user', true), "
        "(2, '合作者', 'x', 'human', 'user', true), "
        "(3, '管理员', 'x', 'human', 'admin', true), "
        "(120, 'AI账号', 'x', 'ai', 'user', true)"
    ))
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, user_id, name, state, discoverable, user_can_view_logs) VALUES "
        "(:agent, :owner, :ai_user, '测试 AI', 'active', true, true)"
    ), {"agent": AGENT, "owner": OWNER, "ai_user": AI_USER})
    await db.execute(text(
        "INSERT INTO agent_collaborators (agent_id, user_id, can_edit, can_delete, can_manage_collaborators) "
        "VALUES (:agent, :collab, true, false, false)"
    ), {"agent": AGENT, "collab": COLLAB})
    await db.commit()


def _client() -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 1)),
        base_url="http://test",
    )


def _headers(user_id: int, role: str = "user") -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": user_id, "username": f"u{user_id}", "role": role}
    )}


async def test_api_chain_reports_log_access_for_owner_collaborator_and_admin(migrated_db):
    from app.database import async_session

    async with async_session() as db:
        await _seed(db)

    async with _client() as client:
        owner = await client.get(f"/agents/{AGENT}/api-chain", headers=_headers(OWNER))
        assert owner.status_code == 200, owner.text
        assert owner.json().get("logs_available") is True

        admin = await client.get(f"/agents/{AGENT}/api-chain", headers=_headers(ADMIN, "admin"))
        assert admin.status_code == 200, admin.text
        assert admin.json().get("logs_available") is True

        allowed = await client.get(f"/agents/{AGENT}/api-chain", headers=_headers(COLLAB))
        assert allowed.status_code == 200, allowed.text
        assert allowed.json().get("logs_available") is True

        async with async_session() as db:
            await db.execute(text(
                "UPDATE agents SET user_can_view_logs = false WHERE id = :agent"
            ), {"agent": AGENT})
            await db.commit()

        denied = await client.get(f"/agents/{AGENT}/api-chain", headers=_headers(COLLAB))
        assert denied.status_code == 200, denied.text
        assert denied.json().get("logs_available") is False

        owner_still = await client.get(f"/agents/{AGENT}/api-chain", headers=_headers(OWNER))
        assert owner_still.status_code == 200, owner_still.text
        assert owner_still.json().get("logs_available") is True

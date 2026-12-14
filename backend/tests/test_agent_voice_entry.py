"""私聊页的通话入口：按 AI 的虚拟账号 id 换算成 AI，并告诉界面「现在能不能通话」。

守三件事：

1. 路径不被 /{agent_id} 抢走（by-user 必须先注册），返回的是 agents.id 而不是 users.id；
2. 总开关关着时 ready=false，并给出可读原因——界面据此不画入口；
3. 非 AI 账号一律 404，不猜。
"""
import httpx
import pytest
from sqlalchemy import text


async def _seed() -> None:
    from app.database import async_session
    from db_reset import clear
    from app.utils.credential_payload import encrypt_credentials

    async with async_session() as db:
        await clear(db, "users", "agents", "user_api_providers", "user_api_profiles",
                    "agent_voice_configs")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(0, '系统', '!', 'system', 'user', true), "
            "(1, '主人', 'x', 'human', 'user', true), "
            "(2, '阿寻', 'x', 'ai', 'user', true)"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, user_id, name, state) VALUES "
            "(7, 1, 2, '阿寻', 'active')"
        ))
        await db.execute(text(
            "INSERT INTO user_api_providers "
            "(id, user_id, kind, name, preset_key, protocol, ws_url, base_url, "
            " default_primary, sort_order) VALUES "
            "(51, 0, 'realtime', '通话厂商-入口', 'qwen-audio-live', 'qwen-live', "
            " 'wss://dashscope.aliyuncs.com/api-ws/v1/realtime', "
            " 'https://dashscope.aliyuncs.com', 'qwen-audio-turbo-latest', 0)"
        ))
        await db.execute(
            text(
                "INSERT INTO user_api_profiles "
                "(id, user_id, provider_id, name, credentials_encrypted, is_default, sort_order) "
                "VALUES (55, 0, 51, '通话档-入口', :key, false, 0)"
            ),
            {"key": encrypt_credentials({"api_key": "sk-entry"})},
        )
        await db.execute(text(
            "INSERT INTO agent_voice_configs "
            "(id, agent_id, provider, base_url, voice_id, model, probe_ok, probe_kind, "
            " realtime_profile_id) VALUES (59, 7, '', '', '', '', false, '', 55)"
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


async def test_by_user_returns_agent_id_and_does_not_shadow_agent_detail(monkeypatch):
    from app.config import settings

    await _seed()
    monkeypatch.setattr(settings, "realtime_voice_enabled", True)
    async with _client() as client:
        resp = await client.get("/agents/by-user/2", headers=_user_headers())

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"] == 7, "这是 agents.id，不是 users.id；被 /{agent_id} 抢走的话会拿到 2 或 404"
    assert body["name"] == "阿寻"
    assert body["voice_call_ready"] is True


async def test_switch_off_reports_not_ready_with_reason(monkeypatch):
    from app.config import settings

    await _seed()
    monkeypatch.setattr(settings, "realtime_voice_enabled", False)
    async with _client() as client:
        resp = await client.get("/agents/by-user/2", headers=_user_headers())

    body = resp.json()
    assert body["voice_call_ready"] is False
    assert body["voice_call_reason"], "关着的时候要说明原因，界面才能给出可读提示"


async def test_human_account_is_not_an_agent():
    await _seed()
    async with _client() as client:
        resp = await client.get("/agents/by-user/1", headers=_user_headers())

    assert resp.status_code == 404

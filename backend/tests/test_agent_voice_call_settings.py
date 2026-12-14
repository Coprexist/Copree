"""AI 语音设置里的通话两项：绑定配置档、存音色，且不碰 TTS 那一半。

守三件事：

1. 只传通话字段时，TTS 的厂商/地址/音色原样保留（曾经整行覆写，空串即清空）；
2. 绑定校验按 kind 走：TTS 档不能绑到通话上（400）；
3. 传 null 解绑，响应里如实回 null。
"""
import httpx
import pytest
from sqlalchemy import text


async def _seed() -> None:
    from app.database import async_session
    from db_reset import clear
    from app.utils.credential_payload import encrypt_credentials

    async with async_session() as db:
        await clear(db, "users", "agents", "agent_voice_configs", "user_api_providers",
                    "user_api_profiles")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(0, '系统', '!', 'system', 'user', true), "
            "(1, '主人', 'x', 'human', 'user', true), "
            "(900, '小栖', '!', 'ai', 'user', true)"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, user_id, name, state) VALUES "
            "(61, 1, 900, '小栖', 'active')"
        ))
        await db.execute(text(
            "INSERT INTO user_api_providers "
            "(id, user_id, kind, name, preset_key, protocol, ws_url, base_url, "
            " default_primary, sort_order) VALUES "
            "(71, 1, 'realtime', '通话厂商-绑定', 'qwen-audio-live', 'qwen-live', "
            " 'wss://dashscope.aliyuncs.com/api-ws/v1/realtime', "
            " 'https://dashscope.aliyuncs.com', 'qwen-audio-4.0-realtime-preview', 0), "
            "(72, 1, 'voice', '语音厂商-绑定', 'breeze', 'breeze-tts', NULL, "
            " 'https://api.breeze.blue/v1', '', 0)"
        ))
        await db.execute(
            text(
                "INSERT INTO user_api_profiles "
                "(id, user_id, provider_id, name, credentials_encrypted, is_default, sort_order) VALUES "
                "(81, 1, 71, '我的通话档', :key, false, 0), "
                "(82, 1, 72, '我的语音档', :key, false, 0)"
            ),
            {"key": encrypt_credentials({"api_key": "sk-test"})},
        )
        # TTS 那半先有一套配置（probe 已有结论，避免保存时真的去连一次）
        await db.execute(
            text(
                "INSERT INTO agent_voice_configs "
                "(agent_id, provider, base_url, voice_id, model, probe_ok, probe_kind) VALUES "
                "(61, 'breeze', 'https://api.breeze.blue/v1', 'voc_keep', '', true, '')"
            ),
        )
        await db.commit()


def _client() -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 1)),
        base_url="http://test",
    )


def _headers() -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": 1, "username": "主人", "role": "user"})}


async def test_call_fields_do_not_touch_tts_fields():
    await _seed()
    async with _client() as client:
        resp = await client.put(
            "/agents/61/voice",
            json={"realtime_profile_id": 81, "realtime_voice": "zhixia"},
            headers=_headers(),
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["realtime_profile_id"] == 81
    assert body["realtime_voice"] == "zhixia"
    # TTS 那一半必须原样保留
    assert body["provider"] == "breeze"
    assert body["base_url"] == "https://api.breeze.blue/v1"
    assert body["voice_id"] == "voc_keep"


async def test_tts_profile_cannot_bind_to_calls():
    await _seed()
    async with _client() as client:
        resp = await client.put(
            "/agents/61/voice",
            json={"realtime_profile_id": 82},
            headers=_headers(),
        )
    assert resp.status_code == 400, resp.text
    assert "不是实时语音类型" in resp.text


async def test_null_unbinds_the_call_profile():
    await _seed()
    async with _client() as client:
        await client.put(
            "/agents/61/voice",
            json={"realtime_profile_id": 81, "realtime_voice": "yunshu"},
            headers=_headers(),
        )
        resp = await client.put(
            "/agents/61/voice",
            json={"realtime_profile_id": None},
            headers=_headers(),
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["realtime_profile_id"] is None
    assert body["realtime_voice"] == "yunshu", "解绑不该顺手清掉音色"

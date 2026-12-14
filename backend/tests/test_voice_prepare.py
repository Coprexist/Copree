"""通话前的判断：开关 → AI 存在 → 配置可用，每一步都有自己的关闭码。

关闭码是前端唯一的判断依据，所以这里逐个钉住——改顺序或改码都会被发现。
"""
from sqlalchemy import text

import pytest


async def _seed() -> None:
    from app.database import async_session
    from app.utils.credential_payload import encrypt_credentials

    async with async_session() as db:
        # 单进程全量跑时库在文件之间不清空：先按固定 id 清掉自己的行，
        # 否则上一轮残留的「同名厂商」会让本次插入被唯一约束静默跳过。
        for statement in (
            "DELETE FROM agent_voice_configs WHERE agent_id = 61",
            "DELETE FROM user_api_profiles WHERE id = 81",
            "DELETE FROM user_api_providers WHERE id = 71",
            "DELETE FROM agents WHERE id = 61",
        ):
            await db.execute(text(statement))
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, role, is_active) VALUES "
            "(0, '系统', '!', 'user', true), (1, '主人', 'x', 'user', true), "
            "(900, '小栖', '!', 'ai', true) ON CONFLICT DO NOTHING"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, user_id, name, state, current_system_prompt) "
            "VALUES (61, 1, 900, '小栖', 'active', '你是一只安静的猫。') "
            "ON CONFLICT (id) DO UPDATE SET current_system_prompt = EXCLUDED.current_system_prompt"
        ))
        await db.execute(text(
            "INSERT INTO user_api_providers "
            "(id, user_id, kind, name, preset_key, protocol, ws_url, base_url, "
            " credentials_encrypted, default_primary, sort_order) VALUES "
            "(71, 0, 'realtime', '通话厂商-准备', 'qwen-audio-live', 'qwen-live', "
            " 'wss://dashscope.aliyuncs.com/api-ws/v1/realtime', "
            " 'https://dashscope.aliyuncs.com', NULL, "
            " 'qwen-audio-turbo-latest', 0) ON CONFLICT DO NOTHING"
        ))
        await db.execute(
            text(
                "INSERT INTO user_api_profiles "
                "(id, user_id, provider_id, name, credentials_encrypted, primary_model, "
                " is_default, sort_order) VALUES (81, 0, 71, '通话档', :key, '', false, 0) "
                "ON CONFLICT (id) DO UPDATE SET credentials_encrypted = EXCLUDED.credentials_encrypted"
            ),
            {"key": encrypt_credentials({"api_key": "sk-live"})},
        )
        await db.execute(text(
            "INSERT INTO agent_voice_configs (id, agent_id, provider, base_url, voice_id, model, "
            " probe_ok, probe_kind, realtime_profile_id) VALUES (91, 61, '', '', '', '', "
            " false, '', 81) "
            "ON CONFLICT (agent_id) DO UPDATE SET realtime_profile_id = EXCLUDED.realtime_profile_id"
        ))
        await db.commit()


async def test_disabled_feature_closes_with_4003():
    from app.database import async_session
    from app.services.realtime.prepare import VoiceDenied, prepare_call

    await _seed()
    async with async_session() as db:
        with pytest.raises(VoiceDenied) as caught:
            await prepare_call(db, agent_id=61, enabled=False)

    assert caught.value.code == 4003
    assert "未开启" in caught.value.reason


async def test_unknown_agent_closes_with_4004():
    from app.database import async_session
    from app.services.realtime.prepare import VoiceDenied, prepare_call

    await _seed()
    async with async_session() as db:
        with pytest.raises(VoiceDenied) as caught:
            await prepare_call(db, agent_id=999999, enabled=True)

    assert caught.value.code == 4004


async def test_missing_configuration_closes_with_4005():
    from app.database import async_session
    from app.services.realtime.prepare import VoiceDenied, prepare_call

    await _seed()
    async with async_session() as db:
        await db.execute(text(
            "UPDATE agent_voice_configs SET realtime_profile_id = NULL WHERE agent_id = 61"
        ))
        await db.commit()
        with pytest.raises(VoiceDenied) as caught:
            await prepare_call(db, agent_id=61, enabled=True)

    assert caught.value.code == 4005
    assert "实时语音配置" in caught.value.reason


async def test_ready_call_carries_endpoint_and_persona():
    from app.database import async_session
    from app.services.realtime.prepare import prepare_call

    await _seed()
    async with async_session() as db:
        call = await prepare_call(db, agent_id=61, enabled=True)

    assert call.endpoint.adapter.name == "qwen-live"
    assert call.endpoint.url.endswith("?model=qwen-audio-turbo-latest")
    assert call.endpoint.headers["Authorization"] == "Bearer sk-live"
    assert call.instructions.startswith("你正在与用户实时语音通话")
    assert "你是一只安静的猫" in call.instructions


def test_long_persona_is_truncated():
    from app.services.realtime.prepare import MAX_PERSONA_CHARS, instructions_for

    class _Agent:
        name = "小栖"
        current_system_prompt = "猫" * (MAX_PERSONA_CHARS + 100)

    text_out = instructions_for(_Agent())

    assert "设定过长" in text_out
    assert len(text_out) < MAX_PERSONA_CHARS + 300

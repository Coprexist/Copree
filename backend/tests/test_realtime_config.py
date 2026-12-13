"""实时语音配置解析：先看 AI 绑的档，再看用户分到的池，都没有就明说没配。

守四件事：

1. 绑了实时语音配置档就用它，Key 解密后可用；
2. 绑的是 TTS 档时明确拒绝——两套端点不能互相顶替；
3. 没绑定时退回实时语音池，且池按 kind 过滤（LM 池的成员不能分给通话）；
4. 两条都没有时给出可操作的提示，不抛原始异常。
"""
from sqlalchemy import text

import pytest


class _VoiceStub:
    """只带一列的形状：解析只看 realtime_profile_id，不需要真的 agent_voice_configs 行。"""

    def __init__(self, realtime_profile_id=None):
        self.realtime_profile_id = realtime_profile_id


async def _seed() -> None:
    from app.database import async_session
    from app.utils.crypto import encrypt_secret

    async with async_session() as db:
        # 单进程全量跑时库在文件之间不清空：先按固定 id 清掉自己的行，
        # 否则上一轮残留的「同名厂商」会让本次插入被唯一约束静默跳过。
        for statement in (
            "DELETE FROM api_pool_members WHERE id = 201",
            "DELETE FROM user_api_profiles WHERE id IN (41, 42)",
            "DELETE FROM user_api_providers WHERE id IN (31, 32)",
            "DELETE FROM api_pools WHERE id IN (21, 22)",
        ):
            await db.execute(text(statement))
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, role, is_active) VALUES "
            "(0, '系统', '!', 'user', true), (1, '主人', 'x', 'user', true) "
            "ON CONFLICT DO NOTHING"
        ))
        await db.execute(text(
            "INSERT INTO user_api_providers "
            "(id, user_id, kind, name, preset_key, base_url, default_api_key_encrypted, "
            " default_primary, sort_order) VALUES "
            "(31, 0, 'realtime', '通话厂商-解析', 'qwen-audio-live', "
            " 'wss://dashscope.aliyuncs.com/api-ws/v1/realtime', NULL, "
            " 'qwen-audio-turbo-latest', 0), "
            "(32, 0, 'voice', '语音厂商-解析', 'breeze', 'https://api.breeze.blue/v1', NULL, "
            " '', 0) ON CONFLICT DO NOTHING"
        ))
        await db.execute(
            text(
                "INSERT INTO user_api_profiles "
                "(id, user_id, provider_id, name, api_key_encrypted, primary_model, "
                " is_default, sort_order) VALUES "
                "(41, 0, 31, '通话档', :key, 'qwen3-omni-flash-realtime', false, 0), "
                "(42, 0, 32, '语音档', :key, '', false, 0) "
                "ON CONFLICT (id) DO UPDATE SET api_key_encrypted = EXCLUDED.api_key_encrypted"
            ),
            {"key": encrypt_secret("sk-voice")},
        )
        await db.execute(text(
            "INSERT INTO api_pools (id, name, kind, is_active) VALUES "
            "(21, '通话池', 'realtime', true), (22, '语音池', 'voice', false) "
            "ON CONFLICT DO NOTHING"
        ))
        await db.execute(text(
            "INSERT INTO api_pool_members (id, pool_id, profile_id, is_active, priority) VALUES "
            "(201, 21, 41, true, 0) ON CONFLICT DO NOTHING"
        ))
        await db.execute(text("DELETE FROM user_api_assignments WHERE user_id = 1"))
        await db.commit()


async def test_bound_profile_wins_and_key_is_decrypted():
    from app.database import async_session
    from app.services.realtime.config import resolve_realtime_config

    await _seed()
    async with async_session() as db:
        cfg = await resolve_realtime_config(db, _VoiceStub(41), owner_user_id=1)

    assert cfg.source == "profile"
    assert cfg.preset_key == "qwen-audio-live"
    assert cfg.api_key == "sk-voice"
    assert cfg.model == "qwen3-omni-flash-realtime"


async def test_tts_profile_cannot_stand_in_for_a_call():
    from app.database import async_session
    from app.services.realtime.config import RealtimeNotConfigured, resolve_realtime_config

    await _seed()
    async with async_session() as db:
        with pytest.raises(RealtimeNotConfigured, match="不是实时语音类型"):
            await resolve_realtime_config(db, _VoiceStub(42), owner_user_id=1)


async def test_pool_is_the_fallback_and_kind_filtered():
    from app.database import async_session
    from app.services.realtime.config import resolve_realtime_config

    await _seed()
    async with async_session() as db:
        cfg = await resolve_realtime_config(db, _VoiceStub(), owner_user_id=1)

    assert cfg.source == "pool"
    assert cfg.preset_key == "qwen-audio-live"
    assert cfg.api_key == "sk-voice"


async def test_no_configuration_says_what_to_do():
    from app.database import async_session
    from app.services.realtime.config import RealtimeNotConfigured, resolve_realtime_config

    await _seed()
    async with async_session() as db:
        await db.execute(text("UPDATE api_pools SET is_active = false WHERE kind = 'realtime'"))
        await db.commit()
        with pytest.raises(RealtimeNotConfigured, match="还没有可用的实时语音配置"):
            await resolve_realtime_config(db, _VoiceStub(), owner_user_id=1)

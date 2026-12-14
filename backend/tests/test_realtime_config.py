"""实时语音配置解析：只认 AI 绑定的那条档，解析不出就明说。

守四件事：

1. 绑了实时语音配置档就用它，Key 解密后可用，音色取自这条 AI 的 realtime_voice；
2. 绑的是 TTS 档时明确拒绝——两套端点不能互相顶替；
3. 没绑定时**不去池里找**（通话按秒计费，暂不参与池），直接报「还没绑定」；
4. 配置档归平台时标记为平台出 Key，结算时扣发起者额度；否则只记录时长。
"""
from sqlalchemy import text

import pytest


class _VoiceStub:
    """只带两列的形状：解析只看 realtime_profile_id 与 realtime_voice。"""

    def __init__(self, realtime_profile_id=None, realtime_voice=""):
        self.realtime_profile_id = realtime_profile_id
        self.realtime_voice = realtime_voice


async def _seed() -> None:
    from app.database import async_session
    from app.utils.credential_payload import encrypt_credentials

    async with async_session() as db:
        # 单进程全量跑时库在文件之间不清空：先按固定 id 清掉自己的行，
        # 否则上一轮残留的「同名厂商」会让本次插入被唯一约束静默跳过。
        for statement in (
            "DELETE FROM api_pool_members WHERE id = 201",
            "DELETE FROM user_api_profiles WHERE id IN (41, 42, 43)",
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
            "(id, user_id, kind, name, preset_key, protocol, ws_url, base_url, "
            " default_primary, sort_order) VALUES "
            "(31, 0, 'realtime', '通话厂商-解析', 'qwen-audio-live', 'qwen-live', "
            " 'wss://dashscope.aliyuncs.com/api-ws/v1/realtime', "
            " 'https://dashscope.aliyuncs.com', 'qwen-audio-4.0-realtime-preview', 0), "
            "(32, 0, 'voice', '语音厂商-解析', 'breeze', 'breeze-tts', NULL, "
            " 'https://api.breeze.blue/v1', '', 0) "
            "ON CONFLICT DO NOTHING"
        ))
        await db.execute(
            text(
                "INSERT INTO user_api_profiles "
                "(id, user_id, provider_id, name, credentials_encrypted, primary_model, "
                " is_default, sort_order) VALUES "
                "(41, 0, 31, '平台通话档', :key, 'qwen-audio-4.0-realtime-preview', false, 0), "
                "(42, 0, 32, '语音档', :key, '', false, 0), "
                "(43, 1, 31, '个人通话档', :key, '', false, 0) "
                "ON CONFLICT (id) DO UPDATE SET credentials_encrypted = EXCLUDED.credentials_encrypted"
            ),
            {"key": encrypt_credentials({"api_key": "sk-voice"})},
        )
        await db.execute(text(
            "INSERT INTO api_pools (id, name, kind, is_active) VALUES "
            "(21, '通话池', 'realtime', true) ON CONFLICT DO NOTHING"
        ))
        await db.execute(text(
            "INSERT INTO api_pool_members (id, pool_id, profile_id, is_active, priority) VALUES "
            "(201, 21, 41, true, 0) ON CONFLICT DO NOTHING"
        ))
        await db.execute(text("DELETE FROM user_api_assignments WHERE user_id = 1"))
        await db.commit()


async def test_bound_profile_is_used_with_its_own_voice():
    from app.database import async_session
    from app.services.realtime.config import resolve_realtime_config

    await _seed()
    async with async_session() as db:
        cfg = await resolve_realtime_config(db, _VoiceStub(41, "zhixia"))

    assert cfg.preset_key == "qwen-audio-live"
    assert cfg.credentials["api_key"] == "sk-voice"
    assert cfg.model == "qwen-audio-4.0-realtime-preview"
    assert cfg.voice == "zhixia"
    assert cfg.profile_id == 41


async def test_tts_profile_cannot_stand_in_for_a_call():
    from app.database import async_session
    from app.services.realtime.config import RealtimeNotConfigured, resolve_realtime_config

    await _seed()
    async with async_session() as db:
        with pytest.raises(RealtimeNotConfigured, match="不是实时语音类型"):
            await resolve_realtime_config(db, _VoiceStub(42))


async def test_pool_is_not_a_fallback_for_calls():
    from app.database import async_session
    from app.services.realtime.config import RealtimeNotConfigured, resolve_realtime_config

    await _seed()
    async with async_session() as db:
        with pytest.raises(RealtimeNotConfigured, match="还没有绑定"):
            await resolve_realtime_config(db, _VoiceStub())


async def test_platform_profile_is_billed_to_the_caller():
    from app.database import async_session
    from app.services.realtime.config import resolve_realtime_config

    await _seed()
    async with async_session() as db:
        platform = await resolve_realtime_config(db, _VoiceStub(41))
        personal = await resolve_realtime_config(db, _VoiceStub(43))

    assert platform.billed_to_platform is True
    assert personal.billed_to_platform is False

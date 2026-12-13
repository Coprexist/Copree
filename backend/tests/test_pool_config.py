"""配置池选择：池成员是配置引用，池里不存 Key。

守四件事：

1. 池按 kind 过滤：LLM 池不会把语音配置分出去；
2. 成员停用后不参与分配，但记录仍在；
3. 429 重试可以排除一条成员，排除后没有候选就是 None；
4. Key、地址、模型都来自配置档 → 厂商，池成员里没有这些字段。
"""
from sqlalchemy import text


async def _seed() -> None:
    from app.database import async_session

    async with async_session() as db:
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, role, is_active) VALUES "
            "(0, '系统', '!', 'user', true), (1, '主人', 'x', 'user', true) "
            "ON CONFLICT DO NOTHING"
        ))
        await db.execute(text(
            "INSERT INTO user_api_providers "
            "(id, user_id, kind, name, base_url, default_api_key_encrypted, "
            " default_primary, sort_order) VALUES "
            "(1, 0, 'llm', '福利厂商', 'https://api.deepseek.com', 'enc-key', "
            " 'deepseek-flash', 0) ON CONFLICT DO NOTHING"
        ))
        await db.execute(text(
            "INSERT INTO user_api_profiles "
            "(id, user_id, provider_id, name, is_default, sort_order) VALUES "
            "(10, 0, 1, '福利档', false, 0), (11, 0, 1, '备用档', false, 0) "
            "ON CONFLICT DO NOTHING"
        ))
        await db.execute(text(
            "INSERT INTO api_pools (id, name, kind, is_active) VALUES (1, '默认池', 'llm', true) "
            "ON CONFLICT DO NOTHING"
        ))
        await db.execute(text(
            "INSERT INTO api_pool_members (id, pool_id, profile_id, is_active, priority) VALUES "
            "(100, 1, 10, true, 5), (101, 1, 11, false, 0) ON CONFLICT DO NOTHING"
        ))
        # 同一模块里多个用例共用一个库：每条用例开始前把成员状态摆回基线
        await db.execute(text("UPDATE api_pool_members SET is_active = true WHERE id = 100"))
        await db.execute(text("UPDATE api_pool_members SET is_active = false WHERE id = 101"))
        await db.execute(text("DELETE FROM user_api_assignments WHERE user_id = 1"))
        await db.commit()


async def test_selects_an_active_member_with_config_fields():
    from app.database import async_session
    from app.services.infrastructure.pool_config import select_pool_config

    await _seed()
    async with async_session() as db:
        cfg = await select_pool_config(db, 1)

    assert cfg is not None
    assert cfg.member_id == 100
    assert cfg.profile_id == 10
    assert cfg.name == "福利档"
    assert cfg.base_url == "https://api.deepseek.com"
    assert cfg.default_model == "deepseek-flash"
    assert cfg.api_key_encrypted == "enc-key", "Key 从配置 → 厂商取，池成员里没有"


async def test_inactive_member_is_not_a_candidate():
    from app.database import async_session
    from app.services.infrastructure.pool_config import select_pool_config

    await _seed()
    async with async_session() as db:
        cfg = await select_pool_config(db, 1, exclude_member_id=100)

    assert cfg is None, "唯一启用的成员被排除后，停用的成员不能顶上来"


async def test_excluding_a_member_falls_back_to_the_next_active_one():
    from app.database import async_session
    from app.services.infrastructure.pool_config import select_pool_config

    await _seed()
    async with async_session() as db:
        await db.execute(text("UPDATE api_pool_members SET is_active = true WHERE id = 101"))
        await db.commit()
        cfg = await select_pool_config(db, 1, exclude_member_id=100)

    assert cfg is not None
    assert cfg.member_id == 101


async def test_pool_kind_filters_members():
    from app.database import async_session
    from app.services.infrastructure.pool_config import select_pool_config

    await _seed()
    async with async_session() as db:
        cfg = await select_pool_config(db, 1, kind="voice")

    assert cfg is None, "LLM 池的成员不能分给语音请求"

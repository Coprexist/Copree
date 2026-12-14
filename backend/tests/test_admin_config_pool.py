"""配置池管理接口：池成员是配置引用。

守四件事：

1. 列表把池与成员一次给全，Key 只出脱敏预览；
2. 加成员按配置 id，不接收裸 Key；
3. 同一条配置不能重复入池（409）；
4. 删除只移除成员，配置本身保留。
"""
import httpx
from sqlalchemy import text


async def _seed() -> None:
    from app.database import async_session
    from app.utils.credential_payload import encrypt_credentials

    async with async_session() as db:
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, role, is_active) VALUES "
            "(0, '系统', '!', 'user', true), (1, '管理员', 'x', 'admin', true) "
            "ON CONFLICT (id) DO UPDATE SET role = 'admin', is_active = true"
        ))
        await db.execute(text(
            "INSERT INTO user_api_providers "
            "(id, user_id, kind, name, base_url, credentials_encrypted, "
            " default_primary, sort_order) VALUES "
            "(1, 0, 'llm', '福利厂商', 'https://api.deepseek.com', :key, "
            " 'deepseek-flash', 0) ON CONFLICT DO NOTHING"
        ), {"key": encrypt_credentials({"api_key": "sk-member-1234"})})
        await db.execute(text(
            "INSERT INTO user_api_profiles "
            "(id, user_id, provider_id, name, is_default, sort_order) VALUES "
            "(10, 0, 1, '福利档', false, 0), (12, 0, 1, '新档', false, 0) "
            "ON CONFLICT DO NOTHING"
        ))
        # 实时语音配置：池不接受它（通话按秒计费，与 token 额度不是一种口径）
        await db.execute(text(
            "INSERT INTO user_api_providers "
            "(id, user_id, kind, name, preset_key, base_url, default_primary, sort_order) VALUES "
            "(3, 0, 'realtime', '通话厂商', 'qwen-audio-live', "
            " 'https://dashscope.aliyuncs.com', 'qwen-audio-4.0-realtime-preview', 0) "
            "ON CONFLICT DO NOTHING"
        ))
        await db.execute(text(
            "INSERT INTO user_api_profiles "
            "(id, user_id, provider_id, name, is_default, sort_order) VALUES "
            "(20, 0, 3, '通话档', false, 0) ON CONFLICT DO NOTHING"
        ))
        await db.execute(text(
            "INSERT INTO api_pools (id, name, kind, is_active) VALUES (1, '默认池', 'llm', true) "
            "ON CONFLICT DO NOTHING"
        ))
        await db.execute(text("DELETE FROM api_pool_members"))
        await db.execute(text(
            "INSERT INTO api_pool_members (id, pool_id, profile_id, is_active, priority) VALUES "
            "(100, 1, 10, true, 5)"
        ))
        # 显式 id 插入不会推进序列：新建接口再插一行会撞 (id)=(1)
        for seq, table in (
            ("user_api_providers_id_seq", "user_api_providers"),
            ("user_api_profiles_id_seq", "user_api_profiles"),
            ("api_pools_id_seq", "api_pools"),
            ("api_pool_members_id_seq", "api_pool_members"),
        ):
            await db.execute(text(f"SELECT setval('{seq}', COALESCE((SELECT max(id) FROM {table}), 1))"))
        await db.commit()


def _client() -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 1)),
        base_url="http://test",
    )


def _admin_headers() -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": 1, "username": "管理员", "role": "admin"})}


async def test_list_returns_pools_and_members_with_masked_key(migrated_db):
    await _seed()
    async with _client() as client:
        resp = await client.get("/admin/config-pool", headers=_admin_headers())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [p["name"] for p in body["pools"]] == ["默认池"]
    assert body["members"][0]["profile_id"] == 10
    preview = body["members"][0]["api_key_preview"]
    assert preview == "****1234" and "sk-member-1234" not in preview, "接口只回凭据末四位"


async def test_realtime_profiles_never_enter_the_pool(migrated_db):
    await _seed()
    async with _client() as client:
        candidates = await client.get("/admin/config-pool/profiles", headers=_admin_headers())
        assert candidates.status_code == 200, candidates.text
        kinds = {row["kind"] for row in candidates.json()}
        assert "realtime" not in kinds, "实时语音配置不应出现在池的候选里"

        rejected = await client.post(
            "/admin/config-pool/members",
            json={"profile_id": 20, "priority": 0},
            headers=_admin_headers(),
        )
    assert rejected.status_code == 400, rejected.text
    assert "不参与配置池" in rejected.json()["detail"]


async def test_add_member_by_profile_and_reject_duplicate(migrated_db):
    await _seed()
    async with _client() as client:
        ok = await client.post(
            "/admin/config-pool/members",
            json={"profile_id": 12, "priority": 1},
            headers=_admin_headers(),
        )
        assert ok.status_code == 200, ok.text

        dup = await client.post(
            "/admin/config-pool/members",
            json={"profile_id": 12},
            headers=_admin_headers(),
        )
        assert dup.status_code == 409


async def test_update_member_only_touches_scheduling_fields(migrated_db):
    await _seed()
    async with _client() as client:
        resp = await client.put(
            "/admin/config-pool/members/100",
            json={"is_active": False, "priority": 9},
            headers=_admin_headers(),
        )
        assert resp.status_code == 200, resp.text
        listed = await client.get("/admin/config-pool", headers=_admin_headers())
    member = listed.json()["members"][0]
    assert member["is_active"] is False
    assert member["priority"] == 9


async def test_delete_member_keeps_the_profile(migrated_db):
    await _seed()
    async with _client() as client:
        resp = await client.delete("/admin/config-pool/members/100", headers=_admin_headers())
        assert resp.status_code == 200, resp.text
    from app.database import async_session
    async with async_session() as db:
        n = (await db.execute(text("SELECT count(*) FROM user_api_profiles WHERE id = 10"))).scalar()
    assert n == 1, "删成员不删配置"


async def test_create_platform_profile_creates_config_and_member(migrated_db):
    """引导落点：建的是配置，Key 在厂商行上，池成员只引用配置。"""
    await _seed()
    async with _client() as client:
        resp = await client.post(
            "/admin/config-pool/platform-profiles",
            json={
                "name": "引导配置",
                "provider_name": "引导厂商",
                "api_base_url": "https://api.deepseek.com",
                "api_key": "sk-guide",
            },
            headers=_admin_headers(),
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    from app.database import async_session
    async with async_session() as db:
        provider = (await db.execute(text(
            "SELECT user_id, credentials_encrypted IS NOT NULL FROM user_api_providers "
            "WHERE id = (SELECT provider_id FROM user_api_profiles WHERE id = :p)"
        ), {"p": body["profile_id"]})).one()
        member = (await db.execute(text(
            "SELECT count(*) FROM api_pool_members WHERE profile_id = :p"
        ), {"p": body["profile_id"]})).scalar()

    assert provider[0] == 0, "平台配置的厂商挂在 user_id = 0"
    assert provider[1] is True, "Key 加密存在厂商行上，配置行不存明文"
    assert member == 1

"""外驻的「我是谁」：读展示字段、改展示字段、头像单独取。

运行时手里只有 `agent_id` 与 `endpoint_id` 两个数字。没有这一组接口，面板只能显示
`copree-perch-dafeiyu` 这种配的 key，用户看不出自己在跟哪个 AI 打交道，也没法让它
把名字、简介、状态改成用户认得的那个。

守四条：
- **只给展示字段**：人设、模型、API 配置一概不出门——外驻是另一个进程，少一个泄露面。
- **只改展示字段**：白名单之外的字段当场 422，不静默丢弃（静默丢弃 = 客户端以为改了）。
- **写受 is_ai_editable 约束**：外驻代表这只 AI，等价于「AI 改自己」，关掉开关就改不了。
- **头像只认分片通道的 upload_id**：协议侧不能给头像填任意 URL。
"""
import io
import tempfile
from pathlib import Path

import httpx
from sqlalchemy import text


def _png(size=(4, 4)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, (12, 180, 90)).save(buf, format="PNG")
    return buf.getvalue()


def _avatar_dir() -> Path:
    """头像落盘改到临时目录：用例不许往真实 uploads/avatars 里写东西。"""
    from app.config import settings

    path = Path(tempfile.mkdtemp(prefix="endpoint-avatar-"))
    settings.avatars_dir = str(path)
    return path


async def _seed() -> None:
    """主人 + 两只 AI + 一个群：跨 AI 认领那条用例需要第二个接入点。"""
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "users", "agents", "groups")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '主人', 'x', 'human', 'user', true), "
            "(2, '阿寻', 'x', 'ai', 'user', true), "
            "(3, '小虾', 'x', 'ai', 'user', true)"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, user_id, name, state, avatar_url, is_ai_editable) VALUES "
            "(1, 1, 2, '大肥鱼', 'active', '/api/fs/download-avatar/agent_1_old.png', true), "
            "(2, 1, 3, '小虾', 'active', NULL, true)"
        ))
        await db.execute(text(
            "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode,"
            " include_ai_in_avatar, searchable, auto_approve_join, approve_invites,"
            " proxy_announcement, name_from_channel) VALUES "
            "(10, '茶馆', 'human', 1, 'default', true, false, true, false, true, false)"
        ))
        await db.execute(text(
            "INSERT INTO group_members (group_id, member_type, member_id) VALUES (10, 'ai', 2)"
        ))
        await db.commit()


def _client(ip: str = "198.18.0.91") -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 1)),
        base_url="http://test",
    )


def _user_headers() -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": 1, "username": "主人", "role": "user"})}


async def _endpoint_headers(client: httpx.AsyncClient, agent_id: int = 1) -> tuple[dict, int]:
    resp = await client.post(
        f"/agents/{agent_id}/endpoints", json={"name": f"DSH-{agent_id}"}, headers=_user_headers(),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["id"]


async def test_profile_returns_display_fields(migrated_db):
    """名字、头像、所在群、这次授权都要给到。"""
    await _seed()
    async with _client() as client:
        headers, endpoint_id = await _endpoint_headers(client)
        resp = await client.get("/agent-endpoint/profile", headers=headers)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["identity"]["name"] == "大肥鱼"
    assert body["identity"]["user_id"] == 2
    assert body["identity"]["state"] == "active"
    assert body["avatar"]["url"] == "/api/fs/download-avatar/agent_1_old.png"
    assert body["avatar"]["thumb_url"].endswith("?thumb=1")
    assert len(body["avatar"]["etag"]) == 16
    assert body["endpoint"]["id"] == endpoint_id
    assert body["groups"] == [{"id": 10, "name": "茶馆"}]


async def test_fields_selector_narrows_the_response(migrated_db):
    """要哪组给哪组：面板只刷头像时不必把群列表一起搬走。"""
    await _seed()
    async with _client() as client:
        headers, _ = await _endpoint_headers(client)
        only_avatar = (await client.get(
            "/agent-endpoint/profile?fields=avatar", headers=headers)).json()
        only_identity = (await client.get(
            "/agent-endpoint/profile?fields=identity", headers=headers)).json()
        everything = (await client.get(
            "/agent-endpoint/profile?fields=all", headers=headers)).json()

    # etag 是顶层版本号，任何一次读取都带：客户端据此判断手里那份过没过时
    assert set(only_avatar) == {"profile_etag", "avatar"}
    assert set(only_identity) == {"profile_etag", "identity"}
    assert set(everything) == {"profile_etag", "identity", "avatar", "groups", "endpoint", "persona"}


async def test_unknown_field_group_is_rejected(migrated_db):
    """写错分组名要当场报出来，而不是给一份"什么都没有"的 200。"""
    await _seed()
    async with _client() as client:
        headers, _ = await _endpoint_headers(client)
        resp = await client.get("/agent-endpoint/profile?fields=nope", headers=headers)

    assert resp.status_code == 422
    assert "nope" in resp.json()["detail"]


async def test_profile_does_not_leak_model_or_keys(migrated_db):
    """模型与密钥不出这个门；人设出（2026-12-13 改：宿主得知道自己是谁）。"""
    await _seed()
    async with _client() as client:
        headers, _ = await _endpoint_headers(client)
        body = (await client.get("/agent-endpoint/profile", headers=headers)).json()

    assert "persona" in body, "人设随默认分组提供"
    assert "system_prompt" in body["persona"]
    flat = repr({k: v for k, v in body.items() if k != "persona"})
    for leaked in ("system_prompt", "api_key", "chat_model", "temperature"):
        assert leaked not in flat, f"响应里出现了 {leaked}"


async def test_profile_requires_a_live_token(migrated_db):
    """撤销即 401：读资料的鉴权与调工具同一条判据，不存在更宽松的入口。"""
    await _seed()
    async with _client() as client:
        headers, endpoint_id = await _endpoint_headers(client)
        assert (await client.get("/agent-endpoint/profile", headers=headers)).status_code == 200

        revoked = await client.delete(
            f"/agents/1/endpoints/{endpoint_id}", headers=_user_headers())
        assert revoked.status_code == 200
        assert (await client.get("/agent-endpoint/profile", headers=headers)).status_code == 401


async def test_patch_renames_the_ai_and_its_identity_row(migrated_db):
    """改名必须同时改 users.username：消息头、私信列表读的是后者，只改一半会长期显示旧名。"""
    await _seed()
    from app.database import async_session

    async with _client("198.18.0.92") as client:
        headers, _ = await _endpoint_headers(client)
        resp = await client.patch(
            "/agent-endpoint/profile", headers=headers, json={"name": "大鱼鱼"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["identity"]["name"] == "大鱼鱼"

    async with async_session() as db:
        username = (await db.execute(text(
            "SELECT username FROM users WHERE id = 2"))).scalar_one()
        audited = (await db.execute(text(
            "SELECT count(*) FROM system_logs WHERE log_type = 'agent_profile_update'"))).scalar_one()
    assert username == "大鱼鱼"
    assert audited >= 1, "外驻改资料没有落审计"


async def test_patch_rejects_fields_outside_the_whitelist(migrated_db):
    """白名单之外当场 422：不能改头像 URL、不能碰人设、空请求也要报错。"""
    await _seed()
    async with _client("198.18.0.93") as client:
        headers, _ = await _endpoint_headers(client)

        avatar = await client.patch(
            "/agent-endpoint/profile", headers=headers,
            json={"avatar_url": "/api/fs/download-avatar/evil.png"})
        prompt = await client.patch(
            "/agent-endpoint/profile", headers=headers,
            json={"system_prompt": "你是一只猫"})
        empty = await client.patch("/agent-endpoint/profile", headers=headers, json={})

    assert avatar.status_code == 422, avatar.text
    assert prompt.status_code == 422, prompt.text
    assert empty.status_code == 400, empty.text


async def test_patch_respects_the_is_ai_editable_switch(migrated_db):
    """关掉「允许 AI 自修改」之后外驻也改不了自己：权限就一条，不另发明。"""
    await _seed()
    from app.database import async_session

    async with async_session() as db:
        await db.execute(text("UPDATE agents SET is_ai_editable = false WHERE id = 1"))
        await db.commit()

    async with _client("198.18.0.94") as client:
        headers, _ = await _endpoint_headers(client)
        resp = await client.patch(
            "/agent-endpoint/profile", headers=headers, json={"name": "偷偷改名"})

    assert resp.status_code == 400
    assert "自修改" in resp.json()["detail"]


async def test_avatar_bytes_carry_an_etag_and_honour_if_none_match(migrated_db):
    """头像单独取：带 ETag，第二次带 If-None-Match 只换 304；没有头像就是 404。"""
    tmp = _avatar_dir()
    await _seed()
    (tmp / "agent_1_old.png").write_bytes(_png())

    async with _client("198.18.0.95") as client:
        headers, _ = await _endpoint_headers(client)
        first = await client.get("/agent-endpoint/profile/avatar", headers=headers)
        assert first.status_code == 200, first.text
        assert first.headers["content-type"] == "image/png"
        etag = first.headers["etag"]
        assert first.content == _png()

        again = await client.get(
            "/agent-endpoint/profile/avatar", headers={**headers, "If-None-Match": etag})
        assert again.status_code == 304
        assert again.content == b""

    async with _client("198.18.0.96") as client:
        # 小虾还没有头像（avatar_url 为 NULL）：新 AI 一律如此，这里不该是错误页
        headers, _ = await _endpoint_headers(client, agent_id=2)
        missing = await client.get("/agent-endpoint/profile/avatar", headers=headers)
    assert missing.status_code == 404


async def test_avatar_can_be_replaced_from_a_chunked_upload(migrated_db):
    """头像走分片通道：传完拿 upload_id 认领，落盘、换 URL、临时目录清掉。"""
    tmp = _avatar_dir()
    await _seed()

    async with _client("198.18.0.97") as client:
        headers, _ = await _endpoint_headers(client)
        init = await client.post(
            "/agent-endpoint/uploads/direct?filename=avatar.png&purpose=avatar",
            headers=headers, content=_png((32, 32)),
        )
        assert init.status_code == 200, init.text
        upload_id = init.json()["upload_id"]

        claim = await client.put(
            "/agent-endpoint/profile/avatar", headers=headers, json={"upload_id": upload_id})
        assert claim.status_code == 200, claim.text
        avatar_url = claim.json()["avatar_url"]
        assert avatar_url.startswith("/api/fs/download-avatar/agent_1_")

        files = sorted(p.name for p in tmp.iterdir())
        assert any(n.startswith("agent_1_") and not n.startswith("thumb_") for n in files)
        assert any(n.startswith("thumb_agent_1_") for n in files)
        # 旧头像在换新的时候删掉：头像目录不该只增不减
        assert "agent_1_old.png" not in files

        from app.paths import UPLOAD_CHUNKS_DIR
        assert not (UPLOAD_CHUNKS_DIR / upload_id).exists(), "认领成功却留着临时聚合文件"


async def test_another_endpoint_cannot_claim_my_upload(migrated_db):
    """同一主人名下的两只 AI 也不能互相认领：meta 里记着开单的接入点。"""
    tmp = _avatar_dir()
    await _seed()

    async with _client("198.18.0.98") as client:
        mine, _ = await _endpoint_headers(client, agent_id=1)
        theirs, _ = await _endpoint_headers(client, agent_id=2)

        init = await client.post(
            "/agent-endpoint/uploads/direct?filename=avatar.png&purpose=avatar",
            headers=mine, content=_png(),
        )
        upload_id = init.json()["upload_id"]

        stolen = await client.put(
            "/agent-endpoint/profile/avatar", headers=theirs, json={"upload_id": upload_id})

    assert stolen.status_code == 403, stolen.text
    assert list(tmp.iterdir()) == [], "被拒的认领不该落任何文件"

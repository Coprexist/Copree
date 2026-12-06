"""外驻的分片上传通道：与 /uploads 同一份落盘，认证面不同。

外驻手里只有自己的令牌，主体是「这只 AI」，不是「这个人」。所以通道要单开一条，
但落盘、聚合、过期必须与 /uploads 完全一致 —— 两条通道各写一遍分片逻辑，迟早有一边
少一道校验。这里守四件事：
- 认外驻令牌，不认登录态；
- 归属记成 AI 的主人（配额与文件空间都挂在人身上）；
- meta 里写下开单的接入点（认领时据此拒绝跨 AI 认领）；
- 错误状态码与 /uploads 同一张表（同一个超限不该在两条路上报出两个码）。
"""
import httpx
from sqlalchemy import text


async def _seed() -> None:
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "users", "agents", "groups")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '主人', 'x', 'human', 'user', true), "
            "(2, '阿寻', 'x', 'ai', 'user', true)"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, user_id, name, state, is_ai_editable) VALUES "
            "(1, 1, 2, '大肥鱼', 'active', true)"
        ))
        await db.commit()


def _client(ip: str = "198.18.0.71") -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 1)), base_url="http://test")


def _user_headers() -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": 1, "username": "主人", "role": "user"})}


async def _endpoint_headers(client: httpx.AsyncClient) -> tuple[dict, int]:
    resp = await client.post(
        "/agents/1/endpoints", json={"name": "我的 DSH"}, headers=_user_headers())
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["id"]


async def test_chunked_upload_records_the_opening_endpoint(migrated_db):
    """init → 逐片 PUT → complete：形状与 /uploads 一致，meta 记下来源与接入点。"""
    await _seed()
    from app.services import upload_chunks

    payload = b"q" * (5 * 1024 * 1024 + 11)
    async with _client() as client:
        headers, endpoint_id = await _endpoint_headers(client)
        init = await client.post(
            "/agent-endpoint/uploads", headers=headers,
            json={"filename": "big.bin", "size": len(payload), "purpose": "attachment"},
        )
        assert init.status_code == 200, init.text
        body = init.json()
        assert set(body) >= {"upload_id", "chunk_size", "max_bytes", "direct_max_bytes"}

        step = body["chunk_size"]
        for i in range(0, len(payload), step):
            put = await client.put(
                f"/agent-endpoint/uploads/{body['upload_id']}/chunks/{i // step}",
                headers=headers, content=payload[i:i + step],
            )
            assert put.status_code == 200, put.text
        done = await client.post(
            f"/agent-endpoint/uploads/{body['upload_id']}/complete", headers=headers)
        assert done.status_code == 200, done.text
        assert done.json()["size"] == len(payload)

    # 归属是 AI 的主人（不传就不该读得到），来源与开单的接入点都留在 meta 里
    meta = upload_chunks.meta(body["upload_id"], 1)
    assert meta["origin"] == "endpoint"
    assert meta["endpoint_id"] == endpoint_id
    upload_chunks.discard(body["upload_id"])


async def test_direct_upload_is_the_same_channel_for_small_files(migrated_db):
    """小图与大文件同一条通道：direct 只是「只有一片」的形态，落盘结构完全一样。"""
    await _seed()
    from app.services import upload_chunks

    async with _client("198.18.0.72") as client:
        headers, _ = await _endpoint_headers(client)
        resp = await client.post(
            "/agent-endpoint/uploads/direct?filename=avatar.png&purpose=avatar",
            headers=headers, content=b"tiny-image-bytes",
        )
        assert resp.status_code == 200, resp.text
        upload_id = resp.json()["upload_id"]
        assert resp.json()["sha256"]

    meta = upload_chunks.meta(upload_id, 1)
    assert meta["size"] == len(b"tiny-image-bytes")
    assert meta["purpose"] == "avatar"
    upload_chunks.discard(upload_id)


async def test_channel_requires_an_endpoint_token(migrated_db):
    """不带令牌 → 401；带浏览器登录态也不行：这是外驻的面，人走 /uploads。"""
    await _seed()
    async with _client("198.18.0.73") as client:
        anonymous = await client.post(
            "/agent-endpoint/uploads", json={"filename": "a.bin", "size": 10})
        browser = await client.post(
            "/agent-endpoint/uploads", json={"filename": "a.bin", "size": 10},
            headers=_user_headers(),
        )

    assert anonymous.status_code == 401, anonymous.text
    assert browser.status_code == 401, browser.text


async def test_cancel_removes_the_temporary_directory(migrated_db):
    """取消上传就删临时目录：放弃的东西不该在临时区等到一小时过期。"""
    await _seed()
    from app.paths import UPLOAD_CHUNKS_DIR

    async with _client("198.18.0.74") as client:
        headers, _ = await _endpoint_headers(client)
        init = await client.post(
            "/agent-endpoint/uploads", headers=headers,
            json={"filename": "big.bin", "size": 1024},
        )
        upload_id = init.json()["upload_id"]
        assert (UPLOAD_CHUNKS_DIR / upload_id).exists()

        by_browser = await client.delete(
            f"/agent-endpoint/uploads/{upload_id}", headers=_user_headers())
        assert by_browser.status_code == 401, by_browser.text

        gone = await client.delete(f"/agent-endpoint/uploads/{upload_id}", headers=headers)
        assert gone.status_code == 204, gone.text
        assert not (UPLOAD_CHUNKS_DIR / upload_id).exists()

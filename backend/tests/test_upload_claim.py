"""分片传完之后由业务端点「认领」——字节已经在服务端，端点只负责落盘入库。

为什么要单测这条路径：聊天页的大文件不再整块塞进一个 multipart，而是分片 + 认领。
认领是新的写入口，三件事一件都不能少：落进正确的目录、响应形状与 multipart 直传
逐字段一致、超过**本业务**上限时拒收并把临时聚合文件删掉（否则要白等一小时过期）。
"""
import pytest
import httpx

pytestmark = pytest.mark.anyio

OWNER = 970201


def _token(user_id: int) -> dict:
    from app.utils.auth import create_access_token
    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": user_id, "username": f"claim-probe-{user_id}", "role": "user"})}


def _client(ip: str = "198.18.0.61") -> httpx.AsyncClient:
    from app.main import app
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 123)), base_url="http://test")


async def _seed():
    from _seed import reset_and_seed_users
    from app.database import async_session

    async with async_session() as db:
        await reset_and_seed_users(db, [(OWNER, "claim-probe", "human")])


async def _upload_in_chunks(client, payload: bytes, purpose: str = "attachment") -> str:
    """按后端下发的大小切片上传，返回已 complete 的 upload_id。"""
    init = await client.post("/uploads", headers=_token(OWNER),
                             json={"filename": "big.bin", "size": len(payload),
                                   "purpose": purpose})
    assert init.status_code == 200, init.text
    body = init.json()
    step = body["chunk_size"]
    for i in range(0, len(payload), step):
        put = await client.put(f"/uploads/{body['upload_id']}/chunks/{i // step}",
                               headers=_token(OWNER), content=payload[i:i + step])
        assert put.status_code == 200, put.text
    done = await client.post(f"/uploads/{body['upload_id']}/complete", headers=_token(OWNER))
    assert done.status_code == 200, done.text
    return body["upload_id"]


async def test_claim_attachment_lands_in_chat_dir(migrated_db):
    """认领附件：落进 users/{uid}/chat，响应与 /upload-attachment 同一套键，临时目录即删。"""
    await _seed()
    from pathlib import Path

    from app.paths import UPLOAD_CHUNKS_DIR
    from app.services.content.file_service import disk_path, user_chat_dir

    payload = b"z" * (9 * 1024 * 1024 + 7)      # 两片，且明显超过直传阈值
    async with _client() as client:
        upload_id = await _upload_in_chunks(client, payload)
        resp = await client.post("/fs/claim-attachment", headers=_token(OWNER),
                                 json={"upload_id": upload_id})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert set(body) == {"file_id", "name", "path", "size", "mime_type"}
        assert body["size"] == len(payload)
        assert isinstance(body["file_id"], int)
        # 目录函数给的是站内相对路径，拼磁盘一律走 disk_path（全仓唯一拼法）
        landed = Path(disk_path(user_chat_dir(OWNER))) / body["name"]
        assert landed.exists()
        assert landed.stat().st_size == len(payload)
        # 同一个文件不留两份：认领成功就删临时聚合文件
        assert not (UPLOAD_CHUNKS_DIR / upload_id).exists()


async def test_claim_upload_lands_in_my_files(migrated_db):
    """认领到「我的文件」：响应与 /upload 同一套键（含配额相关的 collaboration_mode）。"""
    await _seed()
    from app.models.file import FileMetadata
    from sqlalchemy import select

    payload = b"y" * (9 * 1024 * 1024)
    async with _client() as client:
        upload_id = await _upload_in_chunks(client, payload, purpose="attachment")
        resp = await client.post("/fs/claim-upload", headers=_token(OWNER),
                                 json={"upload_id": upload_id})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert set(body) == {"id", "path", "size", "mime_type",
                             "collaboration_mode", "created_at"}
        assert body["size"] == len(payload)

        from app.database import async_session
        async with async_session() as db:
            row = (await db.execute(
                select(FileMetadata).where(FileMetadata.id == body["id"]))).scalar_one()
        assert row.size == len(payload)


async def test_claim_rejects_over_limit_and_cleans_up(migrated_db, monkeypatch):
    """切了片不等于绕过上限：认领时按业务上限再校验一次，被拒就当场清掉临时文件。"""
    await _seed()
    import app.config as config_module
    from app.paths import UPLOAD_CHUNKS_DIR

    monkeypatch.setattr(config_module, "get_effective_upload_max_size_mb", lambda: 1)

    payload = b"w" * (2 * 1024 * 1024)          # 2MB > 1MB 上限
    async with _client() as client:
        upload_id = await _upload_in_chunks(client, payload)
        resp = await client.post("/fs/claim-attachment", headers=_token(OWNER),
                                 json={"upload_id": upload_id})
        assert resp.status_code == 413, resp.text
        assert "1MB" in resp.json()["detail"]
        assert not (UPLOAD_CHUNKS_DIR / upload_id).exists()

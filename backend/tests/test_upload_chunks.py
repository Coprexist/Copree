"""分片上传通道：创建 / 续传 / 完成 / 取消，以及完成后的 resolve-upload。

通道只落文件系统、不碰数据库，所以这里不建表，直接连 ASGI 断言响应形状与状态码。
重点钉三件容易漏的事：只有本人能续传/完成/取消、乱序与重传也能拼回原文件、
过期的临时目录会在下一次「新建上传」时被扫掉。
"""
import json
import shutil
import time

import httpx
import pytest

pytestmark = pytest.mark.anyio

OWNER, OTHER = 970001, 970002

# 一篇最小的原始导出（resolve-upload 会走 deepseek.export_raw）
RAW = {
    "id": "97000000-0000-4000-8000-000000000001",
    "title": "分片上传测试",
    "current_message_id": 3,
    "messages": [
        {"id": 1, "parent_id": None, "role": "USER",
         "inserted_at": "2026-08-16T09:26:19.720Z",
         "fragments": [{"type": "REQUEST", "content": "你好"}]},
        {"id": 2, "parent_id": 1, "role": "ASSISTANT",
         "inserted_at": "2026-08-16T09:26:20.720Z",
         "fragments": [{"type": "RESPONSE", "content": "你好呀"}]},
        {"id": 3, "parent_id": 2, "role": "USER",
         "inserted_at": "2026-08-16T09:26:21.720Z",
         "fragments": [{"type": "REQUEST", "content": "再见"}]},
    ],
}


def _token(user_id: int) -> dict:
    from app.utils.auth import create_access_token
    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": user_id, "username": f"import-probe-{user_id}", "role": "user"})}


def _client(ip: str = "198.18.0.41") -> httpx.AsyncClient:
    from app.main import app
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 123)), base_url="http://test")


def _uploads_dir():
    from app.paths import UPLOAD_CHUNKS_DIR
    return UPLOAD_CHUNKS_DIR


async def _create(client, size: int, headers=None) -> dict:
    resp = await client.post("/uploads", headers=headers or _token(OWNER),
                             json={"filename": "session.json", "size": size,
                                   "purpose": "chat_import"})
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _put(client, upload_id: str, index: int, data: bytes, headers=None):
    return await client.put(f"/uploads/{upload_id}/chunks/{index}",
                            headers=headers or _token(OWNER), content=data)


async def _seed_users():
    """预览即落库之后，resolve-upload 会写 import_sessions（user_id 有外键）——
    真实请求里 token 对应的账号总在库里，这里把它补上。"""
    from _seed import reset_and_seed_users
    from app.database import async_session

    async with async_session() as db:
        await reset_and_seed_users(db, [(OWNER, "import-a", "human"), (OTHER, "import-b", "human")])


async def test_upload_chunks_then_resolve_and_cleanup(migrated_db):
    """完整链路：建会话 → 传片 → 完成 → resolve-upload，响应与 /resolve 一致，用完即删。"""
    await _seed_users()
    payload = json.dumps(RAW, ensure_ascii=False).encode("utf-8")

    async with _client() as client:
        created = await _create(client, len(payload))
        assert created["chunk_size"] == 8 * 1024 * 1024
        assert created["max_bytes"] >= len(payload)
        upload_id = created["upload_id"]

        # 按后端下发的片大小切（4MB 以内就是一片），与前端行为一致
        for i, start in enumerate(range(0, len(payload), created["chunk_size"])):
            part = payload[start:start + created["chunk_size"]]
            put = await _put(client, upload_id, i, part)
            assert put.status_code == 200, put.text
            assert put.json() == {"received": start + len(part), "chunks": i + 1}

        done = await client.post(f"/uploads/{upload_id}/complete",
                                 headers=_token(OWNER))
        assert done.status_code == 200, done.text
        body = done.json()
        assert body["upload_id"] == upload_id
        assert body["size"] == len(payload)
        # complete 额外存档 sha256：业务方要核对时不必再读一遍聚合文件
        assert len(body["sha256"]) == 64

        preview = await client.post("/chat-import/resolve-upload", headers=_token(OWNER),
                                    json={"upload_id": upload_id})
        assert preview.status_code == 200, preview.text
        body = preview.json()
        # import_id 是新契约：其余字段与 /resolve 逐字段相同
        assert set(body) == {"import_id", "transcript", "stats", "warnings", "suggested_summary"}
        assert body["import_id"]
        assert body["transcript"]["origin"]["parser"] == "deepseek.export_raw"
        assert [m["role"] for m in body["transcript"]["messages"]] == [
            "user", "assistant", "user"]
        assert body["stats"]["messages"] == 3

        # 与 /resolve 同一个响应结构：同一份 payload 走两处，结果必须逐字段相等
        resolved = await client.post(
            "/chat-import/resolve", headers=_token(OWNER),
            json={"source": {"type": "text", "value": payload.decode("utf-8")}})
        assert resolved.status_code == 200, resolved.text
        resolved_body = resolved.json()
        assert resolved_body.pop("import_id") and body.pop("import_id")
        assert resolved_body == body, "响应结构仍要逐字段一致（import_id 之外）"

        # 用完即删：整个上传目录不见了
        assert not (_uploads_dir() / upload_id).exists()


async def test_chunks_can_arrive_out_of_order_and_be_retried(monkeypatch, migrated_db):
    """乱序 + 重传同一片：complete 按序号拼，分片数不会因为重传变多。"""
    await _seed_users()
    from app.services import upload_chunks, upload_policy, upload_policy
    monkeypatch.setattr(upload_policy, "CHUNK_SIZE", 8)

    payload = json.dumps(RAW, ensure_ascii=False).encode("utf-8")
    parts = [payload[i:i + 8] for i in range(0, len(payload), 8)]
    assert len(parts) >= 3

    async with _client() as client:
        created = await _create(client, len(payload))
        assert created["chunk_size"] == 8
        upload_id = created["upload_id"]

        for idx in [len(parts) - 1] + list(range(len(parts) - 1)):
            resp = await _put(client, upload_id, idx, parts[idx])
            assert resp.status_code == 200, resp.text
        again = await _put(client, upload_id, 0, parts[0])
        assert again.json()["chunks"] == len(parts), "重传是覆盖，不是新增分片"

        # 单片超过约定大小：在读取请求体之前就回 413
        too_long = await _put(client, upload_id, 0, b"x" * 9)
        assert too_long.status_code == 413, too_long.text

        done = await client.post(f"/uploads/{upload_id}/complete",
                                 headers=_token(OWNER))
        assert done.status_code == 200, done.text
        preview = await client.post("/chat-import/resolve-upload", headers=_token(OWNER),
                                    json={"upload_id": upload_id})
        assert preview.status_code == 200, preview.text
        assert preview.json()["transcript"]["messages"][0]["content"] == "你好"


async def test_complete_rejects_missing_chunks_or_size_mismatch(monkeypatch):
    """没传齐不能完成；分片总长与声明大小对不上也不收——否则解析到的是半截 JSON。"""
    from app.services import upload_chunks, upload_policy, upload_policy
    monkeypatch.setattr(upload_policy, "CHUNK_SIZE", 8)

    async with _client() as client:
        created = await _create(client, 40)      # 5 片
        upload_id = created["upload_id"]
        assert (await _put(client, upload_id, 0, b"a" * 8)).status_code == 200
        assert (await _put(client, upload_id, 2, b"c" * 8)).status_code == 200
        resp = await client.post(f"/uploads/{upload_id}/complete",
                                 headers=_token(OWNER))
        assert resp.status_code == 409 and "还缺" in resp.json()["detail"], resp.text

        # 补齐片数但总长少 4 字节：声明 40，实际 36
        for idx in (1, 3):
            assert (await _put(client, upload_id, idx, b"x" * 8)).status_code == 200
        assert (await _put(client, upload_id, 4, b"x" * 4)).status_code == 200
        resp = await client.post(f"/uploads/{upload_id}/complete",
                                 headers=_token(OWNER))
        assert resp.status_code == 409 and "不一致" in resp.json()["detail"], resp.text


async def test_declared_size_over_limit_is_413():
    """声明的大小先于任何字节被拦：不让人先传 200MB 再被拒。"""
    from app.services.upload_policy import channel_max_bytes

    # 上限由业务上限派生（不再是独立配置项），所以超限值也从派生函数取
    too_big = channel_max_bytes() + 1
    async with _client() as client:
        resp = await client.post("/uploads", headers=_token(OWNER),
                                 json={"filename": "big.json", "size": too_big,
                                       "purpose": "chat_import"})
        assert resp.status_code == 413, resp.text


async def test_resolve_upload_requires_complete_state():
    async with _client() as client:
        created = await _create(client, 4)
        upload_id = created["upload_id"]
        resp = await client.post("/chat-import/resolve-upload", headers=_token(OWNER),
                                 json={"upload_id": upload_id})
        assert resp.status_code == 409, resp.text


async def test_only_owner_can_continue_complete_or_cancel():
    """meta 里的 user_id 是唯一判据：别人拿到 upload_id 也续不了、完成不了、取消不了。"""
    async with _client() as client:
        created = await _create(client, 4)
        upload_id = created["upload_id"]
        other = _token(OTHER)

        assert (await _put(client, upload_id, 0, b"abcd", headers=other)).status_code == 403
        assert (await client.post(f"/uploads/{upload_id}/complete",
                                  headers=other)).status_code == 403
        assert (await client.delete(f"/uploads/{upload_id}",
                                    headers=other)).status_code == 403
        assert (await client.post("/chat-import/resolve-upload", headers=other,
                                  json={"upload_id": upload_id})).status_code == 403

        # 本人取消：204 且不留响应体；之后完成接口按「不存在」回
        cancel = await client.delete(f"/uploads/{upload_id}", headers=_token(OWNER))
        assert cancel.status_code == 204 and cancel.content == b""
        assert (await client.post(f"/uploads/{upload_id}/complete",
                                  headers=_token(OWNER))).status_code == 404


async def test_unknown_or_malformed_upload_id_is_404():
    async with _client() as client:
        for uid in ("0" * 32, "not-a-uuid"):
            resp = await client.delete(f"/uploads/{uid}", headers=_token(OWNER))
            assert resp.status_code == 404, resp.text
        resp = await client.post("/chat-import/resolve-upload", headers=_token(OWNER),
                                 json={"upload_id": "0" * 32})
        assert resp.status_code == 404, resp.text


async def test_stale_upload_dirs_are_swept_on_next_create():
    """惰性清理：1 小时没完成的目录在下一次新建上传时消失，刚建的目录不动。"""
    from app.services import upload_chunks, upload_policy, upload_policy

    stale = _uploads_dir() / ("a" * 32)
    stale.mkdir(parents=True, exist_ok=True)
    (stale / "meta.json").write_text(json.dumps({
        "user_id": OWNER, "size": 1,
        "created_at": time.time() - upload_chunks.TTL_SECONDS - 60,
    }), encoding="utf-8")

    fresh = _uploads_dir() / ("b" * 32)
    fresh.mkdir(parents=True, exist_ok=True)   # 没有 meta：用目录 mtime，刚建的不该被删

    async with _client() as client:
        await _create(client, 4)

    assert not stale.exists(), "超过 1 小时未完成的目录应被清掉"
    assert fresh.exists(), "刚建的目录不该被误删"
    shutil.rmtree(fresh, ignore_errors=True)



async def test_direct_upload_completes_in_one_request():
    """小文件走直传：一次 POST 到齐，返回的 sha256 与内容一致，业务方按同一套接口取走。"""
    import hashlib

    from app.services import upload_chunks, upload_policy, upload_policy

    payload = json.dumps({"hello": "你好"}, ensure_ascii=False).encode("utf-8")
    async with _client() as client:
        resp = await client.post(
            "/uploads/direct",
            params={"filename": "small.json", "purpose": "chat_import"},
            headers=_token(OWNER),
            content=payload,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["size"] == len(payload)
        assert body["sha256"] == hashlib.sha256(payload).hexdigest()

        got, name = upload_chunks.read_completed_bytes(body["upload_id"], OWNER)
        assert got == payload
        assert name == "small.json"

        # 直传落的就是「已完成」状态：同一套取消接口照样删得掉
        assert (await client.delete("/uploads/" + body["upload_id"],
                                    headers=_token(OWNER))).status_code == 204


async def test_direct_upload_rejects_oversized_body():
    """超过直传上限直接 413（靠 Content-Length 提前拒），前端据此降级到分片。"""
    from app.services import upload_chunks, upload_policy, upload_policy

    big = b"x" * (upload_policy.DIRECT_MAX_BYTES + 1)
    async with _client() as client:
        resp = await client.post("/uploads/direct", params={"filename": "big.bin"},
                                 headers=_token(OWNER), content=big)
        assert resp.status_code == 413, resp.text


async def test_complete_returns_sha256_and_is_idempotent():
    """complete 存档 sha256；重复调用幂等（网络重试不该报错，也不该重算成别的值）。"""
    import hashlib

    payload = b"0123456789abcdef"
    async with _client() as client:
        init = await _create(client, len(payload))
        assert init["direct_max_bytes"] > 0, "init 要把直传阈值一并告诉前端"
        step = init["chunk_size"]
        for index in range(0, len(payload), step):
            await _put(client, init["upload_id"], index // step, payload[index:index + step])

        first = await client.post("/uploads/" + init["upload_id"] + "/complete",
                                  headers=_token(OWNER))
        assert first.status_code == 200, first.text
        assert first.json()["sha256"] == hashlib.sha256(payload).hexdigest()

        again = await client.post("/uploads/" + init["upload_id"] + "/complete",
                                  headers=_token(OWNER))
        assert again.status_code == 200
        assert again.json()["sha256"] == first.json()["sha256"]


async def test_legacy_imports_path_still_serves():
    """旧路径 /imports/uploads 是别名：已发布前端还在调它，改名不能把它删掉。"""
    async with _client() as client:
        resp = await client.post("/imports/uploads", headers=_token(OWNER),
                                 json={"filename": "old.json", "size": 4,
                                       "purpose": "chat_import"})
        assert resp.status_code == 200, resp.text
        uid = resp.json()["upload_id"]
        assert (await client.delete("/imports/uploads/" + uid,
                                    headers=_token(OWNER))).status_code == 204

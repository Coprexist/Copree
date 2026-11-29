"""上传策略的派生关系 —— 这条不变量是「算出来的」，不是「校验拦住的」。

用户看到的症状是「上传失败」，根因却可能是管理员调了业务上限、而通道没跟上。
所以这里钉三件事：通道永远够装业务上限、两个业务口径互不连坐、下限兜住极端配置。
"""
import pytest
import httpx

pytestmark = pytest.mark.anyio

OWNER = 970301
MIB = 1024 * 1024


def _token(user_id: int) -> dict:
    from app.utils.auth import create_access_token
    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": user_id, "username": f"policy-probe-{user_id}", "role": "user"})}


def _client(ip: str = "198.18.0.71") -> httpx.AsyncClient:
    from app.main import app
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 123)), base_url="http://test")


async def _seed():
    from _seed import reset_and_seed_users
    from app.database import async_session

    async with async_session() as db:
        await reset_and_seed_users(db, [(OWNER, "policy-probe", "human")])


def _policy_under(monkeypatch, upload_mb: int, import_mb: int) -> dict:
    """把两个业务上限调成指定值，取当时派生出来的策略。"""
    from app.config import settings
    from app.services import upload_policy

    monkeypatch.setattr(settings, "upload_max_size_mb", upload_mb)
    monkeypatch.setattr(settings, "import_max_size_mb", import_mb)
    return upload_policy.policy()


def test_channel_is_derived_from_the_larger_business_limit(monkeypatch):
    """压小附件不该把导入一起掐死：通道跟着大的那个走。"""
    p = _policy_under(monkeypatch, 5, 32)
    assert p["max_bytes_by_purpose"]["attachment"] == 5 * MIB
    assert p["max_bytes_by_purpose"]["chat_import"] == 32 * MIB
    assert p["channel_max_bytes"] == 32 * MIB


def test_large_business_limit_raises_the_channel(monkeypatch):
    """管理员把上限调到 200MB 时，通道自动跟上——这正是以前会踩的坑。"""
    p = _policy_under(monkeypatch, 200, 32)
    assert p["channel_max_bytes"] == 200 * MIB


def test_channel_floor_survives_tiny_limits(monkeypatch):
    """两个业务上限都被调到 1MB 时，通道仍留出装下几片的余地。"""
    from app.services import upload_policy

    p = _policy_under(monkeypatch, 1, 1)
    assert p["channel_max_bytes"] == upload_policy.CHANNEL_FLOOR_BYTES


def test_chunk_size_and_direct_threshold_are_not_business_config(monkeypatch):
    """片大小与直传阈值是部署契约：业务上限怎么调都不动它们。"""
    from app.services import upload_policy

    before = _policy_under(monkeypatch, 32, 32)
    after = _policy_under(monkeypatch, 200, 1)
    assert before["chunk_size"] == after["chunk_size"] == upload_policy.CHUNK_SIZE
    assert before["direct_max_bytes"] == after["direct_max_bytes"] == upload_policy.DIRECT_MAX_BYTES


async def test_user_limits_endpoint_downlinks_the_policy(migrated_db):
    """前端不再自己写死阈值：这些字段必须从服务端拿得到。"""
    from app.services.upload_policy import CHUNK_SIZE, DIRECT_MAX_BYTES

    async with _client() as client:
        resp = await client.get("/user/config/upload-limits")
        assert resp.status_code == 200, resp.text
        body = resp.json()

    assert body["chunk_size"] == CHUNK_SIZE
    assert body["direct_max_bytes"] == DIRECT_MAX_BYTES
    # 通道上限永远 ≥ 任何业务上限：这条就是前端「文件还是被拒了」的防线
    assert body["channel_max_bytes"] >= max(body["max_bytes_by_purpose"].values())
    assert set(body["max_bytes_by_purpose"]) == {"attachment", "chat_import"}


async def test_import_over_limit_is_rejected(migrated_db, monkeypatch):
    """导入上限调小后必须真的拦住——它以前只靠通道上限，等于没校验。"""
    await _seed()
    from app.config import settings
    from app.services import upload_chunks

    monkeypatch.setattr(settings, "import_max_size_mb", 1)

    payload = b'{"title":"big","messages":[],"pad":"' + b"x" * (2 * MIB) + b'"}'
    async with _client() as client:
        init = await client.post("/uploads", headers=_token(OWNER),
                                 json={"filename": "big.json", "size": len(payload),
                                       "purpose": "chat_import"})
        assert init.status_code == 200, init.text
        body = init.json()
        step = body["chunk_size"]
        for i in range(0, len(payload), step):
            put = await client.put(f"/uploads/{body['upload_id']}/chunks/{i // step}",
                                   headers=_token(OWNER), content=payload[i:i + step])
            assert put.status_code == 200, put.text
        done = await client.post(f"/uploads/{body['upload_id']}/complete", headers=_token(OWNER))
        assert done.status_code == 200, done.text

        resp = await client.post("/chat-import/resolve-upload", headers=_token(OWNER),
                                 json={"upload_id": body["upload_id"]})
        assert resp.status_code == 413, resp.text
        assert "1MB" in resp.json()["detail"]
        # 被拒时临时聚合文件也删掉，不留着等过期
        assert not (upload_chunks.UPLOAD_CHUNKS_DIR / body["upload_id"]).exists()

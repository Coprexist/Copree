"""协议清单与「自定义厂商选协议」的接口契约。

守四件事：

1. 协议清单只列已实现的协议，按类别过滤；
2. 自定义厂商必须声明协议，类别不符或未知协议在保存时就拒；
3. 实时语音必须带 wss 通话端点，其余类别不保存它；
4. 从内置预设接入的厂商，协议由预设决定。
"""
import httpx
from sqlalchemy import text


async def _seed() -> None:
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "users", "user_api_providers", "user_api_profiles")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '主人', 'x', 'human', 'user', true)"
        ))
        await db.commit()


def _client() -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 1)),
        base_url="http://test",
    )


def _headers() -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": 1, "username": "主人", "role": "user"})}


async def test_protocol_list_is_filtered_by_kind():
    await _seed()
    async with _client() as client:
        llm = await client.get("/user/api-config/protocols?kind=llm", headers=_headers())
        voice = await client.get("/user/api-config/protocols?kind=voice", headers=_headers())
        realtime = await client.get("/user/api-config/protocols?kind=realtime", headers=_headers())

    assert {row["key"] for row in llm.json()["protocols"]} >= {
        "openai-chat", "azure-openai-chat"}
    assert {row["key"] for row in voice.json()["protocols"]} >= {
        "breeze-tts", "minimax-tts", "openai-speech"}
    assert {row["key"] for row in realtime.json()["protocols"]} >= {
        "qwen-live", "openai-realtime"}
    for row in llm.json()["protocols"]:
        assert row["label"] and row["summary"]

    # 协议族与分支：同族的多家厂商共用一个族，只在分支上不同
    llm_rows = {row["key"]: row for row in llm.json()["protocols"]}
    assert llm_rows["openai-chat"]["family"] == llm_rows["azure-openai-chat"]["family"]
    assert llm_rows["openai-chat"]["family_label"] == llm_rows["azure-openai-chat"]["family_label"]
    assert llm_rows["openai-chat"]["branch"] != llm_rows["azure-openai-chat"]["branch"]

    voice_rows = {row["key"]: row for row in voice.json()["protocols"]}
    assert voice_rows["openai-speech"]["family"] == voice_rows["azure-openai-speech"]["family"]
    assert voice_rows["elevenlabs-tts"]["family"] == voice_rows["breeze-tts"]["family"]
    assert voice_rows["breeze-tts"]["family"] != voice_rows["openai-speech"]["family"]

    realtime_rows = {row["key"]: row for row in realtime.json()["protocols"]}
    assert (realtime_rows["openai-realtime"]["family"]
            == realtime_rows["azure-openai-realtime"]["family"])


async def test_custom_speech_provider_declares_protocol():
    await _seed()
    async with _client() as client:
        resp = await client.post(
            "/user/api-config/providers",
            json={"kind": "voice", "name": "自建网关", "protocol": "openai-speech",
                  "base_url": "https://tts.example.com/v1"},
            headers=_headers(),
        )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["protocol"] == "openai-speech"
    assert body["protocol_label"]
    assert body["protocol_family"] == "openai-speech"
    assert body["protocol_family_label"]
    assert body["protocol_branch"] == "openai"
    assert body["protocol_branch_label"]


async def test_protocol_must_match_kind():
    await _seed()
    async with _client() as client:
        resp = await client.post(
            "/user/api-config/providers",
            json={"kind": "voice", "name": "错配", "protocol": "openai-chat",
                  "base_url": "https://x.test"},
            headers=_headers(),
        )
    assert resp.status_code == 400
    assert "不匹配" in resp.json()["detail"]


async def test_unknown_protocol_is_rejected():
    await _seed()
    async with _client() as client:
        resp = await client.post(
            "/user/api-config/providers",
            json={"kind": "voice", "name": "未知", "protocol": "nope",
                  "base_url": "https://x.test"},
            headers=_headers(),
        )
    assert resp.status_code == 400
    assert "未知" in resp.json()["detail"]


async def test_realtime_provider_needs_ws_url():
    await _seed()
    async with _client() as client:
        missing = await client.post(
            "/user/api-config/providers",
            json={"kind": "realtime", "name": "无端点", "protocol": "qwen-live",
                  "base_url": "https://dashscope.aliyuncs.com"},
            headers=_headers(),
        )
        ok = await client.post(
            "/user/api-config/providers",
            json={"kind": "realtime", "name": "有端点", "protocol": "qwen-live",
                  "base_url": "https://dashscope.aliyuncs.com",
                  "ws_url": "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"},
            headers=_headers(),
        )

    assert missing.status_code == 400
    assert "wss" in missing.json()["detail"]
    assert ok.status_code == 201, ok.text
    assert ok.json()["ws_url"].startswith("wss://")


async def test_preset_provider_takes_protocol_from_preset():
    await _seed()
    async with _client() as client:
        resp = await client.post(
            "/user/api-config/providers/connect",
            json={"kind": "realtime", "preset_keys": ["qwen-audio-live"]},
            headers=_headers(),
        )
    assert resp.status_code == 201, resp.text
    created = resp.json()["created"][0]
    assert created["protocol"] == "qwen-live"
    assert created["ws_url"].startswith("wss://")

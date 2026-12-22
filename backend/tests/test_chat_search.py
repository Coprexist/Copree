"""会话内消息搜索与定位窗口：字面匹配、分页、撤回排除、附件名命中与越权拒绝。"""
import json

import httpx
from sqlalchemy import text

GROUP_A, GROUP_B = 701, 702
DM_SESSION, OTHER_DM = "1_41", "2_41"


async def _seed():
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "messages", "dm_messages", "dm_sessions", "group_members", "groups",
                    "agents", "users")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '甲', 'x', 'human', 'user', true), "
            "(2, '乙', 'x', 'human', 'user', true), "
            "(3, '丙', 'x', 'human', 'user', true), "
            "(41, '浮生', 'x', 'ai', 'user', true)"
        ))
        await db.execute(text(
            f"INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar) VALUES "
            f"({GROUP_A}, '甲群', 'human', 1, 'default', true), "
            f"({GROUP_B}, '乙群', 'human', 3, 'default', true)"
        ))
        await db.execute(text(
            f"INSERT INTO group_members (group_id, member_type, member_id, role) VALUES "
            f"({GROUP_A}, 'human', 1, 'owner'), ({GROUP_A}, 'human', 2, 'member'), "
            f"({GROUP_B}, 'human', 3, 'owner')"
        ))
        await db.execute(text(
            "INSERT INTO messages (id, group_id, sender_type, sender_id, content) VALUES "
            f"(1, {GROUP_A}, 'human', 1, '今天进度不错'), "
            f"(2, {GROUP_A}, 'human', 2, '这条进度已撤回'), "
            f"(3, {GROUP_A}, 'human', 1, '已经 100% 完成'), "
            f"(4, {GROUP_A}, 'human', 2, '进度报告在这里')"
        ))
        attachments = [{
            "file_id": 55, "path": "x/季度报告.pdf", "name": "季度报告.pdf",
            "size": 2048, "mime_type": "application/pdf",
        }]
        await db.execute(text(
            "INSERT INTO messages (id, group_id, sender_type, sender_id, content, attachments) VALUES "
            f"(5, {GROUP_A}, 'human', 2, '看看这个', CAST(:att AS JSONB))"
        ), {"att": json.dumps(attachments)})
        await db.execute(text(
            "INSERT INTO messages (id, group_id, sender_type, sender_id, content) VALUES "
            f"(6, {GROUP_A}, 'human', 1, '进度更新'), "
            f"(7, {GROUP_A}, 'human', 1, '随便聊聊'), "
            f"(8, {GROUP_B}, 'human', 3, '进度在别的群')"
        ))
        await db.execute(text("UPDATE messages SET revoked_at = now() WHERE id = 2"))

        await db.execute(text(
            "INSERT INTO dm_sessions (session_id, user1_id, user2_id) VALUES "
            "(:s1, 1, 41), (:s2, 2, 41)"
        ), {"s1": DM_SESSION, "s2": OTHER_DM})
        await db.execute(text(
            "INSERT INTO dm_messages (id, session_id, sender_id, content, message_type) VALUES "
            "(1, :s1, 1, '周末去爬山吗', 'normal'), "
            "(2, :s1, 41, '周末在赶进度', 'normal'), "
            "(3, :s1, 1, '进度？', 'normal'), "
            "(4, :s1, 41, '爬山的事之后再说', 'normal'), "
            "(5, :s2, 2, '进度只在另一个私信', 'normal')"
        ), {"s1": DM_SESSION, "s2": OTHER_DM})
        await db.commit()


def _token(user_id: int, name: str) -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": user_id, "username": name, "role": "user"})}


def _client(ip: str = "127.0.0.1") -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 123)), base_url="http://test",
    )


async def test_group_search_matches_literally_and_skips_revoked(migrated_db):
    from app.chat.message_search import search_group_messages
    from app.database import async_session

    await _seed()
    async with async_session() as db:
        out = await search_group_messages(db, GROUP_A, "进度")
        assert out["total"] == 3, out
        assert [item["id"] for item in out["results"]] == [6, 4, 1], out["results"]
        assert out["results"][0]["sender_name"] == "甲", out["results"][0]
        assert "进度" in out["results"][0]["snippet"]
        assert all(item["id"] != 2 for item in out["results"]), "撤回消息不得进入结果"

        by_name = await search_group_messages(db, GROUP_A, "季度")
        assert by_name["total"] == 1, by_name
        hit = by_name["results"][0]
        assert hit["id"] == 5 and hit["matched_in"] == "attachment"
        assert hit["snippet"] == "[附件] 季度报告.pdf", hit

        # LIKE 通配符按字面匹配：% 只命中正文含 % 的那条，_ 不当作任意单字符
        percent = await search_group_messages(db, GROUP_A, "%")
        assert [item["id"] for item in percent["results"]] == [3], percent
        underscore = await search_group_messages(db, GROUP_A, "_")
        assert underscore["total"] == 0, underscore

        other = await search_group_messages(db, GROUP_B, "进度")
        assert [item["id"] for item in other["results"]] == [8], other


async def test_group_search_paginates_and_shares_sender_identity(migrated_db):
    from app.chat.message_search import search_group_messages
    from app.database import async_session

    await _seed()
    async with async_session() as db:
        first = await search_group_messages(db, GROUP_A, "进度", limit=2)
        assert [item["id"] for item in first["results"]] == [6, 4], first
        assert first["total"] == 3 and first["has_more"] is True, first
        assert first["results"][1]["sender_name"] == "乙", first["results"][1]

        second = await search_group_messages(db, GROUP_A, "进度", limit=2, before_id=4)
        assert [item["id"] for item in second["results"]] == [1], second
        assert second["total"] == 3 and second["has_more"] is False, second


async def test_group_search_route_requires_membership_and_nonempty_query(migrated_db):
    await _seed()
    async with _client() as client:
        ok = await client.get(f"/gm/{GROUP_A}/messages/search", params={"q": "进度"},
                              headers=_token(2, "乙"))
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["total"] == 3 and [item["id"] for item in body["results"]] == [6, 4, 1], body

        outsider = await client.get(f"/gm/{GROUP_A}/messages/search", params={"q": "进度"},
                                    headers=_token(3, "丙"))
        assert outsider.status_code == 403, outsider.text

        blank = await client.get(f"/gm/{GROUP_A}/messages/search", params={"q": "   "},
                                 headers=_token(2, "乙"))
        assert blank.status_code == 400, blank.text


async def test_dm_search_limits_to_session_members(migrated_db):
    from app.chat.message_search import search_dm_messages
    from app.database import async_session

    await _seed()
    async with async_session() as db:
        out = await search_dm_messages(db, DM_SESSION, 1, "进度")
        assert out["total"] == 2, out
        assert [item["id"] for item in out["results"]] == [3, 2], out["results"]
        assert out["results"][0]["sender_name"] == "甲", out["results"][0]
        assert out["results"][1]["sender_type"] == "ai", out["results"][1]
        assert all(item["id"] != 5 for item in out["results"]), "不能搜到其他私信"

        for session_id, user_id in ((DM_SESSION, 2), (DM_SESSION, 3), ("9_9", 1)):
            try:
                await search_dm_messages(db, session_id, user_id, "进度")
            except ValueError:
                continue
            raise AssertionError(f"{session_id} / {user_id} 不该被放行")

    async with _client() as client:
        ok = await client.get(f"/dm/{DM_SESSION}/messages/search", params={"q": "进度"},
                              headers=_token(1, "甲"))
        assert ok.status_code == 200, ok.text
        assert ok.json()["total"] == 2
        denied = await client.get(f"/dm/{DM_SESSION}/messages/search", params={"q": "进度"},
                                  headers=_token(3, "丙"))
        assert denied.status_code == 400, denied.text


async def test_group_around_returns_continuous_window_and_boundaries(migrated_db):
    from app.chat.message_search import get_group_messages_around
    from app.database import async_session

    await _seed()
    async with async_session() as db:
        window = await get_group_messages_around(db, GROUP_A, 4, limit=5)
        assert [m["id"] for m in window["messages"]] == [2, 3, 4, 5, 6], window
        assert window["has_more_before"] is True and window["has_more_after"] is True, window
        revoked = window["messages"][0]
        assert revoked["revoked"] is True and revoked["content"] == "", revoked
        assert revoked["sender_name"] == "乙", revoked

        whole = await get_group_messages_around(db, GROUP_A, 4, limit=80)
        assert [m["id"] for m in whole["messages"]] == [1, 2, 3, 4, 5, 6, 7], whole
        assert whole["has_more_before"] is False and whole["has_more_after"] is False, whole

        try:
            await get_group_messages_around(db, GROUP_A, 8)
        except LookupError:
            pass
        else:
            raise AssertionError("其他群的消息不得作为定位目标")

    async with _client() as client:
        resp = await client.get(f"/gm/{GROUP_A}/messages/around", params={"message_id": 4, "limit": 5},
                                headers=_token(2, "乙"))
        assert resp.status_code == 200, resp.text
        assert [m["id"] for m in resp.json()["messages"]] == [2, 3, 4, 5, 6]
        missing = await client.get(f"/gm/{GROUP_A}/messages/around", params={"message_id": 9999},
                                   headers=_token(2, "乙"))
        assert missing.status_code == 404, missing.text
        outsider = await client.get(f"/gm/{GROUP_A}/messages/around", params={"message_id": 4},
                                    headers=_token(3, "丙"))
        assert outsider.status_code == 403, outsider.text


async def test_dm_around_returns_window_and_rejects_other_sessions(migrated_db):
    from app.chat.message_search import get_dm_messages_around
    from app.database import async_session

    await _seed()
    async with async_session() as db:
        window = await get_dm_messages_around(db, DM_SESSION, 1, 2, limit=3)
        assert [m["id"] for m in window["messages"]] == [1, 2, 3], window
        assert window["has_more_before"] is False and window["has_more_after"] is True, window
        assert window["messages"][0]["sender_name"] == "甲", window["messages"][0]
        assert window["messages"][1]["sender_type"] == "ai", window["messages"][1]

        for message_id, user_id in ((5, 1), (2, 2), (9999, 1)):
            try:
                await get_dm_messages_around(db, DM_SESSION, user_id, message_id)
            except (LookupError, ValueError):
                continue
            raise AssertionError(f"消息 {message_id} / 用户 {user_id} 不该被放行")

    async with _client() as client:
        resp = await client.get(f"/dm/{DM_SESSION}/messages/around", params={"message_id": 2, "limit": 3},
                                headers=_token(1, "甲"))
        assert resp.status_code == 200, resp.text
        assert [m["id"] for m in resp.json()["messages"]] == [1, 2, 3]
        wrong = await client.get(f"/dm/{DM_SESSION}/messages/around", params={"message_id": 5},
                                 headers=_token(1, "甲"))
        assert wrong.status_code == 404, wrong.text
        denied = await client.get(f"/dm/{DM_SESSION}/messages/around", params={"message_id": 2},
                                  headers=_token(3, "丙"))
        assert denied.status_code == 400, denied.text

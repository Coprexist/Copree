"""已读位与未读计数契约：群聊与私信统一以消息 id 作为已读位。

已读位只前进不回退；未读消息满足 id 大于已读位且不是自己发出的消息；
first_unread_message_id 取未读消息中 id 最小的一条。已读位为 NULL 时按 0 计算。
"""
import httpx
from sqlalchemy import text


def _client(ip: str) -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 123)), base_url="http://test"
    )


def _token(user_id: int, name: str) -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": user_id, "username": name, "role": "user"})}


async def _seed_group():
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "messages", "group_members", "groups", "users")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type) VALUES "
            "(1, '甲', 'x', 'human'), (2, '乙', 'x', 'human'), (3, '丙', 'x', 'human')"
        ))
        await db.execute(text(
            "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar) VALUES "
            "(100, '测试群', 'human', 1, 'default', true), "
            "(101, '另一群', 'human', 1, 'default', true)"
        ))
        await db.execute(text(
            "INSERT INTO group_members (group_id, member_type, member_id, role) VALUES "
            "(100, 'human', 1, 'owner'), (100, 'human', 2, 'member'), "
            "(101, 'human', 1, 'owner'), (101, 'human', 2, 'member')"
        ))
        ids = []
        for sender, content in [(2, "第一条"), (1, "我发的"), (2, "第二条"), (2, "第三条")]:
            mid = (await db.execute(text(
                "INSERT INTO messages (group_id, sender_type, sender_id, content) "
                "VALUES (100, 'human', :s, :c) RETURNING id"
            ), {"s": sender, "c": content})).scalar()
            ids.append(int(mid))
        other_mid = (await db.execute(text(
            "INSERT INTO messages (group_id, sender_type, sender_id, content) "
            "VALUES (101, 'human', 2, '别的群') RETURNING id"
        ))).scalar()
        await db.commit()
    return ids, int(other_mid)


async def _seed_dm():
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "dm_messages", "dm_sessions", "users")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type) VALUES "
            "(1, '甲', 'x', 'human'), (41, '乙', 'x', 'human')"
        ))
        await db.execute(text(
            "INSERT INTO dm_sessions (session_id, user1_id, user2_id, last_message_at) "
            "VALUES ('1_41', 1, 41, '2026-10-01 10:00:00')"
        ))
        ids = []
        for sender, content in [(1, "甲说"), (41, "乙一"), (1, "甲又说"), (41, "乙二"), (41, "乙三")]:
            mid = (await db.execute(text(
                "INSERT INTO dm_messages (session_id, sender_id, content, message_type) "
                "VALUES ('1_41', :s, :c, 'normal') RETURNING id"
            ), {"s": sender, "c": content})).scalar()
            ids.append(int(mid))
        await db.execute(text(
            "UPDATE dm_sessions SET last_message_id = :mid WHERE session_id = '1_41'"
        ), {"mid": ids[-1]})
        await db.commit()
    return ids


async def test_group_unread_uses_read_position_and_excludes_self(migrated_db):
    from app.chat.gm import list_user_groups
    from app.chat.unread import group_unread_map
    from app.database import async_session
    from app.models.group import GroupMember
    from sqlalchemy import select

    ids, other_mid = await _seed_group()
    async with async_session() as db:
        result = await group_unread_map(db, [100, 101, 999], 1)
        assert result[100]["unread_count"] == 3, result
        assert result[100]["first_unread_message_id"] == ids[0]
        assert result[101]["unread_count"] == 1
        assert result[101]["first_unread_message_id"] == other_mid
        assert result[999] == {"unread_count": 0, "first_unread_message_id": None}

        peer = await group_unread_map(db, [100], 2)
        assert peer[100]["unread_count"] == 1, "乙只看到甲发的那条，自己发的三条不算"
        assert peer[100]["first_unread_message_id"] == ids[1]

        groups = await list_user_groups(db, 1)
        g100 = next(g for g in groups if g["id"] == 100)
        assert g100["unread_count"] == 3
        assert g100["first_unread_message_id"] == ids[0]

        member = (await db.execute(select(GroupMember).where(
            GroupMember.group_id == 100,
            GroupMember.member_type == "human",
            GroupMember.member_id == 1,
        ))).scalar_one()
        member.last_read_message_id = ids[2]
        await db.flush()
        after = await group_unread_map(db, [100], 1)
        assert after[100]["unread_count"] == 1
        assert after[100]["first_unread_message_id"] == ids[3]


async def test_group_read_endpoint_partial_monotonic_and_validation(migrated_db):
    ids, other_mid = await _seed_group()
    from app.database import async_session

    async with async_session() as db:
        await db.execute(text(
            "UPDATE groups SET announcement = '公告', "
            "announcement_updated_at = '2020-01-01 00:00:00' WHERE id = 100"
        ))
        await db.commit()

    async with _client("198.18.0.51") as client:
        headers = _token(1, "甲")
        before = await client.get("/groups/100/unread", headers=headers)
        assert before.status_code == 200, before.text
        assert before.json()["unread_count"] == 3
        assert before.json()["first_unread_message_id"] == ids[0]
        assert before.json()["has_announcement"] is True

        read = await client.post(
            "/groups/100/read", json={"last_read_message_id": ids[2]}, headers=headers,
        )
        assert read.status_code == 200, read.text
        read_body = read.json()
        assert read_body["ok"] is True and read_body["updated"] is True, read_body
        assert read_body["unread_count"] == 1, read_body
        assert read_body["first_unread_message_id"] == ids[3], read_body
        assert read_body["last_read_message_id"] == ids[2], read_body
        assert read_body["last_message_id"] == ids[3], read_body

        partial = await client.get("/groups/100/unread", headers=headers)
        body = partial.json()
        assert body["unread_count"] == 1, body
        assert body["first_unread_message_id"] == ids[3]
        assert body["has_announcement"] is False, "last_read_at 已写为当前时间，公告不再提示"

        # 更小的已读位不能回退
        older = await client.post(
            "/groups/100/read", json={"last_read_message_id": ids[0]}, headers=headers,
        )
        assert older.status_code == 200
        after_older = await client.get("/groups/100/unread", headers=headers)
        assert after_older.json()["unread_count"] == 1
        assert after_older.json()["first_unread_message_id"] == ids[3]

        # 消息不属于该群时返回 400
        invalid = await client.post(
            "/groups/100/read", json={"last_read_message_id": other_mid}, headers=headers,
        )
        assert invalid.status_code == 400, invalid.text

        # 不传 body 时推进到该群当前最大消息 id
        full = await client.post("/groups/100/read", headers=headers)
        assert full.status_code == 200, full.text
        full_body = full.json()
        assert full_body["updated"] is True, full_body
        assert full_body["unread_count"] == 0, full_body
        assert full_body["first_unread_message_id"] is None, full_body
        assert full_body["last_read_message_id"] == ids[3], full_body
        assert full_body["last_message_id"] == ids[3], full_body
        after_full = await client.get("/groups/100/unread", headers=headers)
        assert after_full.json()["unread_count"] == 0
        assert after_full.json()["first_unread_message_id"] is None

    async with async_session() as db:
        row = (await db.execute(text(
            "SELECT last_read_message_id FROM group_members "
            "WHERE group_id = 100 AND member_type = 'human' AND member_id = 1"
        ))).scalar()
    assert row == ids[3], "未传 last_read_message_id 时取该群当前最大消息 id"


async def test_new_member_join_does_not_count_history(migrated_db):
    from app.chat.gm import add_member
    from app.chat.unread import group_unread_map
    from app.database import async_session

    ids, _ = await _seed_group()
    async with async_session() as db:
        member = await add_member(db, 100, "human", 3)
        assert member.last_read_message_id == ids[3], "入群时已读位记为该群当前最大消息 id"
        await db.flush()
        joined = await group_unread_map(db, [100], 3)
        assert joined[100] == {"unread_count": 0, "first_unread_message_id": None}

        new_id = (await db.execute(text(
            "INSERT INTO messages (group_id, sender_type, sender_id, content) "
            "VALUES (100, 'human', 2, '入群后') RETURNING id"
        ))).scalar()
        await db.flush()
        after = await group_unread_map(db, [100], 3)
        assert after[100]["unread_count"] == 1
        assert after[100]["first_unread_message_id"] == int(new_id)

        await db.execute(text(
            "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar) "
            "VALUES (102, '空群', 'human', 1, 'default', true)"
        ))
        empty_member = await add_member(db, 102, "human", 3)
        assert empty_member.last_read_message_id is None, "空群没有消息，已读位保持 NULL"

        first_id = (await db.execute(text(
            "INSERT INTO messages (group_id, sender_type, sender_id, content) "
            "VALUES (102, 'human', 2, '第一条') RETURNING id"
        ))).scalar()
        await db.flush()
        empty_after = await group_unread_map(db, [102], 3)
        assert empty_after[102]["unread_count"] == 1
        assert empty_after[102]["first_unread_message_id"] == int(first_id)


async def test_dm_unread_uses_read_position_and_excludes_self(migrated_db):
    from app.chat.dm import list_dm_sessions
    from app.chat.unread import dm_unread_map
    from app.database import async_session

    ids = await _seed_dm()
    async with async_session() as db:
        me = await dm_unread_map(db, ["1_41"], 1)
        assert me["1_41"]["unread_count"] == 3, me
        assert me["1_41"]["first_unread_message_id"] == ids[1]
        peer = await dm_unread_map(db, ["1_41"], 41)
        assert peer["1_41"]["unread_count"] == 2, "乙只看到甲发的两条，自己发的不算未读"
        assert peer["1_41"]["first_unread_message_id"] == ids[0]

        sessions = await list_dm_sessions(db, 1)
        s = next(x for x in sessions if x["session_id"] == "1_41")
        assert s["unread_count"] == 3
        assert s["first_unread_message_id"] == ids[1]
        assert s["last_message_id"] == ids[-1]


async def test_dm_read_endpoint_partial_monotonic_and_validation(migrated_db):
    ids = await _seed_dm()
    from app.database import async_session

    async with async_session() as db:
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type) VALUES (99, '丙', 'x', 'human')"
        ))
        await db.execute(text(
            "INSERT INTO dm_sessions (session_id, user1_id, user2_id, last_message_at) "
            "VALUES ('1_99', 1, 99, '2026-09-01 10:00:00')"
        ))
        other_id = (await db.execute(text(
            "INSERT INTO dm_messages (session_id, sender_id, content, message_type) "
            "VALUES ('1_99', 99, '别的会话', 'normal') RETURNING id"
        ))).scalar()
        await db.commit()

    async with _client("198.18.0.52") as client:
        headers = _token(1, "甲")
        read = await client.post(
            "/dm/1_41/read", json={"last_read_message_id": ids[3]}, headers=headers,
        )
        assert read.status_code == 200, read.text
        read_body = read.json()
        assert read_body["ok"] is True and read_body["read_count"] == 2, read_body
        assert read_body["unread_count"] == 1, read_body
        assert read_body["first_unread_message_id"] == ids[4], read_body
        assert read_body["last_read_message_id"] == ids[3], read_body
        assert read_body["last_message_id"] == ids[4], read_body

        sessions = (await client.get("/dm/sessions", headers=headers)).json()
        s = next(x for x in sessions if x["session_id"] == "1_41")
        assert s["unread_count"] == 1
        assert s["first_unread_message_id"] == ids[4]

        # 更小的已读位不能回退
        older = await client.post(
            "/dm/1_41/read", json={"last_read_message_id": ids[1]}, headers=headers,
        )
        assert older.status_code == 200 and older.json()["read_count"] == 0
        sessions = (await client.get("/dm/sessions", headers=headers)).json()
        s = next(x for x in sessions if x["session_id"] == "1_41")
        assert s["unread_count"] == 1
        assert s["first_unread_message_id"] == ids[4]

        # 消息不属于该会话时返回 400
        invalid = await client.post(
            "/dm/1_41/read", json={"last_read_message_id": int(other_id)}, headers=headers,
        )
        assert invalid.status_code == 400, invalid.text

        # 不传 body 时推进到该会话当前最大消息 id
        full = await client.post("/dm/1_41/read", headers=headers)
        assert full.status_code == 200
        full_body = full.json()
        assert full_body["ok"] is True and full_body["read_count"] == 1, full_body
        assert full_body["unread_count"] == 0, full_body
        assert full_body["first_unread_message_id"] is None, full_body
        assert full_body["last_read_message_id"] == ids[4], full_body
        assert full_body["last_message_id"] == ids[4], full_body
        sessions = (await client.get("/dm/sessions", headers=headers)).json()
        s = next(x for x in sessions if x["session_id"] == "1_41")
        assert s["unread_count"] == 0
        assert s["first_unread_message_id"] is None

    async with async_session() as db:
        row = (await db.execute(text(
            "SELECT user1_last_read_message_id, user2_last_read_message_id "
            "FROM dm_sessions WHERE session_id = '1_41'"
        ))).one()
        assert row[0] == ids[4], "未传 last_read_message_id 时会话最大消息 id 写入当前用户已读位"
        assert row[1] is None, "对方已读位不受影响"
        own_unread = (await db.execute(text(
            "SELECT count(*) FROM dm_messages "
            "WHERE session_id = '1_41' AND sender_id = 41 AND read_at IS NULL"
        ))).scalar()
        assert own_unread == 0, "已读位以内的对方消息 read_at 同步补齐"


async def test_dm_get_messages_does_not_toggle_read_state(migrated_db):
    ids = await _seed_dm()
    from app.database import async_session

    async with _client("198.18.0.53") as client:
        headers = _token(1, "甲")
        msgs = await client.get("/dm/1_41/messages", headers=headers)
        assert msgs.status_code == 200, msgs.text
        detail = await client.get("/dm/1_41", headers=headers)
        assert detail.status_code == 200, detail.text

        sessions = (await client.get("/dm/sessions", headers=headers)).json()
        s = next(x for x in sessions if x["session_id"] == "1_41")
        assert s["unread_count"] == 3
        assert s["first_unread_message_id"] == ids[1]

    async with async_session() as db:
        pos = (await db.execute(text(
            "SELECT user1_last_read_message_id FROM dm_sessions WHERE session_id = '1_41'"
        ))).scalar()
        read_rows = (await db.execute(text(
            "SELECT count(*) FROM dm_messages "
            "WHERE session_id = '1_41' AND sender_id != 1 AND read_at IS NOT NULL"
        ))).scalar()
    assert pos is None, "GET 消息与 GET 会话详情都不推进已读位"
    assert read_rows == 0, "GET 消息与 GET 会话详情都不写 read_at"


async def test_dm_send_sets_sender_position_and_peer_read_at(migrated_db):
    ids = await _seed_dm()
    from app.chat.dm import send_dm_message
    from app.chat.unread import dm_unread_map
    from app.database import async_session

    async with async_session() as db:
        payload = await send_dm_message(
            db, "1_41", sender_id=1, content="回复", skip_friendship_check=True,
        )
        await db.commit()

    async with async_session() as db:
        row = (await db.execute(text(
            "SELECT user1_last_read_message_id, user2_last_read_message_id "
            "FROM dm_sessions WHERE session_id = '1_41'"
        ))).one()
        assert row[0] == int(payload["id"]), "发送者的已读位推进到本条新消息"
        assert row[1] is None, "对方已读位不变"
        unread_peer_read = (await db.execute(text(
            "SELECT count(*) FROM dm_messages "
            "WHERE session_id = '1_41' AND sender_id = 41 AND read_at IS NULL"
        ))).scalar()
        assert unread_peer_read == 0, "回复即已读补齐对方消息的 read_at"

        mine = await dm_unread_map(db, ["1_41"], 1)
        assert mine["1_41"] == {"unread_count": 0, "first_unread_message_id": None}
        peer = await dm_unread_map(db, ["1_41"], 41)
        assert peer["1_41"]["unread_count"] == 3, "甲原有的两条消息加新回复对乙都是未读"
        assert peer["1_41"]["first_unread_message_id"] == ids[0]

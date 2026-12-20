"""消息分页契约：相同 created_at 的消息按 id 兜底排序。

私信与会话列表的未读区间依赖消息顺序：首屏要以 id 上最新的一条结尾，before_id 与 after_id
分别沿 id 向前、向后取紧贴游标的一页。同时间戳消息只按 created_at 排序时，数据库可以返回
不稳定顺序，前端按数组末项推进已读位就会漏掉最新一条未读消息。
"""
from sqlalchemy import text


async def _seed_dm(db):
    for sender, content in [(1, "一"), (41, "二"), (1, "三"), (41, "四"), (41, "五")]:
        mid = (await db.execute(text(
            "INSERT INTO dm_messages (session_id, sender_id, content, message_type, created_at) "
            "VALUES ('1_41', :sender, :content, 'normal', '2026-12-19 13:31:26.802308') RETURNING id"
        ), {"sender": sender, "content": content})).scalar()
    ids = [int(row[0]) for row in (await db.execute(text(
        "SELECT id FROM dm_messages WHERE session_id = '1_41' ORDER BY id"
    ))).all()]
    await db.execute(text(
        "UPDATE dm_sessions SET last_message_id = :mid, last_message_at = "
        "'2026-12-19 13:31:26.802308' WHERE session_id = '1_41'"
    ), {"mid": ids[-1]})
    return ids


async def _seed_group(db):
    await db.execute(text(
        "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar) "
        "VALUES (100, '测试群', 'human', 1, 'default', true)"
    ))
    await db.execute(text(
        "INSERT INTO group_members (group_id, member_type, member_id, role) VALUES "
        "(100, 'human', 1, 'owner'), (100, 'human', 2, 'member')"
    ))
    for content in ["一", "二", "三", "四", "五"]:
        await db.execute(text(
            "INSERT INTO messages (group_id, sender_type, sender_id, content, created_at) "
            "VALUES (100, 'human', 2, :content, '2026-12-19 13:31:26.802308')"
        ), {"content": content})
    ids = [int(row[0]) for row in (await db.execute(text(
        "SELECT id FROM messages WHERE group_id = 100 ORDER BY id"
    ))).all()]
    return ids


async def test_dm_pagination_orders_tied_timestamps_by_id(migrated_db):
    from app.chat.dm import get_dm_messages
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "dm_messages", "dm_sessions", "users")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '甲', 'x', 'human', 'user', true), (41, '乙', 'x', 'human', 'user', true)"
        ))
        await db.execute(text(
            "INSERT INTO dm_sessions (session_id, user1_id, user2_id) VALUES ('1_41', 1, 41)"
        ))
        ids = await _seed_dm(db)
        await db.commit()

    async with async_session() as db:
        initial = await get_dm_messages(db, "1_41", 1, limit=2)
        assert [m["id"] for m in initial] == ids[3:5], "首屏按 id 升序，末条是最新消息"

        before = await get_dm_messages(db, "1_41", 1, limit=2, before_id=ids[3])
        assert [m["id"] for m in before] == ids[1:3], "before_id 紧贴游标向前取一页"

        after = await get_dm_messages(db, "1_41", 1, limit=2, after_id=ids[2])
        assert [m["id"] for m in after] == ids[3:5], "after_id 紧贴游标向后取一页"


async def test_group_pagination_orders_tied_timestamps_by_id(migrated_db):
    from app.chat.gm import get_gm_messages
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "messages", "group_members", "groups", "users")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '甲', 'x', 'human', 'user', true), (2, '乙', 'x', 'human', 'user', true)"
        ))
        ids = await _seed_group(db)
        await db.commit()

    async with async_session() as db:
        initial = await get_gm_messages(db, 100, limit=2)
        assert [m.id for m in initial] == ids[3:5], "首屏按 id 升序，末条是最新消息"

        before = await get_gm_messages(db, 100, limit=2, before_id=ids[3])
        assert [m.id for m in before] == ids[1:3], "before_id 紧贴游标向前取一页"

        after = await get_gm_messages(db, 100, limit=2, after_id=ids[2])
        assert [m.id for m in after] == ids[3:5], "after_id 紧贴游标向后取一页"

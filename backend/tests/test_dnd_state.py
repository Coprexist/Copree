"""免打扰状态（2026-12-19）

1. 取消后的哨兵值与已过期时间不再被当成正在免打扰；
2. 私信永久免打扰落成远期时间，不再写 NULL；
3. 群聊与私信取消后都恢复为非免打扰。
"""
from datetime import datetime, timedelta

import pytest

pytestmark = pytest.mark.anyio


def test_active_until_hides_expired_values():
    from app.utils.pure.timeutil import active_until, utc_now

    future = utc_now() + timedelta(minutes=10)
    past = utc_now() - timedelta(minutes=1)
    assert active_until(future) == future
    assert active_until(past) is None
    assert active_until(datetime(2000, 1, 1)) is None
    assert active_until(None) is None


async def _seed_dm(db):
    from sqlalchemy import text

    from db_reset import clear

    await clear(db, "dm_sessions", "users")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(1, '甲', 'x', 'human'), (2, '乙', 'x', 'human')"
    ))
    await db.execute(text(
        "INSERT INTO dm_sessions (session_id, user1_id, user2_id) VALUES ('1_2', 1, 2)"
    ))
    await db.commit()


async def test_dm_permanent_dnd_stores_future_time_and_cancels(migrated_db):
    from sqlalchemy import select

    from app.chat.dm import cancel_dm_dnd, is_user_in_dm_dnd, set_dm_dnd
    from app.database import async_session
    from app.models.dm import DMSession
    from app.utils.pure.timeutil import active_until, utc_now

    async with async_session() as db:
        await _seed_dm(db)
        await set_dm_dnd(db, "1_2", 1, duration_minutes=None)
        await db.commit()
        session = (await db.execute(select(DMSession).where(DMSession.session_id == "1_2"))).scalar_one()
        assert session.user1_dnd_until is not None, "永久免打扰不能写 NULL"
        assert session.user1_dnd_until > utc_now() + timedelta(days=365)
        assert session.user2_dnd_until is None, "免打扰按人独立"
        assert active_until(session.user1_dnd_until) is not None
        assert await is_user_in_dm_dnd(db, "1_2", 1) is True
        assert await is_user_in_dm_dnd(db, "1_2", 2) is False

        await cancel_dm_dnd(db, "1_2", 1)
        await db.commit()
        session = (await db.execute(select(DMSession).where(DMSession.session_id == "1_2"))).scalar_one()
        assert session.user1_dnd_until is None
        assert await is_user_in_dm_dnd(db, "1_2", 1) is False


async def test_group_dnd_cancel_leaves_no_active_state(migrated_db):
    from sqlalchemy import select, text

    from app.chat.delivery import cancel_group_dnd, set_group_dnd
    from app.database import async_session
    from app.models.group import GroupMember
    from app.utils.pure.timeutil import active_until, utc_now

    async with async_session() as db:
        from db_reset import clear

        await clear(db, "groups", "users")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type) VALUES (1, '甲', 'x', 'human')"
        ))
        await db.execute(text(
            "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar) "
            "VALUES (64, '群', 'human', 1, 'default', true)"
        ))
        await db.execute(text(
            "INSERT INTO group_members (group_id, member_type, member_id, role) VALUES (64, 'human', 1, 'owner')"
        ))
        await db.commit()

        await set_group_dnd(db, 1, 64, duration_minutes=None, member_type="human")
        await db.commit()
        member = (await db.execute(select(GroupMember).where(
            GroupMember.group_id == 64, GroupMember.member_type == "human",
            GroupMember.member_id == 1))).scalar_one()
        assert member.dnd_until is not None and member.dnd_until > utc_now() + timedelta(days=365)
        assert active_until(member.dnd_until) is not None

        await cancel_group_dnd(db, 1, 64, member_type="human")
        await db.commit()
        member = (await db.execute(select(GroupMember).where(
            GroupMember.group_id == 64, GroupMember.member_type == "human",
            GroupMember.member_id == 1))).scalar_one()
        assert active_until(member.dnd_until) is None, "取消后写回的哨兵值不能再当成免打扰"

"""系统通知与系统账号：私信里的系统身份显示为「系统」，新库自动补 users.id=0。

2026-12-21 线上：新装的桌面库没有 id=0 的用户行，系统通知会话在私信列表里落到「未知:0」。
这里钉三件事：
1. 系统会话的对方资料与消息发送者由系统身份直接给出，不依赖 users 表有 0 行；
2. 系统通知发送返回 system 身份；
3. 数据库初始化幂等补建系统账号，已有 id=0 的行不覆盖。
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


async def _seed_with_system_user():
    from app.database import async_session
    from app.db_migrate import ensure_system_user
    from app.database import engine
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "dm_messages", "dm_sessions", "pending_messages", "messages",
                    "group_members", "groups", "agents", "users")
        await db.commit()
    inserted = await ensure_system_user(engine)
    async with async_session() as db:
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type) VALUES "
            "(1, '人类', 'x', 'human'), (41, '小满', 'x', 'ai')"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, name, user_id, discoverable) VALUES (25, 1, '小满', 41, true)"
        ))
        await db.execute(text(
            "INSERT INTO dm_sessions (session_id, user1_id, user2_id) VALUES "
            "('0_1', 0, 1), ('1_41', 1, 41)"
        ))
        await db.execute(text(
            "INSERT INTO dm_messages (session_id, sender_id, content, message_type, created_at) VALUES "
            "('0_1', 0, 'AI 缺少 API Key', 'system', '2026-12-21 19:38:00'), "
            "('1_41', 1, '在吗', 'normal', '2026-12-21 19:39:00')"
        ))
        await db.commit()
    return inserted


async def test_dm_list_and_messages_show_system_identity(migrated_db):
    from app.chat.dm import get_dm_session, list_dm_sessions
    from app.database import async_session
    from app.utils.display_name import display_names

    await _seed_with_system_user()
    async with async_session() as db:
        rows = await list_dm_sessions(db, 1)
        by_session = {r["session_id"]: r for r in rows}
        partner = by_session["0_1"]["partner"]
        assert partner["id"] == 0, partner
        assert partner["name"] == "系统", partner
        assert partner["type"] == "system", partner
        assert "未知" not in partner["name"], partner

        detail = await get_dm_session(db, "0_1", 1, message_limit=10)
        assert detail["partner"]["name"] == "系统", detail["partner"]
        notice = [m for m in detail["messages"] if m["message_type"] == "system"]
        assert notice, detail["messages"]
        assert notice[0]["sender_name"] == "系统", notice[0]
        assert notice[0]["sender_type"] == "system", notice[0]

        names = await display_names(db, [0, 1])
        assert names[0] == "系统", names


async def test_send_system_dm_message_has_system_identity(migrated_db):
    from app.chat.dm import get_dm_session, get_or_create_dm_session, send_dm_message
    from app.database import async_session
    from app.models.sender import SYSTEM_SENDER

    await _seed_with_system_user()
    async with async_session() as db:
        dm = await get_or_create_dm_session(
            db, SYSTEM_SENDER.sender_id, 1, skip_friendship_check=True,
        )
        payload = await send_dm_message(
            db, dm["session_id"], SYSTEM_SENDER.sender_id, "测试系统通知",
            skip_friendship_check=True, message_type="system",
        )
        assert payload["sender_name"] == SYSTEM_SENDER.name == "系统", payload
        assert payload["sender_type"] == "system", payload
        await db.commit()

        detail = await get_dm_session(db, dm["session_id"], 1, message_limit=10)
        msg = detail["messages"][-1]
        assert msg["sender_name"] == "系统", msg
        assert msg["sender_type"] == "system", msg


async def test_ensure_system_user_inserts_once_and_keeps_existing(tmp_path):
    from app.db_migrate import ensure_system_user
    from app.models.user import User

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'new.db'}")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(User.__table__.create)
        assert await ensure_system_user(engine) is True
        assert await ensure_system_user(engine) is False
        async with engine.connect() as conn:
            row = (await conn.execute(text(
                "SELECT id, username, type, is_active FROM users WHERE id = 0"
            ))).one()
        assert row[0] == 0 and row[1] == "系统" and row[2] == "system", row
        assert not bool(row[3]), row  # 系统账号不接受登录
    finally:
        await engine.dispose()

    engine2 = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'existing.db'}")
    try:
        async with engine2.begin() as conn:
            await conn.run_sync(User.__table__.create)
            await conn.execute(text(
                "INSERT INTO users (id, username, password_hash, type, is_active) "
                "VALUES (0, '旧系统', 'x', 'system', true)"
            ))
        assert await ensure_system_user(engine2) is False
        async with engine2.connect() as conn:
            username = (await conn.execute(text("SELECT username FROM users WHERE id = 0"))).scalar_one()
        assert username == "旧系统", username
    finally:
        await engine2.dispose()


async def test_system_session_without_system_user_row(tmp_path):
    """用户线上场景：users 表没有 id=0，但已有 0_1 会话与 sender_id=0 的通知。"""
    from app.chat.dm import get_dm_session, list_dm_sessions
    from app.database import Base
    from app.models.user import User
    import app.models  # noqa: F401 —— 注册全部表

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'nosystem.db'}")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        Session = async_sessionmaker(engine, expire_on_commit=False)
        async with Session() as db:
            db.add(User(id=1, username="人类", password_hash="x", type="human"))
            await db.flush()
            await db.execute(text(
                "INSERT INTO dm_sessions (session_id, user1_id, user2_id) VALUES ('0_1', 0, 1)"
            ))
            await db.execute(text(
                "INSERT INTO dm_messages (session_id, sender_id, content, message_type, created_at) "
                "VALUES ('0_1', 0, 'AI 缺少 API Key', 'system', '2026-12-21 19:38:00')"
            ))
            await db.commit()

            rows = await list_dm_sessions(db, 1)
            assert len(rows) == 1, rows
            partner = rows[0]["partner"]
            assert partner["id"] == 0 and partner["name"] == "系统" and partner["type"] == "system", partner

            detail = await get_dm_session(db, "0_1", 1, message_limit=10)
            msg = detail["messages"][0]
            assert msg["sender_name"] == "系统", msg
            assert msg["sender_type"] == "system", msg
    finally:
        await engine.dispose()

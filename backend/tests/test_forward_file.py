"""转发图片：看得见就能发、来源帧收到不唤醒的回执、同名不同内容不串。

对应线上的一次事故（2026-12-10，file 613 / 614）：AI 手上只有 inbox 里那张旧图——
它没有"收"过正确的那张，而 send_file 当时只接受自己文件空间里的路径。于是它每一轮都
从 inbox 里捞出同一张发出去，"找到了正确的"只是嘴上找到了。
"""
import os
import tempfile

from sqlalchemy import text

AI_AGENT, OTHER_AGENT = 49, 29
AI_USER, HUMAN = 120, 1
GROUP = 5
DM_SESSION = f"{HUMAN}_{AI_USER}"


async def _seed(db):
    from db_reset import clear

    await clear(db, "file_references", "file_metadata", "messages", "dm_messages", "dm_sessions",
                "agent_history_entries", "group_members", "groups", "users", "agents")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(:human, '主人', 'x', 'human'), (:ai, '鲸鱼娘账号', 'x', 'ai'), (7, '路人', 'x', 'human')"
    ), {"human": HUMAN, "ai": AI_USER})
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, discoverable) VALUES "
        "(:a, :owner, '鲸鱼娘', :ai_user, true), (:b, 7, '别人家的', 7, true)"
    ), {"a": AI_AGENT, "b": OTHER_AGENT, "owner": HUMAN, "ai_user": AI_USER})
    await db.execute(text(
        "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar) "
        "VALUES (:g, '测试群', 'human', :owner, 'default', true)"
    ), {"g": GROUP, "owner": HUMAN})
    await db.execute(text(
        "INSERT INTO group_members (group_id, member_type, member_id, role) VALUES "
        "(:g, 'human', :owner, 'owner'), (:g, 'ai', :ai_user, 'member')"
    ), {"g": GROUP, "owner": HUMAN, "ai_user": AI_USER})
    await db.commit()
    await db.execute(text("SELECT setval(pg_get_serial_sequence('file_metadata', 'id'), 100)"))
    await db.commit()


async def _group_attachment(db, *, file_id: int, name: str, mime: str, body: bytes, data_dir: str):
    """一份附在群消息上、属于别人的附件（物理文件 + 元数据 + 消息）"""
    rel = f"attachments/qq/{file_id}/{name}"
    path = os.path.join(data_dir, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(body)
    await db.execute(text(
        "INSERT INTO file_metadata (id, path, owner_type, owner_id, size, mime_type, collaboration_mode) "
        "VALUES (:id, :path, 'human', :owner, :size, :mime, 'solo')"
    ), {"id": file_id, "path": rel, "owner": HUMAN, "size": len(body), "mime": mime})
    await db.execute(text(
        "INSERT INTO messages (id, group_id, sender_type, sender_id, content, attachments) "
        "VALUES (:mid, :g, 'human', :owner, '[图片]', CAST(:att AS JSONB))"
    ), {"mid": 900 + file_id, "g": GROUP, "owner": HUMAN,
        "att": f'[{{"file_id": {file_id}, "path": "{rel}", "name": "{name}", "mime_type": "{mime}"}}]'})
    await db.commit()
    return rel


async def _dm_attachment(db, *, file_id: int, name: str, body: bytes, data_dir: str):
    """一份附在私信上、由人类发出的附件"""
    rel = f"users/{HUMAN}/chat/{file_id}/{name}"
    path = os.path.join(data_dir, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(body)
    await db.execute(text(
        "INSERT INTO file_metadata (id, path, owner_type, owner_id, size, mime_type, collaboration_mode) "
        "VALUES (:id, :path, 'human', :owner, :size, 'image/png', 'solo')"
    ), {"id": file_id, "path": rel, "owner": HUMAN, "size": len(body)})
    await db.execute(text(
        "INSERT INTO dm_sessions (session_id, user1_id, user2_id) VALUES (:sid, :a, :b)"
    ), {"sid": DM_SESSION, "a": HUMAN, "b": AI_USER})
    await db.execute(text(
        "INSERT INTO dm_messages (id, session_id, sender_id, content, attachments, message_type) "
        "VALUES (:mid, :sid, :sender, '[图片]', :att, 'normal')"
    ), {"mid": 800 + file_id, "sid": DM_SESSION, "sender": HUMAN,
        "att": f'[{{"file_id": {file_id}, "path": "{rel}", "name": "{name}", "mime_type": "image/png"}}]'})
    await db.commit()
    return rel


async def test_seen_file_can_be_forwarded_without_fetching_it(migrated_db):
    """看见的附件直接就能发：不先收进自己空间，也不多出副本。"""
    from app.config import settings
    from app.database import async_session
    from app.tools.chat_social.send_file import _collect_attachments

    data_dir = tempfile.mkdtemp(prefix="forward-seen-")
    original = settings.data_dir
    settings.data_dir = data_dir
    try:
        async with async_session() as db:
            await _seed(db)
            await _group_attachment(db, file_id=51, name="正确那张.png", mime="image/png",
                                    body=b"the-right-one", data_dir=data_dir)
            attachments, problems = await _collect_attachments(
                db, AI_AGENT, paths=[], file_ids=[51])
            copies = (await db.execute(text(
                "SELECT count(*) FROM file_metadata WHERE owner_type='ai' AND owner_id=:a"
            ), {"a": AI_AGENT})).scalar()

        assert problems == [], problems
        assert [a["file_id"] for a in attachments] == [51]
        assert attachments[0]["mime_type"] == "image/png"
        assert copies == 0, "转发不该在 AI 自己的空间里留下一份副本"
    finally:
        settings.data_dir = original


async def test_invisible_file_id_is_reported_back(migrated_db):
    """看不见的 file_id 要如实回给模型，而不是发一张别的图出去。"""
    from app.database import async_session
    from app.tools.chat_social.send_file import _collect_attachments

    async with async_session() as db:
        await _seed(db)
        attachments, problems = await _collect_attachments(db, AI_AGENT, paths=[], file_ids=[999])

    assert attachments == []
    assert problems and "999" in problems[0]


async def test_receipt_lands_in_source_frame_and_follows_unlock(migrated_db):
    """来源帧收到一条 notice：不唤醒、只追加；离场跟随解锁（带 drop_on_unlock）。"""
    from app.config import settings
    from app.database import async_session
    from app.services.content.forward_receipt import notify_forward_source
    from app.services.history import history_service

    data_dir = tempfile.mkdtemp(prefix="forward-receipt-")
    original = settings.data_dir
    settings.data_dir = data_dir
    try:
        async with async_session() as db:
            await _seed(db)
            await _dm_attachment(db, file_id=52, name="截图.png", body=b"png", data_dir=data_dir)
            written = await notify_forward_source(
                db, file_ids=[52], from_agent_id=AI_AGENT,
                current_session_id=f"group:{GROUP}", target_label=f"群 {GROUP}")
            await db.commit()
            entries = await history_service.read(db, AI_AGENT, DM_SESSION)

        receipts = [e for e in entries if (e.get("ref") or "").startswith("forward:")]
        assert written == [52]
        assert len(receipts) == 1, receipts
        receipt = receipts[0]
        assert receipt["kind"] == "notice"
        assert receipt["flags"]["drop_on_unlock"] is True
        assert "file_id=52" in receipt["content"]
        assert f"群 {GROUP}" in receipt["content"]
    finally:
        settings.data_dir = original


async def test_receipt_is_not_written_twice(migrated_db):
    """发送重试不该写出第二条一样的回执。"""
    from app.config import settings
    from app.database import async_session
    from app.services.content.forward_receipt import notify_forward_source
    from app.services.history import history_service

    data_dir = tempfile.mkdtemp(prefix="forward-retry-")
    original = settings.data_dir
    settings.data_dir = data_dir
    try:
        async with async_session() as db:
            await _seed(db)
            await _dm_attachment(db, file_id=53, name="重复.png", body=b"png", data_dir=data_dir)
            for _ in range(2):
                await notify_forward_source(
                    db, file_ids=[53], from_agent_id=AI_AGENT,
                    current_session_id=f"group:{GROUP}", target_label=f"群 {GROUP}")
                await db.commit()
            entries = await history_service.read(db, AI_AGENT, DM_SESSION)

        assert len([e for e in entries if (e.get("ref") or "").startswith("forward:")]) == 1
    finally:
        settings.data_dir = original


async def test_receipt_is_skipped_inside_the_same_frame(migrated_db):
    """就在这个会话里转手：自己知道，不必自我通知。"""
    from app.config import settings
    from app.database import async_session
    from app.services.content.forward_receipt import notify_forward_source
    from app.services.history import history_service

    data_dir = tempfile.mkdtemp(prefix="forward-same-")
    original = settings.data_dir
    settings.data_dir = data_dir
    try:
        async with async_session() as db:
            await _seed(db)
            await _dm_attachment(db, file_id=54, name="本帧.png", body=b"png", data_dir=data_dir)
            written = await notify_forward_source(
                db, file_ids=[54], from_agent_id=AI_AGENT,
                current_session_id=DM_SESSION, target_label=f"群 {GROUP}")
            await db.commit()
            entries = await history_service.read(db, AI_AGENT, DM_SESSION)

        assert written == []
        assert not [e for e in entries if (e.get("ref") or "").startswith("forward:")]
    finally:
        settings.data_dir = original


async def test_same_name_different_bytes_become_two_files(migrated_db):
    """同名不同内容必须收到两份：只按路径判重会把第二张认成第一张。"""
    from app.config import settings
    from app.database import async_session
    from app.services.content import file_service

    data_dir = tempfile.mkdtemp(prefix="forward-dupe-")
    original = settings.data_dir
    settings.data_dir = data_dir
    try:
        async with async_session() as db:
            await _seed(db)
            await _group_attachment(db, file_id=61, name="猫.png", mime="image/png",
                                    body=b"first-image", data_dir=data_dir)
            await _group_attachment(db, file_id=62, name="猫.png", mime="image/png",
                                    body=b"second-image", data_dir=data_dir)
            first = await file_service.ai_fetch_attachment(db, AI_AGENT, 61)
            second = await file_service.ai_fetch_attachment(db, AI_AGENT, 62)
            await db.commit()
            first_bytes = open(os.path.join(data_dir, file_service.disk_path(
                file_service.ai_stored_path(AI_AGENT, first["path"]))), "rb").read()
            second_bytes = open(os.path.join(data_dir, file_service.disk_path(
                file_service.ai_stored_path(AI_AGENT, second["path"]))), "rb").read()

        assert first["path"] == "inbox/猫.png"
        assert second["path"] == "inbox/猫.62.png", second["path"]
        assert second["already"] is False
        assert first_bytes == b"first-image"
        assert second_bytes == b"second-image"
    finally:
        settings.data_dir = original


async def test_expand_message_does_not_leak_revoked_text(migrated_db):
    """撤回的原文只留在库里：展开也是渲染，不能把它漏给 AI。"""
    from app.database import async_session
    from app.tools.chat_social.expand_message import ExpandMessage

    async with async_session() as db:
        await _seed(db)
        await db.execute(text(
            "INSERT INTO messages (id, group_id, sender_type, sender_id, content, revoked_at) "
            "VALUES (950, :g, 'human', :owner, '这句话本来就该消失', now())"
        ), {"g": GROUP, "owner": HUMAN})
        await db.commit()
        result = await ExpandMessage().execute(
            db, AI_AGENT, GROUP, {"group_id": GROUP, "msg_ids": [950]}, {})

    expanded = result["expanded"]["950"]
    assert "这句话本来就该消失" not in expanded
    assert expanded == "（这条消息已被撤回）"

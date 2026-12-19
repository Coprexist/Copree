"""消息 reply 摘要契约：群聊与私信的历史列表、发送响应、撤回与缺失目标、发送兜底。

摘要字段：id / sender_name / content / image / revoked / missing；
非回复消息 reply=null；目标已撤回时不返回原文与缩略图；目标不存在或不在同一会话范围内时 missing=true。
"""
import json

from sqlalchemy import text

from app.utils.message_serializer import (
    REPLY_CONTENT_LIMIT,
    build_reply_summary,
    reply_image,
    reply_summaries,
    truncate_reply_content,
)


def test_truncate_reply_content_keeps_mention_tokens():
    assert REPLY_CONTENT_LIMIT == 200
    assert truncate_reply_content("短文本") == "短文本"
    assert truncate_reply_content("") == ""
    assert truncate_reply_content(None) == ""
    assert truncate_reply_content("甲" * 205) == "甲" * 200
    # 令牌恰好结束在截断点：完整保留
    exact = "甲" * 193 + "<@!123>"
    assert len(exact) == 200
    assert truncate_reply_content(exact) == exact
    # 令牌跨过截断点：回退到令牌起点，结果不含残缺令牌
    crossing = "甲" * 198 + "<@!123>" + "尾"
    cut = truncate_reply_content(crossing)
    assert cut == "甲" * 198
    assert "<@!" not in cut and len(cut) <= 200
    # 截断点之前已有令牌：保留前面的令牌，只回退后面的
    earlier = "<@!1>" + "甲" * 192 + "<@!2>" + "尾"
    cut2 = truncate_reply_content(earlier)
    assert cut2 == "<@!1>" + "甲" * 192
    assert len(cut2) == 197
    # 按 Unicode 字符计数：每个 emoji 算一个字符
    assert truncate_reply_content("😀" * 250) == "😀" * 200


def test_reply_summary_image_and_revoke():
    atts = [
        {"file_id": 1, "name": "note.txt", "mime_type": "text/plain"},
        {"file_id": 2, "name": "p.png", "mime_type": "image/png"},
        {"file_id": 3, "name": "q.png", "mime_type": "image/png"},
    ]
    assert reply_image(atts) == {"file_id": 2, "name": "p.png"}
    # 通用 MIME 按扩展名兜底，与前端 firstImageAttachment 同口径
    assert reply_image([
        {"file_id": 4, "name": "a.webp", "mime_type": "application/octet-stream"},
    ]) == {"file_id": 4, "name": "a.webp"}
    assert reply_image(atts, revoked=True) is None
    assert reply_image(None) is None
    assert reply_image([{"name": "no-id.png", "mime_type": "image/png"}]) is None

    class _Target:
        id = 9
        sender_name = None
        content = "原文"
        attachments = atts
        revoked_at = None

    summary = build_reply_summary(9, _Target(), "小明")
    assert summary == {
        "id": 9,
        "sender_name": "小明",
        "content": "原文",
        "image": {"file_id": 2, "name": "p.png"},
        "revoked": False,
        "missing": False,
    }

    class _Revoked(_Target):
        revoked_at = object()

    assert build_reply_summary(9, _Revoked(), "小明") == {
        "id": 9,
        "sender_name": "小明",
        "content": "",
        "image": None,
        "revoked": True,
        "missing": False,
    }
    assert build_reply_summary(10, None) == {
        "id": 10,
        "sender_name": "",
        "content": "",
        "image": None,
        "revoked": False,
        "missing": True,
    }


async def _seed_conversations(db):
    from db_reset import clear

    await clear(
        db, "pending_messages", "messages", "group_members", "groups",
        "dm_messages", "dm_sessions", "agents", "users",
    )
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(1, '群主', 'x', 'human'), (7, '小明', 'x', 'human'), "
        "(40, '化学老师', 'x', 'ai')"
    ))
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, discoverable) VALUES "
        "(24, 1, '化学老师', 40, true)"
    ))
    await db.execute(text(
        "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar) "
        "VALUES (64, '测试群', 'human', 1, 'default', true), "
        "(65, '越界群', 'human', 1, 'default', true)"
    ))
    await db.execute(text(
        "INSERT INTO group_members (group_id, member_type, member_id, role) VALUES "
        "(64, 'human', 1, 'owner'), (64, 'human', 7, 'member'), (64, 'ai', 40, 'member')"
    ))
    await db.commit()


async def _seed_dm(db):
    from app.chat.dm import get_or_create_dm_session

    await _seed_conversations(db)
    created = await get_or_create_dm_session(db, 1, 7, skip_friendship_check=True)
    return created["session_id"]


async def test_group_history_and_send_share_reply_summary(migrated_db):
    from app.chat.gm import gm_message_to_dict, send_gm_message
    from app.database import async_session
    from app.routers.gm import get_gm_message_list

    async with async_session() as db:
        await _seed_conversations(db)
        original = await send_gm_message(db, 64, "human", 7, "<@!1> 这张图")
        original.attachments = [
            {"file_id": 101, "name": "p.png", "mime_type": "image/png"},
            {"file_id": 102, "name": "q.png", "mime_type": "image/png"},
        ]
        await db.flush()
        reply = await send_gm_message(db, 64, "human", 1, "收到", reply_to=original.id)
        await db.commit()

        expected = {
            "id": original.id,
            "sender_name": "小明",
            "content": "<@!1> 这张图",
            "image": {"file_id": 101, "name": "p.png"},
            "revoked": False,
            "missing": False,
        }
        # 发送响应与 WS 推送共用 gm_message_to_dict
        response = gm_message_to_dict(reply, sender_name="群主")
        assert response["reply_to"] == original.id, response
        assert response["reply"] == expected, response["reply"]

        history = await get_gm_message_list(
            group_id=64, limit=20, before_id=None, after_id=None,
            current_user={"user_id": 1}, db=db,
        )
        row = next(item for item in history if item["id"] == reply.id)
        assert row["reply"] == expected, row["reply"]
        plain_row = next(item for item in history if item["id"] == original.id)
        assert plain_row["reply"] is None, plain_row["reply"]


async def test_group_reply_summary_revoked_and_missing(migrated_db):
    from app.chat.gm import send_gm_message
    from app.chat.revoke import revoke_group_message
    from app.database import async_session
    from app.models.message import Message
    from app.routers.gm import get_gm_message_list

    async with async_session() as db:
        await _seed_conversations(db)
        original = await send_gm_message(db, 64, "human", 7, "撤回前的原文")
        original.attachments = [{"file_id": 103, "name": "p.png", "mime_type": "image/png"}]
        await db.flush()
        reply = await send_gm_message(db, 64, "human", 1, "引用它", reply_to=original.id)
        await db.commit()

        target = await db.get(Message, original.id)
        await revoke_group_message(db, target, actor_id=7)
        await db.commit()

        # 历史里的脏引用：目标不存在，或目标属于别的群
        foreign = await send_gm_message(db, 65, "human", 7, "越界群的原文", allow_non_member=True)
        missing = Message(group_id=64, sender_type="human", sender_id=1,
                          content="引用不存在的消息", reply_to=999999)
        crossing = Message(group_id=64, sender_type="human", sender_id=1,
                           content="引用越界消息", reply_to=foreign.id)
        db.add_all([missing, crossing])
        await db.commit()

        history = await get_gm_message_list(
            group_id=64, limit=20, before_id=None, after_id=None,
            current_user={"user_id": 1}, db=db,
        )
        row = next(item for item in history if item["id"] == reply.id)
        assert row["reply"] == {
            "id": original.id,
            "sender_name": "小明",
            "content": "",
            "image": None,
            "revoked": True,
            "missing": False,
        }, row["reply"]
        assert "撤回前的原文" not in json.dumps(history, ensure_ascii=False)
        revoked_row = next(item for item in history if item["id"] == original.id)
        assert revoked_row["revoked"] is True and revoked_row["content"] == ""

        missing_row = next(item for item in history if item["id"] == missing.id)
        assert missing_row["reply"] == {
            "id": 999999,
            "sender_name": "",
            "content": "",
            "image": None,
            "revoked": False,
            "missing": True,
        }, missing_row["reply"]
        crossing_row = next(item for item in history if item["id"] == crossing.id)
        assert crossing_row["reply"]["missing"] is True, crossing_row["reply"]
        assert crossing_row["reply"]["content"] == ""
        assert "越界群的原文" not in json.dumps(crossing_row, ensure_ascii=False)


async def test_group_reply_content_truncated_in_history(migrated_db):
    from app.chat.gm import send_gm_message
    from app.database import async_session
    from app.routers.gm import get_gm_message_list

    async with async_session() as db:
        await _seed_conversations(db)
        original = await send_gm_message(db, 64, "human", 7, "甲" * 250)
        await db.flush()
        reply = await send_gm_message(db, 64, "human", 1, "引用长文", reply_to=original.id)
        await db.commit()

        history = await get_gm_message_list(
            group_id=64, limit=20, before_id=None, after_id=None,
            current_user={"user_id": 1}, db=db,
        )
        row = next(item for item in history if item["id"] == reply.id)
        assert row["reply"]["content"] == "甲" * 200, len(row["reply"]["content"])


async def test_group_send_ignores_revoked_or_missing_reply_to(migrated_db):
    from app.chat.gm import gm_message_to_dict, send_gm_message
    from app.chat.revoke import revoke_group_message
    from app.database import async_session
    from app.models.message import Message

    async with async_session() as db:
        await _seed_conversations(db)
        original = await send_gm_message(db, 64, "human", 7, "会被撤回")
        await db.commit()
        target = await db.get(Message, original.id)
        await revoke_group_message(db, target, actor_id=7)
        await db.commit()

        revoked_reply = await send_gm_message(
            db, 64, "human", 1, "正文照发", reply_to=original.id,
        )
        missing_reply = await send_gm_message(
            db, 64, "human", 1, "正文照发2", reply_to=999999,
        )
        echoed_revoked = await send_gm_message(
            db, 64, "human", 1, f"代发 [msg_id={original.id}]",
        )
        foreign = await send_gm_message(db, 65, "human", 7, "别的群的消息", allow_non_member=True)
        cross_group = await send_gm_message(
            db, 64, "human", 1, "跨群引用", reply_to=foreign.id,
        )
        await db.commit()

        for message, content in [
            (revoked_reply, "正文照发"),
            (missing_reply, "正文照发2"),
            (echoed_revoked, "代发"),
            (cross_group, "跨群引用"),
        ]:
            assert message.content == content, message.content
            assert message.reply_to is None, message.reply_to
            payload = gm_message_to_dict(message, sender_name="群主")
            assert payload["reply"] is None and payload["reply_to"] is None, payload


async def test_group_reply_summaries_uses_fixed_queries(migrated_db):
    from sqlalchemy import event

    from app.chat.gm import get_gm_messages, send_gm_message
    from app.database import async_session, engine

    async with async_session() as db:
        await _seed_conversations(db)
        original = await send_gm_message(db, 64, "human", 7, "被引用")
        await db.flush()
        for index in range(5):
            await send_gm_message(
                db, 64, "human", 1, f"引用 {index}", reply_to=original.id,
            )
        await db.commit()
        messages = await get_gm_messages(db, 64, limit=20)
        assert sum(1 for m in messages if m.reply_to == original.id) == 5

        selects: list[str] = []

        def _record(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                selects.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", _record)
        try:
            result = await reply_summaries(db, messages, kind="group")
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", _record)

        assert len(result) == 5, result
        assert all(summary["id"] == original.id for summary in result.values()), result
        # 5 条引用只产生 2 条查询：目标消息 1 条、发送者名字 1 条
        assert len(selects) == 2, selects


async def test_dm_history_and_send_share_reply_summary(migrated_db):
    from app.chat.dm import send_dm_message
    from app.database import async_session
    from app.models.dm import DMMessage
    from app.routers.dm import get_dm_message_list

    async with async_session() as db:
        session_id = await _seed_dm(db)
        original = await send_dm_message(
            db, session_id, sender_id=7, content="<@!1> 私信原文",
            skip_friendship_check=True,
        )
        target = await db.get(DMMessage, original["id"])
        target.attachments = json.dumps([
            {"file_id": 201, "name": "dm.png", "mime_type": "image/png"},
        ])
        await db.flush()
        reply = await send_dm_message(
            db, session_id, sender_id=1, content="收到",
            reply_to=original["id"], skip_friendship_check=True,
        )
        await db.commit()

        expected = {
            "id": original["id"],
            "sender_name": "小明",
            "content": "<@!1> 私信原文",
            "image": {"file_id": 201, "name": "dm.png"},
            "revoked": False,
            "missing": False,
        }
        assert original["reply"] is None, original["reply"]
        assert reply["reply_to"] == original["id"], reply
        assert reply["reply"] == expected, reply["reply"]

        history = await get_dm_message_list(
            session_id=session_id, limit=50, before_id=None, after_id=None,
            current_user={"user_id": 1}, db=db,
        )
        row = next(item for item in history if item["id"] == reply["id"])
        assert row["reply"] == expected, row["reply"]
        plain_row = next(item for item in history if item["id"] == original["id"])
        assert plain_row["reply"] is None, plain_row["reply"]


async def test_dm_reply_summary_revoked_and_missing(migrated_db):
    from app.chat.dm import get_or_create_dm_session, send_dm_message
    from app.chat.revoke import revoke_dm_message
    from app.database import async_session
    from app.models.dm import DMMessage
    from app.routers.dm import get_dm_message_list

    async with async_session() as db:
        session_id = await _seed_dm(db)
        original = await send_dm_message(
            db, session_id, sender_id=7, content="私信撤回前的原文",
            skip_friendship_check=True,
        )
        target = await db.get(DMMessage, original["id"])
        target.attachments = json.dumps([
            {"file_id": 202, "name": "dm.png", "mime_type": "image/png"},
        ])
        await db.flush()
        reply = await send_dm_message(
            db, session_id, sender_id=1, content="引用它",
            reply_to=original["id"], skip_friendship_check=True,
        )
        await db.commit()

        target = await db.get(DMMessage, original["id"])
        await revoke_dm_message(db, target, actor_id=7)
        await db.commit()

        other_session = (await get_or_create_dm_session(
            db, 1, 40, skip_friendship_check=True,
        ))["session_id"]
        other = await send_dm_message(
            db, other_session, sender_id=1, content="另一个会话的消息",
            skip_friendship_check=True,
        )
        missing = DMMessage(
            session_id=session_id, sender_id=1, content="引用不存在的消息", reply_to=999999,
        )
        crossing = DMMessage(
            session_id=session_id, sender_id=1, content="引用别的会话的消息", reply_to=other["id"],
        )
        db.add_all([missing, crossing])
        await db.commit()

        history = await get_dm_message_list(
            session_id=session_id, limit=50, before_id=None, after_id=None,
            current_user={"user_id": 1}, db=db,
        )
        row = next(item for item in history if item["id"] == reply["id"])
        assert row["reply"] == {
            "id": original["id"],
            "sender_name": "小明",
            "content": "",
            "image": None,
            "revoked": True,
            "missing": False,
        }, row["reply"]
        assert "私信撤回前的原文" not in json.dumps(history, ensure_ascii=False)
        revoked_row = next(item for item in history if item["id"] == original["id"])
        assert revoked_row["revoked"] is True and revoked_row["content"] == ""

        missing_row = next(item for item in history if item["id"] == missing.id)
        assert missing_row["reply"] == {
            "id": 999999,
            "sender_name": "",
            "content": "",
            "image": None,
            "revoked": False,
            "missing": True,
        }, missing_row["reply"]
        crossing_row = next(item for item in history if item["id"] == crossing.id)
        assert crossing_row["reply"]["missing"] is True, crossing_row["reply"]
        assert "另一个会话的消息" not in json.dumps(crossing_row, ensure_ascii=False)


async def test_dm_send_ignores_revoked_or_missing_reply_to(migrated_db):
    from app.chat.dm import get_or_create_dm_session, send_dm_message
    from app.chat.revoke import revoke_dm_message
    from app.database import async_session
    from app.models.dm import DMMessage

    async with async_session() as db:
        session_id = await _seed_dm(db)
        original = await send_dm_message(
            db, session_id, sender_id=7, content="会被撤回",
            skip_friendship_check=True,
        )
        await db.commit()
        target = await db.get(DMMessage, original["id"])
        await revoke_dm_message(db, target, actor_id=7)
        await db.commit()

        other_session = (await get_or_create_dm_session(
            db, 1, 40, skip_friendship_check=True,
        ))["session_id"]
        other = await send_dm_message(
            db, other_session, sender_id=1, content="另一个会话的消息",
            skip_friendship_check=True,
        )
        revoked_reply = await send_dm_message(
            db, session_id, sender_id=1, content="正文照发",
            reply_to=original["id"], skip_friendship_check=True,
        )
        missing_reply = await send_dm_message(
            db, session_id, sender_id=1, content="正文照发2",
            reply_to=999999, skip_friendship_check=True,
        )
        cross_session = await send_dm_message(
            db, session_id, sender_id=1, content="跨会话引用",
            reply_to=other["id"], skip_friendship_check=True,
        )
        echoed_revoked = await send_dm_message(
            db, session_id, sender_id=1, content=f"代发 [msg_id={original['id']}]",
            skip_friendship_check=True,
        )
        await db.commit()

        for payload, content in [
            (revoked_reply, "正文照发"),
            (missing_reply, "正文照发2"),
            (cross_session, "跨会话引用"),
            (echoed_revoked, "代发"),
        ]:
            assert payload["content"] == content, payload["content"]
            assert payload["reply_to"] is None, payload["reply_to"]
            assert payload["reply"] is None, payload["reply"]

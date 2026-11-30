"""回复段：`messages.reply_to` 是**消息层**的事实，由结构呈现，不靠正文抄引用

用户 2026-11-30 定的口径：回复是消息层（reply_to）、引用是业务层（file_references），两件事。
给 AI 的形态是「回复」段——恒第一、带原消息说话人和 20 字预览；查不到 / 已撤回也给占位，
因为"他在回一条有内容的话"和"他随手回了一句"对理解完全不同。
"""
from datetime import datetime

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.anyio

GROUP_ID = 69
GROUP_REF = "group:69"
AT = datetime(2026, 11, 1, 14, 56)


class _Agent:
    def __init__(self, agent_id: int = 47, name: str = "古河渚", user_id: int = 110):
        self.id, self.name, self.user_id = agent_id, name, user_id


async def _seed(db) -> None:
    from db_reset import clear

    await clear(db, "users", "groups")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(1, '主人', 'x', 'human'), (113, '书爱', 'x', 'human'), (110, '古河渚', 'x', 'ai')"))
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, discoverable) "
        "VALUES (47, 1, '古河渚', 110, true)"))
    await db.execute(text(
        "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar, "
        "searchable, auto_approve_join, approve_invites, max_msg_display_len) "
        "VALUES (69, '群', 'human', 1, 'default', true, true, true, true, 3840)"))
    await db.commit()


async def _message(db, message_id: int, content: str, *, sender_type="human", sender_id=113,
                   reply_to=None, revoked_at=None) -> None:
    from app.models.message import Message

    db.add(Message(id=message_id, group_id=GROUP_ID, sender_type=sender_type, sender_id=sender_id,
                   content=content, reply_to=reply_to, revoked_at=revoked_at, created_at=AT))
    await db.commit()


async def _blocks(db) -> dict[str, str]:
    from app.services.history.context_sync import sync_group_history

    entries = await sync_group_history(db, _Agent(), GROUP_ID, cap=20, max_len=3840)
    return {e["ref"]: e["content"] for e in entries if e["kind"] == "message"}


async def test_reply_segment_names_the_original_and_comes_first(migrated_db):
    from app.database import async_session
    from app.utils.pure.message_block import REPLY, parse_block

    async with async_session() as db:
        await _seed(db)
        await _message(db, 2147, "你说我发的语音听起来像谁？")
        await _message(db, 2150, "像你，不是很明显吗。", sender_type="ai", sender_id=110,
                       reply_to=2147)
        blocks = await _blocks(db)

        block = blocks["2150"]
        assert "- 回复 2147｜书爱（id=113）：「你说我发的语音听起来像谁？」" in block, block
        assert parse_block(block)["segments"][0]["kind"] == REPLY, block
        # 原消息自己没在回复谁：不该凭空长出一个回复段
        assert "- 回复" not in blocks["2147"], blocks["2147"]


async def test_reply_to_your_own_message_reads_as_you(migrated_db):
    """回自己说过的话：说话人写「你（古河渚）」，与自己发的消息 header 同一套写法"""
    from app.database import async_session

    async with async_session() as db:
        await _seed(db)
        await _message(db, 2148, "先别急，我再看一眼。", sender_type="ai", sender_id=110)
        await _message(db, 2151, "那条我说错了。", sender_type="ai", sender_id=110, reply_to=2148)
        blocks = await _blocks(db)

        assert "- 回复 2148｜你（古河渚）：「先别急，我再看一眼。」" in blocks["2151"], blocks["2151"]


async def test_reply_preview_is_clipped_and_escaped(migrated_db):
    """预览只取 20 字（认出是哪条就够，不是复述）；引号提前闭合会被转义"""
    from app.database import async_session

    async with async_session() as db:
        await _seed(db)
        await _message(db, 2147, "他说「你好」然后走了，" + "后面还有很长一段话" * 5)
        await _message(db, 2150, "嗯。", reply_to=2147)
        blocks = await _blocks(db)

        line = [l for l in blocks["2150"].splitlines() if l.startswith("- 回复")][0]
        assert "』" in line, "预览里的右引号要转义，否则结构提前闭合"
        preview = line.split("「", 1)[1].rsplit("」", 1)[0]
        assert preview.endswith("…") and len(preview) == 21, preview   # 20 字 + 省略号


async def test_missing_and_revoked_targets_get_placeholders(migrated_db):
    from app.database import async_session

    async with async_session() as db:
        await _seed(db)
        await _message(db, 2147, "我发的那张图你看到了吗？", revoked_at=AT)
        await _message(db, 2150, "看到了。", reply_to=2147)
        await _message(db, 2152, "这条在回一个不存在的号。", reply_to=9_999_999)
        blocks = await _blocks(db)

        assert "- 回复 2147｜书爱（id=113）：「（已撤回）」" in blocks["2150"], blocks["2150"]
        assert "- 回复 9999999｜「（已不存在）」" in blocks["2152"], blocks["2152"]


async def test_dm_reply_uses_the_same_shape(migrated_db):
    """私信与群聊同一套：查名字的口径不同，段的写法一处都不许分叉"""
    from app.database import async_session
    from app.models.dm import DMMessage, DMSession
    from app.services.history.context_sync import sync_dm_history

    async with async_session() as db:
        await _seed(db)
        db.add(DMSession(session_id="110_113", user1_id=110, user2_id=113))
        await db.commit()
        db.add(DMMessage(id=1, session_id="110_113", sender_id=113, content="在吗？", created_at=AT))
        await db.commit()
        db.add(DMMessage(id=2, session_id="110_113", sender_id=110, content="在。", reply_to=1,
                         created_at=AT))
        await db.commit()

        entries = await sync_dm_history(db, _Agent(), "110_113", cap=20)
        blocks = {e["ref"]: e["content"] for e in entries if e["kind"] == "message"}
        assert "- 回复 1｜书爱（id=113）：「在吗？」" in blocks["2"], blocks["2"]

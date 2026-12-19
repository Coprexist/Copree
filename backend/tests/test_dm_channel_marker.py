"""私信 AI 账本为外部通道用户标注渠道来源。

群聊账本通过 resolve_speaker_names 的 with_channel=True 在名字后追加 [QQ]。私信账本此前
直接取站内显示名，AI 在私信里无法区分对方是否来自外部通道。本文件钉住三条口径：
AI 账本带标记；站内显示名保持原样；回复段与消息条目的说话人使用同一口径。
"""
from datetime import datetime

import pytest
from sqlalchemy import select, text

pytestmark = pytest.mark.anyio

AT = datetime(2026, 12, 19, 1, 36, 46)
EXTERNAL_NAME = "书爱 Shu Ai Neumann ᴸᴼᵛᴱ#5"


class _Agent:
    def __init__(self):
        self.id, self.name, self.user_id = 73, "大肥鱼", 253


async def _seed(db):
    from db_reset import clear
    from app.models.dm import DMMessage, DMSession

    await clear(db, "dm_messages", "dm_sessions", "pending_messages", "messages",
                "group_members", "groups", "agents", "users")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type, origin_channel) VALUES "
        "(12, '清风无殇', 'x', 'human', NULL), "
        "(253, '大肥鱼', 'x', 'ai', NULL), "
        "(258, '书爱 Shu Ai Neumann ᴸᴼᵛᴱ#5', 'x', 'external', 'qq')"
    ))
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, discoverable) "
        "VALUES (73, 12, '大肥鱼', 253, true)"
    ))
    await db.commit()
    db.add(DMSession(session_id="253_258", user1_id=253, user2_id=258))
    await db.commit()
    db.add(DMMessage(id=6611, session_id="253_258", sender_id=258,
                     content="111，这里是QQ，转到你那边是怎么样的？", created_at=AT))
    await db.commit()
    db.add(DMMessage(id=6612, session_id="253_258", sender_id=253,
                     content="变成一条私信进来了。", reply_to=6611, created_at=AT))
    await db.commit()


async def test_dm_ai_ledger_marks_external_channel_sender(migrated_db):
    from app.database import async_session
    from app.services.history.context_sync import sync_dm_history

    async with async_session() as db:
        await _seed(db)
        entries = await sync_dm_history(db, _Agent(), "253_258", cap=20)
    blocks = {e["ref"]: e["content"] for e in entries if e["kind"] == "message"}
    assert f"{EXTERNAL_NAME}[QQ]" in blocks["6611"], blocks["6611"]
    assert f"{EXTERNAL_NAME}[QQ]（id=258）" in blocks["6612"], blocks["6612"]


async def test_dm_ui_names_keep_channel_mark_out(migrated_db):
    from app.chat.dm import resolve_dm_sender_names
    from app.database import async_session
    from app.models.dm import DMMessage

    async with async_session() as db:
        await _seed(db)
        rows = (await db.execute(select(DMMessage).where(DMMessage.id == 6611))).scalars().all()
        plain = await resolve_dm_sender_names(db, rows)
        marked = await resolve_dm_sender_names(db, rows, with_channel=True)
    assert plain == {258: EXTERNAL_NAME}, plain
    assert marked == {258: f"{EXTERNAL_NAME}[QQ]"}, marked

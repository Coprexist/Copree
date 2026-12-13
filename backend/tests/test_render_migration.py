"""渲染版本迁移：旧账本字节不动、前缀不断、通知只投一次、compact 才重渲染

设计与口径：docs/dev/conversation_history.md §4.3「版本与迁移」。

这组守卫盯的是**长线**代价，不是功能好坏：条目 content 是"渲染即落库"的最终字节，
重写它等于把整段前缀缓存作废。所以更新到新版排版时只做四件事——旧字节不动、
只读判定、给一条建议 compact 的通知、compact 时顺手重渲染。测试逐条钉住。
"""
from datetime import datetime

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.anyio

GROUP_ID = 69
GROUP_REF = "group:69"
OLD_2147 = "[Shanghai 11-01 14:56] 书爱（id=113）: 旧消息 [msg_id=2147]"
OLD_2149 = "[Shanghai 11-01 14:56] 书爱（id=113）: 另一条旧消息 [msg_id=2149]"


class _Agent:
    """渲染只用到这三个字段（名字进说话人、user_id 判"是不是我"）——不必真建 agents 行。"""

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


async def _add_message(db, message_id: int, content: str) -> None:
    from app.models.message import Message

    db.add(Message(id=message_id, group_id=GROUP_ID, sender_type="human", sender_id=113,
                   content=content, created_at=datetime(2026, 11, 1, 14, 56)))
    await db.commit()


async def _old_entry(db, ref: str, content: str) -> None:
    """落一条**旧排版**条目（没有 render_version = v2 之前落的，正是要迁移的那批）。"""
    from app.services.history import history_service
    from app.utils.pure.history import make_entry

    await history_service.append(
        db, 47, GROUP_REF, [make_entry("message", content, actor="user", ref=ref)])


async def test_old_entries_are_never_rewritten_and_stay_a_prefix(migrated_db):
    """更新到新版排版时：旧条目逐字节不变，新内容只往后追加（前缀严格覆盖旧账本）"""
    from app.database import async_session
    from app.services.history import history_service
    from app.services.history.context_sync import sync_group_history
    from app.utils.pure.message_block import RENDER_VERSION, parse_block

    async with async_session() as db:
        await _seed(db)
        await _add_message(db, 2147, "旧消息")
        await _old_entry(db, "2147", OLD_2147)
        before = await history_service.read(db, 47, GROUP_REF)
        assert [e["content"] for e in before] == [OLD_2147]

        await _add_message(db, 2149, "新消息")
        after = await sync_group_history(db, _Agent(), GROUP_ID, cap=20, max_len=3840)

        assert [e["content"] for e in after[:len(before)]] == [e["content"] for e in before], \
            "旧账本必须仍是新账本的严格前缀（否则整段前缀 miss）"
        assert after[0]["content"] == OLD_2147, "旧条目一个字节都不许动"

        fresh = after[-1]
        assert fresh["flags"]["render_version"] == RENDER_VERSION
        assert "〔msg_id=2149〕" in fresh["content"], fresh["content"]
        assert fresh["content"].splitlines()[-1] == "  〔/2149〕", "块要有头有尾"
        assert parse_block(fresh["content"])["message_id"] == 2149


async def test_old_bytes_survive_a_plain_read(migrated_db):
    """读账本不重渲染：构建请求那一步只读字节（不做读时升级、不补写 flags）"""
    from app.database import async_session
    from app.services.history import history_service

    async with async_session() as db:
        await _seed(db)
        await _old_entry(db, "2147", OLD_2147)
        rows = await history_service.read(db, 47, GROUP_REF)
        assert rows[0]["content"] == OLD_2147
        assert "render_version" not in rows[0]["flags"], "读路径不替旧条目补版本号"


async def test_format_notice_is_delivered_once_per_ledger(migrated_db):
    """通知：账本里有旧排版才投；投过不再投（同 ref 幂等）；全新会话不投"""
    from app.ai.llm import _render_migration_notice
    from app.database import async_session
    from app.services.history import history_service
    from app.services.history.context_sync import append_events
    from app.utils.pure.message_block import NOTICE_REF

    assert _render_migration_notice([]) is None, "全新会话没有旧消息，不该投"

    async with async_session() as db:
        await _seed(db)
        await _old_entry(db, "2147", OLD_2147)
        ledger = await history_service.read(db, 47, GROUP_REF)
        event = _render_migration_notice(ledger)
        assert event is not None and event["kind"] == "notice"
        assert event["ref"] == NOTICE_REF and "compress_context" in event["content"]
        assert "file_id" in event["content"], "旧附件要按编号取，通知得说清 compact 之后才有编号"

        assert await append_events(db, _Agent(), GROUP_REF, [event]), "第一次要落账"
        # 投过之后：幂等由「账本里已有这个 ref」判定，不再靠写入侧按正文去重
        ledger = await history_service.read(db, 47, GROUP_REF)
        assert _render_migration_notice(ledger) is None, "这段账本已经提示过，不再产生"


async def test_compact_rerenders_the_kept_messages(migrated_db):
    """compact 是唯一合法的换字节点：保留的消息按新版重渲染，取不到原文的原样搬运"""
    from app.database import async_session
    from app.services.history import history_service
    from app.services.history.context_sync import rewrite_context
    from app.utils.pure.message_block import RENDER_VERSION, parse_block

    async with async_session() as db:
        await _seed(db)
        await _add_message(db, 2147, "旧消息")
        await _old_entry(db, "2147", OLD_2147)
        await _old_entry(db, "2149", OLD_2149)          # 消息行不存在：取不到原文
        await _old_entry(db, "not-a-message", "坏数据")  # ref 不是消息 id
        assert await history_service.count(db, 47, GROUP_REF) == 3

        await rewrite_context(db, _Agent(), GROUP_REF, summary="之前聊了些旧消息",
                              keep_last=20, group_id=GROUP_ID)
        after = await history_service.read(db, 47, GROUP_REF)

        assert after[0]["kind"] == "summary" and "旧消息" in after[0]["content"]
        messages = {e["ref"]: e for e in after if e["kind"] == "message"}
        assert set(messages) == {"2147", "2149", "not-a-message"}

        re_rendered = messages["2147"]
        assert re_rendered["flags"]["render_version"] == RENDER_VERSION
        assert "〔msg_id=2147〕" in re_rendered["content"], re_rendered["content"]
        assert parse_block(re_rendered["content"])["message_id"] == 2147
        assert "[msg_id=2147]" not in re_rendered["content"], "重渲染后不该留着旧排版的标记"

        assert messages["2149"]["content"] == OLD_2149, "取不到原文：原样搬运，别丢条目"
        assert messages["not-a-message"]["content"] == "坏数据", "ref 不是消息 id 也要原样保留"

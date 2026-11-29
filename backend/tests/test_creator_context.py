"""创建助手的会话压缩、状态块、变更记录与导入检索。

对应「像群视界机器人那样自己存会话」的几条硬要求：
- 上下文 = system + 摘要 + 边界之后**全部**消息（不滑窗），前缀只增不减；
- compact = 摘要 + 边界推进，保留最近 N 条真实消息；
- 表单快照/变更记录在**每轮末尾**的状态块里，system 里没有；
- 导入资料只在 system 里放摘要与统计，正文由 search_import 检索，命中不截断。
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

pytestmark = pytest.mark.anyio

USER_ID = 9721
IMPORT_USER = 9722


class _Patch:
    def __init__(self):
        self._undo: list = []

    def set(self, obj, name: str, value) -> None:
        self._undo.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        for obj, name, old in reversed(self._undo):
            setattr(obj, name, old)


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _ns(**kwargs):
    """消息行的最小替身：纯函数测试不建 ORM 对象。"""
    defaults = {"id": 0, "role": "", "content": "", "reasoning": None,
                "tool_id": None, "tool_name": None, "tool_detail": None, "is_error": False}
    return SimpleNamespace(**{**defaults, **kwargs})


async def _seed(db, *user_ids: int):
    from _seed import reset_and_seed_users

    ids = user_ids or (USER_ID,)
    await reset_and_seed_users(db, [(u, f"creator-ctx-{u}", "human") for u in ids])


async def _seed_messages(db, draft, rounds: int):
    from app.services.creator import agent_creator_service as creator

    for i in range(1, rounds + 1):
        await creator.save_message(db, draft.id, "user", f"用户{i}")
        await creator.save_message(db, draft.id, "assistant", f"回答{i}")
    await db.commit()


async def test_compact_keeps_summary_and_the_recent_window(migrated_db):
    """compact 之后：摘要落 draft，上下文只剩边界之后的最近几条；旧消息仍可展示。"""
    import app.services.chat_compact as chat_compact
    import app.services.creator.creator_llm as creator_llm
    from app.database import async_session
    from app.services.creator import agent_creator_service as creator

    async def fake_summarize(rows, **kwargs):
        return "模型摘要：这段在聊人设四层。", {
            "compressed": True, "before_tokens": 100, "after_tokens": 20,
            "compression_ratio_pct": 80,
        }

    async def fake_llm(db_, user_id):
        return None, "http://llm.test", "test-model"

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)
        await _seed_messages(db, draft, 6)      # 12 条真实消息

        with _Patch() as patch:
            patch.set(chat_compact, "summarize_rows", fake_summarize)
            patch.set(creator_llm, "resolve_creator_llm", fake_llm)
            result = await creator.compact_draft(db, USER_ID, draft, keep_last=4)

        await db.refresh(draft)
        assert result["success"] and not result["skipped"] and result["model_summary"]
        assert draft.summary == "模型摘要：这段在聊人设四层。"
        assert draft.summary_boundary_id is not None

        context_rows = await creator.history_rows(db, draft)
        assert [r.content for r in context_rows] == ["用户5", "回答5", "用户6", "回答6"], \
            "边界之后是全部（这里是保留的最近 4 条），不是滑窗重拼"

        # 用户看得到的记录不受影响：旧消息还在表里
        shown = await creator.load_transcript(db, draft.id)
        assert len([m for m in shown if m["role"] == "user"]) == 6
        assert shown[0]["content"] == "用户1"


async def test_compact_falls_back_to_rule_summary_when_model_fails(migrated_db):
    """摘要模型不可用也要压：规则摘要丢细节，压不掉的是整段历史——后者更糟。"""
    import app.services.chat_compact as chat_compact
    import app.services.creator.creator_llm as creator_llm
    from app.database import async_session
    from app.services.creator import agent_creator_service as creator

    async def broken_summarize(rows, **kwargs):
        raise RuntimeError("模型没配")

    async def fake_llm(db_, user_id):
        return None, "http://llm.test", "test-model"

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)
        await _seed_messages(db, draft, 4)

        with _Patch() as patch:
            patch.set(chat_compact, "summarize_rows", broken_summarize)
            patch.set(creator_llm, "resolve_creator_llm", fake_llm)
            result = await creator.compact_draft(db, USER_ID, draft, keep_last=2)

        await db.refresh(draft)
        assert result["success"] and result["model_summary"] is False
        assert "【创建会话摘要】" in draft.summary
        assert draft.summary_boundary_id is not None


async def test_state_block_holds_snapshot_and_recent_changes(migrated_db):
    """易变状态全在末尾状态块：表单快照 + 最近变更 + 冲突裁决。"""
    from app.database import async_session
    from app.services.creator import agent_creator_service as creator

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)
        await creator.update_draft(db, draft, form={"name": "小满", "temperature": 0.7}, preset="chat")
        await creator.record_change_note(
            db, draft.id, ["name：「空」→「小满」"], actor="assistant")
        await db.commit()

        block = await creator.build_state_block(db, draft)
        assert block.startswith("【当前状态 · 以此为准】")
        assert '"name": "小满"' in block
        assert "当前档位：chat" in block
        assert "最近的表单变更" in block and "name" in block
        assert "以它为准" in block or "以此为准" in block


async def test_user_edits_are_recorded_and_coalesced(migrated_db):
    """用户手改表单要落 note（actor=user）；前端自动保存太密，同一窗口内合并。"""
    from app.database import async_session
    from app.models.agent_creation import AgentCreationMessage
    from app.services.creator import agent_creator_service as creator

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)
        old_form = dict(draft.form or {})
        await creator.update_draft(db, draft, form={"name": "用户自己填的名字"})

        recorded = await creator.record_user_edits(
            db, draft, old_form=old_form, old_preset=None, old_sub=None)
        assert recorded is True

        again = await creator.record_user_edits(
            db, draft, old_form={"name": "另一个"}, old_preset=None, old_sub=None)
        assert again is False, "120 秒窗口内的连续回写合并成一条"

        rows = (await db.execute(
            select(AgentCreationMessage).where(
                AgentCreationMessage.draft_id == draft.id,
                AgentCreationMessage.role == "note",
            )
        )).scalars().all()
        assert len(rows) == 1
        assert "用户修改了表单" in rows[0].content
        assert "用户自己填的名字" in rows[0].content


async def test_search_import_returns_full_message_text(migrated_db):
    """导入检索：命中消息原文完整返回，不截断；system 摘要里没有正文。"""
    from app.database import async_session
    from app.models.chat_import import ImportSession
    from app.services.chat_import import import_sessions
    from app.services.creator import agent_creator_service as creator

    long_text = "前面的铺垫。" + "关键词细节" * 1200      # 7200 字左右
    now = _now()
    async with async_session() as db:
        await _seed(db, IMPORT_USER)
        draft = await creator.create_draft(db, IMPORT_USER)
        row = ImportSession(
            user_id=IMPORT_USER, platform="deepseek", title="装修",
            transcript={
                "version": 1,
                "title": "装修",
                "summary": "我们之前在 DeepSeek 聊过装修预算。",
                "messages": [
                    {"role": "user", "content": long_text, "at": "2026-11-20T10:00:00+00:00"},
                    {"role": "assistant", "content": "好的，按 90 平算", "at": "2026-11-21T10:00:00+00:00"},
                ],
            },
            stats={"messages": 2, "user_messages": 1, "assistant_messages": 1,
                   "first_at": "2026-11-20T10:00:00+00:00", "last_at": "2026-11-21T10:00:00+00:00"},
            created_at=now,
        )
        db.add(row)
        await db.flush()
        await creator.update_draft(db, draft, import_id=row.id)

        # system 里的摘要：只有几百字与统计，没有正文
        brief = import_sessions.brief(row)
        assert "装修" in brief and "共 2 条" in brief
        assert "关键词细节" not in brief

        text, event, lines = await creator._run_tool(
            db, draft, "search_import", {"keyword": "关键词"})
        assert "命中 1 条" in text
        assert long_text in text, "命中原文必须完整返回，不截断"
        assert len(text) >= len(long_text)
        assert event and event.get("ok") is True
        assert lines == []

        # 时间/角色过滤：只要 11-21 之后的对方消息
        only_later = import_sessions.search(row, from_at="2026-11-21", role="assistant")
        assert only_later["total"] == 1
        assert only_later["returned"][0]["content"] == "好的，按 90 平算"

        # 一个筛选条件都不给：参数错误，别把整段 transcript 倒出来
        bad_text, bad_event, _ = await creator._run_tool(db, draft, "search_import", {})
        assert "检索参数不对" in bad_text and bad_event.get("ok") is False


async def test_import_session_ttl_cleans_only_unused_previews(migrated_db):
    """TTL：超期 + 没被草稿关联 + 没转正的预览清掉；已关联/已转正的保留。"""
    from app.database import async_session
    from app.models.chat_import import ImportSession
    from app.services.chat_import import import_sessions
    from app.services.creator import agent_creator_service as creator

    old = _now() - timedelta(hours=25)
    transcript = {"version": 1, "messages": [{"role": "user", "content": "旧对话"}]}
    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)

        unused = ImportSession(user_id=USER_ID, platform="deepseek", transcript=transcript,
                               stats={}, created_at=old)
        referenced = ImportSession(user_id=USER_ID, platform="deepseek", transcript=transcript,
                                   stats={}, created_at=old)
        promoted = ImportSession(user_id=USER_ID, platform="deepseek", transcript=transcript,
                                 stats={}, created_at=old, promoted_at=old)
        db.add_all([unused, referenced, promoted])
        await db.flush()
        draft.import_id = referenced.id
        await db.commit()
        unused_id = unused.id

        removed = await import_sessions.cleanup_stale(db)
        await db.commit()

        assert removed == 1
        left = (await db.execute(select(ImportSession.id))).scalars().all()
        assert unused_id not in left
        assert referenced.id in left and promoted.id in left


async def test_empty_conversation_compact_is_a_noop(migrated_db):
    """空对话 / 只有 tool 没有真实消息：compact 直接跳过，不花模型调用、不写摘要。"""
    from app.database import async_session
    from app.services.creator import agent_creator_service as creator

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)
        await creator.save_message(db, draft.id, "tool", "只有工具结果", tool_id="c1",
                                   tool_name="x", tool_detail="{}")
        await db.commit()

        result = await creator.compact_draft(db, USER_ID, draft)
        assert result["success"] is True and result["skipped"] is True
        assert result["reason"] == "window"

        await db.refresh(draft)
        assert draft.summary is None and draft.summary_boundary_id is None


async def test_summary_without_boundary_falls_back_to_full_history(migrated_db):
    """summary 有、boundary 空（老数据/异常回滚）：当没有摘要走全量历史，别把摘要重复注入。"""
    from app.database import async_session
    from app.services.creator import agent_creator_service as creator

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)
        await _seed_messages(db, draft, 2)
        draft.summary = "旧摘要"
        draft.summary_boundary_id = None
        await db.commit()

        assert creator.has_summary(draft) is False, "摘要与边界必须成对"
        rows = await creator.history_rows(db, draft)
        assert len(rows) == 4, "边界缺失时退回全量历史（宁可多花 token，不能少看消息）"


async def test_boundary_pointing_past_the_data_does_not_crash(migrated_db):
    """边界 id 已被删/对不上任何行：上下文为空但摘要仍可用，下一轮照常能跑。"""
    from app.database import async_session
    from app.services.creator import agent_creator_service as creator

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)
        await _seed_messages(db, draft, 1)
        draft.summary = "旧摘要"
        draft.summary_boundary_id = 999_999      # 比所有消息 id 都大
        await db.commit()

        assert creator.has_summary(draft) is True
        assert await creator.history_rows(db, draft) == [], "边界之后没有消息也不报错"
        shown = await creator.load_transcript(db, draft.id)
        assert len(shown) == 2, "展示仍是全部消息（压缩只影响上下文）"


def test_orphan_tool_rows_are_dropped_from_context():
    """只有 tool 行（没有 assistant 主语）：上下文里直接丢，发出去会被 API 400。"""
    from app.services.creator.agent_creator_service import to_context_messages

    msg = {"id": 1, "role": "tool", "content": "没人调我", "tool_id": "c1",
           "tool_name": "x", "tool_detail": "{}", "reasoning": None, "is_error": False}
    assert to_context_messages([_ns(**msg)]) == []


def _load_migration(filename: str):
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / filename
    spec = importlib.util.spec_from_file_location(f"_mig_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_splitter_skips_junk_and_keeps_pairs():
    """0141 的老快照拆分：system 跳过、悬空调用/回复丢弃、空 assistant 不落行。"""
    mod = _load_migration("0141_creator_messages_and_import_sessions.py")
    rows = mod._split_snapshot([
        {"role": "system", "content": "每轮重算的表单快照"},
        {"role": "user", "content": "帮我建一个"},
        {"role": "assistant", "content": "我先查",
         "tool_calls": [
             {"id": "c1", "type": "function",
              "function": {"name": "read_manual", "arguments": '{"doc":"ai-guide"}'}},
             {"id": "c2", "type": "function", "function": {"name": "web_search", "arguments": "{}"}},
         ]},
        {"role": "tool", "tool_call_id": "c1", "content": "文档正文"},
        {"role": "tool", "tool_call_id": "c9", "content": "悬空回复"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c8", "type": "function", "function": {"name": "x", "arguments": "{}"}}]},
        {"role": "assistant", "content": "填好了"},
    ])
    assert [r["role"] for r in rows] == ["user", "assistant", "tool", "assistant"]
    assert rows[1]["content"] == "我先查"
    assert rows[2]["tool_id"] == "c1" and rows[2]["content"] == "文档正文"
    assert rows[2]["tool_detail"] == '{"doc":"ai-guide"}', "重放 tool_calls 要 arguments"
    assert rows[-1]["content"] == "填好了"

    assert mod._split_snapshot([]) == []
    assert mod._split_snapshot("不是数组") == [], "脏数据不抛异常（迁移要在生产数据上跑）"


async def test_migration_migrates_latest_snapshot_idempotently(migrated_db):
    """0141 的数据搬迁：每个草稿取最新快照拆行；重复执行不重复插。"""
    import json as _json
    import os

    from sqlalchemy import create_engine, text

    from app.database import async_session
    from db_reset import clear

    mod = _load_migration("0141_creator_messages_and_import_sessions.py")
    snapshot = [
        {"role": "system", "content": "旧提示词"},
        {"role": "user", "content": "帮我建一个"},
        {"role": "assistant", "content": "我先查", "tool_calls": [
            {"id": "c1", "type": "function",
             "function": {"name": "read_manual", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "文档正文"},
        {"role": "assistant", "content": "填好了"},
    ]

    from _seed import reset_and_seed_users

    async with async_session() as db:
        await reset_and_seed_users(db, [(USER_ID, "迁移测试", "human")])
        await db.execute(text(
            "INSERT INTO agent_creation_drafts (id, user_id, title, form, status) "
            "VALUES (7, :u, '老草稿', CAST('{}' AS jsonb), 'open')"), {"u": USER_ID})
        await db.commit()

    # conftest 把同步连接串放在 DATABASE_URL_SYNC（由 TEST_DATABASE_URL 推导，少传一个变量）
    engine = create_engine(os.environ["DATABASE_URL_SYNC"])
    try:
        with engine.begin() as conn:
            conn.execute(text(
                "INSERT INTO ai_conversation_logs "
                "(agent_id, user_id, conversation_type, session_id, messages, message_count) "
                "VALUES (NULL, :u, 'creator', '7', CAST(:m AS jsonb), 5)"),
                {"u": USER_ID, "m": _json.dumps(snapshot, ensure_ascii=False)})

            moved_first = mod._migrate_old_creator_logs(conn)
            moved_again = mod._migrate_old_creator_logs(conn)

            stored = conn.execute(text(
                "SELECT role, content FROM agent_creation_messages "
                "WHERE draft_id = 7 ORDER BY id")).all()

        assert moved_first == 4, "system 跳过、没有回复的调用丢弃"
        assert moved_again == 0, "重复执行不重复插（幂等）"
        assert [(r[0], r[1]) for r in stored] == [
            ("user", "帮我建一个"), ("assistant", "我先查"),
            ("tool", "文档正文"), ("assistant", "填好了"),
        ]
    finally:
        engine.dispose()


async def test_delete_draft_cascades_messages(migrated_db):
    """删草稿：消息行跟着 CASCADE 走，不留下无主的会话。"""
    from sqlalchemy import func
    from app.database import async_session
    from app.models.agent_creation import AgentCreationMessage
    from app.services.creator import agent_creator_service as creator

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)
        await _seed_messages(db, draft, 2)
        draft_id = draft.id

        await creator.delete_draft(db, draft)

        left = (await db.execute(
            select(func.count()).select_from(AgentCreationMessage)
            .where(AgentCreationMessage.draft_id == draft_id)
        )).scalar_one()
        assert left == 0


async def test_patch_rejects_someone_elses_import_session(migrated_db):
    """挂导入资料要校验归属：别人的预览对本账号等于不存在（404，不泄露存在性）。"""
    from fastapi import HTTPException

    from app.database import async_session
    from app.models.chat_import import ImportSession
    from app.routers.agent_creator import DraftPatch, patch_draft
    from app.services.creator import agent_creator_service as creator

    async with async_session() as db:
        # 两个账号：草稿是 USER_ID 的，预览是 IMPORT_USER 名下的
        await _seed(db, USER_ID, IMPORT_USER)
        draft = await creator.create_draft(db, USER_ID)
        other = ImportSession(user_id=IMPORT_USER, platform="deepseek",
                              transcript={"messages": []}, stats={})
        await db.flush()
        db.add(other)
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await patch_draft(
                draft_id=draft.id, req=DraftPatch(import_id=other.id),
                current_user={"user_id": USER_ID}, db=db,
            )
        assert exc.value.status_code == 404



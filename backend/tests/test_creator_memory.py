"""创建助手的会话：一行一条消息、前缀稳定、收尾回复不丢。

背景（2026-10-19，草稿 16）：第二轮问「你记得你刚刚说了些什么吗？」，助手答
「我这边没有上一轮或者更早聊天的记录」——它确实没看到任何回答。旧实现在收尾轮
漏了把正文写进存档；这一版把消息逐条落库，收尾、工具、变更记录都按发生顺序进表。

新架构的另一半是**前缀稳定**（2026-11-29）：system 恒定，表单快照放在每轮末尾的状态块，
上下文只取「压缩边界之后的全部消息」。本文件把这两条都钉住。
"""
from types import SimpleNamespace

import pytest
from sqlalchemy import select

pytestmark = pytest.mark.anyio

USER_ID = 9711
FINAL_REPLY = "文档讲的是人设四层：身份、关系、说话方式、边界。"


class _Patch:
    """自带 runner 没有 monkeypatch：就地换属性，退出时换回来"""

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


def _ns(**kwargs):
    defaults = {"id": 0, "role": "", "content": "", "reasoning": None,
                "tool_id": None, "tool_name": None, "tool_detail": None, "is_error": False}
    return SimpleNamespace(**{**defaults, **kwargs})


async def _seed(db):
    from _seed import reset_and_seed_users

    await reset_and_seed_users(db, [(USER_ID, "creator-memory", "human")])


def test_context_rebuilds_tool_pairing_and_skips_reasoning():
    """历史回放：assistant 行 + 紧跟的 tool 行重建 tool_calls 配对；思考不进；悬空 tool 丢弃。"""
    from app.services.creator.agent_creator_service import to_context_messages

    long_result = "# 创建 AI 参考\n" + "长正文" * 800
    rows = [
        _ns(id=1, role="user", content="你创建AI有专业参考文档吗"),
        _ns(id=2, role="assistant", content="我先查一下文档。", reasoning="用户在问参考文档"),
        _ns(id=3, role="tool", content=long_result, tool_id="c1",
            tool_name="read_manual", tool_detail='{"doc":"ai-guide"}'),
        _ns(id=4, role="assistant", content=FINAL_REPLY),
        _ns(id=5, role="note", content="【表单变更】填写助手修改了表单：name：「空」→「小满」"),
        _ns(id=6, role="tool", content="悬空结果", tool_id="c9", tool_name="x", tool_detail="{}"),
    ]
    msgs = to_context_messages(rows)

    assert [m["role"] for m in msgs] == ["user", "assistant", "tool", "assistant", "system"]
    assert msgs[1]["tool_calls"][0]["id"] == "c1"
    assert msgs[1]["tool_calls"][0]["function"]["name"] == "read_manual"
    assert msgs[1]["tool_calls"][0]["function"]["arguments"] == '{"doc":"ai-guide"}'
    assert msgs[2]["tool_call_id"] == "c1"
    assert msgs[2]["content"] == long_result, "工具结果进上下文时不许截断"
    assert msgs[3]["content"] == FINAL_REPLY
    assert "【表单变更】" in msgs[4]["content"]
    assert "思考" not in str(msgs), "reasoning 只给页面看，不进上下文"
    assert [m.get("tool_call_id") for m in msgs if m["role"] == "tool"] == ["c1"], "悬空 tool 丢掉"

    # 历史里的 arguments 可能被截断：非法 JSON 原样重放会让整个请求 400，收敛成 {}
    broken = to_context_messages([
        _ns(id=1, role="assistant", content="查", reasoning=None),
        _ns(id=2, role="tool", content="结果", tool_id="c1", tool_name="x",
            tool_detail='{"doc": "ai-gui'),
    ])
    assert broken[0]["tool_calls"][0]["function"]["arguments"] == "{}"


def test_system_prompt_is_stable_and_carries_no_form_snapshot():
    """system 恒定：表单快照、变更记录都不在 system 里（进了就是每轮断前缀缓存）。"""
    from app.services.creator.agent_creator_service import build_system_prompt

    system = build_system_prompt()
    assert "当前表单快照（JSON）" not in system
    assert "bookmark-unique-value-42" not in system
    assert "你是「AI 创建助手」" in system
    assert build_system_prompt() == system, "同样输入必须字节一致（缓存命中的前提）"


async def test_turn_persists_final_reply_and_keeps_the_prefix(migrated_db):
    """走真实的一轮：消息逐条落表；下一轮的请求前缀只增长、不改写。"""
    import app.services.chat_compact as chat_compact
    import app.services.creator.creator_llm as creator_llm
    from app.database import async_session
    from app.models.agent_creation import AgentCreationMessage
    from app.services.creator import agent_creator_service as creator

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)
        await creator.update_draft(db, draft, form={"name": "bookmark-unique-value-42"})

        calls: list[list[dict]] = []

        async def fake_stream(model, api_base, api_key, messages, tools, out):
            calls.append([dict(m) for m in messages])
            out.clear()
            out.update({"content": FINAL_REPLY, "reasoning": "", "usage": None, "tool_calls": []})
            if False:
                yield ""

        async def fake_llm(db_, user_id):
            return None, "http://llm.test", "test-model"

        with _Patch() as patch:
            patch.set(creator, "_stream_once", fake_stream)
            patch.set(creator, "creator_tools", lambda **kw: [])
            patch.set(creator_llm, "resolve_creator_llm", fake_llm)

            async for _ in creator._run_turn(db, USER_ID, draft, "你创建AI有专业参考文档吗"):
                pass
            # 第二轮：上一轮的历史必须原样出现在前缀里
            async for _ in creator._run_turn(db, USER_ID, draft, "你还记得刚才说了什么吗"):
                pass

        rows = (await db.execute(
            select(AgentCreationMessage).where(AgentCreationMessage.draft_id == draft.id)
            .order_by(AgentCreationMessage.id)
        )).scalars().all()
        assert [r.role for r in rows] == ["user", "assistant", "user", "assistant"], \
            "每条消息一行，不是每轮一段快照"
        assert rows[1].content == FINAL_REPLY and rows[3].content == FINAL_REPLY

        first, second = calls[0], calls[1]
        assert first[0] == second[0], "system 恒定，两轮字节一致"
        assert first[1] == second[1], "上一轮的 user 消息原样留在前缀里"
        assert first[-1]["role"] == "system" and "【当前状态" in first[-1]["content"]
        assert "bookmark-unique-value-42" in first[-1]["content"], "表单快照在末尾的状态块里"
        assert "bookmark-unique-value-42" not in first[0]["content"], "system 里没有快照"
        assert second[1]["content"] == "你创建AI有专业参考文档吗"
        assert second[-1]["content"].startswith("【当前状态"), "易变状态永远在末尾"


async def test_turn_records_tool_steps_in_order(migrated_db):
    """工具轮：assistant(tool_calls) → tool 结果 → 表单变更 note，按发生顺序落表。"""
    import app.services.creator.creator_llm as creator_llm
    from app.database import async_session
    from app.models.agent_creation import AgentCreationMessage
    from app.services.creator import agent_creator_service as creator

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)

        rounds = [
            {"content": "我把名字填上。", "reasoning": "先定名字", "usage": None,
             "tool_calls": [{"id": "c1", "name": "set_agent_form",
                             "arguments": '{"fields": {"name": "小满"}}'}]},
            {"content": FINAL_REPLY, "reasoning": "", "usage": None, "tool_calls": []},
        ]

        async def fake_stream(model, api_base, api_key, messages, tools, out):
            out.clear()
            out.update(rounds.pop(0))
            if False:
                yield ""

        async def fake_llm(db_, user_id):
            return None, "http://llm.test", "test-model"

        with _Patch() as patch:
            patch.set(creator, "_stream_once", fake_stream)
            patch.set(creator, "creator_tools", lambda **kw: [{"type": "function"}])
            patch.set(creator_llm, "resolve_creator_llm", fake_llm)
            async for _ in creator._run_turn(db, USER_ID, draft, "帮我建一个小满"):
                pass

        await db.refresh(draft)
        assert (draft.form or {}).get("name") == "小满"

        rows = (await db.execute(
            select(AgentCreationMessage).where(AgentCreationMessage.draft_id == draft.id)
            .order_by(AgentCreationMessage.id)
        )).scalars().all()
        assert [r.role for r in rows] == ["user", "assistant", "tool", "note", "assistant"]
        assert rows[1].content == "我把名字填上。" and rows[1].reasoning == "先定名字"
        assert rows[2].tool_id == "c1" and rows[2].tool_name == "set_agent_form"
        assert "小满" in rows[3].content and "填写助手" in rows[3].content
        assert rows[4].content == FINAL_REPLY, "收尾回复必须进表"


async def test_import_brief_goes_to_system_and_enables_search_tool(migrated_db):
    """挂了导入资料：system 只放摘要与统计（不放正文），工具集里才有 search_import。"""
    import app.services.creator.creator_llm as creator_llm
    from app.database import async_session
    from app.models.chat_import import ImportSession
    from app.services.creator import agent_creator_service as creator

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)
        row = ImportSession(
            user_id=USER_ID, platform="deepseek", title="装修",
            transcript={
                "version": 1, "title": "装修",
                "summary": "我们之前在 DeepSeek 聊过装修预算，最后定了 90 平方案。",
                "messages": [{"role": "user", "content": "正文秘密-unique-42", "at": None}],
            },
            stats={"messages": 1, "user_messages": 1, "assistant_messages": 0},
        )
        db.add(row)
        await db.flush()
        await creator.update_draft(db, draft, import_id=row.id)

        system_seen: list[str] = []
        has_import_seen: list[bool] = []

        async def fake_stream(model, api_base, api_key, messages, tools, out):
            system_seen.append(messages[0]["content"])
            out.clear()
            out.update({"content": "好", "reasoning": "", "usage": None, "tool_calls": []})
            if False:
                yield ""

        def fake_tools(has_import=False):
            has_import_seen.append(has_import)
            return []

        async def fake_llm(db_, user_id):
            return None, "http://llm.test", "test-model"

        with _Patch() as patch:
            patch.set(creator, "_stream_once", fake_stream)
            patch.set(creator, "creator_tools", fake_tools)
            patch.set(creator_llm, "resolve_creator_llm", fake_llm)
            async for _ in creator._run_turn(db, USER_ID, draft, "按导入的资料来写"):
                pass

        assert has_import_seen == [True], "有可读的导入资料才给 search_import"
        assert "【导入资料】" in system_seen[0] and "装修预算" in system_seen[0]
        assert "正文秘密-unique-42" not in system_seen[0], "system 里不放正文，细节靠检索"


CLOSING = "工具轮用满了，先说下现在填到哪一步：人设还在改。"


async def test_round_cap_spends_one_free_closing_round(migrated_db):
    """工具轮用尽后白送一轮（这一轮不递工具）：会话必须以 assistant 收尾，否则下一轮又失忆。"""
    import app.services.creator.creator_llm as creator_llm
    from app.database import async_session
    from app.models.agent_creation import AgentCreationMessage
    from app.services.creator import agent_creator_service as creator

    async with async_session() as db:
        await _seed(db)
        draft = await creator.create_draft(db, USER_ID)

        rounds = [
            {"content": "", "reasoning": "", "usage": None,
             "tool_calls": [{"id": f"c{i}", "name": "read_manual", "arguments": "{}"}]}
            for i in range(creator.MAX_TOOL_ROUNDS)
        ] + [{"content": CLOSING, "reasoning": "", "usage": None, "tool_calls": []}]
        tools_seen: list[list] = []

        async def fake_stream(model, api_base, api_key, messages, tools, out):
            tools_seen.append(list(tools))
            out.clear()
            out.update(rounds.pop(0))
            if False:
                yield ""

        async def fake_tool(db_, draft_, name, args):
            return "文档正文", None, []

        async def fake_llm(db_, user_id):
            return None, "http://llm.test", "test-model"

        with _Patch() as patch:
            patch.set(creator, "_stream_once", fake_stream)
            patch.set(creator, "_run_tool", fake_tool)
            patch.set(creator, "creator_tools", lambda **kw: [{"type": "function"}])
            patch.set(creator_llm, "resolve_creator_llm", fake_llm)
            events = [ev async for ev in creator._run_turn(db, USER_ID, draft, "帮我建一个逻各斯")]

        assert rounds == [], "工具轮用尽后必须还有一次收尾调用"
        assert tools_seen[:-1] and all(t for t in tools_seen[:-1]), "工具轮照旧带工具"
        assert tools_seen[-1] == [], "收尾轮不递工具（模型只能把话说完）"
        assert any("工具轮次到上限" in ev for ev in events), "用满轮次要如实告诉用户"

        rows = (await db.execute(
            select(AgentCreationMessage).where(AgentCreationMessage.draft_id == draft.id)
            .order_by(AgentCreationMessage.id)
        )).scalars().all()
        assert rows[-1].role == "assistant" and rows[-1].content == CLOSING

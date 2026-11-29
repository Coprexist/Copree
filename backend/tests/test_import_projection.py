"""导入段投影：第一条完整、其余 user 折 30/20、AI 只留最后 6 条、水位推到底。

两件事分开钉：
- 纯规则（projection.project）不碰 DB，断言折叠形态与 note 文案；
- 真库闭环（importer.import_transcript）断言投影真的进了账本、且 sync_dm_history
  不会把整段再补一遍（水位从账本 message ref 推）。
"""
import pytest

pytestmark = pytest.mark.anyio

OWNER, AGENT_USER, AGENT_ID = 991001, 991002, 991003


def _items(n_pairs: int = 8):
    items = []
    idx = 1
    for i in range(1, n_pairs + 1):
        items.append({"role": "user", "id": idx,
                      "content": f"用户第{i}条：" + "内容" * 30})
        idx += 1
        items.append({"role": "assistant", "id": idx,
                      "content": f"AI第{i}条：" + "回复" * 30})
        idx += 1
    return items


def test_projection_keeps_first_and_last_ai_and_folds_other_users():
    from app.services.chat_import.projection import HEAD_CHARS, TAIL_CHARS, project

    items = _items(8)
    result = project(items, creator_user_id=42)
    entries = result["entries"]
    stats = result["stats"]

    # 第一条：note（说明省略量 + 指路），不是消息
    assert entries[0]["kind"] == "note" and entries[0]["actor"] == "system"
    note = entries[0]["content"]
    assert "read_conversation" in note and "target_user_id=42" in note
    assert "省略" in note or "折叠" in note
    assert "expand_message" not in note, "导入段没有这个工具，写它就是教 AI 撞墙"

    messages = [e for e in entries if e["kind"] == "message"]
    refs = [e["ref"] for e in messages]
    assert refs[-1] == str(items[-1]["id"]), "最后一条必须带 ref，否则同步水位推不动"
    assert len(set(refs)) == len(refs), "每条 DM 消息只投影一次"

    # 第一条完整
    assert messages[0]["content"] == items[0]["content"]
    # 其余 user：前 30 + 省略 + 后 20
    user_contents = [e["content"] for e in messages if e["actor"] == "user"]
    folded = user_contents[1]
    assert folded.startswith(items[2]["content"][:HEAD_CHARS])
    assert folded.endswith(items[2]["content"][-TAIL_CHARS:])
    assert "中间省略" in folded

    # AI：前两条（不在最后 6 条里）不注入；最后 6 条完整
    injected_ai = [e["content"] for e in messages if e["actor"] == "self"]
    assert injected_ai == [items[i]["content"] for i in (5, 7, 9, 11, 13, 15)]
    omitted_ai = [it for it in items if it["role"] == "assistant"]
    assert omitted_ai[0]["content"] not in injected_ai
    assert omitted_ai[1]["content"] not in injected_ai
    for it in omitted_ai[-6:]:
        assert it["content"] in injected_ai

    assert stats == {"total": 16, "injected": 14, "full_kept": 7,
                     "folded_user": 7, "omitted_ai": 2,
                     "budget_shrunk": 0, "dropped": 0}


def test_projection_shrinks_from_the_oldest_under_budget():
    from app.services.chat_import.projection import project

    items = _items(8)
    items[0]["content"] = "第一条超长：" + "字" * 50_000
    result = project(items, creator_user_id=42, budget=500)
    messages = [e for e in result["entries"] if e["kind"] == "message"]

    assert result["stats"]["budget_shrunk"] or result["stats"]["dropped"]
    assert messages[-1]["ref"] == str(items[-1]["id"]), "最后一条永远保留（水位锚点）"
    assert messages[-1]["content"] == items[-1]["content"], "最后一条不被再折叠"
    # 最老的超长第一条被折过或省掉
    assert all(len(e["content"]) < 50_000 for e in messages)


def test_fold_text_fixed_chars_does_not_change_the_default_path():
    from app.utils.pure.history import FOLD_HEAD_RATIO, fold_text

    long_text = "开" * 1000
    fixed = fold_text(long_text, head_chars=30, tail_chars=20,
                      omitted_hint="…（中间省略 {omitted} 字；用 read_conversation 看原文）")
    assert fixed.startswith("开" * 30) and fixed.endswith("开" * 20)
    assert "中间省略 950 字" in fixed and "read_conversation" in fixed
    assert "expand_message" not in fixed

    default = fold_text(long_text, limit=100)
    assert "expand_message" in default, "群聊/私信默认路径一个字不改"
    assert default.startswith("开" * int(100 * FOLD_HEAD_RATIO))

    assert fold_text("短句", head_chars=30, tail_chars=20) == "短句"
    assert fold_text("", head_chars=30, tail_chars=20) == ""


async def _seed(db):
    from _seed import reset_and_seed_users, seed_agent

    await reset_and_seed_users(db, [(OWNER, "投影主人", "human"),
                                    (AGENT_USER, "投影AI", "ai")])
    await seed_agent(db, agent_id=AGENT_ID, owner_id=OWNER, name="投影AI", user_id=AGENT_USER)


async def test_import_projects_into_ledger_and_advances_watermark(migrated_db):
    from sqlalchemy import func, select

    from app.database import async_session
    from app.models.agent import Agent
    from app.models.dm import DMMessage
    from app.services.chat_import.importer import import_transcript
    from app.services.chat_import.schema import Transcript, Turn
    from app.services.history import history_service as hs
    from app.services.history.context_sync import context_ref, sync_dm_history

    turns = []
    for item in _items(8):
        turns.append(Turn(role=item["role"], content=item["content"]))
    transcript = Transcript(messages=turns)

    async with async_session() as db:
        await _seed(db)
        agent = (await db.execute(select(Agent).where(Agent.id == AGENT_ID))).scalars().one()

        result = await import_transcript(
            db, agent=agent, creator_user_id=OWNER, transcript=transcript)
        await db.commit()

        ref = context_ref(session_id=result["session_id"])
        entries = await hs.read(db, AGENT_ID, ref)
        messages = [e for e in entries if e["kind"] == "message"]
        assert messages, "投影必须进账本"
        last_id = (await db.execute(select(func.max(DMMessage.id)))).scalar_one()
        assert messages[-1]["ref"] == str(last_id), "水位锚点 = 导入段最后一条"
        assert result["projected"]["injected"] == len(messages)

        # 下一次同步不能再补：水位已经在导入段末尾
        before = len(entries)
        after = await sync_dm_history(db, agent, result["session_id"], cap=20)
        await db.commit()
        assert len(after) == before, "sync_dm_history 把导入段又补了一遍（水位没推进）"

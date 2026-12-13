"""重复的事件条目：照样落账。

这里曾经是 test_ledger_repeat_fold.py，钉的是相反的行为（同 kind 同 ref 一字不差就不落）。
那条机制已删除：它只有一个「字面一样」的判据，分不出「同一条被投递两遍」与「两件不同的
事碰巧写成一样」，会把真实发生过的事件抹掉。账本只回答「发生过什么」，长度交给压缩；
「哪条不值得记」由产生它的人在造条目时决定（工具那侧见 executor 的 ledger_worthy_tools）。
"""
import pytest
from sqlalchemy import text

from app.utils.pure.history import make_entry

pytestmark = pytest.mark.anyio


def _tool(text_: str) -> dict:
    return make_entry("tool", f"[本轮工具] {text_}", actor="self")


async def _seed(db):
    from db_reset import clear

    await clear(db, "agent_history_entries", "agents", "users")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES (1, '群主', 'x', 'human')"))
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, discoverable, ai_type) "
        "VALUES (1, 1, '测试AI', true, 'resonance')"))
    await db.commit()


async def test_append_events_writes_even_the_same_line_again(migrated_db):
    """一字不差的两条也各落一条——它们是两次发生，不是同一句话说了两遍。"""
    from app.database import async_session
    from app.models.agent import Agent
    from app.services.history import history_service
    from app.services.history.context_sync import append_events

    async with async_session() as db:
        await _seed(db)
        agent = await db.get(Agent, 1)

        first = await append_events(db, agent, "group:7", [_tool("send_gm(ok)")])
        assert len(first) == 1
        again = await append_events(db, agent, "group:7", [_tool("send_gm(ok)")])
        assert len(again) == 1, "第二次同样的事件也是一次发生，必须落"

        rows = await history_service.read(db, 1, "group:7")
        assert len([r for r in rows if r["kind"] == "tool"]) == 2


async def test_identical_notices_across_rounds_are_both_kept(migrated_db):
    """两次内容相同的通知 = 两次事件，第一条不能被第二条顶掉。"""
    from app.database import async_session
    from app.models.agent import Agent
    from app.services.history import history_service
    from app.services.history.context_sync import append_events

    async def _notice():
        return make_entry("notice", "【通道变化】本群改成只 @ 我，以这条为准", ref="channel_mode:at")

    async with async_session() as db:
        await _seed(db)
        agent = await db.get(Agent, 1)
        await append_events(db, agent, "group:7", [await _notice()])
        await append_events(db, agent, "group:7", [await _notice()])
        rows = await history_service.read(db, 1, "group:7")
        assert len([r for r in rows if r["kind"] == "notice"]) == 2

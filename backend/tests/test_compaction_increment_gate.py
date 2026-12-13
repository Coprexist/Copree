"""冷路径的第二道门槛：自上次压缩以来的**增量**。

§6 原来只有一个体积门槛（T_idle = 窗口 20%，128K 下约 25.6K）。压完地板只有 7.5K 左右，
之后哪怕涨到 18K——离 T_idle 还差一半——也永远触发不了，可缓存过期后的每一次唤醒都要为那
10K 增量重新付全价。于是补一条增量门槛，与体积门槛是 **or**（任一满足就压），共用同一个
「12h 没被唤醒」的前提。

这里钉住四件事：增量门槛的边界、与体积门槛的 or 关系、没有基准时按 0 算（整份都是新增）、
基准来自**最近一段**的 after_tokens 且不串到别的会话/别的 AI。
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio

MIN_MESSAGES = 8   # 与 MIN_MESSAGES_FOR_COMPRESSION 对齐：条数不够不压


def _msgs(n: int, text: str = "上下文增量门槛测试") -> list[dict]:
    return [{"role": "user" if i % 2 == 0 else "assistant", "content": text}
            for i in range(n)]


def test_increment_gate_boundary_is_exact():
    """门槛就是传进去的那个数：差 1 token 不压，够 1 token 就压。"""
    from app.services.memory.context_compression_service import (
        estimate_tokens, should_compact_by_increment,
    )

    messages = _msgs(10, "上下文增量门槛测试" * 20)   # ≈1.2K tokens，留得出正数基准
    estimated = estimate_tokens(messages)
    assert estimated > 1000, "基准必须是正数，否则会被下界钳成 0（那是另一条测试）"

    assert should_compact_by_increment(messages, estimated - 1000, increment=1001) is False
    assert should_compact_by_increment(messages, estimated - 1000, increment=1000) is True


def test_increment_gate_treats_missing_baseline_as_zero():
    """没有基准（从未压缩 / 老段没有 after_tokens）＝ 整份上下文都是新增。

    宁可多压一次，也不要因为缺基准让这条门槛永远不触发。
    """
    from app.services.memory.context_compression_service import (
        estimate_tokens, should_compact_by_increment,
    )

    messages = _msgs(10)
    estimated = estimate_tokens(messages)

    assert should_compact_by_increment(messages, 0, increment=estimated) is True
    assert should_compact_by_increment(messages, None, increment=estimated) is True


def test_increment_gate_respects_min_messages_and_disabled_increment():
    """条数不够不压（与体积门槛同一条底线）；increment<=0 视为关闭，不当作「永远该压」。"""
    from app.services.memory.context_compression_service import should_compact_by_increment

    assert should_compact_by_increment(_msgs(MIN_MESSAGES - 1), 0, increment=1) is False
    assert should_compact_by_increment(_msgs(10), 0, increment=1) is True
    assert should_compact_by_increment(_msgs(10), 0, increment=0) is False
    assert should_compact_by_increment(_msgs(10), 0, increment=-5) is False


def test_cold_gate_is_or_of_volume_and_increment():
    """两条门槛是 or：体积够（增量 0）要压；增量够（体积不大）也要压；都不够不压。"""
    from app.services.memory.context_compression_service import (
        cold_compaction_due, compression_thresholds, estimate_tokens,
    )

    thresholds = compression_thresholds(0.60)      # hot 0.60 → idle ≈ 0.2966
    window = 128_000
    big = _msgs(60, "很长的一段上下文" * 120)        # ≈38K tokens，刚过 T_idle
    small = _msgs(10, "上下文增量门槛测试" * 300)    # ≈18K tokens：压完 7.5K 又涨了 10K 的那种体积
    assert estimate_tokens(big) >= int(window * thresholds.idle)
    assert estimate_tokens(small) < int(window * thresholds.idle), "体积没到 T_idle"

    # ①体积到线，即使一条都没新增（base = 当前体积）
    assert cold_compaction_due(big, context_window=window, thresholds=thresholds,
                               base_tokens=estimate_tokens(big)) is True
    # ②体积很小，但自上次压缩涨了 10K（压完地板 7.5K → 现在 18K 那种情形）
    assert cold_compaction_due(small, context_window=window, thresholds=thresholds,
                               base_tokens=estimate_tokens(small) - 10_000) is True
    # ③两条都不满足：体积小、增量也不够
    assert cold_compaction_due(small, context_window=window, thresholds=thresholds,
                               base_tokens=estimate_tokens(small) - 1_000) is False


async def _seed_agent(db, agent_id: int) -> None:
    from sqlalchemy import text
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES (1, 'owner', 'x', 'human')"
        " ON CONFLICT (id) DO NOTHING"))
    await db.execute(text(
        f"INSERT INTO users (id, username, password_hash, type) VALUES ({agent_id}, 'u{agent_id}', 'x', 'ai')"
        " ON CONFLICT (id) DO NOTHING"))
    await db.execute(text(
        f"INSERT INTO agents (id, owner_id, name, user_id, discoverable)"
        f" VALUES ({agent_id}, 1, 'a{agent_id}', {agent_id}, true)"
        " ON CONFLICT (id) DO NOTHING"))
    await db.commit()


async def test_latest_after_tokens_reads_newest_segment_of_this_conversation(migrated_db):
    """基准取最近一段；别的会话、别的 AI 的段不能串进来。"""
    from app.database import async_session
    from app.services.history import context_segment_service as svc

    async with async_session() as db:
        await _seed_agent(db, 911)
        await _seed_agent(db, 912)

        assert await svc.latest_after_tokens(db, agent_id=911, context_ref="group:5") == 0, \
            "还没压过 = 没有基准"

        await svc.save(db, segment_id=svc.new_segment_id(), agent_id=911,
                       context_ref="group:5", messages=_msgs(3), after_tokens=7_500)
        await svc.save(db, segment_id=svc.new_segment_id(), agent_id=911,
                       context_ref="group:5", messages=_msgs(3), after_tokens=8_200)
        # 干扰项：同一 AI 的另一个会话、另一个 AI 的同一会话
        await svc.save(db, segment_id=svc.new_segment_id(), agent_id=911,
                       context_ref="group:6", messages=_msgs(3), after_tokens=99_000)
        await svc.save(db, segment_id=svc.new_segment_id(), agent_id=912,
                       context_ref="group:5", messages=_msgs(3), after_tokens=88_000)
        await db.commit()

        assert await svc.latest_after_tokens(db, agent_id=911, context_ref="group:5") == 8_200


async def test_latest_after_tokens_falls_back_to_zero_for_old_segments(migrated_db):
    """老段没有这一列（NULL）：按 0 算，即整份上下文都当成新增。"""
    from app.database import async_session
    from app.services.history import context_segment_service as svc

    async with async_session() as db:
        await _seed_agent(db, 913)
        await svc.save(db, segment_id=svc.new_segment_id(), agent_id=913,
                       context_ref="1_253", messages=_msgs(3))   # 不传 after_tokens
        await db.commit()

        assert await svc.latest_after_tokens(db, agent_id=913, context_ref="1_253") == 0

async def test_segment_write_uses_canonical_ref_and_stores_after_tokens(migrated_db):
    """写段与读基准必须同一把键：私信的会话键是 `1_253`，不是 `dm:1_253`。

    这两处一旦不一致，读取端永远查到空、基准永远按 0 算——不会报错，只会悄悄改成「每次都压」。
    """
    from app.ai.executor import _save_compressed_segment
    from app.database import async_session
    from app.services.history.context_segment_service import latest_after_tokens, new_segment_id

    class _Agent:
        id = 914

    async with async_session() as db:
        await _seed_agent(db, 914)
        await _save_compressed_segment(
            db, _Agent(), conversation_type="dm", group_id=None, session_id="1_253",
            before=_msgs(4), segment_ref=new_segment_id(), after_tokens=7_400,
        )
        await db.commit()

        assert await latest_after_tokens(db, agent_id=914, context_ref="1_253") == 7_400
def test_cold_gate_reads_the_increment_from_thresholds():
    """增量门槛随阈值对象走（不再是函数里的常量）——面板改的就是这个数。"""
    from app.services.memory.context_compression_service import (
        cold_compaction_due, compression_thresholds, estimate_tokens,
    )

    window = 128_000
    messages = _msgs(10, "上下文增量门槛测试" * 300)      # ≈18K：体积远不到 T_idle
    base = estimate_tokens(messages) - 6_000              # 自上次压缩涨了 6K

    loose = compression_thresholds(0.60, increment=5_000)
    tight = compression_thresholds(0.60, increment=50_000)
    assert cold_compaction_due(messages, context_window=window, thresholds=loose,
                               base_tokens=base) is True
    assert cold_compaction_due(messages, context_window=window, thresholds=tight,
                               base_tokens=base) is False


async def test_db_knob_overrides_increment_and_clamps(migrated_db):
    """增量门槛是库里的一列：设了就用它；写坏了（越界）回默认，不能变成每次唤醒都压。"""
    from sqlalchemy import text

    from app.database import async_session
    from app.services.memory.context_compression_service import (
        COMPACT_INCREMENT_TOKENS, get_compression_thresholds,
    )

    async with async_session() as db:
        await db.execute(text(
            "INSERT INTO conversation_log_config (id, compression_threshold, compact_increment_tokens) "
            "VALUES (1, 60, 5000) ON CONFLICT (id) DO UPDATE SET "
            "compression_threshold=60, compact_increment_tokens=5000"
        ))
        await db.commit()
        assert (await get_compression_thresholds(db)).increment == 5_000

        # 60 只可能是「60 token」——那是每次唤醒都压，必须回默认
        await db.execute(text("UPDATE conversation_log_config SET compact_increment_tokens=60 WHERE id=1"))
        await db.commit()
        assert (await get_compression_thresholds(db)).increment == COMPACT_INCREMENT_TOKENS

        # NULL = 用代码默认（管理员没改过）
        await db.execute(text("UPDATE conversation_log_config SET compact_increment_tokens=NULL WHERE id=1"))
        await db.commit()
        assert (await get_compression_thresholds(db)).increment == COMPACT_INCREMENT_TOKENS

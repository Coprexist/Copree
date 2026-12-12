"""投递道（delivery_lane）：kind 推导、落库、兜底，以及由它派生的三份策略。

设计见 docs/dev/conversation_history.md §4「投递道」：
- kind 是事实（这条是什么，写入后不变），lane 是策略（按什么规则与人共存）；
- lane 由 kind 推导（多对一），写入点只有 make_entry 一处，不做成入参；
- 四处判断改为查策略表（LANE_POLICY + KIND_EXCEPTIONS），本文件把"与切换前逐 kind
  等价"钉住——改策略表时若动了既有 kind 的行为，这里先红。
"""
import pytest

pytestmark = pytest.mark.anyio


def test_every_kind_has_a_lane():
    """KINDS 里每个 kind 都必须归类——新增 kind 时漏了这条闸，就该红。"""
    from app.utils.pure.history import DELIVERY_LANES, KINDS, LANE_OF_KIND

    missing = [k for k in KINDS if k not in LANE_OF_KIND]
    assert missing == [], f"这些 kind 还没有投递道：{missing}"
    stray = {lane for lane in LANE_OF_KIND.values()} - set(DELIVERY_LANES)
    assert stray == set(), f"映射里出现了没登记的道：{stray}"


def test_lane_groups_follow_coexistence_rules():
    """抽查几条代表性映射：对话流 / 过程 / 随行信息 / 平台通知 / 计划板。"""
    from app.utils.pure.history import lane_of

    assert lane_of("message") == "message"
    assert lane_of("gap") == "message"          # 缺口是对话流的一部分
    assert lane_of("summary") == "message"      # 压缩摘要是对话摘要
    assert lane_of("tool") == "tool"
    assert lane_of("thinking") == "tool"        # 保留的思考是过程
    assert lane_of("handoff") == "note"         # 轮末交接是随行信息
    assert lane_of("note") == "note"
    assert lane_of("memory") == "note"
    assert lane_of("experience") == "note"
    assert lane_of("notice") == "notice"        # 平台通知
    assert lane_of("plan") == "plan"


def test_unknown_kind_falls_back_to_message():
    """认不出的 kind 与 make_entry 的归一同一口径：都退回 message。"""
    from app.utils.pure.history import lane_of, make_entry

    assert lane_of("no-such-kind") == "message"
    entry = make_entry("no-such-kind", "内容")
    assert entry["kind"] == "message" and entry["delivery_lane"] == "message"


def test_policy_matches_the_pre_lane_whitelists():
    """三份派生清单必须与切换前的白名单逐项相等。

    这是"重构不改变行为"的钉子：策略表可以改，但那三处判断的既有结论不许悄悄变。
    真要改（比如 gap 改成可压缩、thinking 改成可折叠），先改这里并说明理由。
    """
    from app.utils.pure.history import (
        FOLD_KINDS, NEVER_COMPRESSIBLE, PROXY_VISIBLE_KINDS,
    )

    assert NEVER_COMPRESSIBLE == (
        "gap", "note", "notice", "handoff", "memory", "experience", "plan")
    assert FOLD_KINDS == ("tool", "notice")
    assert PROXY_VISIBLE_KINDS == ("message",)


def test_policy_lands_on_the_lane_default_with_kind_exceptions():
    """策略 = 道默认 + kind 例外：例外只有三处，且都写清了理由。"""
    from app.utils.pure.history import KIND_EXCEPTIONS, KINDS, LANE_POLICY, policy_of

    assert set(KIND_EXCEPTIONS) == {"gap", "thinking", "message"}
    assert set(KIND_EXCEPTIONS) <= set(KINDS), "例外里出现了认不出的 kind"
    # 缺口在 message 道里却不可压缩
    assert LANE_POLICY["message"].compressible is True
    assert policy_of("gap").compressible is False
    # 思考在 tool 道里却不可折叠
    assert LANE_POLICY["tool"].fold is True
    assert policy_of("thinking").fold is False
    # 代理只认消息本身，不含同道的缺口/建议/摘要
    assert policy_of("message").proxy_visible is True
    assert policy_of("suggestion").proxy_visible is False
    assert policy_of("summary").proxy_visible is False


def test_unknown_kind_uses_the_message_lane_policy():
    """认不出的 kind 与 lane_of 同一口径：按 message 道的默认走。"""
    from app.utils.pure.history import LANE_POLICY, policy_of

    assert policy_of("no-such-kind") == LANE_POLICY["message"]


def test_is_compressible_prefers_explicit_flag():
    """flags.compressible 是调用方按上下文临时决定的，优先于策略表。"""
    from app.utils.pure.history import is_compressible, make_entry

    assert is_compressible(make_entry("message", "普通消息")) is True
    assert is_compressible(make_entry("gap", "缺口")) is False
    assert is_compressible(make_entry("notice", "通知")) is False
    forced = make_entry("notice", "临时可以揉进摘要", flags={"compressible": True})
    assert is_compressible(forced) is True
    kept = make_entry("message", "临时不许揉", flags={"compressible": False})
    assert is_compressible(kept) is False


def test_fold_repeats_follows_policy():
    """折叠只看策略：tool/notice 折，thinking 例外不折，两条便签是两件事。"""
    from app.utils.pure.history import fold_repeats, make_entry

    batch = [
        make_entry("tool", "[本轮工具] a(ok)"),
        make_entry("tool", "[本轮工具] a(ok)"),
        make_entry("thinking", "[本轮思考] 同一段推理"),
        make_entry("thinking", "[本轮思考] 同一段推理"),
        make_entry("note", "便签：同一句话", ref="note:1"),
        make_entry("note", "便签：同一句话", ref="note:1"),
    ]
    kept = fold_repeats(batch, {})
    assert [e["kind"] for e in kept] == ["tool", "thinking", "thinking", "note", "note"]


def test_make_entry_carries_lane_for_every_kind():
    """make_entry 是唯一写入点：它出的条目必须自带 delivery_lane。"""
    from app.utils.pure.history import KINDS, lane_of, make_entry

    for kind in KINDS:
        entry = make_entry(kind, "内容")
        assert entry["delivery_lane"] == lane_of(kind), kind


async def _seed(db):
    from sqlalchemy import text
    from db_reset import clear

    await clear(db, "agents", "users")
    await db.execute(text("""
        INSERT INTO users (id, username, password_hash, type) VALUES
        (1, '测试用户', 'x', 'human'),
        (2, '测试AI账号', 'x', 'ai')
    """))
    await db.execute(text("""
        INSERT INTO agents (id, owner_id, name, user_id, discoverable)
        VALUES (1, 1, '测试AI', 2, true)
    """))
    await db.commit()


async def test_append_persists_lane_and_reads_back(migrated_db):
    """落库后读回来还带着道——列真的写进去了，不是只在内存字典里。"""
    from app.database import async_session
    from app.services.history import history_service as hs
    from app.utils.pure.history import make_entry

    async with async_session() as db:
        await _seed(db)
        await hs.append(db, 1, "group:64", [
            make_entry("message", "在吗", actor="user"),
            make_entry("notice", "[能力变更通知] 测试", flags={"drop_on_unlock": True}),
            make_entry("plan", "[计划板] 十点提醒", flags={"drop_on_unlock": True}),
        ])
        await db.commit()

        rows = await hs.read(db, 1, "group:64")
        assert [r["delivery_lane"] for r in rows] == ["message", "notice", "plan"]


async def test_handmade_entry_without_lane_is_filled_by_kind(migrated_db):
    """不走 make_entry 的手拼条目（如 frame_reminder）也要落成有效的道，不能留空。"""
    from app.database import async_session
    from app.services.history import history_service as hs

    async with async_session() as db:
        await _seed(db)
        await hs.append(db, 1, "dm:1_2", [{
            "kind": "note", "actor": "system", "content": "手拼的提醒",
            "ref": "manual", "flags": {"drop_on_unlock": True},
        }])
        await db.commit()

        rows = await hs.read(db, 1, "dm:1_2")
        assert rows[0]["delivery_lane"] == "note"

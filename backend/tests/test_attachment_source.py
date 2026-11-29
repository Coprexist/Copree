"""file_fetch 的取数层（services/content/attachment_source）

工具层不写这些判断，就是为了能在这里逐条钉死：编号怎么算、缺号怎么报、
不传参数收几个。它们错了，AI 就会「以为收了第二张、其实收的是第一张」。

除了纯函数选区，这里还直接打真库（migrated_db）：取数层的 bug 以前一条都没被测到——
2026-11-29 线上「群里 AI 收不到附件」，就是 `attachments IS NOT NULL` 把 JSON null
当成了"有附件"，而当时只测了下面的纯函数。
"""
import json

from sqlalchemy import text

from app.services.content.attachment_source import message_attachments, select_for_fetch

A = {"file_id": 11, "path": "a.png", "name": "a.png", "mime_type": "image/png"}
B = {"file_id": 12, "path": "b.png", "name": "b.png", "mime_type": "image/png"}
C = {"file_id": 13, "path": "c.txt", "name": "c.txt", "mime_type": "text/plain"}
ATT = [A, B, C]


# ── 选区（纯函数）：编号与回执口径 ──────────────────────────────────────────

def test_no_argument_takes_every_attachment():
    """不传 = 收整条消息：旧实现只取第一个，那是漏收不是约定。"""
    sel = select_for_fetch(ATT)
    assert sel.file_ids == (11, 12, 13)
    assert sel.missing_indexes == ()
    assert sel.is_empty is False


def test_indexes_follow_the_order_the_model_gave():
    sel = select_for_fetch(ATT, indexes=[3, 1])
    assert sel.file_ids == (13, 11), "按模型给的顺序收，不替它重排"


def test_missing_index_is_reported_with_what_is_available():
    sel = select_for_fetch(ATT, indexes=[2, 9])
    assert sel.file_ids == (12,)
    assert sel.missing_indexes == (9,)
    assert sel.available_indexes == (1, 2, 3), "报错要说清这条消息有哪些号"


def test_explicit_file_ids_pass_through():
    sel = select_for_fetch(ATT, file_ids=[12])
    assert sel.file_ids == (12,)


def test_scalar_is_tolerated():
    """模型偶尔把 [2] 写成 2：宽容一个单值，别让它整次调用失败。"""
    assert select_for_fetch(ATT, indexes=2).file_ids == (12,)


def test_cards_do_not_take_a_number():
    """卡片类附件（好友/群邀请）没有文件语义，不占编号——否则会和标记层错位。"""
    cards = [{"type": "friend_request", "id": 99}, A]
    sel = select_for_fetch(cards, indexes=[1])
    assert sel.file_ids == (11,)


def test_empty_message_selects_nothing():
    sel = select_for_fetch([])
    assert sel.is_empty is True
    assert sel.file_ids == ()


# ── 取数（真库）：哪条消息算「有附件」 ──────────────────────────────────────

async def _seed(db):
    from db_reset import clear

    await clear(db, "messages", "dm_messages", "dm_sessions",
                "group_members", "groups", "users")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(1, '主人', 'x', 'human'), (9, '私聊对象', 'x', 'human')"
    ))
    await db.execute(text(
        "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar) "
        "VALUES (5, '测试群', 'human', 1, 'default', true), "
        "       (6, '别的群', 'human', 1, 'default', true)"
    ))
    await db.commit()


async def _message(db, mid: int, *, raw: str | None, group_id: int = 5) -> None:
    """插一条消息。raw 是 attachments 的原样 SQL 值——要能造出历史上的各种"空"。

    None 写 SQL NULL；"null"/"[]" 写 JSON 值；正常的给 json.dumps(list)。
    """
    value = "NULL" if raw is None else "CAST(:att AS JSONB)"
    params: dict = {"mid": mid, "g": group_id}
    if raw is not None:
        params["att"] = raw
    await db.execute(text(
        "INSERT INTO messages (id, group_id, sender_type, sender_id, content, attachments) "
        f"VALUES (:mid, :g, 'human', 1, '一条消息', {value})"
    ), params)


async def test_latest_skips_messages_that_have_no_attachment(migrated_db):
    """没有附件的消息不能算「带附件」——JSON null 也不行。

    这就是 2026-11-29 线上那条：历史库里 4968 条无附件消息存的是 JSON null，
    `attachments IS NOT NULL` 全命中，于是"最近一条带附件的消息"永远是刚发的那句文字。
    """
    from app.database import async_session

    async with async_session() as db:
        await _seed(db)
        await _message(db, 101, raw=json.dumps([A]))
        await _message(db, 102, raw="null")   # 历史 JSON null
        await _message(db, 103, raw="[]")     # 空数组
        await _message(db, 104, raw=None)     # 正常的 SQL NULL
        await db.commit()
        got = await message_attachments(db, group_id=5)

    assert [a["file_id"] for a in got] == [11], "要往回找到真正带附件的那条"


async def test_message_id_reads_the_named_message(migrated_db):
    """引用着一条旧消息说「把那张再发一遍」：按 message_id 取，不看"最近一条"。"""
    from app.database import async_session

    async with async_session() as db:
        await _seed(db)
        await _message(db, 101, raw=json.dumps([A]))
        await _message(db, 102, raw=json.dumps([B]))   # 更近的一条，与引用无关
        await db.commit()
        got = await message_attachments(db, group_id=5, message_id=101)
        empty = await message_attachments(db, group_id=5, message_id=999)

    assert [a["file_id"] for a in got] == [11]
    assert empty == [], "不存在的 id 一律当没有，不抛异常"


async def test_message_id_does_not_cross_conversations(migrated_db):
    """id 来自模型，它可能记错或串会话：不属于当前会话的 id 一律读不到。"""
    from app.database import async_session

    async with async_session() as db:
        await _seed(db)
        await _message(db, 201, raw=json.dumps([B]), group_id=6)
        await db.commit()
        got = await message_attachments(db, group_id=5, message_id=201)

    assert got == [], "别的群的消息 id 不能从本群读出来"


async def test_dm_text_column_parses_and_skips_null_forms(migrated_db):
    """私信是 TEXT 列：合法数组要解出来，'null'/'[]' 这些历史写法照样当没有。"""
    from app.database import async_session

    async with async_session() as db:
        await _seed(db)
        await db.execute(text(
            "INSERT INTO dm_sessions (session_id, user1_id, user2_id) VALUES ('1_9', 1, 9)"
        ))
        for mid, raw in ((1, "null"), (2, "[]"), (3, json.dumps([C], ensure_ascii=False))):
            await db.execute(text(
                "INSERT INTO dm_messages (id, session_id, sender_id, content, attachments, message_type) "
                "VALUES (:mid, '1_9', 1, '一条私信', :att, 'normal')"
            ), {"mid": mid, "att": raw})
        await db.commit()
        got = await message_attachments(db, session_id="1_9")

    assert [a["file_id"] for a in got] == [13]

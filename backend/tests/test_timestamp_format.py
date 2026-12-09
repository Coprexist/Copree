"""对外时间格式只有一种：ISO 8601（UTC）

回归背景：接口曾用 str(datetime) 出去，得到「2026-08-11 08:50:55.25+00:00」——
空格 + 偏移不是标准 ISO，Safari 直接解析成 Invalid Date，头部只剩「最近在线」四个字。
现在的口径：所有对外 JSON 的时间字段都走 app.utils.pure.timeutil.to_iso()。
"""
import pathlib
import re
from datetime import datetime, timedelta, timezone

from _sourcefiles import read_text
from sqlalchemy import text


TIME_FIELDS = (
    "created_at", "updated_at", "started_at", "finished_at", "ended_at", "run_at",
    "executed_at", "published_at", "last_active_at", "last_message_at", "resolved_at",
    "redeemed_at", "expires_at", "dnd_until", "offline_until", "url_rotated_at", "cached_at",
)


async def _seed():
    from app.database import async_session

    async with async_session() as db:
        from db_reset import clear
        await clear(db, "dm_messages", "dm_sessions", "agents", "users")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, is_active) VALUES "
            "(1, '人类', 'x', 'human', true), (41, '对端', 'x', 'human', true)"
        ))
        await db.execute(text(
            "UPDATE users SET last_active_at = '2026-08-11 08:50:55.250688+00' WHERE id = 41"
        ))
        await db.execute(text(
            "INSERT INTO dm_sessions (session_id, user1_id, user2_id) VALUES ('1_41', 1, 41)"
        ))
        await db.commit()


async def test_partner_last_active_at_is_iso(migrated_db):
    from app.chat.dm import get_dm_session
    from app.database import async_session

    await _seed()
    async with async_session() as db:
        detail = await get_dm_session(db, "1_41", 1, summary=True)
    value = detail["partner"]["last_active_at"]
    # 有 T 分隔才是各浏览器都认的格式；空格版本 Safari 会判 Invalid
    assert "T" in value, value
    assert value.startswith("2026-08-11T08:50:55"), value


def test_to_iso_normalizes_naive_and_aware():
    from app.utils.pure.timeutil import to_iso

    # 库里无时区列存的就是 UTC：补上 +00:00 而不是让前端猜
    assert to_iso(datetime(2026, 8, 11, 8, 50, 55)) == "2026-08-11T08:50:55+00:00"
    # 带时区的按 UTC 归一，输出形态一致
    plus_eight = timezone(timedelta(hours=8))
    assert to_iso(datetime(2026, 8, 11, 16, 50, 55, tzinfo=plus_eight)) == "2026-08-11T08:50:55+00:00"
    assert to_iso(None) is None


def test_no_raw_str_on_datetime_fields():
    """源码守卫：对外时间字段不许再写 str(x.created_at)——那正是这次的根因。

    允许 to_iso() 这一个出口；新增代码若又图省事写了 str()，这条会直接红。
    """
    root = pathlib.Path(__file__).resolve().parents[1] / "app"
    pattern = re.compile(r'str\(\s*[A-Za-z_][\w.\[\]\'"]*\s*\)')
    offenders = []
    for path in sorted(root.rglob("*.py")):
        for lineno, line in enumerate(read_text(path).splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            for match in pattern.finditer(line):
                if any("." + field in match.group(0) for field in TIME_FIELDS):
                    offenders.append(f"{path.relative_to(root)}:{lineno}: {line.strip()}")
    assert not offenders, "时间字段请用 to_iso()：\n" + "\n".join(offenders)

"""测试库连接串的口令补齐（`tests/_dburl.py`）。

规则来自一次真实故障：部署把口令从 `DATABASE_URL` 里移走、改由 `app/config.py` 从
`data/.secrets/db_password` 读出来再拼回去，而测试基建仍按旧形状推导连接串，
`ensure_database` 去连 `postgres` 库时报「no password supplied」——报错离原因很远，
看起来像测试代码坏了。下面几条钉住补齐的边界。
"""
from __future__ import annotations

from pathlib import Path

from _dburl import with_password

PLAINTEXT = "postgresql+asyncpg://ai_chat@postgres:5432/ai_group_chat_test"


def test_url_that_already_has_a_password_is_left_alone(tmp_path):
    """外部实例的连接串自带口令：不介入，原样返回。"""
    url = "postgresql+asyncpg://ai_chat:given@db.example.com:5432/ai_group_chat_test"
    assert with_password(url, tmp_path) == url


def test_missing_secret_file_keeps_the_url(tmp_path):
    """读不到口令文件就当没有：CI 与外部实例不该因为缺这个文件而改变行为。"""
    assert with_password(PLAINTEXT, tmp_path / "no-such-dir") == PLAINTEXT


def test_empty_secret_file_keeps_the_url(tmp_path):
    (tmp_path / "db_password").write_text("  \n")
    assert with_password(PLAINTEXT, tmp_path) == PLAINTEXT


def test_password_comes_from_the_same_file_the_app_reads(tmp_path):
    (tmp_path / "db_password").write_text("s3cret-pw\n")

    from sqlalchemy.engine import make_url

    assert make_url(with_password(PLAINTEXT, tmp_path)).password == "s3cret-pw"


def test_password_special_characters_survive_the_round_trip(tmp_path):
    """口令是随机串，带 `@` / `#` / `/` 都可能：拼回连接串时必须转义，否则解析会错位。"""
    raw = "a@b#c/d:e"
    (tmp_path / "db_password").write_text(raw)
    url = with_password(PLAINTEXT, tmp_path)

    from sqlalchemy.engine import make_url

    parsed = make_url(url)
    assert parsed.password == raw
    assert parsed.host == "postgres" and parsed.database == "ai_group_chat_test"

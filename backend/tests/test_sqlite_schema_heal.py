"""桌面版（SQLite）的结构自愈：老库升级后新列要能自己补上。

边界都钉在这里：

- 普通列：直接 ADD COLUMN；
- 常量默认值（含字符串）：**必须带引号**进 ADD COLUMN —— 2026-12-02 的 preview.3 就是
  手拼 \`DEFAULT all\` 让 agents.tool_scope 等三列整列没补上，升级后一访问到这张表就
  no such column；
- 非常量默认值（CURRENT_TIMESTAMP）：进不了 ADD COLUMN，要补可空列再回填；
- NOT NULL 且无默认值的列：补不了只能跳过，但**不许打断启动**；
- 全模型每一列带默认值的列：拿真 SQLite 执行一次 ADD COLUMN —— 这条是「看着能行」
  与「确实能行」的分界，也是同类问题第二次复发时唯一会先红的地方。
"""
import sqlite3
from contextlib import closing

import pytest
from sqlalchemy import Column, Integer, MetaData, String, Table
from sqlalchemy.dialects import sqlite as sqlite_dialect
from sqlalchemy.ext.asyncio import create_async_engine

import app.models  # noqa: F401 —— 让 Base.metadata 收齐全部表
from app.database import Base
from app.db_migrate import _plan_column_patch, sync_sqlite_columns


def _engine(tmp_path):
    return create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}")


def _create_tables(sync_conn, *names):
    """只建这几张表。

    全量 `Base.metadata.create_all` 是 109 张表 1153 列，SQLite 上实测 **32 秒**（每条 DDL
    一个事务、每次提交等磁盘）；而下面四条用例各自只关心一两张表的补列行为，
    被自愈的表不存在时 `sync_sqlite_columns` 本来就会跳过。全量建表与本文件要验的事无关，
    却是 2026-12-09 全量测试里最大的一块时间（四条合计 165 秒）。
    """
    Base.metadata.create_all(
        sync_conn, tables=[Base.metadata.tables[name] for name in names]
    )


async def _columns(conn, table):
    rows = (await conn.exec_driver_sql(f'PRAGMA table_info("{table}")')).fetchall()
    return {row[1] for row in rows}


async def _defaults(conn, table):
    rows = (await conn.exec_driver_sql(f'PRAGMA table_info("{table}")')).fetchall()
    return {row[1]: row[4] for row in rows}


# 全模型里每一列带默认值的列：参数化之后清单自动跟着模型变，不用手工维护
DEFAULTED = [
    pytest.param(column, id=f"{table.name}.{column.name}")
    for table in Base.metadata.sorted_tables
    for column in table.c
    if column.server_default is not None and not column.primary_key
]


@pytest.mark.parametrize("column", DEFAULTED)
def test_every_defaulted_column_is_accepted_by_sqlite(column):
    """SQLite 亲自执行一遍 ADD COLUMN 与回填。默认值渲染错了，这一条先红。"""
    patch = _plan_column_patch(column, sqlite_dialect.dialect())
    with closing(sqlite3.connect(":memory:")) as raw:
        raw.execute('CREATE TABLE "probe" (id INTEGER PRIMARY KEY)')
        raw.execute(f'ALTER TABLE "probe" ADD COLUMN {patch.definition}')
        raw.execute('INSERT INTO "probe" (id) VALUES (1)')
        if patch.two_step:
            raw.execute(
                f'UPDATE "probe" SET "{column.name}" = {patch.default} '
                f'WHERE "{column.name}" IS NULL'
            )
        raw.execute(f'SELECT "{column.name}" FROM "probe"').fetchone()


@pytest.mark.parametrize("table,column,expected", [
    ("agents", "tool_scope", "DEFAULT 'all'"),
    ("agents", "plain_text_action", "DEFAULT 'silent'"),
    ("channel_token_policy", "reset_period", "DEFAULT ''"),
    ("channel_token_policy", "reset_anchor", "DEFAULT '00:00'"),
])
def test_string_defaults_are_quoted(table, column, expected):
    """回归：preview.3 的这几列曾因为 \`DEFAULT all\` 整列没补上。"""
    patch = _plan_column_patch(
        Base.metadata.tables[table].c[column], sqlite_dialect.dialect()
    )
    assert expected in patch.definition
    assert patch.two_step is False


def test_expression_default_is_planned_as_backfill():
    """CURRENT_TIMESTAMP 这类默认值不能进 ADD COLUMN，计划里要转成回填。"""
    from app.models.file import FileMetadata

    column = FileMetadata.__table__.c.last_referenced_at
    patch = _plan_column_patch(column, sqlite_dialect.dialect())
    assert "DEFAULT" not in patch.definition
    assert "NOT NULL" not in patch.definition
    assert patch.two_step is True
    assert patch.default == "(CURRENT_TIMESTAMP)"


def test_constant_default_stays_in_definition():
    table = Table(
        "probe",
        MetaData(),
        Column("id", Integer, primary_key=True),
        Column("state", String(8), nullable=False, server_default="pending"),
    )
    patch = _plan_column_patch(table.c.state, sqlite_dialect.dialect())
    assert "DEFAULT 'pending'" in patch.definition
    assert "NOT NULL" in patch.definition
    assert patch.two_step is False


async def test_missing_column_is_healed(tmp_path):
    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.run_sync(_create_tables, "system_settings")
        await conn.exec_driver_sql(
            "ALTER TABLE system_settings DROP COLUMN memory_daily_target_mb"
        )

    async with engine.begin() as conn:
        await conn.run_sync(sync_sqlite_columns)

    async with engine.connect() as conn:
        assert "memory_daily_target_mb" in await _columns(conn, "system_settings")
    await engine.dispose()


async def test_expression_default_column_is_added(tmp_path):
    """真实老库场景：file_metadata.last_referenced_at 是 NOT NULL + func.now()。"""
    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.run_sync(_create_tables, "file_metadata")
        # 老库里这两样都不存在（列是后加的，索引自然也没有），先删索引再删列
        await conn.exec_driver_sql("DROP INDEX IF EXISTS idx_file_metadata_archive_ref")
        await conn.exec_driver_sql("ALTER TABLE file_metadata DROP COLUMN last_referenced_at")

    async with engine.begin() as conn:
        await conn.run_sync(sync_sqlite_columns)  # 这一行曾经让桌面版直接起不来

    async with engine.connect() as conn:
        assert "last_referenced_at" in await _columns(conn, "file_metadata")
    await engine.dispose()


async def test_preview3_columns_are_healed_with_defaults(tmp_path):
    """同时缺这几列（preview.3 的真实现场）：补完后列在，默认值也在。"""
    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.run_sync(_create_tables, "agents", "channel_token_policy")
        await conn.exec_driver_sql("ALTER TABLE agents DROP COLUMN tool_scope")
        await conn.exec_driver_sql("ALTER TABLE agents DROP COLUMN plain_text_action")
        await conn.exec_driver_sql(
            "ALTER TABLE channel_token_policy DROP COLUMN reset_period"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE channel_token_policy DROP COLUMN reset_anchor"
        )

    async with engine.begin() as conn:
        await conn.run_sync(sync_sqlite_columns)

    async with engine.connect() as conn:
        agent_defaults = await _defaults(conn, "agents")
        assert agent_defaults["tool_scope"] == "'all'"
        assert agent_defaults["plain_text_action"] == "'silent'"
        policy_defaults = await _defaults(conn, "channel_token_policy")
        assert policy_defaults["reset_period"] == "''"
        assert policy_defaults["reset_anchor"] == "'00:00'"
    await engine.dispose()


async def test_single_column_failure_does_not_abort(tmp_path, monkeypatch):
    """某列补不了时整库仍要能起来——补结构是兜底，不是前置条件。"""
    import app.db_migrate as db_migrate

    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.run_sync(_create_tables, "system_settings")
        await conn.exec_driver_sql(
            "ALTER TABLE system_settings DROP COLUMN memory_daily_target_mb"
        )

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(db_migrate, "_heal_one_column", boom)
    async with engine.begin() as conn:
        await conn.run_sync(db_migrate.sync_sqlite_columns)  # 不许抛
    await engine.dispose()

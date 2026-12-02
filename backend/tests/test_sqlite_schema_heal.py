"""桌面版（SQLite）的结构自愈：老库升级后新列要能自己补上。

三类边界都钉在这里：

- 普通列：直接 ADD COLUMN；
- 表达式默认值（CURRENT_TIMESTAMP）：进不了 ADD COLUMN，要补可空列再回填；
- NOT NULL 且无默认值的列：补不了只能跳过，但**不许打断启动**——preview.2 就是一列
  被 SQLite 拒绝、整个桌面版起不来。
"""
from sqlalchemy import Column, Integer, MetaData, String, Table
from sqlalchemy.dialects import sqlite as sqlite_dialect
from sqlalchemy.ext.asyncio import create_async_engine

import app.models  # noqa: F401 —— 让 Base.metadata 收齐全部表
from app.database import Base
from app.db_migrate import _plan_column_patch, sync_sqlite_columns


def _engine(tmp_path):
    return create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}")


async def _columns(conn, table):
    rows = (await conn.exec_driver_sql(f'PRAGMA table_info("{table}")')).fetchall()
    return {row[1] for row in rows}


async def test_missing_column_is_healed(tmp_path):
    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.exec_driver_sql(
            "ALTER TABLE system_settings DROP COLUMN memory_daily_target_mb"
        )

    async with engine.begin() as conn:
        await conn.run_sync(sync_sqlite_columns)

    async with engine.connect() as conn:
        assert "memory_daily_target_mb" in await _columns(conn, "system_settings")
    await engine.dispose()


def test_expression_default_is_planned_as_backfill():
    """CURRENT_TIMESTAMP 这类默认值不能进 ADD COLUMN，计划里要转成回填表达式。"""
    from app.models.file import FileMetadata

    column = FileMetadata.__table__.c.last_referenced_at
    patch = _plan_column_patch(column, sqlite_dialect.dialect())
    assert "DEFAULT" not in patch.definition
    assert "NOT NULL" not in patch.definition
    assert patch.backfill == "CURRENT_TIMESTAMP"


def test_constant_default_stays_in_definition():
    table = Table(
        "probe",
        MetaData(),
        Column("id", Integer, primary_key=True),
        Column("state", String(8), nullable=False, server_default="pending"),
    )
    patch = _plan_column_patch(table.c.state, sqlite_dialect.dialect())
    assert "DEFAULT pending" in patch.definition
    assert "NOT NULL" in patch.definition
    assert patch.backfill is None


async def test_expression_default_column_is_added(tmp_path):
    """真实老库场景：file_metadata.last_referenced_at 是 NOT NULL + func.now()。"""
    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # 老库里这两样都不存在（列是后加的，索引自然也没有），先删索引再删列
        await conn.exec_driver_sql("DROP INDEX IF EXISTS idx_file_metadata_archive_ref")
        await conn.exec_driver_sql("ALTER TABLE file_metadata DROP COLUMN last_referenced_at")

    async with engine.begin() as conn:
        await conn.run_sync(sync_sqlite_columns)  # 这一行曾经让桌面版直接起不来

    async with engine.connect() as conn:
        assert "last_referenced_at" in await _columns(conn, "file_metadata")
    await engine.dispose()


async def test_single_column_failure_does_not_abort(tmp_path, monkeypatch):
    """某列补不了时整库仍要能起来——补结构是兜底，不是前置条件。"""
    import app.db_migrate as db_migrate

    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.exec_driver_sql(
            "ALTER TABLE system_settings DROP COLUMN memory_daily_target_mb"
        )

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(db_migrate, "_heal_one_column", boom)
    async with engine.begin() as conn:
        await conn.run_sync(db_migrate.sync_sqlite_columns)  # 不许抛
    await engine.dispose()

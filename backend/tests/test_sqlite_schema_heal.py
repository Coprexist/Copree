"""桌面版（SQLite）的结构自愈：老库升级后新列要能自己补上。

为什么单独有这条：PostgreSQL 的升级走 prestart.py 的 alembic upgrade，桌面版没有那个
环节，只有 create_all——而 create_all 对已存在的表什么都不做。于是 0.4.x 升级到
1.0.0-preview.1 的用户一打开就是「no such column: system_settings.memory_daily_target_mb」，
/system/settings 直接 500，首页白屏。
"""
from sqlalchemy.ext.asyncio import create_async_engine

import app.models  # noqa: F401 —— 让 Base.metadata 收齐全部表
from app.database import Base
from app.db_migrate import sync_sqlite_columns


def _engine(tmp_path):
    return create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}")


async def _columns(conn, table):
    rows = (await conn.exec_driver_sql(f'PRAGMA table_info("{table}")')).fetchall()
    return {row[1] for row in rows}


async def test_missing_columns_are_healed(tmp_path):
    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # 造一个"老库"：把 1.0.0 新增的列删掉，模拟升级前的那份 schema
        await conn.exec_driver_sql(
            "ALTER TABLE system_settings DROP COLUMN memory_daily_target_mb"
        )

    async with engine.begin() as conn:
        await conn.run_sync(sync_sqlite_columns)

    async with engine.connect() as conn:
        assert "memory_daily_target_mb" in await _columns(conn, "system_settings")
    await engine.dispose()


async def test_heal_is_idempotent(tmp_path):
    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(sync_sqlite_columns)
        await conn.run_sync(sync_sqlite_columns)

    async with engine.connect() as conn:
        # 跑两遍不该重复加列（重复加列 SQLite 会报 duplicate column name）
        assert "memory_daily_target_mb" in await _columns(conn, "system_settings")
    await engine.dispose()

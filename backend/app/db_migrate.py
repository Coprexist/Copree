"""
迁移与结构补齐 — 数据库初始化、新旧库检测、SQLite 结构自愈。

prestart.py（asyncpg）: has_alembic_version_async / has_alembic_version_sync
bootstrap.py（SQLAlchemy AsyncEngine）: prepare_database
桌面版（SQLite）: sync_sqlite_columns
"""
import logging

logger = logging.getLogger("app.db_migrate")


async def has_alembic_version_async(conn) -> bool:
    """检查 alembic_version 表是否存在（asyncpg 连接，prestart.py 用）"""
    row = await conn.fetchval(
        "SELECT EXISTS(SELECT 1 FROM information_schema.tables "
        "WHERE table_name = 'alembic_version')"
    )
    return bool(row)


async def has_alembic_version_async_engine(conn) -> bool:
    """检查 alembic_version 表是否存在（SQLAlchemy AsyncConnection）"""
    from sqlalchemy import text
    result = await conn.execute(
        text("SELECT EXISTS(SELECT 1 FROM information_schema.tables "
             "WHERE table_name = 'alembic_version')")
    )
    return bool(result.scalar())


def has_alembic_version_sync(conn) -> bool:
    """检查 alembic_version 表是否存在（同步连接，备用）"""
    from sqlalchemy import text
    result = conn.execute(
        text("SELECT EXISTS(SELECT 1 FROM information_schema.tables "
             "WHERE table_name = 'alembic_version')")
    )
    return bool(result.scalar())


def sync_sqlite_columns(sync_conn) -> None:
    """把 metadata 里有、SQLite 库里没有的列补上（桌面版专用，幂等）。

    为什么桌面版不用 Alembic：它没有 prestart.py，老库也从没写过 alembic_version，
    迁移链不知道该从哪一处起算——硬塞一个基线会重复执行 ALTER 而炸。这里做的是
    「结构自愈」：只补缺的列、缺的表，已有的列一律不碰，跑多少次结果都一样。

    这一条是必需的，不是兜底：Base.metadata.create_all 对已存在的表什么都不做，
    老版本桌面版升级上来时新列不会自己出现，接口一查就是
    「no such column: system_settings.memory_daily_target_mb」，整站 500。

    边界：只管 ADD COLUMN。改类型、删列、加约束这些 SQLite 表达能力有限，
    要动就写显式迁移脚本，别指望这里兜。
    """
    from sqlalchemy.schema import CreateColumn

    from app.database import Base
    import app.models  # noqa: F401 —— 确保全部模型注册到 Base.metadata

    dialect = sync_conn.dialect
    healed = []
    unsupported = []
    for table in Base.metadata.sorted_tables:
        rows = sync_conn.exec_driver_sql(f'PRAGMA table_info("{table.name}")').fetchall()
        if not rows:
            continue
        existing = {row[1] for row in rows}
        for column in table.columns:
            if column.name in existing:
                continue
            # SQLite 的 ADD COLUMN 只接受可空列，或带默认值的列
            if not column.nullable and column.server_default is None:
                unsupported.append(f"{table.name}.{column.name}")
                continue
            ddl = str(CreateColumn(column).compile(dialect=dialect))
            sync_conn.exec_driver_sql(f'ALTER TABLE "{table.name}" ADD COLUMN {ddl}')
            healed.append(f"{table.name}.{column.name}")

    if healed:
        logger.info("[schema] SQLite 结构补齐 %d 列: %s", len(healed), ", ".join(healed))
    if unsupported:
        logger.warning(
            "[schema] SQLite 无法自动补这 %d 列（NOT NULL 且无默认值），需显式迁移: %s",
            len(unsupported), ", ".join(unsupported),
        )


async def prepare_database(engine) -> None:
    """数据库初始化入口（异步，仅 bootstrap.py 调用）。

    PostgreSQL:
      - 新库（alembic_version 不存在）→ create_all + alembic stamp head
      - 旧库 → 跳过（prestart.py 已执行 alembic upgrade head）
    SQLite（桌面版）:
      - create_all（建缺的表，幂等）+ sync_sqlite_columns（补缺的列，幂等）
    """
    from app.db_providers import get_provider
    provider = get_provider()

    if provider.name == "postgres":
        async with engine.connect() as conn:
            is_new = not await has_alembic_version_async_engine(conn)

        if is_new:
            from app.database import Base
            import app.models  # 确保全部模型注册到 Base.metadata
            import subprocess
            import sys
            from pathlib import Path

            # 创建全部表
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            # 标记 Alembic 为 head
            backend_dir = str(Path(__file__).resolve().parent.parent)
            subprocess.run(
                [sys.executable, "-m", "alembic", "stamp", "head"],
                cwd=backend_dir, check=True,
            )
    else:
        # SQLite：建缺的表 + 补缺的列
        from app.database import Base
        import app.models
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(sync_sqlite_columns)

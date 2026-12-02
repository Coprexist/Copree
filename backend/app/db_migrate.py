"""
迁移与结构补齐 — 数据库初始化、旧库检测、SQLite 结构自愈。

prestart.py（asyncpg）: has_alembic_version_async / has_alembic_version_sync
bootstrap.py（SQLAlchemy AsyncEngine）: prepare_database
桌面版（SQLite）: sync_sqlite_columns

SQLite 自愈的三条边界，都是踩出来的，别随手放宽：

1. 只补结构，不改结构：只做 ADD COLUMN 与建缺表。改类型、删列、加约束这些 SQLite 的
   ALTER 表达能力有限，真需要就写显式迁移脚本。
2. 表达式默认值要两步：CURRENT_TIMESTAMP 这类非恒定默认值进不了 ADD COLUMN
   （Cannot add a column with non-constant default），所以先补可空列、再 UPDATE 回填。
3. 单列失败不许打断启动：2026-12-02 的 preview.2 就是因为一列（file_metadata
   .last_referenced_at）被 SQLite 拒绝，整个桌面版起不来。补结构是兜底，不是前置条件——
   哪一列补不了就跳过并记下来，能起的先起来。
"""
import logging
from dataclasses import dataclass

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


@dataclass(frozen=True)
class ColumnPatch:
    """补一列的计划：ADD COLUMN 的列定义 + 需要回填的表达式默认值（None 表示不用回填）。"""

    definition: str
    backfill: str | None = None


def _plan_column_patch(column, dialect) -> ColumnPatch:
    """把一列翻译成 SQLite 的补列计划。

    server_default 有两种形状：常量（字符串，如 "0"、"pending"）与 SQL 表达式
    （func.now() 这类，arg 不是 str）。常量能直接进 ADD COLUMN；表达式不能，只能先补
    可空列再回填——否则整条 ALTER 会被 SQLite 拒绝。
    """
    arg = column.server_default.arg if column.server_default is not None else None
    constant = arg if isinstance(arg, str) else None
    # 表达式要按目标方言编译：func.now() 在 PostgreSQL 上是 now()，在 SQLite 上才是
    # CURRENT_TIMESTAMP——直接 str() 会拿到默认方言的结果，回填时 SQLite 报「no such function」。
    expression = (
        str(arg.compile(dialect=dialect, compile_kwargs={"literal_binds": True}))
        if (arg is not None and not isinstance(arg, str))
        else None
    )

    parts = [f'"{column.name}"', column.type.compile(dialect=dialect)]
    if constant is not None:
        parts.append("DEFAULT " + constant)
        if not column.nullable:
            parts.append("NOT NULL")
    return ColumnPatch(definition=" ".join(parts), backfill=expression)


def _heal_one_column(sync_conn, table: str, column, dialect) -> bool:
    """补一列；需要回填时把 NULL 补成表达式默认值。返回是否做了回填。"""
    patch = _plan_column_patch(column, dialect)
    sync_conn.exec_driver_sql(f'ALTER TABLE "{table}" ADD COLUMN {patch.definition}')
    if not patch.backfill:
        return False
    sync_conn.exec_driver_sql(
        f'UPDATE "{table}" SET "{column.name}" = {patch.backfill} '
        f'WHERE "{column.name}" IS NULL'
    )
    return True


def sync_sqlite_columns(sync_conn) -> None:
    """把 metadata 里有、SQLite 库里没有的列补上（桌面版专用，幂等）。

    为什么桌面版不用 Alembic：它没有 prestart.py，老库也从没写过 alembic_version，
    迁移链不知道该从哪一处起算——硬塞一个基线只会重复执行 ALTER。所以这里按「模型即
    schema」的口径做结构自愈：只补缺的列，已有的列一律不碰，跑多少次结果都一样。
    """
    from app.database import Base
    import app.models  # noqa: F401 —— 让 Base.metadata 收齐全部表

    dialect = sync_conn.dialect
    patched: list[str] = []
    backfilled: list[str] = []
    skipped: list[str] = []
    failed: list[str] = []

    for table in Base.metadata.sorted_tables:
        rows = sync_conn.exec_driver_sql(f'PRAGMA table_info("{table.name}")').fetchall()
        if not rows:
            continue  # 表不存在：create_all 已经建过，这里只负责补列
        existing = {row[1] for row in rows}
        for column in table.columns:
            if column.name in existing:
                continue
            label = f"{table.name}.{column.name}"
            if not column.nullable and column.server_default is None:
                # NOT NULL 又没默认值：已有行没有值可填，SQLite 也不接受这种 ADD COLUMN
                skipped.append(label)
                continue
            try:
                if _heal_one_column(sync_conn, table.name, column, dialect):
                    backfilled.append(label)
                else:
                    patched.append(label)
            except Exception as exc:  # 单列失败不阻断启动，见模块说明第 3 条
                failed.append(f"{label}（{exc.__class__.__name__}）")
                logger.warning("[schema] 补列失败，跳过 %s：%s", label, exc)

    if patched:
        logger.info("[schema] SQLite 补列 %d 个：%s", len(patched), "、".join(patched))
    if backfilled:
        logger.info("[schema] SQLite 补列并回填 %d 个：%s", len(backfilled), "、".join(backfilled))
    if skipped:
        logger.warning(
            "[schema] 这 %d 列是 NOT NULL 且无默认值，SQLite 补不了，需要显式迁移：%s",
            len(skipped), "、".join(skipped),
        )
    if failed:
        logger.warning(
            "[schema] 这 %d 列补列失败（已跳过，不影响启动）：%s",
            len(failed), "、".join(failed),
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

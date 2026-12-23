"""
迁移与结构补齐 — 数据库初始化、旧库检测、SQLite 结构自愈。

prestart.py（asyncpg）: has_alembic_version_async / has_alembic_version_sync
bootstrap.py（SQLAlchemy AsyncEngine）: prepare_database
桌面版（SQLite）: sync_sqlite_columns

SQLite 自愈的四条边界，都是踩出来的，别随手放宽：

1. 只补结构，不改结构：只做 ADD COLUMN 与建缺表。改类型、删列、加约束这些 SQLite 的
   ALTER 表达能力有限，真需要就写显式迁移脚本。
2. 默认值只由 SQLAlchemy 渲染，不手拼：CreateColumn 把 server_default="all" 渲染成
   DEFAULT 'all'，自己拼 "DEFAULT " + "all" 就成了裸 all —— 2026-12-02 的 preview.3
   正是这样让 agents.tool_scope 等三列补不上（SQLite 报 near "all": syntax error）。
3. 非常量默认值要两步：SQLite 的 ADD COLUMN 只收常量默认值，CURRENT_TIMESTAMP 会被
   拒绝（Cannot add a column with non-constant default），只能先补可空列再回填。
4. 单列失败不许打断启动：2026-12-02 的 preview.2 就是因为一列（file_metadata
   .last_referenced_at）被 SQLite 拒绝，整个桌面版起不来。补结构是兜底，不是前置条件——
   哪一列补不了就退到可空列，再不行才跳过并记下来，能起的先起来。
"""
import logging
import re
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.schema import CreateColumn

from app.models.sender import SYSTEM_SENDER

logger = logging.getLogger("app.db_migrate")


# SQLite 的 ADD COLUMN 只接受「常量」默认值：字面量、数字、NULL、TRUE/FALSE、X'..' blob。
# CURRENT_TIMESTAMP 这类时间关键字虽然能写在 DEFAULT 里，却不在 ADD COLUMN 的白名单中
# （实测报 non-constant default），所以这条正则刻意不放过它——放过它就是把「看起来能行」
# 当成「确实能行」，而那正是 preview.3 的翻车方式。
_CONSTANT_DEFAULT = re.compile(
    r"""^(?:
        NULL | TRUE | FALSE
      | X'[0-9A-Fa-f]*'
      | '(?:[^']|'')*'
      | [-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?
    )$""",
    re.VERBOSE | re.IGNORECASE,
)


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
    """补一列的计划。

    definition：直接进 ADD COLUMN 的列定义（常量默认值与 NOT NULL 都在里面时一步到位）。
    default：这一列默认值的 SQL 片段；None 表示没有默认值。
    two_step：默认值进不了 ADD COLUMN，必须先补可空列再回填。
    """

    definition: str
    default: str | None = None
    two_step: bool = False


def _column_ddl(column, dialect) -> str:
    """一列的完整定义，交给 SQLAlchemy 渲染——引号、类型、默认值一次对齐。"""
    return str(CreateColumn(column).compile(dialect=dialect))


def _relaxed_ddl(column, dialect) -> str:
    """最朴素的可空列定义：SQLite 对 ADD COLUMN 能接受的最低要求。"""
    return f'"{column.name}" {column.type.compile(dialect=dialect)}'


_DDL_DEFAULT = re.compile(r"\bDEFAULT\s+(.+?)(?:\s+NOT\s+NULL)?$", re.DOTALL)


def _default_from_ddl(definition: str) -> str | None:
    """从列定义里取出默认值那一段。

    为什么不自己判断「这是值还是表达式」：server_default 传字符串时既可能是值
    （"all" → DEFAULT 'all'），也可能是一段 SQL 文本，规则本来就在 SQLAlchemy 里；
    照抄一份判定逻辑，早晚和它漂。CreateColumn 已经把两种情况渲染成同一段合法 SQL，
    这里只负责把那段取出来——渲染只有一处来源，就不会再出现「手拼漏引号」。
    """
    match = _DDL_DEFAULT.search(definition)
    return match.group(1) if match else None


def _plan_column_patch(column, dialect) -> ColumnPatch:
    """把一列翻译成 SQLite 的补列计划。

    常量默认值连 NOT NULL 一起进 ADD COLUMN，一步到位；非常量默认值只能补可空列再
    UPDATE 回填。SQLite 收不收，按 _CONSTANT_DEFAULT 判定——它写的是 SQLite 的规则，
    不是我们的猜测。
    """
    definition = _column_ddl(column, dialect)
    default = _default_from_ddl(definition)
    if default is None or _CONSTANT_DEFAULT.match(default):
        return ColumnPatch(definition=definition, default=default)
    return ColumnPatch(definition=_relaxed_ddl(column, dialect), default=default, two_step=True)


def _backfill(sync_conn, table: str, column, value_sql: str) -> None:
    """把已有行的 NULL 填成默认值：老数据不能带着空值进新代码的校验。"""
    sync_conn.exec_driver_sql(
        f'UPDATE "{table}" SET "{column.name}" = {value_sql} '
        f'WHERE "{column.name}" IS NULL'
    )


def _heal_one_column(sync_conn, table: str, column, dialect) -> str:
    """补一列，保证列最终存在。返回 patched / backfilled / degraded。

    主定义被 SQLite 拒绝时退到最朴素的可空列：列存在永远优先于约束完整——缺列的代价
    是这张表一查就 500（no such column），少一个 NOT NULL 只是约束弱一点。
    """
    patch = _plan_column_patch(column, dialect)
    try:
        sync_conn.exec_driver_sql(f'ALTER TABLE "{table}" ADD COLUMN {patch.definition}')
    except Exception:
        # 任何拒绝都降级重试一次：这里不区分错误类型，是因为「列加上」比「弄清为什么」
        # 更紧急；具体原因由调用方通过 degraded 日志暴露出来。
        sync_conn.exec_driver_sql(
            f'ALTER TABLE "{table}" ADD COLUMN {_relaxed_ddl(column, dialect)}'
        )
        if patch.default:
            _backfill(sync_conn, table, column, patch.default)
        logger.warning(
            "[schema] %s.%s 的默认值/非空约束被 SQLite 拒绝，已降级为可空列：%s",
            table, column.name, patch.definition,
        )
        return "degraded"

    if not patch.two_step:
        return "patched"
    _backfill(sync_conn, table, column, patch.default)
    return "backfilled"


def sync_sqlite_columns(sync_conn) -> None:
    """把 metadata 里有、SQLite 库里没有的列补上（桌面版专用，幂等）。

    为什么桌面版不用 Alembic：它没有 prestart.py，老库也从没写过 alembic_version，
    迁移链不知道该从哪一处起算——硬塞一个基线只会重复执行 ALTER。所以这里按「模型即
    schema」的口径做结构自愈：只补缺的列，已有的列一律不碰，跑多少次结果都一样。
    """
    from app.database import Base
    import app.models  # noqa: F401 —— 让 Base.metadata 收齐全部表

    dialect = sync_conn.dialect
    healed: dict[str, list[str]] = {"patched": [], "backfilled": [], "degraded": []}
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
            if column.primary_key:
                # ADD COLUMN 带不了 primary key；主键缺失是整表损坏，交给显式迁移
                skipped.append(f"{label}（主键）")
                continue
            if not column.nullable and column.server_default is None:
                # NOT NULL 又没默认值：已有行没有值可填，SQLite 也不接受这种 ADD COLUMN
                skipped.append(f"{label}（NOT NULL 无默认值）")
                continue
            try:
                healed[_heal_one_column(sync_conn, table.name, column, dialect)].append(label)
            except Exception as exc:  # 单列失败不阻断启动，见模块说明第 4 条
                failed.append(f"{label}（{exc.__class__.__name__}）")
                logger.warning("[schema] 补列失败，跳过 %s：%s", label, exc)

    if healed["patched"]:
        logger.info(
            "[schema] SQLite 补列 %d 个：%s",
            len(healed["patched"]), "、".join(healed["patched"]),
        )
    if healed["backfilled"]:
        logger.info(
            "[schema] SQLite 补列并回填 %d 个：%s",
            len(healed["backfilled"]), "、".join(healed["backfilled"]),
        )
    if healed["degraded"]:
        logger.warning(
            "[schema] 这 %d 列已补上但降级为可空（SQLite 不接受原默认值或非空约束，功能可用、"
            "约束变弱）：%s",
            len(healed["degraded"]), "、".join(healed["degraded"]),
        )
    if skipped:
        logger.warning(
            "[schema] 这 %d 列 SQLite 补不了，需要显式迁移：%s",
            len(skipped), "、".join(skipped),
        )
    if failed:
        logger.warning(
            "[schema] 这 %d 列补列失败（已跳过，不影响启动）：%s",
            len(failed), "、".join(failed),
        )


def reconcile_file_current_rows(sync_conn) -> None:
    """SQLite 老库归一文件当前版本行，并补建部分唯一索引（幂等）。

    sync_sqlite_columns 只补列：旧库补上 is_current 后，已有行全部取默认值 true，
    同一 (owner_type, owner_id, path) 会出现多行当前版本。这里按迁移 0165 的口径
    每组保留一行（优先 physical_key 非空，其次 id 最大），其余行降级为历史行并
    交出物理键与文档缓存。部分唯一索引创建失败不阻断启动，记录警告。
    """
    table = sync_conn.exec_driver_sql(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='file_metadata'"
    ).first()
    if table is None:
        return
    columns = {
        row[1]
        for row in sync_conn.exec_driver_sql('PRAGMA table_info("file_metadata")').fetchall()
    }
    if "is_current" not in columns:
        return
    result = sync_conn.exec_driver_sql(
        """
        WITH ranked AS (
            SELECT id,
                   row_number() OVER (
                       PARTITION BY owner_type, owner_id, path
                       ORDER BY CASE WHEN physical_key IS NULL THEN 1 ELSE 0 END, id DESC
                   ) AS rn
            FROM file_metadata
            WHERE is_current = 1
        )
        UPDATE file_metadata
        SET is_current = 0,
            physical_key = NULL,
            document_text = NULL,
            document_meta = NULL
        WHERE is_current = 1 AND id IN (SELECT id FROM ranked WHERE rn > 1)
        """
    )
    if getattr(result, "rowcount", 0):
        logger.info("[schema] SQLite 归一当前版本行：降级 %d 行", result.rowcount)
    try:
        sync_conn.exec_driver_sql(
            'CREATE UNIQUE INDEX IF NOT EXISTS "uq_file_metadata_current_path" '
            'ON "file_metadata" ("owner_type", "owner_id", "path") WHERE "is_current"'
        )
    except Exception as exc:
        logger.warning("[schema] 创建文件当前版本唯一索引失败（不阻断启动）：%s", exc)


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
            await conn.run_sync(reconcile_file_current_rows)

    try:
        if await ensure_system_user(engine):
            logger.info("[schema] 已补建系统账号（users.id=0）")
    except Exception as exc:
        logger.warning("[schema] 补建系统账号失败（不阻断启动）：%s", exc)


# 系统账号不可登录（is_active=false）；哈希原像不保存，只用于满足 password_hash 的合法 bcrypt 格式。
_SYSTEM_PASSWORD_HASH = "$2b$12$MHajYL57IUmmUuifVYA6T./1d6096eGbHoZRN4daeZ.spaNLneNOq"


async def ensure_system_user(engine) -> bool:
    """确保 users 表有 id=0 的系统账号；返回是否新建。

    桌面版新库只执行 create_all，不执行 Alembic 的数据迁移，迁移链也没有写入系统账号。
    系统通知以 sender_id=0 发言，缺少这一行时私信列表会落到「未知:0」。
    插入按 id 判重保证幂等，已有 id=0 的行不覆盖。
    """
    system_id = SYSTEM_SENDER.sender_id
    async with engine.begin() as conn:
        existing = (await conn.execute(
            text("SELECT 1 FROM users WHERE id = :id"), {"id": system_id}
        )).first()
        if existing is not None:
            return False
        await conn.execute(
            text(
                "INSERT INTO users (id, username, password_hash, type, role, is_active) "
                "SELECT :id, :username, :password_hash, 'system', 'user', :is_active "
                "WHERE NOT EXISTS (SELECT 1 FROM users WHERE id = :id)"
            ),
            {
                "id": system_id,
                "username": SYSTEM_SENDER.name,
                "password_hash": _SYSTEM_PASSWORD_HASH,
                "is_active": False,
            },
        )
    return True

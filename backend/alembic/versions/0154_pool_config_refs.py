"""配置池：池只装调度语义，成员引用配置档

背景：`api_key_pool` 一行同时存了「怎么请求」（地址、Key、模型清单）与「怎么调度」
（优先级、并发、启停），于是裸 Key 成为一种可以绕过配置的实体。按
docs/dev/api_config_chain.md §4.1 拆分：

  api_pools          id / name / kind(llm|voice) / is_active / note
  api_pool_members   pool_id / profile_id / priority / concurrent_limit / is_active

每条 `api_key_pool` 迁移成：一行平台厂商（user_id = 0）+ 一行平台配置档 + 一条池成员。
旧表只读保留，不 drop；downgrade 只删新结构，平台行保留（数据无害，旧表仍是权威）。

版本：0154（0132 的落地实现；0130 之后的编号已被占用，按顺序续 0153）。
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0154"
down_revision: Union[str, None] = "0153"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSON_TYPE = sa.JSON().with_variant(JSONB, "postgresql")

DEFAULT_POOL = "默认池"
MIGRATION_NOTE = "迁移 0154 由 api_key_pool 生成"


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("api_pools"):
        op.create_table(
            "api_pools",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("name", sa.String(100), nullable=False),
            sa.Column("kind", sa.String(16), nullable=False, server_default="llm"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default="1"),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("kind", "name", name="uq_api_pool_name"),
        )
    if not insp.has_table("api_pool_members"):
        op.create_table(
            "api_pool_members",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("pool_id", sa.Integer(), nullable=False),
            sa.Column("profile_id", sa.Integer(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default="1"),
            sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("concurrent_limit", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["pool_id"], ["api_pools.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["profile_id"], ["user_api_profiles.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("pool_id", "profile_id", name="uq_api_pool_member"),
        )

    insp = sa.inspect(op.get_bind())
    cols = {c["name"] for c in insp.get_columns("user_api_assignments")}
    if "pool_id" not in cols:
        op.add_column(
            "user_api_assignments",
            sa.Column("pool_id", sa.Integer(), nullable=True, comment="分到的池（api_pools.id）；NULL = 迁移前未分配"),
        )
        op.create_foreign_key(
            "user_api_assignments_pool_id_fkey", "user_api_assignments",
            "api_pools", ["pool_id"], ["id"], ondelete="SET NULL",
        )

    conn = op.get_bind()
    rows = conn.execute(sa.text(
        "SELECT id, name, api_base_url, api_key_encrypted, is_active, priority, "
        "concurrent_limit, models, default_model FROM api_key_pool ORDER BY id"
    )).mappings().all()
    if not rows:
        return

    pool_id = _ensure_pool(conn)
    for row in rows:
        provider_id, provider_name = _ensure_provider(conn, row)
        profile_id = _ensure_profile(conn, provider_id, provider_name, row)
        _ensure_member(conn, pool_id, profile_id, row)
    conn.execute(
        sa.text("UPDATE user_api_assignments SET pool_id = :p WHERE pool_id IS NULL"),
        {"p": pool_id},
    )


def _ensure_pool(conn) -> int:
    existing = conn.execute(
        sa.text("SELECT id FROM api_pools WHERE kind = 'llm' AND name = :n"),
        {"n": DEFAULT_POOL},
    ).scalar()
    if existing:
        return int(existing)
    conn.execute(
        sa.text("INSERT INTO api_pools (name, kind, is_active, note) VALUES (:n, 'llm', true, :note)"),
        {"n": DEFAULT_POOL, "note": MIGRATION_NOTE},
    )
    return int(conn.execute(
        sa.text("SELECT id FROM api_pools WHERE kind = 'llm' AND name = :n"), {"n": DEFAULT_POOL}
    ).scalar())


def _ensure_provider(conn, row) -> tuple[int, str]:
    name = _unique_name(conn, row["id"], row["name"])
    existing = conn.execute(
        sa.text(
            "SELECT id FROM user_api_providers "
            "WHERE user_id = 0 AND kind = 'llm' AND name = :n"
        ),
        {"n": name},
    ).scalar()
    if existing:
        return int(existing), name
    models = row["models"]
    conn.execute(
        sa.text(
            "INSERT INTO user_api_providers "
            "(user_id, kind, name, preset_key, base_url, default_api_key_encrypted, "
            " options, default_primary, default_secondary, thinking_supported, "
            " system_layout, sort_order) "
            "VALUES (0, 'llm', :name, NULL, :base, :key, :opts, :primary, NULL, "
            "        false, 'anywhere', 0)"
        ),
        {
            "name": name,
            "base": row["api_base_url"] or "",
            "key": row["api_key_encrypted"],
            "opts": json.dumps(models, ensure_ascii=False) if models is not None else None,
            "primary": row["default_model"],
        },
    )
    provider_id = int(conn.execute(
        sa.text(
            "SELECT id FROM user_api_providers "
            "WHERE user_id = 0 AND kind = 'llm' AND name = :n"
        ),
        {"n": name},
    ).scalar())
    return provider_id, name


def _ensure_profile(conn, provider_id: int, name: str, row) -> int:
    existing = conn.execute(
        sa.text("SELECT id FROM user_api_profiles WHERE provider_id = :p AND name = :n"),
        {"p": provider_id, "n": name},
    ).scalar()
    if existing:
        return int(existing)
    conn.execute(
        sa.text(
            "INSERT INTO user_api_profiles "
            "(user_id, provider_id, name, api_key_encrypted, primary_model, "
            " secondary_model, is_default, sort_order) "
            "VALUES (0, :p, :n, NULL, NULL, NULL, false, 0)"
        ),
        {"p": provider_id, "n": name},
    )
    return int(conn.execute(
        sa.text("SELECT id FROM user_api_profiles WHERE provider_id = :p AND name = :n"),
        {"p": provider_id, "n": name},
    ).scalar())


def _ensure_member(conn, pool_id: int, profile_id: int, row) -> None:
    existing = conn.execute(
        sa.text("SELECT id FROM api_pool_members WHERE pool_id = :p AND profile_id = :f"),
        {"p": pool_id, "f": profile_id},
    ).scalar()
    if existing:
        return
    conn.execute(
        sa.text(
            "INSERT INTO api_pool_members "
            "(pool_id, profile_id, is_active, priority, concurrent_limit) "
            "VALUES (:p, :f, :active, :prio, :limit)"
        ),
        {
            "p": pool_id,
            "f": profile_id,
            "active": bool(row["is_active"]),
            "prio": int(row["priority"] or 0),
            "limit": row["concurrent_limit"],
        },
    )


def _unique_name(conn, row_id: int, name: str) -> str:
    """平台行的名字在 user_id = 0 下必须唯一；池名重复时带上旧 id，避免迁移中断。"""
    taken = conn.execute(
        sa.text("SELECT 1 FROM user_api_providers WHERE user_id = 0 AND kind = 'llm' AND name = :n"),
        {"n": name},
    ).first()
    if not taken:
        return name
    return f"{name} #{row_id}"


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    cols = {c["name"] for c in insp.get_columns("user_api_assignments")}
    if "pool_id" in cols:
        fks = [fk["name"] for fk in insp.get_foreign_keys("user_api_assignments")
               if "pool_id" in fk.get("constrained_columns", [])]
        for name in fks:
            op.drop_constraint(name, "user_api_assignments", type_="foreignkey")
        op.drop_column("user_api_assignments", "pool_id")
    if insp.has_table("api_pool_members"):
        op.drop_table("api_pool_members")
    if insp.has_table("api_pools"):
        op.drop_table("api_pools")

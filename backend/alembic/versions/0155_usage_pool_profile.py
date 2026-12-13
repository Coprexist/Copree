"""用量记录补 pool_profile_id：池改成配置引用之后，记「用的是哪条配置」

旧的 `pool_key_id` 指向已废弃的 `api_key_pool`，历史行仍保留、只读。
新写入的记录填 `pool_profile_id`，报表按配置聚合，不再依赖那张旧表。

Revision ID: 0155
Revises: 0154
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0155"
down_revision: Union[str, None] = "0154"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "api_usage_log",
        sa.Column(
            "pool_profile_id", sa.Integer(), nullable=True,
            comment="本次用的池配置（user_api_profiles.id）；NULL = 迁移前的旧记录",
        ),
    )
    op.create_foreign_key(
        "api_usage_log_pool_profile_id_fkey", "api_usage_log",
        "user_api_profiles", ["pool_profile_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(
        "ix_api_usage_log_pool_profile_id", "api_usage_log", ["pool_profile_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_api_usage_log_pool_profile_id", table_name="api_usage_log")
    op.drop_constraint(
        "api_usage_log_pool_profile_id_fkey", "api_usage_log", type_="foreignkey",
    )
    op.drop_column("api_usage_log", "pool_profile_id")

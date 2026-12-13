"""压缩配置新增一项：冷路径的增量门槛，单位为 token。

与 idle_threshold_percent、compress_target_percent 同一组配置项：可空，NULL 表示使用代码
默认值（COMPACT_INCREMENT_TOKENS = 10K），仅保存管理员改动过的值。

Revision ID: 0153
Revises: 0152
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0153"
down_revision: Union[str, None] = "0152"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "conversation_log_config",
        sa.Column(
            "compact_increment_tokens", sa.Integer(), nullable=True,
            comment="冷路径增量门槛（token）：自上次压缩涨够这么多才压；NULL=代码默认",
        ),
    )


def downgrade() -> None:
    op.drop_column("conversation_log_config", "compact_increment_tokens")

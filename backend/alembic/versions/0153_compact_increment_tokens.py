"""压缩配置再加一个旋钮：冷路径的增量门槛（token 绝对值）。

与 idle_threshold_percent / compress_target_percent 同一族：可空，NULL = 用代码默认
（COMPACT_INCREMENT_TOKENS = 10K），管理员改过的才落库。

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

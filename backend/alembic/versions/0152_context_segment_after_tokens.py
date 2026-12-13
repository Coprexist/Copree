"""压缩段记下压后体积，供冷路径的「增量阈值」判定。

冷路径原来只有一个体积门槛（T_idle ≈ 窗口 29.7%）：12h 没聊、且整份上下文还很大才压。
但「大不大」和「涨得多不多」是两件事——压完地板只有 7.5k 左右，之后哪怕只涨到 18k
（离 T_idle 还差一半），那 10.8k 的增量在缓存过期后的每一次唤醒里都要重新读一遍。
增量门槛需要「上次压完多大」这个基准，而压后体积当时算过（stats.after_tokens）却没落库：
token_count 记的是**折叠前**的体积，拿它算增量会把整份历史当成新增。

只加一列，读路径由应用层决定怎么用（没有基准的老段按 0 算）。

Revision ID: 0152
Revises: 0151
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0152"
down_revision: Union[str, None] = "0151"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "context_segments",
        sa.Column(
            "after_tokens", sa.Integer(), nullable=True,
            comment="压缩后整份上下文的体积（估算）：增量判定的基准",
        ),
    )


def downgrade() -> None:
    op.drop_column("context_segments", "after_tokens")

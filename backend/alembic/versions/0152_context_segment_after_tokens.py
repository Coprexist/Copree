"""压缩段记录压后体积，作为冷路径「增量阈值」的基准。

冷路径原有一个体积门槛（T_idle，窗口的 29.7%）：12 小时未被唤醒且整份上下文达到该体积
才压缩。体积与增量是两个量：压缩后地板约 7.5K，历史涨到 18K 时距 T_idle 仍差一半，
而这段增量在缓存过期后每次唤醒都要按未命中重读一遍。

增量门槛需要「上次压缩后的体积」，该值在压缩时已算出（stats.after_tokens）但未落库；
token_count 记录的是折叠前的体积，用它计算增量会把整份历史计为新增。

本迁移只加一列，读取方由应用层决定；没有该值的历史段按 0 处理。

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

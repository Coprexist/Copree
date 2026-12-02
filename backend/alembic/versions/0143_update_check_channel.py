"""更新渠道：管理面板可切 auto / stable / beta

一列就够：NULL 表示跟部署配置走（部署配置再空就是 auto）。为什么落库而不是只读环境变量——
用户要在界面上切，切完得立即生效；而配置类的环境变量改一次要重启整站，等于没做这个开关。

只加列、可回滚。

Revision ID: 0143
Revises: 0142
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0143"
down_revision: Union[str, None] = "0142"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # batch 是为了 SQLite（那边加列会重建表）；PG 上是原地 ALTER
    with op.batch_alter_table("system_settings") as batch:
        batch.add_column(sa.Column(
            "update_check_channel", sa.String(length=8), nullable=True,
            comment="版本更新渠道覆盖（auto/stable/beta；NULL=跟部署配置）"))


def downgrade() -> None:
    with op.batch_alter_table("system_settings") as batch:
        batch.drop_column("update_check_channel")

"""插件运行态快照表

服务插件的运行态改为快照读取：后台采集任务写入 plugin_status_snapshots，
列表、外观、管理台与通道卡片不再在请求内调用插件的 get_status()。

Revision ID: 0163
Revises: 0162
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0163"
down_revision: Union[str, None] = "0162"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "plugin_status_snapshots",
        sa.Column("plugin_id", sa.String(length=80), nullable=False, comment="插件 id"),
        sa.Column("instance", sa.String(length=80), server_default="", nullable=False,
                  comment="实例名；hosted:<agentId> 表示未建实例时的托管状态"),
        sa.Column("payload", sa.Text(), nullable=False, comment="插件 get_status() 返回的 JSON 对象"),
        sa.Column("error", sa.Text(), nullable=False, comment="最近一次采集失败原因；成功为空串"),
        sa.Column("collected_at", sa.DateTime(), nullable=False, comment="最近一次采集完成时间（UTC）"),
        sa.PrimaryKeyConstraint("plugin_id", "instance"),
    )


def downgrade() -> None:
    op.drop_table("plugin_status_snapshots")

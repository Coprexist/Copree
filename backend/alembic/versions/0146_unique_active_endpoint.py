"""外驻：同一 AI 同一时刻只能有一条生效授权。

为什么钉在数据库上：应用层的预检挡不住并发——两个请求同时通过检查，就会写出两条
revoked_at IS NULL 的行。而外驻回答的是「谁在跑这只 AI」，两条生效意味着两个
运行时同时驱动同一个 AI（事件账本没有 ack，两边都会取到同一批事件、各跑一遍）。

多行仍然允许：撤销记录是历史，审计要看得见。条件索引只约束生效的那一条。

这份功能与首个版本同时发布，库中不会有存量重复；真有重复时迁移会直接失败——
这比静默替你选一条保留更安全，授权归属该由人确认。

Revision ID: 0146
Revises: 0145
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0146"
down_revision: Union[str, None] = "0145"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX_NAME = "uq_agent_endpoint_active"


def upgrade() -> None:
    op.execute(
        f"CREATE UNIQUE INDEX {INDEX_NAME} ON agent_endpoints (agent_id) "
        "WHERE revoked_at IS NULL"
    )


def downgrade() -> None:
    op.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")

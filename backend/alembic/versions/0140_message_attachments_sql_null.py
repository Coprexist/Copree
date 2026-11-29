"""messages.attachments：没有附件落 SQL NULL，并钉死列的形状

以前没有附件的消息写的是 JSON `null`（JSONB 列对 Python None 的默认语义），
而 `attachments IS NOT NULL` 把 JSON null 也算成"有值"——「最近一条带附件的消息」
于是永远命中最新那条文字消息，群里 AI 收附件一直是坏的（2026-11-29 线上，
file_fetch 回「最近这条消息可收的编号是：无」）。

这条迁移只做两件事，都是纯数据/结构，不改行为：

1. 把历史上的 JSON `null` 清成真正的 SQL NULL（本次 4968 行，整个 UPDATE 一条语句）；
2. 加一条 CHECK：要么 NULL，要么非空数组。从数据库层把「两种空」的口径钉死，
   写入侧再滑回 JSON null 会当场报错，而不是等下一个 AI 去踩。

逆向只摘约束、不还原数据：把 NULL 改回 JSON null 等于把这个 bug 装回去，
没有哪个回滚场景需要它。

SQLite 老库跳过（`jsonb_array_length` 是 PG 函数）：那边 JSON 列本来就存 TEXT，
迁移不做也不会更糟；新库由模型层的 none_as_null=True 直接写对。

Revision ID: 0140
Revises: 0139
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0140"
down_revision: Union[str, None] = "0139"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CONSTRAINT = "ck_messages_attachments_shape"
SHAPE = (
    "attachments IS NULL "
    "OR (jsonb_typeof(attachments) = 'array' AND jsonb_array_length(attachments) > 0)"
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    # JSON null 与空数组都在「没有附件」这一侧；清洗完才有资格加约束
    op.execute("UPDATE messages SET attachments = NULL WHERE jsonb_typeof(attachments) = 'null'")
    op.execute(
        "UPDATE messages SET attachments = NULL "
        "WHERE jsonb_typeof(attachments) = 'array' AND jsonb_array_length(attachments) = 0"
    )
    op.execute(f"ALTER TABLE messages DROP CONSTRAINT IF EXISTS {CONSTRAINT}")
    op.create_check_constraint(CONSTRAINT, "messages", SHAPE)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.drop_constraint(CONSTRAINT, "messages", type_="check")

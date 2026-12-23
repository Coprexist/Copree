"""file_metadata.is_current：文件路径的当前版本指针

同一 (owner_type, owner_id, path) 只保留一个当前版本：内容变化时旧行降级为历史行
（physical_key 置空、文档缓存清空），新行成为当前行。跨 owner 共享同一路径时各自保留
当前行，内容相同时共享物理键。读取入口统一走 file_service.current_file_at_path，
不再按 path 直接取单行。

回填规则：同一组内优先保留 physical_key 非空的行，其次保留 id 最大的行。
部分唯一索引 uq_file_metadata_current_path 约束数据库层每组至多一行为当前行。

Revision ID: 0165
Revises: 0164
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0165"
down_revision: Union[str, None] = "0164"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "file_metadata",
        sa.Column(
            "is_current", sa.Boolean(), nullable=False, server_default=sa.text("true"),
            comment="当前版本指针：同一 (owner_type, owner_id, path) 至多一行为 true",
        ),
    )
    op.execute(
        """
        WITH ranked AS (
            SELECT id,
                   row_number() OVER (
                       PARTITION BY owner_type, owner_id, path
                       ORDER BY CASE WHEN physical_key IS NULL THEN 1 ELSE 0 END, id DESC
                   ) AS rn
            FROM file_metadata
        )
        UPDATE file_metadata
        SET is_current = false,
            physical_key = NULL,
            document_text = NULL,
            document_meta = NULL
        WHERE id IN (SELECT id FROM ranked WHERE rn > 1)
        """
    )
    op.create_index(
        "uq_file_metadata_current_path",
        "file_metadata",
        ["owner_type", "owner_id", "path"],
        unique=True,
        postgresql_where=sa.text("is_current"),
        sqlite_where=sa.text("is_current"),
    )


def downgrade() -> None:
    op.drop_index("uq_file_metadata_current_path", table_name="file_metadata")
    op.drop_column("file_metadata", "is_current")

"""file_metadata.document_text / document_meta：文档正文抽取缓存

Word / PPT / Excel / PDF 的正文抽取结果放在文件行上，不塞进消息快照：
- 同一份文件被引用 N 次只有一份缓存；
- 懒解析，首次内联或工具读取时写入；
- 失败与不支持同样写入 document_meta，避免重复撞错；
- 文件字节被覆盖写入时清空，收进文件空间等复制路径随行复制。

Revision ID: 0164
Revises: 0163
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0164"
down_revision: Union[str, None] = "0163"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSON_TYPE = sa.JSON().with_variant(JSONB, "postgresql")


def upgrade() -> None:
    op.add_column("file_metadata", sa.Column("document_text", sa.Text(), nullable=True))
    op.add_column(
        "file_metadata",
        sa.Column("document_meta", JSON_TYPE, nullable=True,
                  comment="文档正文抽取元信息（状态/格式/字数/错误/抽取器版本）"),
    )


def downgrade() -> None:
    op.drop_column("file_metadata", "document_meta")
    op.drop_column("file_metadata", "document_text")

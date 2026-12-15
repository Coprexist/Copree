"""未读计数与已读位统一到消息 id：群成员与私信会话新增已读位列

group_members 新增 last_read_message_id，dm_sessions 新增 user1_last_read_message_id
与 user2_last_read_message_id，三者均为可空 BigInteger。已读位取最后一条已读消息的 id，
单调不回退；NULL 按 0 计算。

回填规则：
- 群成员：取该群 messages 中 created_at <= coalesce(last_read_at, joined_at) 的最大 id。
- 私信：user1 取该会话 dm_messages 中 sender_id = user1 或 read_at IS NOT NULL 的最大 id，
  user2 同理。

Revision ID: 0162
Revises: 0161
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0162"
down_revision: Union[str, None] = "0161"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "group_members",
        sa.Column(
            "last_read_message_id", sa.BigInteger(), nullable=True,
            comment="最后已读消息 ID（单调不回退）",
        ),
    )
    op.add_column(
        "dm_sessions",
        sa.Column(
            "user1_last_read_message_id", sa.BigInteger(), nullable=True,
            comment="user1 最后已读消息 ID（单调不回退）",
        ),
    )
    op.add_column(
        "dm_sessions",
        sa.Column(
            "user2_last_read_message_id", sa.BigInteger(), nullable=True,
            comment="user2 最后已读消息 ID（单调不回退）",
        ),
    )

    # 群成员：按旧的 last_read_at / joined_at 基线换算成消息 id
    op.execute(
        """
        UPDATE group_members AS gm
        SET last_read_message_id = (
            SELECT max(m.id)
            FROM messages AS m
            WHERE m.group_id = gm.group_id
              AND m.created_at <= coalesce(gm.last_read_at, gm.joined_at)
        )
        """
    )

    # 私信：自己发的消息视为已读，对方已标 read_at 的消息也视为已读
    op.execute(
        """
        UPDATE dm_sessions AS s
        SET user1_last_read_message_id = (
                SELECT max(m.id)
                FROM dm_messages AS m
                WHERE m.session_id = s.session_id
                  AND (m.sender_id = s.user1_id OR m.read_at IS NOT NULL)
            ),
            user2_last_read_message_id = (
                SELECT max(m.id)
                FROM dm_messages AS m
                WHERE m.session_id = s.session_id
                  AND (m.sender_id = s.user2_id OR m.read_at IS NOT NULL)
            )
        """
    )


def downgrade() -> None:
    op.drop_column("dm_sessions", "user2_last_read_message_id")
    op.drop_column("dm_sessions", "user1_last_read_message_id")
    op.drop_column("group_members", "last_read_message_id")

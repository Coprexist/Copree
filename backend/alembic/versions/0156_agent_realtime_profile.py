"""AI 的实时语音配置：绑哪条 kind=realtime 的配置档

实时语音（一次通话、双向音频）与 TTS 是两套端点、两套凭据、两套计费口径，
所以不能复用 `agent_voice_configs.voice_profile_id`：把 TTS 档绑到通话上会连不上，
把通话档绑到 TTS 上会让语音条发不出去。单开一列，两个用途各自独立。

NULL = 这条语音配置没有单独绑通话档，解析时退回「用户分到的实时语音配置池」。
两条都空就显式失败，不猜、不回落到 TTS 配置。

Revision ID: 0156
Revises: 0155
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0156"
down_revision: Union[str, None] = "0155"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "agent_voice_configs",
        sa.Column(
            "realtime_profile_id", sa.Integer(), nullable=True,
            comment="这个 AI 的通话用哪条实时语音配置档（kind=realtime）；NULL = 用用户分到的池",
        ),
    )
    op.create_foreign_key(
        "agent_voice_configs_realtime_profile_id_fkey", "agent_voice_configs",
        "user_api_profiles", ["realtime_profile_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "agent_voice_configs_realtime_profile_id_fkey",
        "agent_voice_configs", type_="foreignkey",
    )
    op.drop_column("agent_voice_configs", "realtime_profile_id")

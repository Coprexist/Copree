"""实时语音按秒结算：音色、计费单位与会话时长

三件事一起做，它们都只为「一次通话」服务：

1. `agent_voice_configs.realtime_voice`：通话音色。与 TTS 的 `voice_id` 分开存——
   两家音色 id 体系不同，一条配置档下又要能各自设一个。
2. `api_usage_log.billing_unit`：token 还是 second。同一张表能装两种计量，
   报表按单位分组即可，不必为通话再开一张表。
3. `billed_seconds` / `rate_per_minute`：结算时的秒数与费率。
   费率落库是为了审计——三个月后改过设置也能解释当时那笔为什么扣这么多。

回滚只删这几列，历史记录保留（旧行 billing_unit 取默认值 token）。

Revision ID: 0157
Revises: 0156
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0157"
down_revision: Union[str, None] = "0156"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "agent_voice_configs",
        sa.Column(
            "realtime_voice", sa.String(120), nullable=False, server_default="",
            comment="通话音色 id；空 = 用所选预设的默认音色",
        ),
    )
    op.add_column(
        "api_usage_log",
        sa.Column(
            "billing_unit", sa.String(8), nullable=False, server_default="token",
            comment="计量单位：token（文字）| second（通话按秒）",
        ),
    )
    op.add_column(
        "api_usage_log",
        sa.Column(
            "billed_seconds", sa.Numeric(10, 2), nullable=True,
            comment="按秒结算时的会话时长（秒）",
        ),
    )
    op.add_column(
        "api_usage_log",
        sa.Column(
            "rate_per_minute", sa.Numeric(10, 4), nullable=True,
            comment="结算时的费率（credit / 分钟），用于事后解释这笔扣费",
        ),
    )
    op.add_column(
        "api_usage_log",
        sa.Column(
            "profile_id", sa.Integer(), nullable=True,
            comment="本次使用的配置档（user_api_profiles.id）；通话场景下是 AI 绑定的实时语音配置",
        ),
    )
    op.create_foreign_key(
        "api_usage_log_profile_id_fkey", "api_usage_log",
        "user_api_profiles", ["profile_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "api_usage_log_profile_id_fkey", "api_usage_log", type_="foreignkey",
    )
    op.drop_column("api_usage_log", "profile_id")
    op.drop_column("api_usage_log", "rate_per_minute")
    op.drop_column("api_usage_log", "billed_seconds")
    op.drop_column("api_usage_log", "billing_unit")
    op.drop_column("agent_voice_configs", "realtime_voice")

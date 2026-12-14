"""厂商补「语音合成模型」一列

语音条预设需要带合成模型（OpenAI 的 gpt-4o-mini-tts、Groq 的 Orpheus 模型等）。
不放进 default_secondary：那一列是 LLM 的工作模型，语音没有副模型，混用会让
「语音配置的副模型」变成一个说不清的概念。

回填：历史上语音厂商不可能有 default_secondary（语音预设的 work_model 一直为空），
若出现过值，按合成模型迁过来再清空。

Revision ID: 0160
Revises: 0159
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0160"
down_revision: Union[str, None] = "0159"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "user_api_providers",
        sa.Column(
            "tts_model", sa.String(120), nullable=True,
            comment="语音合成模型（仅 kind=voice）",
        ),
    )
    op.execute(
        """
        UPDATE user_api_providers
        SET tts_model = default_secondary, default_secondary = NULL
        WHERE kind = 'voice' AND default_secondary IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_column("user_api_providers", "tts_model")

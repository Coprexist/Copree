"""厂商补「协议」与「通话端点」两列

协议（protocol）以前藏在预设里：LLM 全是 OpenAI 兼容但没有字段，TTS 按 provider 名分派，
实时语音用 adapter 字段。提到厂商行上之后：

- 同一协议下的多家厂商只换地址与 Key，不换代码；
- 自定义厂商也能声明「我这条走哪种请求形状」；
- 实时语音的自定义需要一个明确的 wss 地址（base_url 是 https 根地址，两者不混）。

回填规则（与 utils/pure/protocols.protocol_for_preset 的兜底一致）：
- kind=llm → openai-chat；
- 预设 breeze → breeze-tts，minimax*（国内站 / 国际站）→ minimax-tts；
- 预设 qwen-audio-live → qwen-live，openai-realtime → openai-realtime；
- 其余按类别兜底：voice → openai-speech，realtime → openai-realtime。
实时语音的 ws_url 从预设里取（内置两家），自定义行留空。

Revision ID: 0159
Revises: 0158
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0159"
down_revision: Union[str, None] = "0158"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "user_api_providers",
        sa.Column(
            "protocol", sa.String(40), nullable=False, server_default="openai-chat",
            comment="接入协议（protocols.py 的 key）",
        ),
    )
    op.add_column(
        "user_api_providers",
        sa.Column(
            "ws_url", sa.Text(), nullable=True,
            comment="通话端点（wss），仅实时语音使用",
        ),
    )
    op.execute(
        """
        UPDATE user_api_providers SET protocol = CASE
            WHEN kind = 'llm' THEN 'openai-chat'
            WHEN preset_key = 'breeze' THEN 'breeze-tts'
            WHEN preset_key LIKE 'minimax%' THEN 'minimax-tts'
            WHEN preset_key = 'qwen-audio-live' THEN 'qwen-live'
            WHEN preset_key = 'openai-realtime' THEN 'openai-realtime'
            WHEN kind = 'voice' THEN 'openai-speech'
            WHEN kind = 'realtime' THEN 'openai-realtime'
            ELSE 'openai-chat'
        END
        """
    )
    op.execute(
        """
        UPDATE user_api_providers SET ws_url = CASE preset_key
            WHEN 'qwen-audio-live' THEN 'wss://dashscope.aliyuncs.com/api-ws/v1/realtime'
            WHEN 'openai-realtime' THEN 'wss://api.openai.com/v1/realtime'
            ELSE NULL
        END
        WHERE kind = 'realtime'
        """
    )


def downgrade() -> None:
    op.drop_column("user_api_providers", "ws_url")
    op.drop_column("user_api_providers", "protocol")

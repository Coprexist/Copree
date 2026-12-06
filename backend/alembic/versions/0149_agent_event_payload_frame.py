"""外驻事件载荷归一：旧扁平字段收进 frame / sender。

外驻契约（docs/spec/runtime-integration.md §3）把「路由」收敛成 `frame.ref` 一个键：
群 `group:<id>`、私聊 `dm:<id>`。上线前写入的事件还是扁平形状
（`conversation_type` / `group_id` / `session_id` / `sender_type` / `sender_id`），
留着两代形状并存，读的一侧就永远要写两份判断。

这里一次性把旧行改写成新形状：

- `frame` 由 `conversation_type` + `group_id` / `session_id` 推导；
- `sender` 由 `sender_type` / `sender_id` 收成对象；
- 扁平键删除，避免出现「有两处可写、两处可错」。

数据迁移不可逆：`downgrade` 是空操作。旧形状的原始值在迁移前用
`SELECT payload FROM agent_events` 可导出留档（这条语句在迁移头部注释里给出）。

Revision ID: 0149
Revises: 0148
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0149"
down_revision: Union[str, None] = "0148"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 只处理「有会话定位」的两种事件；唤醒类事件本来就没有帧。
_NORMALIZE = """
UPDATE agent_events
SET payload = (
    (payload - 'conversation_type' - 'group_id' - 'session_id' - 'sender_type' - 'sender_id')
    || jsonb_strip_nulls(jsonb_build_object(
        'frame', CASE
            WHEN payload->>'conversation_type' = 'dm' AND payload->>'session_id' IS NOT NULL
                THEN jsonb_build_object(
                    'ref', 'dm:' || (payload->>'session_id'),
                    'type', 'dm',
                    'session_id', payload->>'session_id'
                )
            WHEN payload->>'group_id' IS NOT NULL
                THEN jsonb_build_object(
                    'ref', 'group:' || (payload->>'group_id'),
                    'type', 'group',
                    'group_id', (payload->>'group_id')::int
                )
            ELSE NULL
        END,
        'sender', CASE
            WHEN payload->>'sender_id' IS NOT NULL OR payload->>'sender_type' IS NOT NULL
                THEN jsonb_strip_nulls(jsonb_build_object(
                    'type', payload->>'sender_type',
                    'id', (payload->>'sender_id')::int
                ))
            ELSE NULL
        END
    ))
)
WHERE payload->'frame' IS NULL
  AND kind IN ('message', 'dm')
"""


def upgrade() -> None:
    op.execute(_NORMALIZE)


def downgrade() -> None:
    # 数据迁移不可逆：扁平字段的信息已收进 frame/sender，回退只会丢结构。
    pass

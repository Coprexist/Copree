"""账本条目加投递道（第一步只写不读，行为不变）。

账本只有一根 seq，但条目不是同一种东西：有人说的话、有工具过程、有平台通知、有便签与
计划板。它们的共存规则不同——能不能合并、活多久、压缩时怎么处理。这些规则现在散在四处
按 kind 白名单判断（NEVER_COMPRESSIBLE / drop_on_unlock / last_of / proxy_judge 只看
kind="message"），加一个 kind 就要回来想一遍它属于哪类。

delivery_lane 是这些判断共用的那一层归类：kind 是多（事实，这条是什么），lane 是少（策略，
按什么规则与人共存）。本步只落列与回填，读路径不动——第二步才把四处判断切到 lane。

Revision ID: 0151
Revises: 0150
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0151"
down_revision: Union[str, None] = "0150"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 与 app/utils/pure/history.LANE_OF_KIND 同一份映射的**冻结快照**：
# 迁移不能 import 应用代码——历史版本的应用可能已经改过映射，而这条迁移要永远回放出
# 当时的口径。以后新增 kind 只改应用层映射，不再回头改这条迁移。
LANE_OF_KIND = {
    "message": "message",
    "gap": "message",
    "suggestion": "message",
    "summary": "message",
    "tool": "tool",
    "thinking": "tool",
    "note": "note",
    "memory": "note",
    "experience": "note",
    "handoff": "note",
    "notice": "notice",
    "plan": "plan",
}


def upgrade() -> None:
    op.add_column(
        "agent_history_entries",
        sa.Column(
            "delivery_lane", sa.String(length=24), nullable=False,
            server_default="message",
            comment="投递道：message/notice/note/plan/tool。由 kind 推导",
        ),
    )
    # 老行按 kind 回填一次。映射到 message 的不必 UPDATE：默认值已经是它。
    # lane / kind 都是本文件里的常量，拼进 SQL 没有注入面。
    for kind, lane in LANE_OF_KIND.items():
        if lane == "message":
            continue
        op.execute(
            f"UPDATE agent_history_entries SET delivery_lane = '{lane}' "
            f"WHERE kind = '{kind}'"
        )


def downgrade() -> None:
    op.drop_column("agent_history_entries", "delivery_lane")

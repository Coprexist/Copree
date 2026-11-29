"""后台任务表
工具超时后由系统接管继续跑（auto），或 AI 自己提交后台（submit）；
auto 每 AI 同时最多 3 个，第 4 个把最早的挤出去（见 app/models/background_task.py）。

Revision ID: 0139
Revises: 0138
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0139"
down_revision: Union[str, None] = "0138"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 与模型层的 json_column() 同一口径：PG 上是 JSONB，别的方言退化成 JSON
JSON_TYPE = sa.JSON().with_variant(JSONB, "postgresql")

# 删除语义的冻结快照：与 app/models/fk_policy.py 同源（规矩见 fk_policy.py 文件头）。
CASCADE = "CASCADE"
SET_NULL = "SET NULL"

FROZEN_POLICY: dict[tuple[str, str], str] = {
    # ── AI 的从属数据 ───────────────────────────────────────────────
    ("agent_alarms", "agent_id"): CASCADE,
    ("agent_attention", "agent_id"): CASCADE,
    ("agent_collaborators", "agent_id"): CASCADE,
    ("agent_collaborators", "user_id"): CASCADE,
    ("agent_config_history", "agent_id"): CASCADE,
    ("agent_configs", "agent_id"): CASCADE,
    ("agent_creation_drafts", "user_id"): CASCADE,
    ("agent_emoji_packs", "agent_id"): CASCADE,
    ("agent_history_entries", "agent_id"): CASCADE,
    ("agent_history_seq", "agent_id"): CASCADE,
    ("agent_knowledge", "agent_id"): CASCADE,
    ("agent_skill_relations", "agent_id"): CASCADE,
    ("agent_skills", "agent_id"): CASCADE,
    ("agent_state_chain", "agent_id"): CASCADE,
    ("agent_state_chain_node", "agent_id"): CASCADE,
    ("agent_state_stack", "agent_id"): CASCADE,
    ("agent_triggers", "agent_id"): CASCADE,
    ("agent_user_configs", "agent_id"): CASCADE,
    ("agent_user_configs", "user_id"): CASCADE,
    ("agent_voice_configs", "agent_id"): CASCADE,
    ("agent_workspace", "agent_id"): CASCADE,
    ("background_tasks", "agent_id"): CASCADE,
    ("channel_conversation_usage", "agent_id"): CASCADE,
    ("channel_token_policy", "agent_id"): CASCADE,
    ("context_segments", "agent_id"): CASCADE,  # 压缩原文的短期缓存，AI 删了就该一起没
    ("member_silences", "agent_id"): CASCADE,
    ("opencli_agent_whitelist", "agent_id"): CASCADE,
    ("pending_messages", "agent_id"): CASCADE,
    ("personality_anchors", "agent_id"): CASCADE,
    ("proxy_judgements", "agent_id"): CASCADE,
    ("structured_records", "agent_id"): CASCADE,
    ("unread_summary_cache", "agent_id"): CASCADE,
    ("vector_acceleration_requests", "requester_id"): CASCADE,  # 短期加速请求，不是账
    ("world_agents", "agent_id"): CASCADE,

    # ── AI 本体与影子账号 ───────────────────────────────────────────
    ("agents", "owner_id"): CASCADE,
    ("agents", "user_id"): SET_NULL,  # 影子账号：删账号不静默删 AI，见文件头约定 1

    # ── 用户的从属数据 ──────────────────────────────────────────────
    ("chat_imports", "agent_id"): CASCADE,      # 导入记账：AI 没了，这批记账也就没有主体
    ("chat_imports", "creator_user_id"): CASCADE,
    ("dm_messages", "sender_id"): CASCADE,  # 与 dm_sessions 的级联同向
    ("dm_sessions", "user1_id"): CASCADE,
    ("dm_sessions", "user2_id"): CASCADE,
    ("group_invitations", "invitee_id"): CASCADE,
    ("group_invitations", "inviter_id"): CASCADE,
    ("group_join_requests", "user_id"): CASCADE,
    ("redemption_records", "user_id"): CASCADE,
    ("rough_memories", "user_id"): CASCADE,
    ("study_records", "user_id"): CASCADE,
    ("study_settings", "user_id"): CASCADE,
    ("user_api_assignments", "user_id"): CASCADE,
    ("user_api_profiles", "user_id"): CASCADE,
    ("user_api_providers", "user_id"): CASCADE,
    ("user_api_scenario_off", "user_id"): CASCADE,
    ("user_api_scenario_routes", "user_id"): CASCADE,
    ("user_api_scenario_status", "user_id"): CASCADE,
    ("user_dm_preferences", "user_id"): CASCADE,
    ("user_group_preferences", "user_id"): CASCADE,
    ("user_plugin_prefs", "user_id"): CASCADE,
    ("user_remarks", "owner_id"): CASCADE,
    ("user_remarks", "target_user_id"): CASCADE,
    ("worlds", "owner_id"): CASCADE,

    # ── 必须是事实的记录：主体没了也要留 ────────────────────────────
    ("ai_conversation_logs", "agent_id"): SET_NULL,
    ("ai_conversation_logs", "user_id"): CASCADE,  # 见文件头约定 2
    ("api_usage_log", "agent_id"): SET_NULL,
    ("api_usage_log", "user_id"): SET_NULL,
    ("conversation_log_config", "updated_by"): SET_NULL,
    ("external_identities", "bound_user_id"): SET_NULL,
    ("external_identities", "user_id"): SET_NULL,
    ("group_invitations", "approved_by"): SET_NULL,
    ("group_join_requests", "resolver_id"): SET_NULL,
    ("opencli_command_whitelist", "created_by"): SET_NULL,
    ("opencli_config", "updated_by"): SET_NULL,
    ("opencli_usage_log", "agent_id"): SET_NULL,
    ("redemption_codes", "created_by"): SET_NULL,
    ("redemption_codes", "used_by"): SET_NULL,
    ("system_settings", "updated_by"): SET_NULL,
    ("world_market_items", "author_id"): SET_NULL,  # 删号不连带下架作品（author_name 已冗余）
}


def upgrade() -> None:
    op.create_table(
        "background_tasks",
        sa.Column("id", sa.String(40), nullable=False),
        sa.Column("agent_id", sa.Integer(), nullable=False),
        sa.Column("tool_name", sa.String(64), nullable=False),
        sa.Column("origin", sa.String(8), server_default="auto", nullable=False),
        sa.Column("status", sa.String(12), server_default="running", nullable=False),
        sa.Column("kept", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("arguments", JSON_TYPE, nullable=True),
        sa.Column("result", JSON_TYPE, nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("context_ref", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bg_tasks_slots", "background_tasks", ["agent_id", "origin", "status"])
    op.create_index("ix_bg_tasks_created", "background_tasks", ["agent_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_bg_tasks_created", table_name="background_tasks")
    op.drop_index("ix_bg_tasks_slots", table_name="background_tasks")
    op.drop_table("background_tasks")

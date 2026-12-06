"""外部 AI 接入点：把 AI 的工具面接到用户自己的运行时上。

一张表就够：一行 = 一次授权（哪个 AI、作用哪个群、令牌哈希、是否已撤销）。
令牌明文不落库，因为「能查回明文」的令牌等于所有人的令牌——库一泄露全线失守；
需要重发就撤销旧的、发新的。

Revision ID: 0144
Revises: 0143
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0144"
down_revision: Union[str, None] = "0143"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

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
    ("agent_endpoints", "agent_id"): CASCADE,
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
    ("import_sessions", "user_id"): CASCADE,    # 预览落下的统一结构：归属人没了就没必要留着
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
    ("agent_endpoints", "created_by"): SET_NULL,  # 授权是谁发的：人没了，授权这件事仍是事实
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
        "agent_endpoints",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("agent_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False,
                  server_default="", comment="用户给这个运行时起的名字"),
        sa.Column("token_hash", sa.String(length=64), nullable=False,
                  comment="sha256(明文令牌) 的十六进制"),
        sa.Column("token_prefix", sa.String(length=16), nullable=False,
                  server_default="", comment="明文前几位，列表里用来辨认是哪一把"),
        sa.Column("scope_group_id", sa.Integer(), nullable=True,
                  comment="作用群；NULL = 没有群上下文"),
        sa.Column("tool_scope", sa.String(length=10), nullable=False,
                  server_default="all", comment="工具集范围：all|minimal|none"),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True,
                  comment="最后一次成功认证的时间（节流写）"),
        sa.Column("revoked_at", sa.DateTime(), nullable=True,
                  comment="撤销时间；非空即永久失效"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scope_group_id"], ["groups.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_agent_endpoint_token"),
    )
    op.create_index("ix_agent_endpoint_agent", "agent_endpoints", ["agent_id"])


def downgrade() -> None:
    op.drop_index("ix_agent_endpoint_agent", table_name="agent_endpoints")
    op.drop_table("agent_endpoints")

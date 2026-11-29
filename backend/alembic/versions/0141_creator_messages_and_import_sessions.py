"""创建助手会话表 + 导入预览表，并把旧快照日志搬进新表

三件事，都是「创建助手要像群视界机器人那样自己存会话」的落地：

1. `agent_creation_messages`（一行一条，照抄 world_chat_messages）：旧路径把整段请求体
   塞进 ai_conversation_logs，下一轮再重拼滑窗，前缀每轮都变、缓存永远命中不了。
   新表让上下文 = 旧消息原样 + 本轮新增，只增不减。
2. `import_sessions`：聊天记录导入的预览结果落库（统一结构 transcript + 统计），
   apply 时只传 import_id，不再每次搬几 MB 的 JSON。
3. `agent_creation_drafts` 补三列：import_id（挂导入资料）、summary 与 summary_boundary_id
   （压缩状态，对应群世界的 chat_summaries / chat_summary_bounds）。

**老数据要搬**：草稿列表是真实用户的「继续上一次的创建」，日志里是他们之前聊过的内容。
每个草稿取最新那条 creator 日志（整段快照就是最完整的），拆成消息行；system 跳过
（每轮重算的表单快照，不是对话），没有回复的 tool_call 丢弃（悬空配对会让下一次请求 400）。
迁移幂等：该草稿在新表里已有行就跳过。搬完不删 ai_conversation_logs 里的旧行
（回滚余地），但新路径不再写它 —— 那是日志，不是上下文。

Revision ID: 0141
Revises: 0140
"""
import json
import logging
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# 与模型层 json_column() 同一口径：PG 上是 JSONB，别的方言退化成 JSON
JSON_TYPE = sa.JSON().with_variant(JSONB(astext_type=sa.Text()), "postgresql")

logger = logging.getLogger(__name__)

revision: str = "0141"
down_revision: Union[str, None] = "0140"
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


def _json(value):
    """JSONB 列在 PG 上是列表/字典，在 SQLite 上是字符串——两种都要能拆。"""
    if isinstance(value, (list, dict)):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="replace")
    if isinstance(value, str) and value.strip():
        try:
            return json.loads(value)
        except ValueError:
            return None
    return None


def _split_snapshot(messages) -> list[dict]:
    """把旧的一整段请求体拆成消息行：system 跳过，tool 只跟在有回复的调用后面。

    assistant 那一行先落、tool 行按 tool_calls 顺序紧随其后——新上下文靠「assistant 行 +
    紧跟的 tool 行」重建 assistant.tool_calls + tool 配对，顺序错了就配不上。

    空对话、只有工具没有正文、调用没有回复、悬空 tool 回复这几种脏数据都只跳过、
    不抛异常：迁移要在生产数据上跑，一条坏记录不该让整次升级失败。
    """
    rows: list[dict] = []
    if not isinstance(messages, list):
        return rows
    i = 0
    while i < len(messages):
        m = messages[i]
        i += 1
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if role in ("system", None):
            continue
        if role == "user":
            rows.append({"role": "user", "content": str(m.get("content") or "")})
            continue
        if role == "tool":
            # 悬空的工具结果（前面的 assistant 没带这个调用，或已经消费过）：丢掉，
            # 否则重建出来的历史是「没有主语的 tool 消息」，下一次请求直接 400
            continue
        if role != "assistant":
            continue
        content = str(m.get("content") or "")
        raw_calls = m.get("tool_calls")
        calls = raw_calls if isinstance(raw_calls, list) else []
        replies: dict[str, dict] = {}
        while i < len(messages):
            nxt = messages[i]
            if not isinstance(nxt, dict) or nxt.get("role") != "tool":
                break
            replies[str(nxt.get("tool_call_id") or "")] = nxt
            i += 1
        # 先把「真的有回复」的调用筛出来：只剩空 assistant 行的话没有信息，别落
        paired = []
        for call in calls:
            if not isinstance(call, dict):
                continue
            cid = str(call.get("id") or "")
            reply = replies.get(cid)
            if reply is None:
                continue    # 没有回复的调用：整条丢掉，别留悬空 tool_call_id
            paired.append((cid, call, reply))
        if not content.strip() and not paired:
            continue
        rows.append({"role": "assistant", "content": content})
        for cid, call, reply in paired:
            fn = call.get("function") or {}
            rows.append({
                "role": "tool",
                "content": str(reply.get("content") or ""),
                "tool_id": cid,
                "tool_name": str(fn.get("name") or "")[:64] or None,
                # 重放 assistant.tool_calls 要用 arguments；旧快照里它就是字符串
                "tool_detail": str(fn.get("arguments") or "{}"),
            })
    return rows


def _migrate_old_creator_logs(bind) -> int:
    """把旧快照日志拆进新表，返回写入条数；**幂等**：该草稿在新表里已有行就跳过。

    幂等判据用「有没有行」而不是另立一张迁移标记表：重复执行（回滚后重升、分叉环境
    合流）时最坏结果是某张草稿的旧消息没搬全——但那需要「上次迁移只写完一半且事务已提交」，
    而 PG 上 alembic 整个 upgrade 是一个事务，中途失败会整体回滚。真出现这种残局，
    日志里能看到的 moved 计数与草稿数对不上，可人工补。
    """
    drafts = bind.execute(sa.text(
        "SELECT id FROM agent_creation_drafts WHERE status IS NULL OR status <> 'deleted' ORDER BY id"
    )).fetchall()
    moved = 0
    for (draft_id,) in drafts:
        already = bind.execute(sa.text(
            "SELECT 1 FROM agent_creation_messages WHERE draft_id = :d LIMIT 1"
        ), {"d": draft_id}).first()
        if already:
            continue
        log = bind.execute(sa.text(
            "SELECT messages, created_at FROM ai_conversation_logs "
            "WHERE conversation_type = 'creator' AND session_id = :sid "
            "ORDER BY created_at DESC NULLS LAST, id DESC LIMIT 1"
        ), {"sid": str(draft_id)}).first()
        if log is None:
            continue
        messages = _json(log[0])
        if not isinstance(messages, list):
            continue
        for row in _split_snapshot(messages):
            bind.execute(sa.text(
                "INSERT INTO agent_creation_messages "
                "(draft_id, role, content, reasoning, tool_id, tool_name, tool_detail, is_error, created_at) "
                "VALUES (:draft_id, :role, :content, NULL, :tool_id, :tool_name, :tool_detail, :is_error, :created_at)"
            ), {"draft_id": draft_id, "created_at": log[1], "is_error": False,
                "tool_id": None, "tool_name": None, "tool_detail": None, **row})
            moved += 1
    return moved


def upgrade() -> None:
    op.create_table(
        "import_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False, comment="归属人"),
        sa.Column("platform", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("title", sa.String(length=200), nullable=True, comment="这段对话的标题"),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("parser", sa.String(length=64), nullable=False, server_default="unknown"),
        sa.Column("parser_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("transcript", JSON_TYPE, nullable=False, comment="统一结构（schema.Transcript 的 JSON）"),
        sa.Column("stats", JSON_TYPE, nullable=True, comment="预览时算好的统计"),
        sa.Column("promoted_at", sa.DateTime(), nullable=True, comment="已落进 AI 历史的时间（NULL=预览）"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_import_sessions_user_id", "import_sessions", ["user_id"])
    op.create_index("ix_import_sessions_user_created", "import_sessions", ["user_id", "created_at"])

    # batch 是为了 SQLite：那边 ALTER TABLE 加不了外键，batch 会重建表；PG 上是原地 ALTER
    with op.batch_alter_table("agent_creation_drafts") as batch:
        batch.add_column(sa.Column(
            "import_id", sa.Integer(), nullable=True,
            comment="挂在这张草稿上的导入资料（import_sessions.id）"))
        batch.add_column(sa.Column(
            "summary", sa.Text(), nullable=True, comment="会话摘要（compact 产物）"))
        batch.add_column(sa.Column(
            "summary_boundary_id", sa.Integer(), nullable=True,
            comment="最后一条已压缩进 summary 的消息 id；之后的全部原样进上下文"))
        batch.create_foreign_key(
            "agent_creation_drafts_import_id_fkey", "import_sessions",
            ["import_id"], ["id"], ondelete="SET NULL")

    op.create_table(
        "agent_creation_messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("draft_id", sa.Integer(), nullable=False, comment="所属草稿"),
        sa.Column("role", sa.String(length=10), nullable=False, comment="user | assistant | tool | note"),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("reasoning", sa.Text(), nullable=True, comment="思考过程（展示用，不进上下文）"),
        sa.Column("tool_id", sa.String(length=64), nullable=True, comment="tool_call id"),
        sa.Column("tool_name", sa.String(length=64), nullable=True),
        sa.Column("tool_detail", sa.Text(), nullable=True, comment="工具参数 JSON（重放 arguments）"),
        sa.Column("is_error", sa.Boolean(), nullable=True, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(["draft_id"], ["agent_creation_drafts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_creation_messages_draft", "agent_creation_messages", ["draft_id", "id"])

    # 老数据搬迁（幂等，见 _migrate_old_creator_logs）
    moved = _migrate_old_creator_logs(op.get_bind())
    logger.info(f"创建助手旧会话迁移：写入 {moved} 条消息（旧日志保留不删，作为回滚余地）")


def downgrade() -> None:
    """回滚只删新结构，不还原数据。

    旧快照日志（ai_conversation_logs 的 creator 行）在整个升级里**一条没删**——回滚到上一版
    代码后，旧路径仍能从那些行拼出会话；新表里的消息只是新架构的副本。所以这里丢掉
    agent_creation_messages 不会造成不可恢复的丢失。
    """
    op.drop_index("ix_agent_creation_messages_draft", table_name="agent_creation_messages")
    op.drop_table("agent_creation_messages")
    with op.batch_alter_table("agent_creation_drafts") as batch:
        batch.drop_constraint("agent_creation_drafts_import_id_fkey", type_="foreignkey")
        batch.drop_column("summary_boundary_id")
        batch.drop_column("summary")
        batch.drop_column("import_id")
    op.drop_index("ix_import_sessions_user_created", table_name="import_sessions")
    op.drop_index("ix_import_sessions_user_id", table_name="import_sessions")
    op.drop_table("import_sessions")

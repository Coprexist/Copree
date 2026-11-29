"""创建 AI 的草稿 —— 辅助填写助手的一侧会话。

一次「创建」拆成两半，各自用现成设施：
- 表单快照与状态：本表（form 就是前端 AgentForm 的原样 JSON，camelCase，不做字段翻译）
- 会话消息：agent_creation_messages（一行一条，照抄群视界机器人的 world_chat_messages）
- 压缩状态：本表的 summary + summary_boundary_id（对应群世界的 chat_summaries / chat_summary_bounds）

为什么不再往 ai_conversation_logs 写整段快照：那是「日志」，语义是事后排查；创建助手的
会话是**上下文**，每轮都要从它拼出请求体。日志上一轮存整段、下一轮再重拼滑窗，前缀每轮
都在变，prompt 缓存永远命中不了（与 docs/dev/conversation_history.md 的结论一致）。
"""
from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text, func,
)

from app.database import Base
from app.db_providers import json_column


class AgentCreationDraft(Base):
    """一次创建 AI 的进行中会话（表单 + 压缩状态；消息在 agent_creation_messages）"""

    __tablename__ = "agent_creation_drafts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True, comment="创建者")
    title = Column(String(100), default="", nullable=False, comment="草稿名（取首句描述，列表展示用）")
    form = Column(json_column(), default=dict, nullable=False, comment="创建表单快照（前端 AgentForm 原样，camelCase）")
    preset = Column(String(30), nullable=True, comment="档位 key（chat|immersive|digital_life）")
    sub = Column(String(40), nullable=True, comment="子档 id（唯一来源见 frontend/src/components/agent-create/presets.ts）")
    status = Column(String(16), default="open", nullable=False, comment="open=未完成 | created=已建号 | abandoned=已放弃")
    agent_id = Column(Integer, nullable=True, comment="建成后的 AI id（status=created 时）")
    # 从聊天记录导入的起点：用户在预览里确认的那一份统一结构（import_sessions）。
    # 只存 id，正文不进对话——助手要细节时用 search_import 工具按需检索。
    import_id = Column(
        Integer, ForeignKey("import_sessions.id", ondelete="SET NULL"), nullable=True,
        comment="挂在这张草稿上的导入资料（import_sessions.id）",
    )
    # 压缩状态（对应群世界 world.config.chat_summaries / chat_summary_bounds）：
    # summary 是摘要正文，summary_boundary_id 是「摘要已覆盖到的最后一条消息 id」。
    # 下一轮从 boundary 之后**全部**带上（不是滑窗）——只增不减，前缀才能命中缓存。
    summary = Column(Text, nullable=True, comment="会话摘要（compact 产物）")
    summary_boundary_id = Column(
        Integer, nullable=True,
        comment="最后一条已压缩进 summary 的消息 id；之后的全部原样进上下文",
    )
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_agent_creation_drafts_user_status", "user_id", "status", "updated_at"),
    )


class AgentCreationMessage(Base):
    """创建助手的一条会话消息（一行一条，照抄 world_chat_messages 的形状）。

    角色语义（和群视界不完全一样，因为创建助手要把工具结果重放进上下文）：
    - user      用户说的话
    - assistant 填写助手的正文；带工具调用时，它的 tool_calls 由紧随其后的 tool 行拼出来
    - tool      一次工具结果（tool_id 与 assistant 的 tool_call id 配对）
    - note      平台记录（表单变更等）；进上下文时投影成 system，给用户看时跳过

    reasoning 只给页面显示，**不进上下文**——与群世界一致：思考重放既贵又会带偏下一轮。
    tool_detail 存工具参数的 JSON 原文：重放 assistant.tool_calls 时 function.arguments 要用它，
    只靠工具名与结果拼不出合法的历史请求。
    """

    __tablename__ = "agent_creation_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    draft_id = Column(
        Integer, ForeignKey("agent_creation_drafts.id", ondelete="CASCADE"),
        nullable=False, comment="所属草稿",
    )
    role = Column(String(10), nullable=False, comment="user | assistant | tool | note")
    content = Column(Text, nullable=False, default="", comment="正文（assistant 只有工具调用时为空串）")
    reasoning = Column(Text, nullable=True, comment="填写助手的思考过程（展示用，不进上下文）")
    tool_id = Column(String(64), nullable=True, comment="tool_call id（assistant.tool_calls 与 tool 回复的配对键）")
    tool_name = Column(String(64), nullable=True, comment="工具名（role=tool）")
    tool_detail = Column(Text, nullable=True, comment="工具参数 JSON（重放 function.arguments；也给卡片展开）")
    is_error = Column(Boolean, nullable=True, default=False, comment="工具执行失败标记（刷新后保持红色）")
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        # 读历史永远是「某张草稿按 id 正序」这一个形状
        Index("ix_agent_creation_messages_draft", "draft_id", "id"),
    )

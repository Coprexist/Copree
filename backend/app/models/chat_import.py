"""
一次「从聊天记录导入」的记账。

为什么单独一张表：导入的消息混在 DM 历史里，光看消息分不出「哪一批」——
要能整批撤销、要在会话里标一句「这段来自导入」、要统计「多少个附件没有原文件」，
都得有一个批次锚点。表里只存来源与统计，正文永远只在 messages 里（单一来源）。
"""
from sqlalchemy import (
    Column, DateTime, ForeignKey, Integer, String, Text, func, Index,
)
from app.database import Base
from app.db_providers import json_column


class ChatImport(Base):
    __tablename__ = "chat_imports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    agent_id = Column(Integer, ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    creator_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    session_id = Column(
        String(64), ForeignKey("dm_sessions.session_id", ondelete="CASCADE"), nullable=False
    )

    platform = Column(String(32), nullable=False, default="unknown")
    parser = Column(String(64), nullable=False, default="unknown")
    parser_version = Column(Integer, nullable=False, default=1)
    source_url = Column(Text, nullable=True)
    title = Column(String(200), nullable=True)

    message_count = Column(Integer, nullable=False, default=0)
    attachment_count = Column(Integer, nullable=False, default=0)
    missing_attachment_count = Column(Integer, nullable=False, default=0)
    first_at = Column(DateTime, nullable=True)
    last_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_chat_imports_agent", "agent_id"),
        Index("ix_chat_imports_session", "session_id"),
    )

class ImportSession(Base):
    """一次「导入预览」落下的统一结构 —— 预览即落库，正文不再随请求搬运。

    为什么单独一张表而不是塞进 chat_imports：chat_imports 记的是「已经写进 DM 历史的那一批」
    （agent 已存在）；预览发生在 AI 创建**之前**，而且要在创建助手里被 search_import 检索。
    两者的生命周期也不同：预览 24 小时内没被草稿关联就该清掉，chat_imports 是审计记录。

    正文（transcript）只在需要时读：创建助手 system 里只放摘要与统计，细节走 search_import。
    TTL 清理规则见 services/chat_import/import_sessions.cleanup_stale（resolve 时惰性扫）。
    """

    __tablename__ = "import_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True,
        comment="归属人：只有本人能挂到自己的草稿上、只有本人能检索",
    )
    platform = Column(String(32), nullable=False, default="unknown")
    title = Column(String(200), nullable=True, comment="这段对话的标题（会话选择器里显示的那个）")
    source_url = Column(Text, nullable=True)
    parser = Column(String(64), nullable=False, default="unknown")
    parser_version = Column(Integer, nullable=False, default=1)
    transcript = Column(json_column(), nullable=False, comment="统一结构（schema.Transcript 的 JSON）")
    stats = Column(json_column(), nullable=True, comment="预览时算好的统计（条数/时间跨度/附件缺失）")
    # 「转正」：apply 成功把这段对话写进 AI 私信后打上时间。转正的不再参与 TTL 清理。
    promoted_at = Column(DateTime, nullable=True, comment="已落进 AI 历史的时间（NULL=还只是预览）")
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_import_sessions_user_created", "user_id", "created_at"),
    )

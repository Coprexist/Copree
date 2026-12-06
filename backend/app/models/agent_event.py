"""
外驻事件流 —— 平台侧「有什么事等它来取」的唯一账本。

一行 = 一个已经发生的事件（一条新消息、一个到期的闹钟）。只存**指针与最少可读内容**：
正文仍在消息表里，外驻要细节就用工具自己取。

游标**不存在平台上**：每次取事件由运行时传 after，平台只返回比它新的一批与 next_cursor。
平台因此不需要记住「它读到哪了」——运行时崩溃重启后从自己存的游标续上（规范 D3：
平台只负责续传，不替运行时记进度）。这也让「多个运行时绑同一个 AI」不需要额外协调。
"""
from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)

from app.database import Base
from app.db_providers import json_column


class AgentEvent(Base):
    """一个待取事件。取走后不删：留作审计与重连补读的依据。"""

    __tablename__ = "agent_events"

    # 全局单调：游标就是它。用 BigInteger，别用 int——一条消息一行，几年就过 21 亿
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    agent_id = Column(Integer, ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    # 事件种类：message / dm / alarm / resume / trigger（先只用前两种，见 events.py）
    kind = Column(String(24), nullable=False)
    # 指针 + 最少可读内容：{group_id, message_id, sender_id, sender_name, content, ...}
    payload = Column(json_column(), nullable=False, default=dict)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        # 取事件只有一条查询：agent 的、比 after 新的一批，按 id 升序
        Index("ix_agent_events_agent_id_id", "agent_id", "id"),
    )

"""后台任务：工具超时后由系统接管继续跑，结果回来再交给 AI

为什么要有这张表：工具超时不是「失败」，只是「本轮不再等」。以前超时直接 cancel，
外部服务晚到的结果无人接收（生图、语音合成、长爬取都会白跑一次）。

两种来源（origin），规则不同——这是本表最要紧的一条契约：
- auto：系统发现工具超时、替它转的后台任务。同一个 AI 同时最多
  MAX_AUTO_PER_AGENT 个，第 N+1 个把最早的挤出去（evicted）。
- submit：AI 自己声明要后台跑的（工具 background = True），不占 auto 的槽位，
  也不会被 FIFO 挤掉。

kept 是 AI 显式「保留」：被保留的 auto 任务升格成它自己的任务（origin 改成 submit），
从此不参与淘汰。提示语就长在工具结果里，不需要 AI 记规则。

状态机（只有一个方向，终态不再变）：
  running → succeeded | failed | evicted | interrupted
  - evicted：被第 4 个 auto 任务挤掉（协程已取消，结果丢弃）
  - interrupted：进程重启，任务无法续跑（语音这类不重放，避免重复发送）
"""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text, func

from app.db_providers import json_column
from app.database import Base

# 对外暴露的任务 id："bg_" + 8 位十六进制：短、可读、不暴露自增号
TASK_ID_PREFIX = "bg_"

ORIGIN_AUTO = "auto"
ORIGIN_SUBMIT = "submit"
ORIGINS = (ORIGIN_AUTO, ORIGIN_SUBMIT)

STATUS_RUNNING = "running"
STATUS_SUCCEEDED = "succeeded"
STATUS_FAILED = "failed"
STATUS_EVICTED = "evicted"
STATUS_INTERRUPTED = "interrupted"
TERMINAL_STATUSES = (STATUS_SUCCEEDED, STATUS_FAILED, STATUS_EVICTED, STATUS_INTERRUPTED)


class BackgroundTask(Base):
    __tablename__ = "background_tasks"

    id = Column(String(40), primary_key=True)
    agent_id = Column(Integer, ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    tool_name = Column(String(64), nullable=False)
    origin = Column(String(8), nullable=False, default=ORIGIN_AUTO)
    status = Column(String(12), nullable=False, default=STATUS_RUNNING)
    # AI 选择保留（升格）后不再参与 auto 的槽位与 FIFO
    kept = Column(Boolean, nullable=False, default=False)
    arguments = Column(json_column(), nullable=True)
    result = Column(json_column(), nullable=True)
    error = Column(Text, nullable=True)
    # 发起时的会话键：完成后知道该把结果送回到哪个会话（群 / 私信 / 世界）
    context_ref = Column(String(64), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    finished_at = Column(DateTime, nullable=True)

    __table_args__ = (
        # 槽位统计与 FIFO 淘汰都按 (agent, origin, status) 走
        Index("ix_bg_tasks_slots", "agent_id", "origin", "status"),
        Index("ix_bg_tasks_created", "agent_id", "created_at"),
    )

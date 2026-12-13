"""
AI 对话日志模型
存储 AI 每次 LLM 完整对话，供管理员和授权用户查看
"""
from sqlalchemy import (
    Column, Integer, String, Boolean, Text, DateTime, ForeignKey, func,
)
from app.db_providers import json_column
from app.database import Base


class ConversationLogConfig(Base):
    """对话日志全局配置（单行表，id=1）"""
    __tablename__ = "conversation_log_config"

    id = Column(Integer, primary_key=True, default=1)
    # 活跃状态（3 天内动过的那段会话）保留多少条
    max_conversation_logs = Column(Integer, default=20)
    # 保留策略的其余旋钮：**NULL = 用代码默认**（默认只留在 utils/pure/conversation_log 一处，
    # 与下面的压缩系数同款约定——管理员改过的才落库）
    idle_keep = Column(Integer, nullable=True)   # 沉寂状态留几条
    aged_keep = Column(Integer, nullable=True)   # 老旧状态留几条
    idle_days = Column(Integer, nullable=True)   # 多少天没动算沉寂
    aged_days = Column(Integer, nullable=True)   # 多少天没动算老旧
    # 新用户的默认保留数
    default_user_conversation_logs = Column(Integer, default=20)
    # 全局默认：用户是否可以查看 AI 对话日志
    default_user_log_access = Column(Boolean, default=False)
    # 全局默认：新创建的 AI 是否默认开启延迟回复功能
    default_delay_reply_enabled = Column(Boolean, default=False)
    # 上下文压缩阈值（占上下文窗口百分比，0.0-1.0，默认 0.60）
    compression_threshold = Column(Integer, default=60)  # 存整数 0-100，前端友好
    # 下面两列是「系数旋钮」，可空：**NULL = 用代码默认**（冷阈值系数 1/e、压后目标 20%）
    # 默认值只留在常量里一处，管理员改过的才落库 —— 免得同一个默认值抄两遍
    idle_threshold_percent = Column(Integer, nullable=True)   # T_idle 插值系数（1-99）
    compress_target_percent = Column(Integer, nullable=True)  # T_post = T_hot × 这个比例（1-99）
    # 冷路径的第二道门槛：自上次压缩以来的**增量**（token，绝对值；NULL = 用代码默认 10K）。
    # 它与上面两个是同一族旋钮，但量纲不同——那两个是比例，这个是 token 数量。
    compact_increment_tokens = Column(Integer, nullable=True)

    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class ConversationLog(Base):
    """AI 单次完整对话记录"""
    __tablename__ = "ai_conversation_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    agent_id = Column(Integer, ForeignKey("agents.id", ondelete="SET NULL"), nullable=True, index=True, comment="普通 AI 记录；世界 AI 用量为空（记账走 user_id）")
    # 世界 AI 用量记账：不建占位 agent，直接记 user_id（世界主人）；普通 AI 记录此列为空
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True, comment="记账人（世界 AI 用量 = 世界主人）")
    # 对话发生的上下文：群聊或私信
    group_id = Column(Integer, ForeignKey("groups.id"), nullable=True)
    session_id = Column(String(50), nullable=True)  # DM session_id
    # group | dm | alarm | world_event | world | friend_request | creator
    # 32 而不是 10：world_event(11) / friend_request(13) 都栽在这列上——超长时 Postgres 直接
    # 报错，错误只落进日志，AI 那一轮的账本就静默丢了（见迁移 0098）
    conversation_type = Column(String(32), nullable=False, default="group")

    # 完整的 messages 数组（JSONB）
    messages = Column(json_column(), nullable=False)
    # 统计信息
    message_count = Column(Integer, default=0)  # messages 数组长度
    token_usage = Column(json_column(), nullable=True)  # {prompt_tokens, completion_tokens, total_tokens}
    # 本轮是否真的产出了对用户可见的东西（发出了消息）。只调了工具、一句话没发出去的轮次
    # 在监控里必须显示为「无输出」——不然截断/空转的轮次和正常回复长得一样
    has_output = Column(Boolean, default=False)
    # 使用的模型
    model = Column(String(50), nullable=True)
    # 是否启用了深度推理
    thinking_enabled = Column(Boolean, default=False)

    # 这轮是在哪段状态下发出的：帧身份 `type|label`（state_key_of 算一次存下）。
    # 裁剪按它分桶（每段状态各留几条）、列表按它归堆；空串 = 那轮没注入状态摘要。
    state_key = Column(String(128), nullable=True, index=True)

    # 这行从哪来：call = 一次真的模型调用；switch = 离开一个状态帧时把那段落下来的一条。
    # 切换行不是调用（没有结局、不算 token、不花额度），列表与详情靠这一列区分。
    origin = Column(String(16), nullable=False, server_default="call", default="call",
                    comment="call = 一次模型调用；switch = 离开状态帧时落的那一段")

    # 本轮实际用的配置：{source, label, model, base_url}。写入方是请求时的同一个 Resolution
    # （与 API 页签的 stepper 同源），排障时不必再靠 model 猜走的是绑定还是池。
    api_meta = Column(json_column(), nullable=True)

    created_at = Column(DateTime, server_default=func.now(), index=True)

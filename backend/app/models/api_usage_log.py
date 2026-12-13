"""
API 用量日志模型
记录每次 LLM 调用的额度消耗，用于用户端展示和审计。
"""
from sqlalchemy import Column, Integer, String, Numeric, DateTime, ForeignKey, func
from app.database import Base


class ApiUsageLog(Base):
    """每次 LLM 调用扣除的额度记录"""
    __tablename__ = "api_usage_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, comment="哪个用户消耗的")
    agent_id = Column(Integer, ForeignKey("agents.id", ondelete="SET NULL"), nullable=True, comment="哪个 AI 产生的调用")
    pool_key_id = Column(Integer, ForeignKey("api_key_pool.id", ondelete="SET NULL"), nullable=True,
                         comment="使用的池 Key（NULL=用户自有 Key 或该 Key 已删除）")
    pool_profile_id = Column(Integer, ForeignKey("user_api_profiles.id", ondelete="SET NULL"), nullable=True,
                             comment="使用的池配置（user_api_profiles.id）；NULL = 用户自有 Key 或迁移前的旧记录")
    source = Column(String(20), nullable=False, default="user_key", comment="来源：user_key | pool_key")
    # 计量单位：文字按 token，通话按秒。两种口径同一张表，报表按 billing_unit 分组。
    billing_unit = Column(String(8), nullable=False, default="token", server_default="token",
                          comment="token（文字）| second（通话）")
    tokens_used = Column(Integer, nullable=False)
    billed_seconds = Column(Numeric(10, 2), nullable=True, comment="按秒结算时的会话时长（秒）")
    rate_per_minute = Column(Numeric(10, 4), nullable=True,
                             comment="结算时的费率（credit / 分钟），用于事后解释这笔扣费")
    profile_id = Column(Integer, ForeignKey("user_api_profiles.id", ondelete="SET NULL"),
                        nullable=True,
                        comment="本次使用的配置档；通话场景下是 AI 绑定的实时语音配置")
    credit_spent = Column(Numeric(6, 2), nullable=False, default=0)
    model = Column(String(50), nullable=True)
    created_at = Column(DateTime, server_default=func.now())

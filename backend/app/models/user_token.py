"""个人令牌 —— 以「用户」身份调用平台接口的凭证。

与外驻令牌（agent_endpoints）是两种身份：那一个代表「某只 AI 在外面跑」，
只作用于那一只 AI；这一个代表「这个人自己的脚本 / CI」，每次调用按路径里的
资源 id 校验归属（agents.owner_id = user_id），越权一律回 404。

令牌明文只在创建响应里出现一次，库里只存 sha256；scopes 是 JSON 数组，
列表原样给前端勾选用。
"""
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)

from app.database import Base
from app.db_providers import json_column


class UserToken(Base):
    """一把个人令牌。"""

    __tablename__ = "user_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(60), nullable=False, default="", comment="用户给这把令牌起的名字")

    token_hash = Column(String(64), nullable=False, comment="sha256(明文令牌) 的十六进制")
    token_prefix = Column(String(16), nullable=False, default="",
                          comment="明文前几位，列表里用来辨认是哪一把")

    scopes = Column(json_column(), nullable=False, default=list, comment="JSON 数组，见 scope 词表")
    expires_at = Column(DateTime, nullable=True, comment="NULL = 不过期")
    last_used_at = Column(DateTime, nullable=True,
                          comment="最后一次成功认证的时间（节流写）")
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    revoked_at = Column(DateTime, nullable=True, comment="撤销时间；非空即永久失效")

    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_user_token_hash"),
        Index("ix_user_tokens_user", "user_id", "revoked_at"),
    )

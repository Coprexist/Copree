"""旧池表（deprecated，只读）。

迁移 0154 之后，池与成员在 `api_pools` / `api_pool_members`：池只保存调度语义，
成员引用配置档（Key、地址、模型都在配置档 → 厂商）。本表的行由迁移搬过去后
不再写入，保留只读一个版本，供回滚与对账；`UserApiAssignment.pool_key_id` 同理。
"""
from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey, func
from app.database import Base
from app.db_providers import json_column


class ApiKeyPool(Base):
    """管理员管理的 API Key 池"""
    __tablename__ = "api_key_pool"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False, comment="管理员命名（如 DeepSeek 主号）")
    api_base_url = Column(Text, nullable=True, comment="API 地址，NULL=继承全局")
    api_key_encrypted = Column(Text, nullable=False, comment="Fernet 加密的 API Key")
    is_active = Column(Boolean, default=True, comment="管理员可禁用")
    priority = Column(Integer, default=0, comment="越高越优先分配")
    concurrent_limit = Column(Integer, nullable=True, comment="并发上限，NULL=按模型默认(pro=500,flash=2500)")
    provider_name = Column(String(100), nullable=True, comment="关联 provider_config[].name，NULL=使用第一个/默认供应商")
    # 「地址」和「能用哪些模型」是同一件事的两半：只有地址不知道名字清单，就会把别家的模型名
    # 发到这家（2026-10-19：grok-4.6 发进 DeepSeek 池，每轮 400，用户那边什么都看不到）
    models = Column(json_column(), nullable=True,
                    comment="待选模型 id 列表；NULL=按 provider_name/api_base_url 关联的供应商预设")
    default_model = Column(String(100), nullable=True,
                           comment="通道不认 AI 自选模型时用它；NULL=供应商预设的 chat_model")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class UserApiAssignment(Base):
    """用户→池 Key 绑定缓存（O(1) 查找，避免每次扫描全池）"""
    __tablename__ = "user_api_assignments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    pool_key_id = Column(Integer, ForeignKey("api_key_pool.id", ondelete="CASCADE"), nullable=True)
    # 迁移 0154 起绑定的是池（配置引用），不再绑定某一把 Key；旧列只读保留一个版本
    pool_id = Column(Integer, ForeignKey("api_pools.id", ondelete="SET NULL"), nullable=True,
                     comment="分到的池（api_pools.id）；NULL = 迁移前未分配")
    assigned_at = Column(DateTime, server_default=func.now())
    last_used_at = Column(DateTime, server_default=func.now())

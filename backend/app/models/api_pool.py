"""配置池：池只保存调度语义，成员引用一条配置档。

为什么池里不存 Key：

- Key、地址、模型清单属于「怎么请求」，只有一处（配置档 → 厂商）。池里再存一份，
  两份就会漂移，而且「裸 Key」会成为一种可以绕过配置直接使用的实体。
- 平台池的成员是 `user_id = 0` 的平台厂商与配置档；个人配置也可以加入池，形状相同。
- 池带 `kind`（llm / voice）：成员只装同一类配置，否则「分到哪个池」对不上是 LLM 还是语音。

旧表 `api_key_pool` 在迁移 0154 之后只读保留，不再写入。
"""
from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func,
)

from app.database import Base


class ApiPool(Base):
    """一个配置池：决定「哪些配置可以被分给谁、按什么优先级试」。"""

    __tablename__ = "api_pools"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False, comment="池名，如「默认池」")
    kind = Column(String(16), nullable=False, default="llm", server_default="llm",
                  comment="llm | voice：成员只能装同一类配置")
    is_active = Column(Boolean, nullable=False, default=True, server_default="1",
                       comment="停用的池不参与分配")
    note = Column(Text, nullable=True, comment="备注")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("kind", "name", name="uq_api_pool_name"),
    )


class ApiPoolMember(Base):
    """池成员：引用一条配置档，外加这一池内才成立的调度语义。"""

    __tablename__ = "api_pool_members"

    id = Column(Integer, primary_key=True, autoincrement=True)
    pool_id = Column(
        Integer, ForeignKey("api_pools.id", ondelete="CASCADE"), nullable=False,
        comment="所属池（api_pools.id）",
    )
    profile_id = Column(
        Integer, ForeignKey("user_api_profiles.id", ondelete="CASCADE"), nullable=False,
        comment="成员配置（user_api_profiles.id）：Key、地址、模型都从这里取，池不复制",
    )
    is_active = Column(Boolean, nullable=False, default=True, server_default="1",
                       comment="这条成员是否参与分配；停用不删，保留它的调度语义")
    priority = Column(Integer, nullable=False, default=0, server_default="0",
                      comment="越高越优先分配")
    concurrent_limit = Column(
        Integer, nullable=True,
        comment="这条成员的并发上限；NULL = 按模型默认",
    )
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("pool_id", "profile_id", name="uq_api_pool_member"),
    )

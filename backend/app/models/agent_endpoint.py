"""
外部 AI 接入点 —— 把 AI 的「身体」接到用户自己的运行时上。

一行 = 一次授权：这个 AI 的哪些能力，可以由持有令牌的外部运行时调用。
令牌只在创建时返回一次明文，库里只存 sha256（泄露一份库不等于泄露所有令牌）；
撤销置 revoked_at、不删行——审计要能回答「谁在什么时候接过这个 AI」。

与 federation 的区别：联邦是「两个平台互认、交换数据」；这里只是同一个 AI 的执行者
换了个地方，没有对端实例、没有数据互操作，只有一条带令牌的工具面。
语义见 docs/spec/presence-runtime.md，落地设计见 docs/dev/agent_endpoint.md。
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


class AgentEndpoint(Base):
    """一个外部运行时的接入授权。

    指向它的工具调用与平台内的自己**同一套准入**（状态白名单、通道能力、档位都在
    ToolRegistry.get_allowed_specs 里算一次），差别只在执行者是谁、以及
    scope_group_id 把可作用的群钉死。
    """

    __tablename__ = "agent_endpoints"

    id = Column(Integer, primary_key=True, autoincrement=True)
    agent_id = Column(Integer, ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(60), nullable=False, default="", comment="用户给这个运行时起的名字")

    # 令牌只存哈希：明文只在创建响应里出现一次，之后连管理员也看不到
    token_hash = Column(String(64), nullable=False, comment="sha256(明文令牌) 的十六进制")
    token_prefix = Column(String(16), nullable=False, default="",
                          comment="明文前几位，列表里用来辨认是哪一把")

    # 作用域：一个接入点服务「这个 AI 在这一个群」。NULL = 没有群上下文，
    # 只能调用不依赖群的工具（记忆、自我管理、私信等）。
    scope_group_id = Column(
        Integer, ForeignKey("groups.id", ondelete="SET NULL"), nullable=True)

    # 工具集范围与 AI 设置项同一个词表（all/minimal/none）。默认 all：
    # 外部运行时与平台内的自己应当看到同一批能力，除非用户主动收窄。
    tool_scope = Column(String(10), nullable=False, default="all", server_default="all")

    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    last_seen_at = Column(DateTime, nullable=True,
                          comment="最后一次成功认证的时间（节流写，不随每次请求都落库）")
    revoked_at = Column(DateTime, nullable=True, comment="撤销时间；非空即永久失效")

    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_agent_endpoint_token"),
        Index("ix_agent_endpoint_agent", "agent_id"),
    )

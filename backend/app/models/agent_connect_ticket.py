"""一次性连接票据：外驻运行时建立长连接的短期凭证。

票据不是长期令牌——MCP 令牌长期有效、适合写进配置文件；票据 5 分钟过期、用一次作废，
这样长连接的 URL 里不会长期带着长期凭证，泄露窗口只有一个握手。

为什么落库而不是签一个无状态 JWT：一次性要判「用没用过」，那是状态；签名票据做不到
「连上即作废」。表很小，留着还能回答「谁在什么时候连过」。
"""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, func

from app.database import Base


class AgentConnectTicket(Base):
    """一张待用的连接票据。用掉之后行还在（审计），但再也换不出连接。"""

    __tablename__ = "agent_connect_tickets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    # 与令牌同一条规矩：库里只存 sha256，明文只在签发响应里出现一次
    # 运行时令牌签的票只听自己这一个外驻；登录态签的票（endpoint_id 为空）听名下全部
    endpoint_id = Column(
        Integer, ForeignKey("agent_endpoints.id", ondelete="CASCADE"), nullable=True,
    )
    token_hash = Column(String(64), nullable=False, unique=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

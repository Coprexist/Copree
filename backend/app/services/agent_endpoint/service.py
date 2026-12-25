"""外部 AI 接入点服务：发令牌、验令牌、算工具面、执行工具。

三件事都走平台既有的单一来源，不另起一套：

- **令牌**：明文只在创建响应里出现一次，库里存 sha256。能查回明文的令牌等于
  所有人的令牌——库一泄露就全线失守；重发就是撤销旧的、发新的。
- **准入**：`ToolRegistry.get_allowed_specs`——状态白名单、通道能力、工具档位，
  与平台内的自己完全是同一条计算路径，不因为"从外面来"就放宽或收紧。
- **执行**：`ToolRegistry.dispatch`——超时、转后台、状态闸、用量记账都在里面，
  外部调用与平台内调用没有第二条执行路径。
"""
from __future__ import annotations

import hashlib
import logging
import secrets
import uuid
from datetime import timedelta
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.agent_connect_ticket import AgentConnectTicket
from app.services.agent_endpoint.connections import endpoint_connections
from app.models.agent_endpoint import AgentEndpoint
from app.services.tool_registry import dispatch_tool_call
from app.utils.pure.timeutil import as_utc, utc_now
from app.utils.pure.tool_spec import ToolSpec

logger = logging.getLogger(__name__)

# 明文前缀：用户在一个列表里认出自己配过的那把令牌；也是鉴权前的廉价早退条件
TOKEN_PREFIX = "cpe_"
_DISPLAY_CHARS = 8

# last_seen_at 的写入节流：工具面可能被高频轮询，不能每个请求都写一行
_LAST_SEEN_WRITE_SECONDS = 60

# 令牌长度上限：正常令牌约 47 字符；超长输入不该被拉进 sha256 计算
_MAX_TOKEN_CHARS = 128

# 连接票据的有效期：只够一次握手。短到泄露也换不出东西，长到网络慢一点也来得及用
CONNECT_TICKET_TTL_SECONDS = 300


def hash_token(token: str) -> str:
    """令牌的落库形态。用 sha256 而不是 bcrypt：令牌是 256 位随机串，不需要慢哈希，
    而每次请求都要验，慢哈希会把工具面的延迟直接抬到几百毫秒。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _issue_token() -> tuple[str, str, str]:
    """生成一把新令牌，返回 (明文, 哈希, 展示前缀)。"""
    plaintext = TOKEN_PREFIX + secrets.token_urlsafe(32)
    display = plaintext[: len(TOKEN_PREFIX) + _DISPLAY_CHARS]
    return plaintext, hash_token(plaintext), display


class EndpointAlreadyActive(Exception):
    """这个 AI 已经有一个生效的外驻。

    外驻回答的是「谁在跑这只 AI」，答案必须唯一：两个运行时同时驱动同一只 AI，
    记忆、会话、状态会被两边各写一遍，而且事件账本没有 ack——两边都会取到同一批。
    多行只作历史（撤销记录留着给人看），生效的永远只有一条。
    """

    def __init__(self, agent_id: int) -> None:
        self.agent_id = agent_id
        super().__init__(f"AI {agent_id} 已有生效的外驻")


class EndpointRevoked(Exception):
    """已撤销的外驻不能再修改配置。

    撤销记录作为历史保留；修改一条失效记录不会让它重新生效，只会让历史与事实不一致。
    """

    def __init__(self, endpoint_id: int) -> None:
        self.endpoint_id = endpoint_id
        super().__init__(f"外驻 {endpoint_id} 已撤销")


async def create_endpoint(
    db: AsyncSession,
    *,
    agent_id: int,
    name: str,
    created_by: Optional[int] = None,
    scope_group_id: Optional[int] = None,
    tool_scope: str = "all",
) -> tuple[AgentEndpoint, str]:
    """新建一次授权。返回 (记录, 明文令牌)——明文只在这一刻存在。

    同一 AI 同时只能有一条生效授权：先做预检（给出可读的 409），再由部分唯一索引
    兜底并发（两个请求同时通过预检时，后者撞索引，照样转成同一个领域错误）。
    """
    active = (await db.execute(
        select(AgentEndpoint.id).where(
            AgentEndpoint.agent_id == agent_id,
            AgentEndpoint.revoked_at.is_(None),
        ).limit(1)
    )).scalar_one_or_none()
    if active is not None:
        raise EndpointAlreadyActive(agent_id)

    plaintext, token_hash, display = _issue_token()
    endpoint = AgentEndpoint(
        agent_id=agent_id,
        name=name,
        token_hash=token_hash,
        token_prefix=display,
        scope_group_id=scope_group_id,
        tool_scope=tool_scope,
        created_by=created_by,
    )
    db.add(endpoint)
    try:
        await db.commit()
    except IntegrityError as exc:      # uq_agent_endpoint_active 的并发兜底
        await db.rollback()
        raise EndpointAlreadyActive(agent_id) from exc
    await db.refresh(endpoint)
    return endpoint, plaintext


async def authenticate(db: AsyncSession, token: str | None) -> AgentEndpoint | None:
    """按明文令牌找到一次仍然有效的授权。撤销即查不到，不靠调用方二次判断。"""
    if not token or len(token) > _MAX_TOKEN_CHARS or not token.startswith(TOKEN_PREFIX):
        return None
    result = await db.execute(
        select(AgentEndpoint).where(
            AgentEndpoint.token_hash == hash_token(token),
            AgentEndpoint.revoked_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def touch(db: AsyncSession, endpoint: AgentEndpoint) -> None:
    """记一次成功认证（节流）。只用于展示「这个运行时最近一次活动」。"""
    now = utc_now()
    last = as_utc(endpoint.last_seen_at)
    if last is not None and (as_utc(now) - last).total_seconds() < _LAST_SEEN_WRITE_SECONDS:
        return
    endpoint.last_seen_at = now
    await db.commit()


async def list_for_agent(db: AsyncSession, agent_id: int) -> list[AgentEndpoint]:
    """这个 AI 的全部接入点（含已撤销：撤销记录要留着给人看）。"""
    result = await db.execute(
        select(AgentEndpoint)
        .where(AgentEndpoint.agent_id == agent_id)
        .order_by(AgentEndpoint.created_at.desc(), AgentEndpoint.id.desc())
    )
    return list(result.scalars().all())


async def scope_groups(db: AsyncSession, agent: Agent) -> list[dict]:
    """这个 AI 可以作为作用域的群（它自己加入的群）。

    判定与群成员表同一口径：`member_type='ai'` 且 `member_id = agent.user_id`
    （AI 在群里的身份是虚拟账号，见 GroupMember 注释）。前端不需要知道这条规则，
    也不需要另拉一次「用户所在群」——那会列出这个 AI 根本不在的群，选了只会在
    创建时被后端拒掉。
    """
    from app.models.group import Group, GroupMember

    result = await db.execute(
        select(Group.id, Group.name)
        .join(GroupMember, GroupMember.group_id == Group.id)
        .where(
            GroupMember.member_type == "ai",
            GroupMember.member_id == agent.user_id,
        )
        .order_by(Group.name, Group.id)
    )
    return [{"id": group_id, "name": name} for group_id, name in result.all()]


async def revoke(db: AsyncSession, *, endpoint_id: int, agent_id: int) -> bool:
    """撤销一次授权。幂等：已撤销的再撤一次仍算成功。"""
    endpoint = await db.get(AgentEndpoint, endpoint_id)
    if endpoint is None or endpoint.agent_id != agent_id:
        return False
    if endpoint.revoked_at is None:
        endpoint.revoked_at = utc_now()
        await db.commit()
    return True


async def update_endpoint(
    db: AsyncSession,
    *,
    agent_id: int,
    endpoint_id: int,
    changes: dict,
) -> AgentEndpoint | None:
    """修改生效外驻的名称、作用群与工具范围。

    令牌哈希、展示前缀与创建时间不在这里改：令牌不可变，换配置不换凭证。
    只接受白名单字段，避免调用方把无关列名带进来。
    """
    result = await db.execute(
        select(AgentEndpoint).where(
            AgentEndpoint.id == endpoint_id,
            AgentEndpoint.agent_id == agent_id,
        )
    )
    endpoint = result.scalar_one_or_none()
    if endpoint is None:
        return None
    if endpoint.revoked_at is not None:
        raise EndpointRevoked(endpoint_id)
    for field in ("name", "scope_group_id", "tool_scope"):
        if field in changes:
            setattr(endpoint, field, changes[field])
    await db.commit()
    await db.refresh(endpoint)
    return endpoint


async def active_for_user(db: AsyncSession, user_id: int) -> list[AgentEndpoint]:
    """这个用户名下所有 AI 的生效外驻。

    一条长连接按用户建立（一个运行时进程可以同时驱动多个 AI），投递时按 endpoint_id
    分流——所以这里返回的是「这条连接有资格收哪些外驻的响铃」。
    """
    result = await db.execute(
        select(AgentEndpoint)
        .join(Agent, Agent.id == AgentEndpoint.agent_id)
        .where(
            Agent.owner_id == user_id,
            AgentEndpoint.revoked_at.is_(None),
        )
        .order_by(AgentEndpoint.id)
    )
    return list(result.scalars().all())


async def issue_connect_ticket(
    db: AsyncSession, user_id: int, *, endpoint: AgentEndpoint | None = None,
) -> tuple[str, int]:
    """签一张一次性连接票据。返回 (明文, 有效秒数)。

    `endpoint` 表示「这张票只听这一个外驻」——运行时用它自己的令牌签票时就这样；
    用户登录态签票时留空，票听名下全部外驻。
    明文只在这次响应里出现，库里存 sha256——与 MCP 令牌同一条规矩。
    """
    plaintext = secrets.token_urlsafe(32)
    db.add(AgentConnectTicket(
        user_id=user_id,
        endpoint_id=endpoint.id if endpoint is not None else None,
        token_hash=hash_token(plaintext),
        expires_at=utc_now() + timedelta(seconds=CONNECT_TICKET_TTL_SECONDS),
    ))
    await db.commit()
    return plaintext, CONNECT_TICKET_TTL_SECONDS


async def active_for_ticket(
    db: AsyncSession, ticket: AgentConnectTicket,
) -> list[AgentEndpoint]:
    """这张票能收哪些外驻的响铃。

    运行时令牌签的票绑定了单个外驻：即使它撤销了，也只听自己那一个（撤销即空）。
    登录态签的票听该用户名下全部生效外驻——一条连接接多个 AI。
    """
    if ticket.endpoint_id is not None:
        endpoint = await db.get(AgentEndpoint, ticket.endpoint_id)
        if endpoint is None or endpoint.revoked_at is not None:
            return []
        return [endpoint]
    return await active_for_user(db, ticket.user_id)


async def consume_connect_ticket(db: AsyncSession, token: str | None) -> AgentConnectTicket | None:
    """用掉一张票据并返回它；不存在 / 过期 / 已用过都返回 None。

    一次性靠一条原子 UPDATE ... RETURNING：同一张票并发连两次，只有一个能拿到行。
    """
    if not token or len(token) > _MAX_TOKEN_CHARS:
        return None
    result = await db.execute(
        update(AgentConnectTicket)
        .where(
            AgentConnectTicket.token_hash == hash_token(token),
            AgentConnectTicket.used_at.is_(None),
            AgentConnectTicket.expires_at > utc_now(),
        )
        .values(used_at=utc_now())
        .returning(AgentConnectTicket)
    )
    ticket = result.scalar_one_or_none()
    await db.commit()
    return ticket


async def allowed_specs(db: AsyncSession, endpoint: AgentEndpoint) -> list[ToolSpec]:
    """这个接入点当前能看到哪些工具。

    与平台内的自己同一套准入：状态白名单决定"现在能做什么"，通道能力决定
    "在这个群里做得到什么"，档位决定"给多少个"。唯一的差别是能力取自
    `scope_group_id` 那一个群；没有群上下文时按"不知道"处理（空集）。
    """
    agent = await db.get(Agent, endpoint.agent_id)
    if agent is None:
        return []

    caps = frozenset()
    if endpoint.scope_group_id is not None:
        from app.services.plugin.channel import channel_caps
        caps = await channel_caps(db, endpoint.scope_group_id)

    # 延迟回复开关属于 AI 的配置，外部运行时也照它办——否则工具面会报出
    # 一个执行时必然被拒的 skill_type（见 _strip_delay_reply 的说明）。
    from app.services.skill.skill_engine import _is_delay_reply_allowed
    delay_allowed = await _is_delay_reply_allowed(db, agent)

    from app.tools.base import ToolRegistry
    from app.services.agent.voice_speed import voice_tooling
    # 内置群聊/私信与闹钟使用同一份语音门控与 speed 规格，外驻工具面与它们一致。
    voice = await voice_tooling(db, endpoint.agent_id)
    specs = ToolRegistry.get_allowed_specs(
        agent.state or "active",
        thinking_enabled=bool(agent.thinking_enabled),
        delay_reply_allowed=delay_allowed,
        tool_scope=endpoint.tool_scope or "all",
        caps=caps,
        voice=voice,
    )

    # 世界侧技能与平台内置群 AI 同一份来源（绑定世界 + 绑定类型）；
    # 执行层 ToolRegistry.dispatch 已支持按绑定世界执行文件式技能，这里补上工具面。
    if (endpoint.tool_scope or "all") == "none" or agent.state == "blocked":
        return specs
    try:
        from app.services.world.world_frame_service import world_skill_specs_for_agent

        names = {spec.name for spec in specs}
        for spec in await world_skill_specs_for_agent(db, agent, endpoint.scope_group_id):
            if spec.name not in names:
                specs.append(spec)
                names.add(spec.name)
    except Exception as e:
        logger.warning(f"外驻世界技能注入失败（agent={endpoint.agent_id}）: {e}")
    return specs


async def fetch_events(
    db: AsyncSession, endpoint: AgentEndpoint, arguments: dict,
) -> dict:
    """取出这个外驻还没看过的事件（协议工具，不是平台工具）。

    不经过 `get_allowed_specs`：事件是协议的一部分，不随 AI 的状态或群能力消失——
    否则「它睡着了就再也收不到叫醒」会成为死锁。
    """
    from app.services.agent_endpoint import events as event_stream

    return await event_stream.fetch(
        db,
        endpoint.agent_id,
        after=arguments.get("after", 0),
        limit=arguments.get("limit", event_stream.DEFAULT_FETCH_LIMIT),
    )


async def execute_tool(
    db: AsyncSession,
    endpoint: AgentEndpoint,
    tool_name: str,
    arguments: dict,
) -> dict:
    """执行一次工具调用。

    先按准入名单校验一次：`dispatch` 会执行任何已注册的工具（状态闸在内），
    但"通道能力不满足"只体现在名单里。不校验就会出现「列表里没有、硬调却能跑」，
    而这正是外部运行时最容易撞上的一类不一致。
    """
    specs = await allowed_specs(db, endpoint)
    if tool_name not in {spec.name for spec in specs}:
        return {
            "error": True,
            "message": (
                f"工具「{tool_name}」不在当前可用范围内。它可能未通过准入，"
                f"或与这个外驻的作用群不匹配。"
            ),
        }

    agent = await db.get(Agent, endpoint.agent_id)
    if agent is None:
        return {"error": True, "message": "这个外驻关联的 AI 已不存在。"}

    # turn_id 每次调用都是新的：外部运行时的每次工具调用就是独立的一轮，
    # 出站消息的幂等键（turn_id:call_id）因此不会把两次真实发言合成一条。
    context = {
        "_agent": agent,
        "agent_name": agent.name,
        "turn_id": f"endpoint:{endpoint.id}:{uuid.uuid4().hex}",
        # 外驻没有平台会话上下文：附件工具按 AI 可访问的消息附件校验，抓取工具按 file_ids 取数。
        "external": True,
        "endpoint_id": endpoint.id,
    }
    return await dispatch_tool_call(
        db,
        endpoint.agent_id,
        endpoint.scope_group_id,
        tool_name,
        arguments,
        context,
        call_id=uuid.uuid4().hex,
    )


def public_view(endpoint: AgentEndpoint) -> dict:
    """给管理界面的安全视图：令牌明文与哈希都不出现。"""
    return {
        "id": endpoint.id,
        "agent_id": endpoint.agent_id,
        "name": endpoint.name,
        "token_prefix": endpoint.token_prefix,
        "scope_group_id": endpoint.scope_group_id,
        "tool_scope": endpoint.tool_scope,
        "created_at": endpoint.created_at.isoformat() if endpoint.created_at else None,
        "last_seen_at": endpoint.last_seen_at.isoformat() if endpoint.last_seen_at else None,
        "revoked_at": endpoint.revoked_at.isoformat() if endpoint.revoked_at else None,
        # 响铃长连接在不在。工具面可能还在轮询，所以这是「加速器在线」，不是「它在不在」
        "online": endpoint_connections.connected(endpoint.id),
    }

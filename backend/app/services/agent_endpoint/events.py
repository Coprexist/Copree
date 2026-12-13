"""外驻事件流：判定接管、记一条事件、取一批事件。

三件事都很小，但各有一条判据：

- **判定**：存在未撤销的外驻 = 这个 AI 的运行交给外部。平台不再跑内置推理，只记账。
  分流点两处：消息（群扇出 / 私信）在候选循环里逐个判；唤醒统一走 `handoff_wake`。
- **记**：只在「这个 AI 有生效的外驻」时写。写事件本身不产生副作用——它只是记账，
  让外部运行时来取。没有外驻的 AI 一条都不写，库不为没人用的功能长大。
- **取**：无状态。运行时传 `after`（它自己存的游标），平台返回更新的一批与
  `next_cursor`。平台不替运行时记进度——它崩溃重启后从自己的游标续上（规范 D3）。

事件的**形状**不在这里：第一层是 `app/services/inbound/event.py`（`InboundEvent`），
外驻这一侧的**内容**由 `inbound/render/transport.py` 渲染。本模块只认 `InboundEvent`，
另外负责**信封**——游标、种类、时刻由 `_envelope()` 统一拼（判据见那里的注释）。
"""
from __future__ import annotations

from typing import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import on_commit
from app.models.agent import Agent
from app.models.agent_endpoint import AgentEndpoint
from app.models.agent_event import AgentEvent
from app.services.agent_endpoint.connections import endpoint_connections
from app.services.agent_endpoint.profile import profile_etag as profile_version
from app.services.inbound.event import (
    KIND_ALARM,
    KIND_FRIEND_REQUEST,
    KIND_TRIGGER,
    KIND_WORLD_EVENT,
    InboundEvent,
)
from app.services.inbound.render.transport import event_payload
from app.utils.pure.timeutil import to_iso, written_at_text

DEFAULT_FETCH_LIMIT = 50
MAX_FETCH_LIMIT = 200

# 唤醒里能转述给外部的。
#
# friend_request 在内：好友申请要不要通过，判断权跟着执行位置走——AI 已外驻，
# 这个决定就该由外驻那一侧做。
# resume 不在内：它是平台自己的上下文轮转（窗口续跑），接管后由外驻自己管进度，
# 转述过去只是多一种它不认识的东西。
RELAYED_WAKE_TYPES = frozenset({
    KIND_ALARM, KIND_TRIGGER, KIND_WORLD_EVENT, KIND_FRIEND_REQUEST,
})


async def active_endpoints(
    db: AsyncSession, agent_ids: Iterable[int],
) -> dict[int, AgentEndpoint]:
    """这些 AI 生效中的外驻——**一条 SQL**，agent_id -> 授权行。

    群消息扇出时不能对每个成员各查一次（20 个 AI 就是 20 条同样的查询）。返回完整行而
    不只 id：响铃要 `endpoint.id`、事件归属也要它，省得再查一次。
    判据只有这一条 where，下面三个入口都由它派生，不会出现「批量版说接管了、单个版说没」。
    """
    ids = sorted({int(x) for x in agent_ids if x})
    if not ids:
        return {}
    result = await db.execute(
        select(AgentEndpoint).where(
            AgentEndpoint.agent_id.in_(ids),
            AgentEndpoint.revoked_at.is_(None),
        )
    )
    return {row.agent_id: row for row in result.scalars().all()}


async def active_endpoint(db: AsyncSession, agent_id: int) -> AgentEndpoint | None:
    """这个 AI 生效中的外驻（没有就 None）。"""
    return (await active_endpoints(db, [agent_id])).get(int(agent_id))


async def active_agent_ids(db: AsyncSession, agent_ids: Iterable[int]) -> set[int]:
    """这些 AI 里哪些已被外驻接管（批量判定的薄封装）。"""
    return set((await active_endpoints(db, agent_ids)).keys())


async def has_active(db: AsyncSession, agent_id: int) -> bool:
    """这个 AI 是否已被外驻接管。撤销是唯一关闭方式，与工具面同一条判据。"""
    return await active_endpoint(db, agent_id) is not None


def ring_frame(endpoint: AgentEndpoint, kind: str, seq: int) -> dict:
    """响铃帧（唯一出处）：只带指针，不带内容。

    `endpoint_id` 是「哪个外驻」——一条连接可能同时服务多个 AI，帧必须自带身份；
    `agent_id` 是冗余，方便运行时直接路由，不必先查表。内容一律不在这里，
    想拿内容得去调 fetch_events（数据格式只留 transport 那一份）。
    """
    return {
        "kind": "ring",
        "endpoint_id": endpoint.id,
        "agent_id": endpoint.agent_id,
        "reason": kind,
        "next_seq": seq,
    }


async def record(
    db: AsyncSession, event: InboundEvent, *,
    agent_id: int | None = None, endpoint: AgentEndpoint | None = None,
) -> AgentEvent:
    """记一条事件；给了 `endpoint` 就顺带挂一次响铃。

    `agent_id` 缺省取事件自带的：唤醒类事件本来就指向某个 AI；消息类事件在扇出时
    才确定归属，由调用方显式给。

    响铃不在这里发：它必须发生在事务提交之后（提前发，对端来取时可能还看不见，而且
    没有第二次机会）。所以这里只登记到会话的提交后回调，由 work_session 统一执行。
    """
    owner = agent_id if agent_id is not None else event.agent_id
    if owner is None:
        raise ValueError(f"{event.kind} 事件没有归属 AI，无法记账")
    kind, payload = event_payload(event)
    row = AgentEvent(agent_id=int(owner), kind=kind, payload=payload)
    db.add(row)
    if endpoint is not None:
        await db.flush()            # 游标要用事件 id
        on_commit(
            db,
            lambda: endpoint_connections.deliver(
                endpoint.id, ring_frame(endpoint, kind, row.id),
            ),
        )
    return row


async def publish(
    db: AsyncSession, event: InboundEvent, *, agent_id: int | None = None,
) -> AgentEvent | None:
    """「判定 + 记录」的单点便捷入口（私信那条路径用的是同两步）。

    批量场景别用它：`active_endpoints` 一次查完，再对每个命中的调 `record`。
    不 commit：调用方在自己的事务里一起提交——事件与「这条消息已落库」是同一件事，
    分开提交会出现「消息在、事件不在」或相反。
    """
    owner = agent_id if agent_id is not None else event.agent_id
    if owner is None:
        return None
    endpoint = await active_endpoint(db, owner)
    if endpoint is None:
        return None
    return await record(db, event, agent_id=owner, endpoint=endpoint)


async def handoff_wake(db: AsyncSession, event: InboundEvent) -> bool:
    """唤醒类事件若已外驻：记账并被驳回平台内置推理（返回 True = 平台不跑这一轮）。

    收在事件分发口一次，闹钟 / 触发器 / 世界事件 / 窗口续跑都只经过它——
    不必在每个 handler 里各判一遍，后来新增的唤醒类型也漏不掉。
    """
    agent_id = event.agent_id
    endpoint = await active_endpoint(db, agent_id) if agent_id else None
    if endpoint is None:
        return False
    if event.kind in RELAYED_WAKE_TYPES:
        await record(db, event, endpoint=endpoint)
    return True


def _envelope(row: AgentEvent) -> dict:
    """一条事件在外驻一侧的信封：游标、种类、时刻。

    与 `inbound/render/transport.event_payload` 分工：那里决定「事件内容长什么样」
    （按 kind 分支），这里决定「信封长什么样」（所有 kind 一致）。信封字段不由 payload
    自带——否则同一条事件换个 kind 就会拼出不同的信封，而宿主读信封的代码只有一份。

    时间给两样，因为服务两种读者：
    - `at` 是机器口径，严格 ISO 8601（UTC，带偏移），走 `to_iso` 这个唯一序列化出口；
    - `at_text` 是提示词素材，展示时区的人读读数并附「大约多久之前」，宿主直接粘贴。
    一个字段同时当这两种用，两头都不讨好：裸 UTC 没有时区标签，模型得自己换算；
    而给人读的中文串，机器解析不了。
    """
    created = row.created_at
    return {
        **(row.payload or {}),
        "seq": row.id,
        "kind": row.kind,
        "at": to_iso(created),
        "at_text": written_at_text(created, settings.display_timezone),
    }


async def fetch(
    db: AsyncSession, agent_id: int, *, after: int = 0, limit: int = DEFAULT_FETCH_LIMIT,
) -> dict:
    """取 `after` 之后的一批事件。

    `next_cursor` 是本批最后一条的 id；没有新事件时原样返回 `after`——调用方可以
    无脑拿它当下一次的 `after`，不需要判断"有没有取到"。
    """
    try:
        after = int(after or 0)
    except (TypeError, ValueError):
        after = 0
    try:
        limit = int(limit or DEFAULT_FETCH_LIMIT)
    except (TypeError, ValueError):
        limit = DEFAULT_FETCH_LIMIT
    limit = max(1, min(limit, MAX_FETCH_LIMIT))

    result = await db.execute(
        select(AgentEvent)
        .where(AgentEvent.agent_id == agent_id, AgentEvent.id > after)
        .order_by(AgentEvent.id)
        .limit(limit)
    )
    rows = list(result.scalars().all())
    # 批次级资料版本：外驻据此判断手里那份资料（人设/名字/头像）是否已过时。
    # 挂在批次上而不是每条事件上——同一次取回的资料版本相同，逐条重复只是浪费字节。
    etag: str | None = None
    if rows:
        agent = await db.get(Agent, agent_id)
        if agent is not None:
            etag = profile_version(agent)
    return {
        "events": [_envelope(row) for row in rows],
        "next_cursor": rows[-1].id if rows else after,
        "profile_etag": etag,
    }

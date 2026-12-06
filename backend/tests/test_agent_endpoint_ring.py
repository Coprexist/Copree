"""外驻响铃：连接注册表、提交后投递、一次性票据。

三件事故意分开测——它们各有一条判据：

1. 响铃只带指针，不带内容（内容永远走 MCP 那一份）；
2. 响铃发生在事务**提交之后**（提前发，对端来取可能还看不见，而且没有第二次机会）；
3. 票据一次性（并发拿同一张票连两次，只有一个能拿到）。
"""
from sqlalchemy import text

from app.services.inbound.event import InboundEvent


async def _seed_agent() -> int:
    from app.database import async_session
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "users", "agents")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) VALUES "
            "(1, '主人', 'x', 'human', 'user', true), "
            "(2, '阿寻', 'x', 'ai', 'user', true)"
        ))
        await db.execute(text(
            "INSERT INTO agents (id, owner_id, user_id, name, state) VALUES "
            "(1, 1, 2, '阿寻', 'active')"
        ))
        await db.commit()
    return 1


class _FakeSocket:
    """只记下写了什么；连接注册表只依赖 send_json 这一个方法。"""

    def __init__(self) -> None:
        self.frames: list[dict] = []

    async def send_json(self, frame: dict) -> None:
        self.frames.append(frame)


async def _endpoint_id(agent_id: int) -> int:
    from app.database import async_session
    from app.services.agent_endpoint import service

    async with async_session() as db:
        endpoint, _ = await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
    return endpoint.id


async def test_ring_is_sent_after_commit_and_carries_no_content(migrated_db):
    """先提交、再响铃：帧里只有指针，内容一律不在这里。"""
    from app.database import async_session, work_session
    from app.services.agent_endpoint import events
    from app.services.agent_endpoint.connections import endpoint_connections

    agent_id = await _seed_agent()
    endpoint_id = await _endpoint_id(agent_id)
    ws = _FakeSocket()
    await endpoint_connections.add(endpoint_id, ws)
    try:
        async with work_session() as db:
            endpoint = await events.active_endpoint(db, agent_id)
            await events.record(
                db, InboundEvent.message(group_id=7, content=""),
                agent_id=agent_id, endpoint=endpoint,
            )
            assert ws.frames == [], "提交前不该发：对端来取时还看不见"

        assert len(ws.frames) == 1
        frame = ws.frames[0]
        assert frame["kind"] == "ring"
        assert frame["endpoint_id"] == endpoint_id
        assert frame["agent_id"] == agent_id
        assert frame["reason"] == "message"
        assert isinstance(frame["next_seq"], int) and frame["next_seq"] > 0
        assert "content" not in frame and "group_id" not in frame
    finally:
        await endpoint_connections.remove(endpoint_id, ws)


async def test_rollback_sends_nothing(migrated_db):
    """事务回滚，响铃一次都不该发——事件不在，叫它来取什么。"""
    from app.database import work_session
    from app.services.agent_endpoint import events
    from app.services.agent_endpoint.connections import endpoint_connections

    agent_id = await _seed_agent()
    endpoint_id = await _endpoint_id(agent_id)
    ws = _FakeSocket()
    await endpoint_connections.add(endpoint_id, ws)
    try:
        try:
            async with work_session() as db:
                endpoint = await events.active_endpoint(db, agent_id)
                await events.record(
                    db, InboundEvent.dm(session_id="1_2", content=""),
                    agent_id=agent_id, endpoint=endpoint,
                )
                raise RuntimeError("这一段工作作废")
        except RuntimeError:
            pass
        assert ws.frames == []
    finally:
        await endpoint_connections.remove(endpoint_id, ws)


async def test_deliver_without_connection_is_a_noop(migrated_db):
    """没有连接就是 0 条：响铃是加速器，不是投递保证。"""
    from app.services.agent_endpoint.connections import endpoint_connections

    assert await endpoint_connections.deliver(999_999, {"kind": "ring"}) == 0


async def test_connect_ticket_is_single_use(migrated_db):
    """同一张票只能换一次连接：第二次拿到 None（不会建立第二条）。"""
    from app.database import async_session
    from app.services.agent_endpoint import service

    await _seed_agent()
    async with async_session() as db:
        ticket, ttl = await service.issue_connect_ticket(db, 1)
        assert ttl == service.CONNECT_TICKET_TTL_SECONDS

        first = await service.consume_connect_ticket(db, ticket)
        assert first is not None and first.user_id == 1
        assert await service.consume_connect_ticket(db, ticket) is None
        assert await service.consume_connect_ticket(db, "不存在的票") is None
        assert await service.consume_connect_ticket(db, None) is None


async def test_expired_ticket_cannot_connect(migrated_db):
    """过期即无效：票据在库里，但换不出连接。"""
    from datetime import timedelta

    from sqlalchemy import update

    from app.database import async_session
    from app.models.agent_connect_ticket import AgentConnectTicket
    from app.services.agent_endpoint import service
    from app.utils.pure.timeutil import utc_now

    await _seed_agent()
    async with async_session() as db:
        ticket, _ = await service.issue_connect_ticket(db, 1)
        await db.execute(update(AgentConnectTicket).values(
            expires_at=utc_now() - timedelta(seconds=1)))
        await db.commit()
        assert await service.consume_connect_ticket(db, ticket) is None


async def test_runtime_token_ticket_only_covers_its_own_endpoint(migrated_db):
    """运行时用自己的令牌签票：票只听它自己，不扩散到同一用户的其他 AI。

    运行时手里只有外驻令牌，没有用户登录态；这条路径让它不需要登录态也能建长连接。
    """
    from app.database import async_session
    from app.services.agent_endpoint import service

    agent_id = await _seed_agent()
    async with async_session() as db:
        endpoint, _ = await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
        ticket, _ttl = await service.issue_connect_ticket(db, 1, endpoint=endpoint)
        used = await service.consume_connect_ticket(db, ticket)
        assert used is not None and used.endpoint_id == endpoint.id

        covered = await service.active_for_ticket(db, used)
        assert [row.id for row in covered] == [endpoint.id]

        # 撤销之后这张票不再覆盖任何外驻（旧的连接即使还在，也接不到新帧）
        await service.revoke(db, endpoint_id=endpoint.id, agent_id=agent_id)
        assert await service.active_for_ticket(db, used) == []


async def test_connection_subscribes_to_every_active_endpoint_of_the_user(migrated_db):
    """一个运行时进程接多个 AI：连接按用户建立，按 endpoint 分流。"""
    from app.database import async_session
    from app.services.agent_endpoint import service

    agent_id = await _seed_agent()
    async with async_session() as db:
        endpoint, _ = await service.create_endpoint(db, agent_id=agent_id, name="我的 DSH")
        active = await service.active_for_user(db, 1)
        assert [row.id for row in active] == [endpoint.id]

        await service.revoke(db, endpoint_id=endpoint.id, agent_id=agent_id)
        assert await service.active_for_user(db, 1) == []

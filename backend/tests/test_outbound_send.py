"""出站两块（受理 intake / 投递 deliver）的口径。

验收的是迁移中最容易坏掉的三件事：

1. **受理拒绝不写库**——失败绝不能留下半条消息；
2. **时间由投递层在落库那一刻取**——不是事务开始时间，也不是调用方给的
   （2026-11-30 线上：语音合成的长事务让 now() 冻在几十秒前，屏幕顺序与时间对不上）；
3. **同一 origin 只投一次**——超时续跑、重复 drain 不能变成两条。

docs/dev/outbound.md 第八节列的全套守卫是迁移第 4 步的事，这里先钉住第 1 步
（send_voice 试点）依赖的四条。
"""
import pytest

pytestmark = pytest.mark.anyio


async def _seed(db):
    """一个 AI（带 users 行）、一个群（AI 是成员）、一条私信会话。"""
    from app.models.agent import Agent
    from app.models.dm import DMSession
    from app.models.group import Group, GroupMember
    from app.models.user import User
    from app.utils.auth import hash_password

    owner = User(username="投递者", password_hash=hash_password("x" * 12),
                 email="outbound-o@test.local", type="human")
    ai_user = User(username="投递AI", password_hash=hash_password("x" * 12),
                   email="outbound-ai@test.local", type="ai")
    db.add_all([owner, ai_user])
    await db.flush()

    agent = Agent(owner_id=owner.id, user_id=ai_user.id, name="投递AI")
    db.add(agent)
    await db.flush()

    group = Group(name="投递测试群", owner_type="human", owner_id=owner.id)
    db.add(group)
    await db.flush()
    db.add(GroupMember(group_id=group.id, member_type="ai", member_id=ai_user.id))
    db.add(GroupMember(group_id=group.id, member_type="human", member_id=owner.id))

    session_id = f"{min(owner.id, ai_user.id)}_{max(owner.id, ai_user.id)}"
    db.add(DMSession(session_id=session_id, user1_id=owner.id, user2_id=ai_user.id))
    await db.commit()

    return {
        "agent": agent.id, "ai_user": ai_user.id, "owner": owner.id,
        "group": group.id, "session": session_id,
    }


def _request(seed, **kwargs):
    from app.chat.send import Actor, Address, SendRequest

    base = {
        "address": Address.group(seed["group"]),
        "sender": Actor.ai(seed["agent"]),
        "origin": "turn-1:call-1",
        "content": "你好",
    }
    base.update(kwargs)
    return SendRequest(**base)


async def _message_count(db, group_id: int) -> int:
    from sqlalchemy import func, select

    from app.models.message import Message

    return (await db.execute(
        select(func.count()).select_from(Message).where(Message.group_id == group_id)
    )).scalar_one()


async def test_accept_resolves_ai_identity(migrated_db):
    """AI 交的是 agents.id，消息表认 users.id——换算只发生在受理层。"""
    from app.chat.send import accept
    from app.database import async_session

    async with async_session() as db:
        from db_reset import clear
        await clear(db, "agents", "users")
        seed = await _seed(db)
        envelope = await accept(db, _request(seed))

        assert envelope.resolved_sender == ("ai", seed["ai_user"])
        assert envelope.sender_name == "投递AI"
        # 受理不落库
        assert await _message_count(db, seed["group"]) == 0


async def test_non_member_rejected_without_writing(migrated_db):
    """不在群里的人发不出去，且失败路径一行都不许写。"""
    from app.chat.send import Address, Actor, IntakeRejected, SendRequest, accept
    from app.database import async_session

    async with async_session() as db:
        from db_reset import clear
        await clear(db, "agents", "users")
        seed = await _seed(db)
        # owner 在群里；换成一个不在这个群的 AI
        from app.models.agent import Agent
        from app.models.user import User
        from app.utils.auth import hash_password

        other_ai = User(username="外来AI", password_hash=hash_password("x" * 12),
                        email="outbound-x@test.local", type="ai")
        db.add(other_ai)
        await db.flush()
        outsider = Agent(owner_id=seed["owner"], user_id=other_ai.id, name="外来AI")
        db.add(outsider)
        await db.commit()

        with pytest.raises(IntakeRejected) as e:
            await accept(db, SendRequest(
                address=Address.group(seed["group"]), sender=Actor.ai(outsider.id),
                origin="turn-1:call-2", content="我不该出现",
            ))

        assert e.value.reason == "sender_not_member"
        assert await _message_count(db, seed["group"]) == 0


async def test_missing_address_and_empty_content_rejected(migrated_db):
    from app.chat.send import Address, IntakeRejected, accept
    from app.database import async_session

    async with async_session() as db:
        from db_reset import clear
        await clear(db, "agents", "users")
        seed = await _seed(db)

        with pytest.raises(IntakeRejected) as e1:
            await accept(db, _request(seed, address=Address.group(999999)))
        assert e1.value.reason == "address_not_found"

        with pytest.raises(IntakeRejected) as e2:
            await accept(db, _request(seed, content="   "))
        assert e2.value.reason == "empty_content"


async def test_deliver_stamps_now_and_builds_payload(migrated_db):
    """落库时间取「此刻」；广播用的消息字典由投递层产出，调用方不用自己拼。"""
    from sqlalchemy import select

    from app.chat.send import accept, deliver
    from app.database import async_session
    from app.models.message import Message
    from app.utils.pure.timeutil import utc_now

    async with async_session() as db:
        from db_reset import clear
        await clear(db, "agents", "users")
        seed = await _seed(db)

        before = utc_now()
        envelope = await accept(db, _request(seed, content="一条投递测试"))
        delivered = await deliver(db, [envelope])
        after = utc_now()

        assert len(delivered) == 1
        assert delivered[0].payload["sender_name"] == "投递AI"
        assert delivered[0].payload["content"] == "一条投递测试"

        row = (await db.execute(
            select(Message).where(Message.id == delivered[0].message_id)
        )).scalar_one()
        # 与「受理时刻」和「调用前后」都对齐——不是事务开始时间
        assert before <= row.created_at <= after
        assert delivered[0].envelope.accepted_at <= row.created_at


async def test_same_origin_delivered_once(migrated_db):
    """同一 origin 调两次 deliver 只落一条（超时续跑、重复 drain 的防线）。"""
    from app.chat.send import accept, deliver
    from app.chat.send.deliver import reset_seen
    from app.database import async_session

    reset_seen()
    async with async_session() as db:
        from db_reset import clear
        await clear(db, "agents", "users")
        seed = await _seed(db)

        envelope = await accept(db, _request(seed, origin="turn-9:call-9"))
        first = await deliver(db, [envelope])
        second = await deliver(db, [envelope])

        assert len(first) == 1
        assert second == []
        assert await _message_count(db, seed["group"]) == 1


async def test_deliver_broadcasts_without_an_explicit_manager(migrated_db, monkeypatch):
    """不传 manager 也广播：默认出口是全局 ChatApi。

    回归（2026-12-04）：外驻的工具上下文是另一处手写的，没有 manager 字段；
    deliver 当时把 None 解释成「不广播」，于是通过外驻发出的消息要刷新前端才看得到。
    广播是投递的一部分，不该靠调用方记得传。
    """
    from app.chat import chat_api
    from app.chat.send import accept, deliver
    from app.chat.send.deliver import reset_seen
    from app.database import async_session

    reset_seen()
    calls: list[tuple] = []

    async def fake_broadcast(group_id, payload, exclude_user_id=None):
        calls.append((group_id, payload))

    monkeypatch.setattr(chat_api, "broadcast_to_group", fake_broadcast)

    async with async_session() as db:
        from db_reset import clear
        await clear(db, "agents", "users")
        seed = await _seed(db)
        envelope = await accept(db, _request(seed, origin="turn-10:call-10"))
        await deliver(db, [envelope])          # 刻意不传 manager

    assert calls, "默认应当广播：漏传 manager 不等于不广播"
    assert calls[0][0] == seed["group"]
    assert calls[0][1]["type"] == "message"

async def test_deliver_empty_list_does_not_touch_db(migrated_db):
    from app.chat.send import deliver
    from app.database import async_session

    async with async_session() as db:
        assert await deliver(db, []) == []

async def test_send_voice_goes_through_intake(migrated_db, monkeypatch):
    """send_voice 试点：工具只构造请求，落库由 deliver 完成。

    合成与上传都用替身（不碰网络、不碰真实 TTS 计费）；要验的是路径——
    工具不再自己 send_gm_message、不再自己 broadcast、不再自己取时间。
    """
    from types import SimpleNamespace

    from sqlalchemy import select

    from app.chat.send.deliver import reset_seen
    from app.database import async_session
    from app.models.message import Message
    from app.services.content import file_service
    from app.tools.chat_social.send_voice import SendVoice

    class _Meta:
        # 附件快照由 file_service.attachment_snapshot 统一构造，它按真 FileMetadata 的字段取值
        # （mime_type 决定前端画播放器还是文件卡片），替身少了字段就不是同一个形状
        id = 424242
        path = "agents/1/voice/fake.mp3"
        size = 4
        mime_type = "audio/mpeg"
        duration_ms = 1200

    class _Broadcasts:
        def __init__(self):
            self.calls: list[tuple] = []

        async def broadcast_to_group(self, group_id, event):
            self.calls.append(("group", group_id, event))

        async def broadcast_to_dm(self, session_id, event):
            self.calls.append(("dm", session_id, event))

    async def _fake_synth(**_kwargs):
        return b"fake"

    async def _fake_upload(*_a, **_kw):
        return _Meta()

    async def _noop(*_a, **_kw):
        return None

    eff = SimpleNamespace(provider="openai", protocol="openai-speech",
                          base_url="http://x", credentials={"api_key": "k"}, voice_id="v", model="")
    cfg = SimpleNamespace(probe_ok=True, probed_at=None, probe_message="")

    async def _fake_voice_of(*_a, **_kw):
        return cfg, eff

    monkeypatch.setattr("app.services.agent.voice_tts.synthesize", _fake_synth)
    monkeypatch.setattr(file_service, "upload_file", _fake_upload)
    monkeypatch.setattr(file_service, "track_attachments", _noop)
    monkeypatch.setattr(file_service, "set_transcript", _noop)
    monkeypatch.setattr("app.services.agent.voice_config.voice_of", _fake_voice_of)

    reset_seen()
    async with async_session() as db:
        from db_reset import clear
        await clear(db, "agents", "users")
        seed = await _seed(db)

        manager = _Broadcasts()
        result = await SendVoice()._send(
            db, seed["agent"], seed["group"],
            {"text": "你好呀", "group_id": seed["group"]},
            {"agent_name": "投递AI", "manager": manager, "turn_id": "t1", "call_id": "c1"},
        )

        assert result.get("success") is True, result
        rows = (await db.execute(
            select(Message).where(Message.group_id == seed["group"])
        )).scalars().all()
        assert len(rows) == 1
        assert rows[0].sender_type == "ai"
        assert rows[0].sender_id == seed["ai_user"]
        assert rows[0].attachments[0]["file_id"] == 424242
        # 广播由投递层做且只做一次
        assert [c[0] for c in manager.calls] == ["group"]

async def test_deliver_keeps_via_mark(migrated_db):
    """导入回填的 via 标记不许被投递层覆盖（前端靠它画「导入」chip）。"""
    from sqlalchemy import select

    from app.chat.send import accept, deliver
    from app.database import async_session
    from app.models.message import Message

    async with async_session() as db:
        from db_reset import clear
        await clear(db, "agents", "users")
        seed = await _seed(db)

        envelope = await accept(db, _request(seed, origin="turn-3:call-3", via="import"))
        delivered = await deliver(db, [envelope])

        row = (await db.execute(
            select(Message).where(Message.id == delivered[0].message_id)
        )).scalar_one()
        assert row.via == "import"

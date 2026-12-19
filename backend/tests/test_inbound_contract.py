"""入站事件的渲染契约：一张 kind × 下游的表。

`test_inbound_transport.py` 钉的是「形状对不对」——帧怎么拼、附件带不带 path。
这里钉的是「有没有漏」：加一种事件要同时动三处（第一层类型、平台侧处理器、外驻载荷），
少动一处就会留下一条没人消费的事件。表里的期望值**故意不复用** `event.py` 的
`WAKE_KINDS` / `CONVERSATION_KINDS`：拿实现自己的常量去断言实现是同义反复，
两边各写一份、对不上才说明有人只改了一处。

三组断言各自守着一条规则：

1. **登记完整**：`CONTRACT` 的键等于 `ALL_KINDS`，值里的字段并集等于
   `InboundEvent` 的字段全集——加 kind 或加字段不登记就红；
2. **填得准**：用每个 kind 的工厂造一条填满的事件，实际填了的字段必须与登记**相等**
   （不是包含）——工厂漏传一个字段、或者登记了工厂根本填不了的字段，都会红；
3. **有去处**：每种事件至少被一个下游消费（外驻转述 / 分发表处理器 / 提示词渲染），
   且外驻载荷的帧与登记一致。
"""
from __future__ import annotations

from dataclasses import MISSING, dataclass, fields
from typing import Any, Callable

import pytest

from app.services.inbound import event as ev
from app.services.inbound.event import ALL_KINDS, SCHEMA_VERSION, InboundEvent
from app.services.inbound.render import platform as plat
from app.services.inbound.render.transport import EventNotRelayed, event_payload


@dataclass(frozen=True)
class Contract:
    """一种 kind 在三个下游的登记。

    - `fields`：这种事件会填的字段，其余字段对它必须保持默认值
    - `relayed`：是否进外驻事件账本；只有转述的才有载荷可言
    - `frame`：转述时 `frame.ref` 的前缀（`group` / `dm`），不转述的填 None
    - `entry`：平台侧入口，`dispatch` = 在 `response_worker._HANDLERS` 里，
      `direct` = 自己的入口直接调用（不经分发表），空串 = 平台侧不经事件处理
    - `prompt`：`platform.py` 里负责它的函数名，None = 平台侧不拼提示词
    """

    fields: frozenset[str]
    relayed: bool
    frame: str | None
    entry: str = ""
    prompt: str | None = None


CONTRACT: dict[str, Contract] = {
    ev.KIND_MESSAGE: Contract(
        fields=frozenset({
            "kind", "content", "agent_id", "conversation_type", "group_id",
            "message_id", "message_type", "sender_type", "sender_id", "sender_name",
            "chain_depth", "source_public_id", "only_ai_ids", "attachments",
        }),
        relayed=True, frame="group", entry="dispatch",
    ),
    ev.KIND_DM: Contract(
        fields=frozenset({
            "kind", "content", "agent_id", "conversation_type", "session_id",
            "message_id", "message_type", "sender_type", "sender_id", "sender_name",
            "chain_depth", "force_own_key", "only_ai_ids", "attachments",
        }),
        relayed=True, frame="dm", entry="dispatch",
    ),
    ev.KIND_ALARM: Contract(
        fields=frozenset({"kind", "agent_id", "alarm_id", "task"}),
        relayed=True, frame=None, entry="dispatch",
    ),
    ev.KIND_TRIGGER: Contract(
        fields=frozenset({"kind", "agent_id", "trigger_id", "task"}),
        relayed=True, frame=None, entry="dispatch",
    ),
    ev.KIND_WORLD_EVENT: Contract(
        fields=frozenset({
            "kind", "agent_id", "world_id", "group_id", "name", "title",
            "payload", "note",
        }),
        relayed=True, frame="group", entry="dispatch", prompt="world_event_wake",
    ),
    ev.KIND_RESUME: Contract(
        fields=frozenset({
            "kind", "agent_id", "ai_user_id", "conversation_type", "content",
            "actor_name", "group_id", "session_id",
        }),
        relayed=False, frame=None, entry="dispatch",
    ),
    ev.KIND_FRIEND_REQUEST: Contract(
        fields=frozenset({
            "kind", "agent_id", "requester_id", "requester_type", "actor_name",
            "content", "request_id",
        }),
        relayed=True, frame=None, entry="direct",
    ),
}


# ── 样例值：每个字段一个「非默认」的值，用来判断工厂有没有把它填上 ──

_ATTACHMENT = {
    "file_id": 212, "path": "emoji/x/deyi.jpg",
    "name": "deyi.jpg", "size": 37750, "mime_type": "image/jpeg",
}

_NON_DEFAULT: dict[str, Any] = {
    "content": "你好",
    "agent_id": 72, "ai_user_id": 6, "conversation_type": "group", "group_id": 91,
    "session_id": "s-1", "message_id": 10, "message_type": "reply",
    "attachments": [_ATTACHMENT],
    "sender_type": "human", "sender_id": 5, "sender_name": "小王", "actor_name": "小王",
    "requester_id": 9, "requester_type": "ai", "request_id": 77,
    "chain_depth": 2, "force_own_key": True, "source_public_id": "pub-1",
    "only_ai_ids": (72,),
    "alarm_id": 1, "trigger_id": 2, "task": "提醒", "world_id": 3,
    "name": "perch", "title": "栖木上线", "payload": {"a": 1}, "note": "带伞",
}


def _default(f) -> Any:
    if f.default is not MISSING:
        return f.default
    return f.default_factory() if f.default_factory is not MISSING else MISSING


# kind 是必填，没有默认值，单独排除；其余字段都能用「值 != 默认值」判断填没填。
_DEFAULTS: dict[str, Any] = {
    f.name: _default(f) for f in fields(InboundEvent) if f.name != "kind"
}


def _filled(event: InboundEvent) -> set[str]:
    """这条事件真正填了的字段（与默认值不同的那些）。"""
    return {name for name, default in _DEFAULTS.items() if getattr(event, name) != default}


# ── 两个入口：直接构造 / 走工厂 ──

def _direct(kind: str) -> InboundEvent:
    """按登记把该 kind 的字段一次填满（不经过工厂）。"""
    return InboundEvent(kind=kind, **{
        name: _NON_DEFAULT[name] for name in CONTRACT[kind].fields if name != "kind"
    })


def _sample_message() -> InboundEvent:
    return InboundEvent.message(
        group_id=91, content="你好", message_id=10, sender_id=5, sender_name="小王",
        agent_id=72, chain_depth=2, message_type="reply",
        source_public_id="pub-1", only_ai_ids=(72,), attachments=[_ATTACHMENT],
    )


def _sample_dm() -> InboundEvent:
    return InboundEvent.dm(
        session_id="s-1", content="你好", message_id=10, sender_id=5, sender_name="小王",
        message_type="reply", agent_id=72, chain_depth=2, force_own_key=True,
        only_ai_ids=(72,), attachments=[_ATTACHMENT],
    )


def _sample_alarm() -> InboundEvent:
    return InboundEvent.alarm(agent_id=72, alarm_id=1, task="提醒")


def _sample_trigger() -> InboundEvent:
    return InboundEvent.trigger(agent_id=72, trigger_id=2, task="提醒")


def _sample_world_event() -> InboundEvent:
    return InboundEvent.world_event(
        agent_id=72, name="perch", title="栖木上线",
        payload={"a": 1}, note="带伞", world_id=3, group_id=91,
    )


def _sample_resume() -> InboundEvent:
    return InboundEvent.resume(
        agent_id=72, conversation_type="group", content="你好", actor_name="小王",
        ai_user_id=6, group_id=91, session_id="s-1",
    )


def _sample_friend_request() -> InboundEvent:
    return InboundEvent.friend_request(
        agent_id=72, requester_id=9, requester_name="小王", message="你好",
        request_id=77, requester_type="ai",
    )


_FACTORIES: dict[str, Callable[[], InboundEvent]] = {
    ev.KIND_MESSAGE: _sample_message,
    ev.KIND_DM: _sample_dm,
    ev.KIND_ALARM: _sample_alarm,
    ev.KIND_TRIGGER: _sample_trigger,
    ev.KIND_WORLD_EVENT: _sample_world_event,
    ev.KIND_RESUME: _sample_resume,
    ev.KIND_FRIEND_REQUEST: _sample_friend_request,
}

KINDS = sorted(CONTRACT)


# ── 1 登记完整 ──

def test_contract_covers_every_kind():
    """新增 kind 必须登记：没登记的种类没有下游断言，等于没人管。"""
    assert set(CONTRACT) == set(ALL_KINDS)


def test_every_field_belongs_to_some_kind():
    """新增字段必须落到某个 kind 的登记里，否则它是「谁都不填」的死字段。"""
    union = set().union(*(c.fields for c in CONTRACT.values()))
    assert union == {f.name for f in fields(InboundEvent)}


def test_every_kind_declares_its_own_kind():
    for kind, contract in CONTRACT.items():
        assert "kind" in contract.fields, f"{kind} 没登记 kind 字段"


# ── 2 填得准 ──

@pytest.mark.parametrize("kind", KINDS)
def test_direct_construction_fills_exactly_the_declared_fields(kind):
    """按登记构造出来的事件，填了的字段必须与登记相等：多一个少一个都说明表写错了。"""
    assert _filled(_direct(kind)) == CONTRACT[kind].fields - {"kind"}


@pytest.mark.parametrize("kind", KINDS)
def test_factory_fills_exactly_the_declared_fields(kind):
    """工厂是投递点唯一的写法：它漏传一个字段，登记里那一行就是空话。"""
    assert _filled(_FACTORIES[kind]()) == CONTRACT[kind].fields - {"kind"}


# ── 3 有去处 ──

@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_has_a_consumer(kind):
    """每种事件至少有一个下游：外驻转述、分发表处理器、提示词渲染，三者有一个即可。"""
    contract = CONTRACT[kind]
    assert contract.relayed or contract.entry or contract.prompt, f"{kind} 没有任何消费方"


def test_dispatch_entries_match_the_handlers_table():
    """`entry == dispatch` 的 kind 必须与 `_HANDLERS` 的键完全一致。

    这条把契约表与分发表钉在一起：往 `_HANDLERS` 加一个 kind 而不登记（或反过来）
    都会红，避免出现「事件有处理器但契约里没有它」这种半登记状态。
    """
    from app.ai.response_worker import _HANDLERS

    assert {k for k, c in CONTRACT.items() if c.entry == "dispatch"} == set(_HANDLERS)


@pytest.mark.parametrize("kind", KINDS)
def test_transport_branch_exists_for_every_kind(kind):
    """每种事件在外驻侧要么有载荷、要么有「按设计不转述」的明确决定。

    落进 `ValueError` 说明少写了一个分支——那是缺口，不是决定。
    """
    contract = CONTRACT[kind]
    event = _FACTORIES[kind]()
    if not contract.relayed:
        assert contract.frame is None
        with pytest.raises(EventNotRelayed):
            event_payload(event)
        return

    relayed_kind, payload = event_payload(event)
    assert relayed_kind == kind
    # 信封字段从唯一出口统一来：任何一种转述载荷都不能缺它，
    # 否则消费方没法判断「这条事件按哪一版语义读」。
    assert payload["schema_version"] == SCHEMA_VERSION
    if contract.frame is None:
        assert "frame" not in payload
    else:
        assert payload["frame"]["type"] == contract.frame
        assert payload["frame"]["ref"].startswith(f"{contract.frame}:")


@pytest.mark.parametrize("kind", KINDS)
def test_prompt_renderer_is_callable_for_the_kinds_that_declare_one(kind):
    """登记了提示词渲染的 kind，那个函数必须存在，且对着真实事件产出非空文本。"""
    name = CONTRACT[kind].prompt
    if name is None:
        return
    session_block, user_content = getattr(plat, name)(_FACTORIES[kind]())
    assert session_block.strip(), f"{kind} 的会话段是空的"
    assert user_content.strip(), f"{kind} 的用户消息是空的"

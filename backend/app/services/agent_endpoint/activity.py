"""外驻的活动状态回传：把运行时报来的「我在处理」变成平台前端看得见的状态。

## 为什么是 REST 而不是 MCP 工具

状态是**每轮都要报**的高频信号。走 `tools/call` 会写进模型的工具上下文——每轮塞一条
「我现在很忙」，等于用协议噪音换可观测性。运行时框架直接 POST 一次更便宜，也不占
它的 token。

## 状态机

    （无） --thinking--> thinking --typing--> typing --idle--> （无）
                          ^------- 又开始了 -------'

三个值只描述**呈现**：前端据此转圈、显示「正在输入」。轮的结果不进这里——
要记「跑完没跑完」，用 `idle` 的 `reason`；TTL 到期记 `expired`。
分清这两层，将来往里加用量、耗时才不会把呈现层撑成一个四不像的 run 对象
（形状参照 A2A 的 task 状态流与 AG-UI 的 `RUN_FINISHED.outcome`，见
docs/dev/agent_endpoint.md §4.4）。

## 为什么每条状态都带过期时刻

外驻是另一个进程。它崩了、被 kill 了、网络断了，都不会有人替它走收尾。所以每条状态
只买到 `ACTIVITY_TTL_SECONDS` 秒，续报即续期；到点没人续就按 idle 收掉并补一条结束
广播。不这样做，群里就会永远转圈——这正是设计文档 §4.4 对 `typing` 的要求，对
`thinking` 同样成立。

## 幂等

同一条状态重复报（心跳续期）只延期、不重复广播：前端每 10 秒闪一下「重新开始思考」
比不显示还糟。重复的 idle 也幂等。
"""
from __future__ import annotations

import asyncio
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import activity_state
from app.chat import chat_api
from app.models.agent import Agent
from app.models.dm import DMSession
from app.models.group import GroupMember

logger = logging.getLogger(__name__)

# 一条状态能活多久。取 30 秒与设计文档 §4.4 一致：够运行时心跳两次，又不至于让
# 崩溃的运行时在群里挂到一分钟。
ACTIVITY_TTL_SECONDS = 30

STATE_THINKING = "thinking"
STATE_TYPING = "typing"
STATE_IDLE = "idle"
STATES = frozenset({STATE_THINKING, STATE_TYPING, STATE_IDLE})

IDLE_COMPLETED = "completed"
# 终态的理由：正常跑完 / 被中断 / 出错。区分它们是为了让平台能记账，
# 前端对三者一视同仁——都只是把指示器收掉。
IDLE_REASONS = frozenset({IDLE_COMPLETED, "aborted", "failed"})
# 没有理由的收尾：TTL 到期（运行时应答消失）。与 completed 分开记，别让崩溃看起来像成功
REASON_EXPIRED = "expired"

# 前端对 "auto" 特判（自动触发不显示指示器）。外驻不是自动触发，给一个自己的来源值，
# 免得被当成用户手动触发的轮
TRIGGER = "endpoint"

# 在飞里的过期任务。留着引用是为了不被 GC 掉，并能在解释器退出时统一收尾
_expiry_tasks: set[asyncio.Task] = set()


class FrameRefError(ValueError):
    """`frame_ref` 解析不出来，或这个会话不属于这个外驻的 AI。"""


def parse_frame_ref(ref: object) -> tuple[str, int | str]:
    """`"group:91"` → `("group", 91)`；`"dm:1_253"` → `("dm", "1_253")`。

    形状直接取事件里 `frame.ref` 那一个字段：运行时手里本来就有它，不必再拆一次
    `type` 和 `group_id`——两处各拆一次，迟早有一处拆错。
    """
    if not isinstance(ref, str) or ":" not in ref:
        raise FrameRefError("frame_ref 形如 group:91 或 dm:1_253，请用事件里的 frame.ref。")
    kind, _, raw = ref.partition(":")
    kind, raw = kind.strip(), raw.strip()
    if kind == "group":
        try:
            return kind, int(raw)
        except ValueError:
            raise FrameRefError("group 的 frame_ref 后半段必须是群 id（整数）。") from None
    if kind == "dm":
        if not raw:
            raise FrameRefError("dm 的 frame_ref 后半段必须是会话 id。")
        return kind, raw
    raise FrameRefError("frame_ref 只支持 group 与 dm 两种会话。")


def _conv_key(kind: str, target: int | str) -> str:
    return activity_state.activity_key(
        kind,
        group_id=target if kind == "group" else None,
        session_id=target if kind == "dm" else None,
    )


async def _owned_agent(
    db: AsyncSession, endpoint, kind: str, target: int | str,
) -> Agent:
    """确认这个会话属于这个外驻的 AI。

    不校验就成一个越权写状态的口子：任何一个外驻令牌都能让别人的群显示「某 AI 正在
    输入」。判定用群成员表/私信参与方，与平台内「它能不能在这里发言」同一口径。
    """
    agent = await db.get(Agent, endpoint.agent_id)
    if agent is None:
        raise FrameRefError("这个外驻关联的 AI 已不存在。")
    if kind == "group":
        member = (await db.execute(
            select(GroupMember.group_id).where(
                GroupMember.group_id == target,
                GroupMember.member_type == "ai",
                GroupMember.member_id == agent.user_id,
            ).limit(1)
        )).scalar_one_or_none()
        if member is None:
            raise FrameRefError("这个 AI 不在该群，不能在那里显示状态。")
    else:
        session = (await db.execute(
            select(DMSession).where(DMSession.session_id == target)
        )).scalar_one_or_none()
        if session is None or agent.user_id not in (session.user1_id, session.user2_id):
            raise FrameRefError("这个私信会话不属于这个 AI。")
    return agent


def _event(
    kind: str, target: int | str, agent: Agent,
    event_type: str, payload: dict | None = None,
) -> dict:
    """按内置推理的既有形状构造事件。

    刻意与 `response_worker` 里那几处逐字段对齐（group 不带 `conversation_type`、
    dm 带）：前端按同一套判断认人认会话，这里多一个键少一个键都可能让它漏判。
    """
    data = {
        "user_id": agent.user_id,
        "agent_name": agent.name,
        "agent_avatar_url": agent.avatar_url,
        "trigger": TRIGGER,
        **(payload or {}),
    }
    event: dict = {"type": event_type}
    if kind == "group":
        data["group_id"] = target
    else:
        event["conversation_type"] = "dm"
        data["agent_id"] = agent.id
        data["session_id"] = target
    event["data"] = data
    return event


async def _broadcast(kind: str, target: int | str, event: dict) -> None:
    try:
        if kind == "group":
            await chat_api.broadcast_to_group(target, event)
        else:
            await chat_api.broadcast_to_dm(target, event)
    except Exception:
        # 广播失败不该让外驻的上报失败：状态已经写进内存，刷新页面照样能看到
        logger.exception("外驻活动状态广播失败 kind=%s target=%s", kind, target)


def _schedule_expiry(
    conv_key: str, agent: Agent, kind: str, target: int | str, generation: str,
) -> None:
    """到期自动收尾。`generation` 是这个任务的凭据：期间被新状态替代过就什么都不做。"""
    task = asyncio.create_task(_expire(conv_key, agent, kind, target, generation))
    _expiry_tasks.add(task)
    task.add_done_callback(_expiry_tasks.discard)


async def _expire(
    conv_key: str, agent: Agent, kind: str, target: int | str, generation: str,
) -> None:
    try:
        # 睡到「当前这次租约」真正到点为止。不能只按 begin 那刻算出来的 30 秒睡一次：
        # 心跳续报会把它往后推，而任务不知道——那样续多少次都白搭，界面表现就是
        # 每 30 秒断一次（用户看到的「思考中断断续续」）。
        while True:
            remaining = activity_state.remaining(conv_key, agent.user_id, generation)
            if remaining is None:
                return          # 已经是新的一轮，或已经被 idle 收掉
            if remaining > 0:
                await asyncio.sleep(remaining)
                continue
            break
        if not activity_state.expire(conv_key, agent.user_id, generation):
            return
        await _broadcast(kind, target, _event(
            kind, target, agent, "ai_thinking_end"))
        logger.info(
            "外驻状态过期自动收尾 agent=%s frame=%s reason=%s",
            agent.id, _conv_key(kind, target), REASON_EXPIRED,
        )
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("外驻状态过期收尾失败 agent=%s", agent.id)


async def report(
    db: AsyncSession,
    endpoint,
    *,
    frame_ref: object,
    state: object,
    reason: object = None,
) -> dict:
    """记一条外驻状态。返回给运行时的回执。

    幂等：同状态重复报只续期不广播；重复 idle 直接成功。
    """
    kind, target = parse_frame_ref(frame_ref)
    if state not in STATES:
        raise ValueError(f"state 只能是：{'、'.join(sorted(STATES))}。")
    if state != STATE_IDLE and reason is not None:
        raise ValueError("reason 只在 state=idle 时有意义。")
    if reason is not None and reason not in IDLE_REASONS:
        raise ValueError(f"reason 只能是：{'、'.join(sorted(IDLE_REASONS))}。")

    agent = await _owned_agent(db, endpoint, kind, target)
    conv_key = _conv_key(kind, target)

    if state == STATE_IDLE:
        activity_state.clear(conv_key, agent.user_id)
        await _broadcast(kind, target, _event(
            kind, target, agent, "ai_thinking_end"))
        outcome = reason or IDLE_COMPLETED
        logger.info("外驻轮结束 agent=%s frame=%s reason=%s",
                    agent.id, frame_ref, outcome)
        return {"state": state, "reason": outcome, "expires_in": 0}

    entry = activity_state.entry_of(conv_key, agent.user_id)
    if entry is not None and entry.get("state") == state:
        activity_state.touch(conv_key, agent.user_id, ACTIVITY_TTL_SECONDS)
        return {"state": state, "expires_in": ACTIVITY_TTL_SECONDS}

    if entry is None:
        generation = uuid.uuid4().hex
        activity_state.begin(
            conv_key, agent.user_id,
            name=agent.name, avatar_url=agent.avatar_url,
            state=state, ttl=ACTIVITY_TTL_SECONDS, generation=generation,
        )
        _schedule_expiry(conv_key, agent, kind, target, generation)
    else:
        # 同一轮里换状态（thinking → typing）：沿用原来的 generation，
        # 到期任务还是那一个，不需要再排一个
        activity_state.mark(conv_key, agent.user_id, state)
        activity_state.touch(conv_key, agent.user_id, ACTIVITY_TTL_SECONDS)

    if state == STATE_THINKING:
        event, payload = "ai_thinking", None
    else:
        event, payload = "ai_typing", {"state": state}
    await _broadcast(kind, target, _event(kind, target, agent, event, payload))
    return {"state": state, "expires_in": ACTIVITY_TTL_SECONDS}

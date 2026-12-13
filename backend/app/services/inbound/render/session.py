"""第二层 · 会话渲染：`InboundEvent` → 实时语音的会话项。

与 `platform.py`（进提示词）、`transport.py`（发外驻）并列：三者唯一的共同输入是
`InboundEvent`，互不引用。本模块只决定「这条事件写进语音会话时长什么样」。

三条约束与另两支相同：

1. **不查库、不发请求**：显示名由调用方取好再传（`speaker_name`）；
2. **形状由这一层定**：输出 `SessionItem`，不认任何厂商的事件名；
3. **按设计不转述的要与「认不出」分开**：`resume` 属于平台自己的上下文轮转，
   语音会话里由开场注入替代，不逐条下发。
"""
from __future__ import annotations

from app.services.inbound.event import (
    KIND_ALARM,
    KIND_DM,
    KIND_FRIEND_REQUEST,
    KIND_MESSAGE,
    KIND_RESUME,
    KIND_TRIGGER,
    KIND_WORLD_EVENT,
    InboundEvent,
)
from app.services.realtime.session import (
    ITEM_INSTRUCTION,
    ITEM_MESSAGE,
    SessionItem,
)


class SessionNotRendered(ValueError):
    """这条事件按设计不进入语音会话。"""


def _attachment_note(event: InboundEvent) -> str:
    if not event.attachments:
        return ""
    names = "、".join(item.name or "附件" for item in event.attachments)
    return f"\n[附件] {names}"


def _message_text(event: InboundEvent, speaker_name: str) -> str:
    speaker = speaker_name or ("AI" if event.sender_type == "ai" else "成员")
    body = event.content or ""
    return f"{speaker}：{body}{_attachment_note(event)}" if body else f"{speaker}{_attachment_note(event)}"


def _wake_text(event: InboundEvent) -> str:
    if event.kind == KIND_ALARM:
        return f"闹钟 #{event.alarm_id} 唤醒：{event.task or ''}"
    if event.kind == KIND_TRIGGER:
        return f"触发器 #{event.trigger_id}：{event.task or ''}"
    if event.kind == KIND_WORLD_EVENT:
        note = f"\n{event.note}" if event.note else ""
        return f"世界事件：{event.title}{note}"
    raise SessionNotRendered(f"语音会话不转述这种唤醒：{event.kind}")


def session_items(event: InboundEvent, *, speaker_name: str = "") -> tuple[SessionItem, ...]:
    """一条事件渲染成的会话项（当前只有零或一条，保留元组以便将来拆分）。"""
    if event.kind in (KIND_MESSAGE, KIND_DM):
        return (SessionItem(
            kind=ITEM_MESSAGE, role="user",
            text=_message_text(event, speaker_name),
        ),)
    if event.kind == KIND_FRIEND_REQUEST:
        who = event.actor_name or "有人"
        detail = f"：{event.content}" if event.content else ""
        return (SessionItem(kind=ITEM_MESSAGE, role="user", text=f"{who} 请求加好友{detail}"),)
    if event.kind in (KIND_ALARM, KIND_TRIGGER, KIND_WORLD_EVENT):
        return (SessionItem(kind=ITEM_INSTRUCTION, role="system", text=_wake_text(event)),)
    if event.kind == KIND_RESUME:
        raise SessionNotRendered("窗口续跑属于平台自己的上下文轮转，语音会话由开场注入替代")
    raise ValueError(f"语音会话不转述这种事件：{event.kind}")


__all__ = ["SessionNotRendered", "session_items"]

"""第二层 · 传输渲染：`InboundEvent` → 外驻事件载荷。

与外驻的其余部分（记账、响铃、MCP 编解码）分开放：这一层只管「一条事件在外驻
一侧长什么样」，改协议字段只动这里。

平台上「进上下文」那半与本模块并列（`render/platform.py`），两者都只吃
`InboundEvent`，互不引用。

**帧是这一层唯一的定位概念。** 一条事件若属于某段对话，就带 `frame` 对象；
外驻按 `frame.ref` 路由，不看 `conversation_type` 之类的散字段——散字段是
「怎么拼出帧」的过程，`frame` 是结果，结果只留一份。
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
    SCHEMA_VERSION,
    InboundEvent,
)


class EventNotRelayed(ValueError):
    """这条事件按设计不下发给外驻。

    与「认不出的 kind」分开：认不出是缺口，要修；这里是决定，`resume` 属于
    平台自己的上下文轮转，外驻自己管进度，下发过去只是多一种它不认识的东西。
    """


# ── 帧 ──

def frame_ref(event: InboundEvent) -> str | None:
    """会话的稳定标识（唯一出处）：群 `group:<id>`，私聊 `dm:<session_id>`。

    没有会话定位的事件（闹钟、触发器、好友申请）返回 None——它们不是「某段
    对话里发生的事」，不该硬塞一个帧。
    """
    if event.conversation_type == "dm" and event.session_id is not None:
        return f"dm:{event.session_id}"
    # 世界事件落在群里时只带 group_id、不带 conversation_type：有群就按群帧算，
    # 不必为了拼引用去补一个它本来没有的字段。
    if event.group_id is not None:
        return f"group:{event.group_id}"
    return None


def frame_payload(event: InboundEvent) -> dict | None:
    """帧指针：路由只需要 `ref`，其余字段供外驻展示与核对。"""
    ref = frame_ref(event)
    if ref is None:
        return None
    if event.conversation_type == "dm":
        return {"ref": ref, "type": "dm", "session_id": event.session_id}
    return {"ref": ref, "type": "group", "group_id": event.group_id}


# ── 发送者 ──

def sender_payload(event: InboundEvent) -> dict | None:
    """发送者对象；各字段都为空时不写这个键（空对象比缺席更容易被误读）。

    `name` 由投递点解析后随事件携带，外驻渲染直接展示，不必再为每条消息查询一次。
    """
    sender: dict = {}
    if event.sender_type:
        sender["type"] = event.sender_type
    if event.sender_id is not None:
        sender["id"] = event.sender_id
    if event.sender_name:
        sender["name"] = event.sender_name
    return sender or None


# ── 附件 ──

def attachments_payload(event: InboundEvent) -> list[dict] | None:
    """附件的转述形状；没有附件返回 None，让调用方决定写不写这个键。

    不输出 `path`，该字段是平台内部的存储位置。输出归一化层派生的 `kind`，
    以及 `file_id` 供外驻按需读取；字节与抽取正文不进入事件载荷。
    """
    if not event.attachments:
        return None
    return [
        {
            "file_id": item.file_id,
            "name": item.name,
            "mime_type": item.mime_type,
            "size": item.size,
            "kind": item.kind,
        }
        for item in event.attachments
    ]


# ── 载荷：每种事件一处，形状只有这份 ──

def message_payload(event: InboundEvent) -> dict:
    """群消息的形状（唯一出处）。"""
    out = {
        "frame": frame_payload(event),
        "message_id": event.message_id,
        "message_type": event.message_type,
        "content": event.content,
        "sender": sender_payload(event),
    }
    # 附件只在真有的时候出现：每条消息都带一个 null，读的人还得判断一次
    if (items := attachments_payload(event)) is not None:
        out["attachments"] = items
    return out


def dm_payload(event: InboundEvent) -> dict:
    """私信的形状（唯一出处）。

    `message_type` 与群消息同形：私信里有群邀请卡片与系统通知，外驻必须能分辨。
    """
    out = {
        "frame": frame_payload(event),
        "message_id": event.message_id,
        "message_type": event.message_type,
        "content": event.content,
        "sender": sender_payload(event),
    }
    if (items := attachments_payload(event)) is not None:
        out["attachments"] = items
    return out


def wake_payload(event: InboundEvent) -> dict:
    """唤醒事件的形状（唯一出处）。

    只带「为什么叫它」：闹钟/触发器带 task，世界事件带 name/title/payload/note。
    世界事件落在某个群里时带帧——它确实是那段对话里发生的事。
    平台内部字段（决策、额度）一律不进来。
    """
    out: dict = {}
    if event.kind == KIND_ALARM:
        out.update(alarm_id=event.alarm_id, task=event.task)
    elif event.kind == KIND_TRIGGER:
        out.update(trigger_id=event.trigger_id, task=event.task)
    elif event.kind == KIND_WORLD_EVENT:
        out.update(
            frame=frame_payload(event),
            world_id=event.world_id,
            name=event.name, title=event.title,
            payload=event.payload or {}, note=event.note,
        )
    # payload 即使是空的也保留（协议里它是「有附加内容」的位）；
    # 其余空值不写，免得事件行里堆一串无意义的空字符串
    return {k: v for k, v in out.items() if k == "payload" or v not in (None, "")}


def friend_request_payload(event: InboundEvent) -> dict:
    """好友申请的形状（唯一出处）。

    没有帧：申请发生时双方还不是会话，硬造一个帧会让外驻去找一段不存在的对话。
    `requester` 与消息的 `sender` 同形，带类型——申请人可以是人类，也可以是另一只 AI。
    `request_id` 是申请记录 ID，外驻用它在处理工具中通过或拒绝这条申请。
    """
    requester: dict = {}
    if event.requester_type:
        requester["type"] = event.requester_type
    if event.requester_id is not None:
        requester["id"] = event.requester_id
    if event.actor_name:
        requester["name"] = event.actor_name
    payload = {"requester": requester or None, "message": event.content}
    if event.request_id is not None:
        payload["request_id"] = event.request_id
    return payload


def event_payload(event: InboundEvent) -> tuple[str, dict]:
    """一条事件在外驻一侧的 (kind, payload)——**唯一出口**。

    新增触发类型时只在这里加一个分支；`record` 与 `fetch` 不必知道种类。
    按设计不转述的抛 `EventNotRelayed`，认不出的抛 `ValueError`：两者是不同的事。

    信封字段（`schema_version`）在这一层统一写，不写进每个 `*_payload`：它描述的是
    「这条事件按哪一版语义读」，与事件内容无关，加一种事件不该多一处可漏。
    """
    kind, payload = _payload_for(event)
    payload["schema_version"] = SCHEMA_VERSION
    return kind, payload


def _payload_for(event: InboundEvent) -> tuple[str, dict]:
    """按 kind 选载荷（不含信封字段）。"""
    if event.kind == KIND_MESSAGE:
        return KIND_MESSAGE, message_payload(event)
    if event.kind == KIND_DM:
        return KIND_DM, dm_payload(event)
    if event.kind in (KIND_ALARM, KIND_TRIGGER, KIND_WORLD_EVENT):
        return event.kind, wake_payload(event)
    if event.kind == KIND_FRIEND_REQUEST:
        return KIND_FRIEND_REQUEST, friend_request_payload(event)
    if event.kind == KIND_RESUME:
        raise EventNotRelayed("窗口续跑属于平台自己的上下文轮转，不下发给外驻")
    raise ValueError(f"外驻不转述这种事件：{event.kind}")


__all__ = [
    "EventNotRelayed", "SCHEMA_VERSION", "attachments_payload", "event_payload",
    "frame_payload", "frame_ref",
    "sender_payload", "message_payload", "dm_payload", "wake_payload",
    "friend_request_payload",
]

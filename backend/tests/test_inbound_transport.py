"""外驻事件载荷：帧指针与发送者对象。

这一层是「一条事件在外驻一侧长什么样」的唯一出口，纯函数、无 DB，所以每个键
都能钉死。守三件事：

1. **路由只看 `frame.ref`**：群 `group:<id>`、私聊 `dm:<session_id>`，没有第二种拼法；
2. **没有会话定位的事件不带帧**：闹钟、触发器、好友申请不是「某段对话里发生的事」，
   硬造一个帧会让外驻去找一段不存在的对话；
3. **按设计不转述的要与「认不出」分开**：`resume` 是决定，不是缺口；
4. **附件单独成面**：纯附件消息（发表情、甩文件）content 是空的，附件必须照常转述；
   平台内部的存储路径不出去，只留文件名、类型、大小和 file_id。
"""
from __future__ import annotations

import pytest

from app.services.inbound.event import SCHEMA_VERSION, InboundEvent
from app.services.inbound.render.transport import (
    EventNotRelayed,
    event_payload,
    frame_ref,
)


def test_group_message_uses_a_group_frame():
    event = InboundEvent.message(
        group_id=91, content="你好", message_id=7, sender_id=5, sender_name="小王",
    )
    kind, payload = event_payload(event)

    assert kind == "message"
    assert payload["frame"] == {"ref": "group:91", "type": "group", "group_id": 91}
    assert payload["content"] == "你好"
    assert payload["message_id"] == 7
    assert payload["sender"] == {"type": "human", "id": 5, "name": "小王"}


def test_dm_uses_a_dm_frame():
    event = InboundEvent.dm(session_id="dm-9", content="在吗", message_id=3, sender_id=5)
    _, payload = event_payload(event)

    assert payload["frame"]["ref"] == "dm:dm-9"
    assert payload["frame"]["type"] == "dm"
    assert payload["frame"]["session_id"] == "dm-9"
    assert payload["message_type"] == "normal"


def test_flat_routing_fields_are_not_duplicated():
    """路由字段只以 frame 出现：留一份散字段就会有两处可写、两处可错。"""
    _, payload = event_payload(InboundEvent.message(group_id=91, content="x"))
    assert "group_id" not in payload
    assert "conversation_type" not in payload


def test_alarm_and_trigger_have_no_frame():
    for event in (
        InboundEvent.alarm(agent_id=72, alarm_id=1, task="提醒"),
        InboundEvent.trigger(agent_id=72, trigger_id=2, task="巡检"),
    ):
        _, payload = event_payload(event)
        assert "frame" not in payload


def test_world_event_keeps_its_frame_only_when_it_lands_in_a_group():
    in_group = InboundEvent.world_event(
        agent_id=72, name="perch", title="栖木上线", group_id=91, world_id=3,
    )
    _, payload = event_payload(in_group)
    assert payload["frame"]["ref"] == "group:91"
    assert payload["world_id"] == 3

    everywhere = InboundEvent.world_event(agent_id=72, name="perch", title="栖木上线")
    _, payload = event_payload(everywhere)
    assert "frame" not in payload
    assert "world_id" not in payload


def test_friend_request_carries_the_requester_not_a_frame():
    event = InboundEvent.friend_request(
        agent_id=72, requester_id=5, requester_name="小王", message="想加你",
    )
    kind, payload = event_payload(event)

    assert kind == "friend_request"
    assert payload == {
        "schema_version": SCHEMA_VERSION,
        "requester": {"type": "human", "id": 5, "name": "小王"},
        "message": "想加你",
    }
    assert "frame" not in payload


def test_friend_request_carries_request_id_and_requester_type():
    """外驻处理申请必须拿到记录 ID 与申请人类型；缺一个就无法通过或拒绝。"""
    event = InboundEvent.friend_request(
        agent_id=72, requester_id=9, requester_name="另一只 AI", message="加个好友",
        request_id=77, requester_type="ai",
    )
    _, payload = event_payload(event)

    assert payload["request_id"] == 77
    assert payload["requester"] == {"type": "ai", "id": 9, "name": "另一只 AI"}


def test_dm_carries_message_type():
    """私信里有群邀请卡片与系统通知，外驻靠 message_type 区分。"""
    _, payload = event_payload(InboundEvent.dm(
        session_id="dm-9", content="[群邀请]", message_type="group_invitation", sender_id=5,
    ))

    assert payload["message_type"] == "group_invitation"


def test_resume_is_not_relayed_and_says_so():
    event = InboundEvent.resume(agent_id=72, conversation_type="group", group_id=91)
    with pytest.raises(EventNotRelayed):
        event_payload(event)


def test_unknown_kind_is_a_gap_not_a_decision():
    """认不出的 kind 抛普通 ValueError：它和「按设计不转述」不是一类事。"""
    with pytest.raises(ValueError) as excinfo:
        event_payload(InboundEvent(kind="created_by_test", agent_id=72))
    assert not isinstance(excinfo.value, EventNotRelayed)


def test_frame_ref_has_exactly_one_spelling():
    assert frame_ref(InboundEvent.message(group_id=91, content="")) == "group:91"
    assert frame_ref(InboundEvent.dm(session_id="9", content="")) == "dm:9"
    assert frame_ref(InboundEvent.alarm(agent_id=72, alarm_id=1, task="")) is None

def test_attachment_only_message_still_carries_the_file():
    """纯附件消息：content 是空的，附件必须照常转述（发表情、甩文件都走这条）。"""
    event = InboundEvent.dm(
        session_id="dm-9", content="", message_id=3, sender_id=5,
        attachments=[{
            "file_id": 212, "path": "emoji/emoji-dafeiyu/deyi.jpg",
            "name": "deyi.jpg", "size": 37750, "mime_type": "image/jpeg",
        }],
    )
    _, payload = event_payload(event)

    assert payload["content"] == ""
    assert payload["attachments"] == [{
        "file_id": 212, "name": "deyi.jpg",
        "mime_type": "image/jpeg", "size": 37750, "kind": "image",
    }]
    assert "path" not in payload["attachments"][0]


def test_attachments_key_is_absent_when_there_are_none():
    """没有附件就不写这个键：每条消息都带一个 null，读的人还得判断一次。"""
    _, payload = event_payload(InboundEvent.message(group_id=91, content="你好"))
    assert "attachments" not in payload


def test_from_raw_normalizes_platform_attachments():
    """旧形状（dict）里的附件也归一成同一个对象：下游不用判断「这条从哪来的」。"""
    event = InboundEvent.from_raw({
        "conversation_type": "dm", "session_id": "dm-9", "content": "",
        "attachments": [{
            "file_id": 7, "path": "x/y.png", "name": "y.png",
            "size": 12, "mime_type": "image/png",
        }],
    })

    assert event.attachments[0].file_id == 7
    assert event.attachments[0].name == "y.png"
    assert event.attachments[0].mime_type == "image/png"
    assert event.attachments[0].size == 12
    assert event.attachments[0].kind == "image"



# ── 两条入口必须得到同一个对象 ──
#
# 工厂（新代码走的路径）与 from_raw（旧形状的兜底）是两个入口。归一规则如果各写
# 一份，同一个字段就会从两边进来时类型不同——2026-12-08 实测过：alarm_id 在工厂
# 里是 int，在 from_raw 里是 str。下面这张表钉住「同样的输入，两边必须相等」。

@pytest.mark.parametrize("raw, built", [
    (
        {"type": "message", "group_id": "1", "message_id": "10",
         "sender_type": "human", "sender_id": "2", "content": "在吗"},
        InboundEvent.message(group_id=1, message_id=10, sender_id=2, content="在吗"),
    ),
    (
        {"type": "dm", "conversation_type": "dm", "session_id": "s1",
         "message_id": "10", "sender_id": "2", "content": "在吗"},
        InboundEvent.dm(session_id="s1", message_id=10, sender_id=2, content="在吗"),
    ),
    (
        {"type": "alarm", "agent_id": "5", "alarm_id": "7", "task": "起床"},
        InboundEvent.alarm(agent_id=5, alarm_id=7, task="起床"),
    ),
    (
        {"type": "trigger", "agent_id": "5", "trigger_id": "8", "task": "收菜"},
        InboundEvent.trigger(agent_id=5, trigger_id=8, task="收菜"),
    ),
    (
        {"type": "world_event", "agent_id": "5", "name": "下雨", "title": "天气",
         "payload": {"mm": 3}, "note": "带伞", "world_id": "3", "group_id": "9"},
        InboundEvent.world_event(agent_id=5, name="下雨", title="天气",
                                 payload={"mm": 3}, note="带伞", world_id=3, group_id=9),
    ),
    (
        {"type": "friend_request", "agent_id": "5", "requester_id": "9",
         "requester_name": "某人", "message": "加个好友",
         "request_id": "77", "requester_type": "ai"},
        InboundEvent.friend_request(agent_id=5, requester_id=9, requester_name="某人",
                                    message="加个好友", request_id=77, requester_type="ai"),
    ),
    (
        {"type": "resume", "agent_id": "5", "ai_user_id": "6", "conversation_type": "group",
         "content": "上次说到这", "actor_name": "某人", "group_id": "9"},
        InboundEvent.resume(agent_id=5, ai_user_id=6, conversation_type="group",
                            content="上次说到这", actor_name="某人", group_id=9),
    ),
])
def test_two_entry_points_agree(raw, built):
    """同一逻辑输入，from_raw 与工厂必须得到相等的事件。漏归一一个字段就红。"""
    assert InboundEvent.from_raw(raw) == built


@pytest.mark.parametrize("kind, raw, field", [
    ("alarm", {"type": "alarm", "agent_id": "5", "alarm_id": "7", "task": "起床"}, "alarm_id"),
    ("trigger", {"type": "trigger", "agent_id": "5", "trigger_id": "8", "task": "收菜"}, "trigger_id"),
    ("world_event", {"type": "world_event", "agent_id": "5", "name": "n", "title": "t",
                     "world_id": "3"}, "world_id"),
    ("friend_request", {"type": "friend_request", "agent_id": "5", "requester_id": "9",
                        "requester_name": "某人", "request_id": "77"}, "requester_id"),
    ("friend_request", {"type": "friend_request", "agent_id": "5", "requester_id": "9",
                        "requester_name": "某人", "request_id": "77"}, "request_id"),
])
def test_ids_are_int_from_the_raw_entry_too(kind, raw, field):
    """id 字段从旧形状进来也要是 int：否则外驻拿字符串比 id 会静默不匹配。"""
    value = getattr(InboundEvent.from_raw(raw), field)
    assert isinstance(value, int), f"{kind}.{field} 还是 {type(value).__name__}"


def test_friend_request_keeps_its_message():
    """旧形状里附言叫 message，工厂里叫 content：兼容层必须搬过去，不能丢。"""
    event = InboundEvent.from_raw({
        "type": "friend_request", "agent_id": "5", "requester_id": "9",
        "requester_name": "某人", "message": "加个好友",
    })
    assert event.content == "加个好友"


def test_attachments_survive_a_second_normalization():
    """构造期归一会被再跑一次：已构造的 Attachment 不能当作认不出的条目丢掉。"""
    first = InboundEvent.message(group_id=1, content="", attachments=[
        {"file_id": "3", "name": "x.png", "mime_type": "image/png", "size": "12"},
    ])
    again = InboundEvent.from_raw({"kind": "message", "group_id": "1", "attachments": first.attachments})
    assert again.attachments == first.attachments
    assert first.attachments[0].file_id == 3



@pytest.mark.parametrize("name, mime, expected", [
    ("deyi.jpg", "image/jpeg", "image"),
    ("voice.ogg", "audio/ogg; codecs=opus", "audio"),
    ("报告.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "document"),
    ("旧报告.doc", "application/msword", "document"),
    ("说明.pdf", "application/octet-stream", "document"),
    ("笔记.txt", "text/plain", "text"),
    ("配置.json", "application/octet-stream", "text"),
    ("归档.tar.gz", "application/octet-stream", "file"),
    ("视频.mp4", "video/mp4", "file"),
])
def test_attachment_kind_is_derived_from_name_and_mime(name, mime, expected):
    """附件类别只由归一化层派生；相同名称与 MIME 在工厂与旧形状入口得到同一类别。"""
    built = InboundEvent.message(group_id=1, content="", attachments=[
        {"file_id": 1, "name": name, "mime_type": mime, "size": 1},
    ])
    raw = InboundEvent.from_raw({
        "kind": "message", "group_id": "1",
        "attachments": [{"file_id": 1, "name": name, "mime_type": mime, "size": 1}],
    })
    assert built.attachments[0].kind == expected
    assert raw.attachments == built.attachments

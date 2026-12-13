"""语音会话渲染：一条事件写进会话时长什么样。

守三件事：

1. 消息类带上说话人；附件在文本里点名，不能只剩一个空白；
2. 唤醒类渲染成指令，不是用户消息（它没有「谁在说」）；
3. `resume` 与另两支渲染器同口径：按设计不转述，与「认不出」分开报。
"""
import pytest

from app.services.inbound.event import InboundEvent
from app.services.inbound.render.session import SessionNotRendered, session_items
from app.services.realtime.session import ITEM_INSTRUCTION, ITEM_MESSAGE


def test_group_message_carries_the_speaker():
    event = InboundEvent.message(group_id=91, content="在吗", message_id=7, sender_id=5)
    (item,) = session_items(event, speaker_name="书爱")

    assert item.kind == ITEM_MESSAGE
    assert item.role == "user"
    assert item.text == "书爱：在吗"


def test_attachment_only_message_still_has_text():
    event = InboundEvent.message(
        group_id=91, content="", message_id=8, sender_id=5,
        attachments=[{"file_id": 3, "name": "deyi.jpg", "mime_type": "image/jpeg", "size": 10}],
    )
    (item,) = session_items(event, speaker_name="书爱")

    assert "deyi.jpg" in item.text


def test_wake_renders_as_instruction():
    event = InboundEvent.alarm(agent_id=72, alarm_id=1, task="提醒喝水")
    (item,) = session_items(event)

    assert item.kind == ITEM_INSTRUCTION
    assert item.role == "system"
    assert "提醒喝水" in item.text


def test_resume_is_a_decision_not_a_gap():
    event = InboundEvent.resume(agent_id=72, conversation_type="group", group_id=91)
    with pytest.raises(SessionNotRendered):
        session_items(event)

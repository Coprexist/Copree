"""上下文顺序与空闲判定：一次「答上一条」漂移事故的根因回归

2026-09-25 实测：群里 @ 了 AI，它却回了**上一条**消息。两层原因：

1. 群/私聊历史按「新 → 旧」注入，而压缩按「旧 → 新」实现「保留最后 N 条」——
   于是它保留了最旧的 20 条、把最新的（含触发消息）压进摘要，AI 看不到当轮消息；
2. 空闲判定把内容里的「北京时间」当 UTC 裸时间比——只要上海时刻 > 当前 UTC 时刻
   （东八区，一天里大半时间成立）就判成「未来」、退一年兜底 → 变成「一年前」，
   于是每轮都触发压缩（用户：「可是没有 12h 啊」）。

2026-12-13 收口：空闲判定不再解析消息行里的时间戳，改读该会话最后一次**真实模型调用**
（ai_conversation_logs.created_at）。消息到了不等于调用过：agent 49 的 group:81 在 11-06
之后还在收消息，下一次调用发生在 12-08。按消息时间判断时该会话始终显示为活跃；
旧实现因此增加「对话跨度」作为第二条判据，该判据对所有多天会话都成立，不能替代调用时间。
"""
from datetime import datetime, timedelta, timezone


def test_split_for_compression_keeps_newest():
    """保留最后 N 条 = 保留**最新的** N 条（列表约定为正序：旧 → 新）"""
    from app.services.memory.context_compression_service import split_for_compression

    messages = [{"role": "system", "content": "rules"}]
    messages += [{"role": "user", "content": f"第 {i} 条"} for i in range(1, 26)]

    start, end = split_for_compression(messages, keep_last_n=20)

    assert start == 1 and end == 6, (start, end)          # 26 条里只压最旧的 5 条
    tail = messages[end:]
    assert len(tail) == 20, len(tail)
    assert tail[-1]["content"] == "第 25 条", "最新的一条必须在保留段里"


def test_idle_uses_last_real_call():
    """空闲判据是「最后一次真实模型调用距今多久」，与账本里的消息时间无关。"""
    from app.ai.executor import _is_conversation_idle

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    assert _is_conversation_idle(now - timedelta(minutes=5)) is False
    assert _is_conversation_idle(now - timedelta(hours=13)) is True


def test_idle_treats_never_called_as_active():
    """没调用过不算空闲：没有上下文可压，不该在第一次唤醒时白跑一遍压缩。"""
    from app.ai.executor import _is_conversation_idle

    assert _is_conversation_idle(None) is False


def test_idle_fires_for_a_session_that_only_received_messages():
    """回归：消息一直进、但模型 32 天没调用过——旧判据（看消息时间）判不出来。"""
    from app.ai.executor import _is_conversation_idle

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    assert _is_conversation_idle(now - timedelta(days=32)) is True

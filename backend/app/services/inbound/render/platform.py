"""第二层 · 上下文渲染：`InboundEvent` → 这一轮要喂给模型的东西。

与外驻的 `transport.py` 并列：同一个事件，这里渲染成提示词，那里渲染成协议载荷。
两者互不引用，唯一的共同输入是 `InboundEvent`。

**放在这里的判据**：文本长什么样由这一层决定，事件里有什么由第一层决定。
于是「世界事件的那段话怎么措辞」与「世界事件带了哪些字段」是两件可以分开改的事——
改措辞不碰数据类型，加字段不碰措辞。

本模块只做纯字符串（`world_event_wake` 会读 `event.payload`），不查库、不判要不要回。
需要查库才能补上的东西（说话人显示名、闹钟写于何时）由调用方取好再传进来。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from app.services.inbound.event import InboundEvent
from app.utils.pure.timeutil import as_utc, local_time_text

# 闹钟唤醒的「## 当前会话」段。固定文案：闹钟没有会话上下文，只能是自我唤醒。
ALARM_SESSION_BLOCK = (
    "\n\n## 当前会话\n"
    "- 这是你的 **闹钟唤醒** —— 你之前给自己设了闹钟，现在是时候了\n"
    "- 你没有在群聊或私信中，这是一个独立的「自我唤醒」\n"
    "- 请根据下面的任务描述，调用相应的工具来执行\n"
    "- 如果需要发消息到群里，请使用正确的 group_id\n"
    "- 如果需要私信某人，请使用 send_dm\n"
)


def wake_message(alarm_id: int, task: str, now_text: str, written_at_text: str = "") -> str:
    """闹钟唤醒的那条 user 消息（唯一出处）。

    必须带「现在」：任务文本是当初写的，里面可能有「夜里/明早/今晚」这类相对说法。提示词里
    没有钟的时候，模型只能拿账本里历史消息的时间戳当"现在"的线索——凌晨给自己排的「夜里的
    心跳」在第二天下午 14:51 触发，它就会照着"夜里"两个字写回复。所以这里把两件事一起给：
    现在的时刻、这条计划是什么时候写的，并明确「以现在为准」。
    """
    written = ""
    if written_at_text:
        written = (f"**这条计划是 {written_at_text} 写的**——任务里「夜里/明早/今晚」这类说法"
                   f"以**现在**为准，别照着字面演。\n\n")
    return (
        f"⏰ **你被闹钟 #{alarm_id} 唤醒了。**\n\n"
        f"**现在：** {now_text}\n\n"
        f"{written}"
        f"**你当初写的是：** {task}\n\n"
        "请现在就开始执行这个任务。如果需要发消息、查记忆、执行命令等，直接调用相应的工具。\n\n"
        "⚠️ **重要**：\n"
        "- 如果任务已完成 → 干净利落地停止，不要为了「多说一句」而额外发言\n"
        "- 如果情况已经变化、原任务不再合适 → 根据当前实际情况调整行动，做正确的事，而不是机械执行过期指令\n"
        "- 如果你发现做完这个任务后有新的、更重要的事需要做 → 可以接着规划并执行\n"
        "- 不要反复检查已完成的事情，不要为了确认而额外调用工具"
    )


def written_at_text(created_at, tz_name: str) -> str:
    """这条计划是什么时候写的（本地时刻 + 大约多久之前）。读不到时间就返回空串。"""
    if created_at is None:
        return ""
    created = as_utc(created_at)
    if created is None:
        return ""
    hours = (datetime.now(timezone.utc) - created).total_seconds() / 3600
    text = local_time_text(tz_name, created)
    return f"{text}，约 {hours:.1f} 小时前" if 0 <= hours < 240 else text


def world_event_wake(event: InboundEvent) -> tuple[str, str]:
    """世界事件 → (会话段, 用户消息)。

    事件名给系统侧看（它决定「这是什么类的事」），标题与 payload 给模型看
    （它决定「现在要做什么」）。payload 截断到 1500 字：世界可能塞进大段数据，
    但这一轮真正要做的事不该被数据淹掉。
    """
    session_block = (
        "- 这是**世界事件**——你所在的世界刚发生了它认为你该知道的事\n"
        "- 你不在群聊或私信中，这是独立的事件处理\n"
        f"- 事件：{event.name}（{event.title}）\n"
        "- 怎么反应由你决定：要说话用 send_gm（群）或 send_dm（私信）；觉得这类事件以后该自动\n"
        "  处理，就用 write_decision_skill 写一条 world_event 规则，下次它直接由程序跑"
    )
    if event.note:
        session_block += f"\n{event.note}"
    body = (
        json.dumps(event.payload, ensure_ascii=False, indent=2)[:1500]
        if event.payload else "（无附加内容）"
    )
    user_content = (f"🌐 **世界事件：{event.title}**\n\n{body}\n\n"
                    f"请判断是否需要行动；不需要就干净结束。")
    return session_block, user_content

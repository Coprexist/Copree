"""出站边界的守卫：把「工具不许自己发消息」变成一条会红的测试。

守卫的意义不是抓现在的代码，是抓**下一个加工具的人**——他多半照现存工具抄，
如果现存工具里还留着 send_gm_message，他就把那条一起抄走。

五条不变量（口径见 docs/dev/outbound.md 第八节与第十节）：

1. app/tools 下不许直连落库原语：消息只从 deliver 落库。
2. 落库原语必须接受 created_at：时间由投递层在落库那一刻给。
3. 唤醒（wake_group_ai / wake_dm_ai）只在入站调用：发送方不决定谁被叫起来。
4. 发消息的工具必须走 chat.send：正向断言，防「绕过 send_gm_message 的另一种写法」。
5. **语音与附件的说明要交代它进历史后长什么样**：这两类消息进历史后也是一段文本，
   跟普通发言长得差不多，AI 会当它只"说给对方听、不留痕"（见第十节末尾）。
"""
import inspect
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"

# 正面写法的两个落库原语。带左括号：注释里提到它们的名字不算违规
PERSIST_PRIMITIVES = ("send_gm_message(", "send_dm_message(")

# 发消息的工具（迁移完成后就是这五个；新加的发送工具必须进这张表并走 chat.send）
SENDING_TOOLS = (
    "chat_social/send_message.py",
    "chat_social/send_dm.py",
    "chat_social/send_file.py",
    "chat_social/send_voice.py",
    "chat_social/cross_post.py",
)


def _py_files(root: Path):
    return sorted(p for p in root.rglob("*.py"))


def test_tools_never_call_persistence_primitives():
    offenders = []
    for path in _py_files(APP / "tools"):
        if path.name == "__init__.py":
            continue
        text = path.read_text(encoding="utf-8")
        for token in PERSIST_PRIMITIVES:
            if token in text:
                offenders.append(f"{path.relative_to(APP.parent)}: {token}")
    assert not offenders, (
        "工具不许自己落库——构造 SendRequest 交给 intake + deliver：\n  "
        + "\n  ".join(offenders)
    )


def test_primitives_accept_created_at():
    """时间只有一个来源：投递层。原语必须能收下它给的时刻。"""
    from app.chat.dm import send_dm_message
    from app.chat.gm import send_gm_message

    for fn in (send_gm_message, send_dm_message):
        params = inspect.signature(fn).parameters
        assert "created_at" in params, f"{fn.__name__} 必须接受 created_at（时间由 deliver 给）"


def test_wake_only_from_inbound():
    """目标会话要不要被唤醒，是入站的事；发送路径上出现 wake_* 就是越界。"""
    allowed = {"group_delivery.py", "dm_delivery.py", "ws.py"}
    offenders = []
    for path in _py_files(APP):
        if path.name in allowed:
            continue
        text = path.read_text(encoding="utf-8")
        for token in ("wake_group_ai(", "wake_dm_ai("):
            if token in text:
                offenders.append(f"{path.relative_to(APP.parent)}: {token}")
    assert not offenders, (
        "出站路径不许决定唤醒谁（唤醒由入站按 trigger/@/意愿判）：\n  "
        + "\n  ".join(offenders)
    )


def test_voice_and_file_tools_disclose_their_history_shape():
    """语音与附件的说明里必须交代「它作为你自己的一条…进消息历史」。

    这两类消息进历史后也是一段文本（旧账本「[语音] 文稿」一行、新账本语音段），跟普通
    发言长得差不多：不说明，AI 会当它只"说给对方听、不留痕"，用文字把同样的话再发一遍；
    下一轮又可能把那条当成别人说的（2026-12-01 反馈：send_voice 的说明里漏了这句）。
    """
    from app.tools.chat_social.send_file import SendFile
    from app.tools.chat_social.send_voice import SendVoice

    for cls in (SendVoice, SendFile):
        assert "进消息历史" in cls.description and "你自己" in cls.description, (
            f"{cls.name} 的说明里缺「发出后它会作为你自己的…进消息历史」："
            "这类消息没有正文，AI 下一轮认不出那是不是自己说的"
        )


def test_sending_tools_use_the_two_layers():
    """正向断言：这五个工具都必须从 chat.send 走，而不是自己拼一套。"""
    missing = []
    for rel in SENDING_TOOLS:
        text = (APP / "tools" / rel).read_text(encoding="utf-8")
        if "from app.chat.send import" not in text:
            missing.append(rel)
    assert not missing, f"这些工具还没走受理/投递两层：{missing}"

"""第一层：把任何触发说成同一份载荷。

这一层只回答一个问题——**这次发生了什么**。它不拼提示词、不判断要不要回、
不查库、不转协议。那些都属于第二层（`app/services/inbound/render/`）。

形状是一条**扁平字段表**：群消息、私信、闹钟、触发器、世界事件、窗口续跑都往
同一组键里填，填不出来的留空，由 `kind` 决定哪些键有意义。不做按来源分叉的嵌套——
那样下游仍然要「先看是哪一种、再决定读哪一块」，等于没统一。

两条硬规矩：

1. **除本模块之外没有第二个地方生成事件。** 投递点不写 dict，调下面某个工厂。
2. **下游只认 `InboundEvent`，不认 dict。** 迁移期由 `from_raw()` 兜住旧形状；
   工厂覆盖完之后，它只剩「拒绝认不出的形状」这一个作用。
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Iterable

from app.utils.pure.attachment_kind import attachment_kind

# ── 类型 ──
# 每一种触发对应一个 kind。前两个是「谁说了话」，其余是「平台主动叫醒」。
KIND_MESSAGE = "message"
KIND_DM = "dm"
KIND_ALARM = "alarm"
KIND_TRIGGER = "trigger"
KIND_WORLD_EVENT = "world_event"
KIND_RESUME = "resume"
KIND_FRIEND_REQUEST = "friend_request"

ALL_KINDS = frozenset({
    KIND_MESSAGE, KIND_DM, KIND_ALARM, KIND_TRIGGER, KIND_WORLD_EVENT, KIND_RESUME,
    KIND_FRIEND_REQUEST,
})

# 平台主动发起的唤醒（不是消息）。这个判定属于第一层的类型系统，不属于任何
# 下游——外驻要它（接管后不跑内置推理），平台侧也要它（走独立唤醒链路）。
WAKE_KINDS = frozenset({
    KIND_ALARM, KIND_TRIGGER, KIND_WORLD_EVENT, KIND_RESUME, KIND_FRIEND_REQUEST,
})

# 带会话定位的（消息类）：有地方可去，能挂到帧上。
CONVERSATION_KINDS = frozenset({KIND_MESSAGE, KIND_DM})

# 事件的语义版本。消费方（外驻运行时）拿它判断「这条事件的字段含义我认不认得」。
#
# **加字段不升版本**：消费方按字段名取值，不认识的键忽略即可，升了反而逼所有人跟着改。
# 升版本的只有三种改动：已有字段的**含义**变了、帧的拼法变了、kind 名或集合变了。
# 版本号只在一处：外驻载荷的信封字段由 render/transport.py 的唯一出口统一写，
# 不在每种载荷里各写一遍——否则加一种事件就多一处可漏。
SCHEMA_VERSION = 1


def _int(value: Any) -> int | None:
    """宽松转 int：外面来的 id 可能是字符串，脏值一律当没有。"""
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class Attachment:
    """消息附件的可转述信息。

    平台存储字段中的 `path` 指向服务器内部位置，外驻无法使用，转述时丢弃。
    保留 `file_id`、展示名、MIME、大小与类别：`file_id` 供外驻按需读取附件，
    `kind` 由展示名与 MIME 派生，供渲染与预取按类别处理，不含字节、正文或渲染结果。
    """

    file_id: int | None = None
    name: str = ""
    mime_type: str = ""
    size: int = 0
    # 类别由名称与 MIME 派生；不由调用方写入，避免同一附件在不同入口出现不同类别。
    kind: str = field(default="", init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", attachment_kind(self.name, self.mime_type))


def _attachments(raw: Iterable[Any] | None) -> tuple[Attachment, ...]:
    """把平台那一侧的附件数组归一成可转述的形状，认不出的条目丢掉。

    已构造好的 `Attachment` 原样保留：构造期归一会再跑一次，不能把上一轮的
    结果当成认不出的条目丢掉。
    """
    if not raw:
        return ()
    out: list[Attachment] = []
    for item in raw:
        if isinstance(item, Attachment):
            out.append(item)
            continue
        if not isinstance(item, dict):
            continue
        out.append(Attachment(
            file_id=_int(item.get("file_id")),
            name=str(item.get("name") or ""),
            mime_type=str(item.get("mime_type") or ""),
            size=int(item.get("size") or 0),
        ))
    return tuple(out)


def _opt_str(value: Any) -> str | None:
    """可选的字符串：缺席保持 None，其余转字符串。"""
    return None if value is None else str(value)


def _count(value: Any) -> int:
    """计数类字段：认不出就是 0，不把脏值传下去。"""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _mapping(value: Any) -> dict:
    """结构化载荷：不是 dict 就当作没有。"""
    return value if isinstance(value, dict) else {}


def _int_tuple(value: Any) -> tuple[int, ...] | None:
    """「只叫这几个」的 id 集合：缺席保持 None，脏值丢掉。"""
    if not value:
        return None
    return tuple(ids) if (ids := [x for x in (_int(v) for v in value) if x is not None]) else None


# 构造期归一：**类型自己拥有规则**，任何构造路径都绕不过去。
# 每一项是 (字段名, 转换函数, 已正确的类型)：类型已经对了就跳过——工厂传的本来就是
# 正确类型，这条快速路径让常见构造不必付出转换的代价，只有旧形状才真的转。
# 加字段只在这张表里加一行，不在工厂与 from_raw 各写一遍。
# 第四项 none_ok：None 本身就是合法值（可选字段），直接跳过；
# 只有默认值不是 None 的字段（计数、附件、载荷）才把 None 也转一遍。
_COERCERS: tuple[tuple[str, Any, type, bool], ...] = (
    # id：外面来的可能是字符串，脏值当没有
    ("agent_id", _int, int, True),
    ("ai_user_id", _int, int, True),
    ("group_id", _int, int, True),
    ("message_id", _int, int, True),
    ("sender_id", _int, int, True),
    ("alarm_id", _int, int, True),
    ("trigger_id", _int, int, True),
    ("world_id", _int, int, True),
    ("requester_id", _int, int, True),
    ("request_id", _int, int, True),
    # 其余类型面
    ("session_id", _opt_str, str, True),
    ("chain_depth", _count, int, False),
    ("attachments", _attachments, tuple, False),
    ("payload", _mapping, dict, False),
    ("only_ai_ids", _int_tuple, tuple, True),
)


@dataclass(frozen=True)
class InboundEvent:
    """一次触发。纯数据：没有业务行为，唯一的处理是构造期把字段收成声明的类型。

    `_COERCERS` 是这张表的唯一出处：工厂与 `from_raw()` 都只填字段，转换在
    `__post_init__` 里跑一次。两条入口对同一份输入必须得到相等的对象，
    `tests/test_inbound_transport.py` 钉住这一点。

    字段分三组，只是阅读上的分组，形状仍然是扁平的：

    - **是什么**：`kind` / `content` / `message_type` / `attachments`
    - **在哪、谁**：`agent_id` / `ai_user_id` / `conversation_type` / `group_id` /
      `session_id` / `message_id` / `sender_type` / `sender_id` / `actor_name`
    - **为什么叫醒**：`alarm_id` / `trigger_id` / `task` / `world_id` / `name` /
      `title` / `payload` / `note` / `requester_id`

    加字段的规矩：**两个出口（进上下文 / 发出去）至少有一个用得上**。只服务单边的
    派生值（例如显示名）不进这里，由渲染器按 id 自己取。
    """

    kind: str
    content: str = ""

    # 谁的事件：agent_id 是「哪个 AI 被唤醒」（消息类由扇出循环填），
    # ai_user_id 是它的登录用户，只有部分来源（续跑）显式带着。
    agent_id: int | None = None
    ai_user_id: int | None = None

    # 会话定位
    conversation_type: str | None = None
    group_id: int | None = None
    session_id: str | None = None
    message_id: int | None = None
    message_type: str = "normal"

    # 附件面：发表情、甩文件时 content 是空的，只有它能让事件不空着。
    attachments: tuple[Attachment, ...] = ()

    # 说话人。actor_name 是平台起名前的原始名字（续跑时是帧上记的那个），
    # 消息类通常为空——显示名由渲染器按 sender_id 查，状态由平台管。
    sender_type: str | None = None
    sender_id: int | None = None
    sender_name: str = ""            # 平台解析后的发送者显示名；消息渲染直接使用
    actor_name: str = ""
    requester_id: int | None = None   # 好友申请：申请人（不是会话对方，尚无会话）
    requester_type: str = "human"     # 好友申请：申请人类型，human | ai
    request_id: int | None = None     # 好友申请：申请记录 ID，供 handle_friend_request 使用

    # 链路
    chain_depth: int = 0
    force_own_key: bool = False
    source_public_id: str | None = None
    only_ai_ids: tuple[int, ...] | None = None

    # 唤醒类专属
    alarm_id: int | None = None
    trigger_id: int | None = None
    task: str | None = None
    world_id: int | None = None
    name: str | None = None
    title: str | None = None
    payload: dict = field(default_factory=dict)
    note: str = ""

    def __post_init__(self) -> None:
        """构造期归一：工厂与 from_raw 共用同一张表，两条入口不会再各转一半。

        frozen 只在赋值完成后生效，构造期仍可改；出来后对外不可变。
        """
        for name, coerce, expected, none_ok in _COERCERS:
            value = getattr(self, name)
            if type(value) is expected or (none_ok and value is None):
                continue                      # 快速路径：工厂传的已经是正确类型
            object.__setattr__(self, name, coerce(value))

    # ── 判据 ──

    @property
    def is_wake(self) -> bool:
        """这次是平台主动叫醒，不是有人说话。"""
        return self.kind in WAKE_KINDS

    @property
    def is_conversation(self) -> bool:
        """这次有会话可去（群或私信）。"""
        return self.kind in CONVERSATION_KINDS

    # ── 工厂：每种来源一处，形状只有这一份 ──

    @classmethod
    def message(
        cls, *, group_id: int, content: str, message_id: int | None = None,
        sender_type: str | None = "human", sender_id: int | None = None,
        sender_name: str = "",
        chain_depth: int = 0, message_type: str = "normal",
        source_public_id: str | None = None, only_ai_ids: Iterable[int] | None = None,
        attachments: Iterable[Any] | None = None, agent_id: int | None = None,
    ) -> "InboundEvent":
        """群里有人说话（人类，或另一个 AI 接话）。"""
        return cls(
            kind=KIND_MESSAGE, content=content or "",
            conversation_type="group", group_id=group_id, message_id=message_id,
            sender_type=sender_type, sender_id=sender_id, sender_name=sender_name,
            chain_depth=chain_depth, message_type=message_type or "normal",
            attachments=attachments,
            source_public_id=source_public_id,
            only_ai_ids=only_ai_ids,
            agent_id=agent_id,
        )

    @classmethod
    def dm(
        cls, *, session_id: str, content: str, message_id: int | None = None,
        sender_type: str | None = "human", sender_id: int | None = None,
        sender_name: str = "", message_type: str = "normal",
        chain_depth: int = 0, force_own_key: bool = False,
        only_ai_ids: Iterable[int] | None = None,
        attachments: Iterable[Any] | None = None, agent_id: int | None = None,
    ) -> "InboundEvent":
        """私信。`message_type` 与群消息同形：normal、group_invitation、system。"""
        return cls(
            kind=KIND_DM, content=content or "",
            conversation_type="dm", session_id=session_id, message_id=message_id,
            sender_type=sender_type, sender_id=sender_id, sender_name=sender_name,
            chain_depth=chain_depth, force_own_key=bool(force_own_key),
            message_type=message_type or "normal",
            attachments=attachments,
            only_ai_ids=only_ai_ids,
            agent_id=agent_id,
        )

    @classmethod
    def alarm(
        cls, *, agent_id: int, alarm_id: int | None, task: str,
    ) -> "InboundEvent":
        """闹钟到点。"""
        return cls(
            kind=KIND_ALARM, agent_id=agent_id,
            alarm_id=alarm_id, task=task or "",
        )

    @classmethod
    def trigger(
        cls, *, agent_id: int, trigger_id: int | None, task: str,
    ) -> "InboundEvent":
        """触发器到点（走与闹钟同一条执行链）。"""
        return cls(
            kind=KIND_TRIGGER, agent_id=agent_id,
            trigger_id=trigger_id, task=task or "",
        )

    @classmethod
    def world_event(
        cls, *, agent_id: int, name: str, title: str,
        payload: dict | None = None, note: str = "",
        world_id: int | None = None, group_id: int | None = None,
    ) -> "InboundEvent":
        """世界发来的一件事。"""
        return cls(
            kind=KIND_WORLD_EVENT, agent_id=agent_id,
            world_id=world_id, group_id=group_id,
            name=str(name or ""), title=str(title or ""),
            payload=payload, note=str(note or ""),
        )

    @classmethod
    def friend_request(
        cls, *, agent_id: int, requester_id: int, requester_name: str, message: str = "",
        request_id: int | None = None, requester_type: str = "human",
    ) -> "InboundEvent":
        """有人加这个 AI：是否通过由它自己判断。

        `actor_name` 是申请人名字，`content` 是附言——与消息类同一个位置，
        因为对模型来说它们本来就是同一句话的两个部分。`request_id` 是申请记录 ID，
        外驻与内置 AI 处理申请时都要用它调用 `handle_friend_request`。这条**不走队列**，
        由 `friend_service.send_friend_request` 在创建申请后直接调用（见 HANDLERS 注释）。
        """
        return cls(
            kind=KIND_FRIEND_REQUEST, agent_id=agent_id,
            requester_id=requester_id, requester_type=str(requester_type or "human"),
            request_id=request_id,
            actor_name=str(requester_name or ""), content=str(message or ""),
        )

    @classmethod
    def resume(
        cls, *, agent_id: int, conversation_type: str, content: str = "",
        actor_name: str = "", ai_user_id: int | None = None,
        group_id: int | None = None, session_id: str | None = None,
    ) -> "InboundEvent":
        """窗口轮到了：不是新刺激，只是「接着跑这一帧」。

        `content` / `actor_name` 是帧上记的最后一次刺激，用来给这一轮一个落点；
        真正的上下文由这一轮自己读会话历史。
        """
        return cls(
            kind=KIND_RESUME, agent_id=agent_id, ai_user_id=ai_user_id,
            conversation_type=conversation_type,
            content=content or "", actor_name=actor_name or "",
            group_id=group_id, session_id=session_id,
        )

    # ── 兼容层：旧形状进来，统一对象出去 ──

    @classmethod
    def from_raw(cls, raw: dict) -> "InboundEvent":
        """把一条原始 dict 归一到 `InboundEvent`。

        `message_queue` 出来的每一条都过这里——这样即使还有没改完的投递点，
        下游看到的也已经是同一个对象。等工厂覆盖完所有投递点，它就只剩
        「拒绝认不出的形状」的作用。
        """
        if isinstance(raw, cls):
            return raw
        if not isinstance(raw, dict):
            raise TypeError(f"事件必须是 dict 或 InboundEvent，收到 {type(raw).__name__}")
        clean = {k: v for k, v in raw.items() if k in _FIELDS}

        kind = str(raw.get("type") or "")
        if kind not in ALL_KINDS:
            # 没有 type 的是「有人说话」：私信看 conversation_type，其余按群消息
            # （历史上群消息一直不带 type，这里如实承接，不改成必填）
            kind = KIND_DM if raw.get("conversation_type") == "dm" else KIND_MESSAGE
        clean["kind"] = kind

        if kind in CONVERSATION_KINDS:
            conv = raw.get("conversation_type") or ("dm" if kind == KIND_DM else "group")
            clean["conversation_type"] = conv
            # 工厂对消息类的默认值是「人说的」；旧形状不带这个键时按同一个默认走，
            # 否则同一个发送方会从两条入口得到不同的身份。
            clean.setdefault("sender_type", "human")

        # 旧形状的键名差异收在这里——这是兼容层唯一的职责，类型转换交给构造期。
        # 续跑事件历史上用 sender_name 带「上一次是谁说的」，归到 actor_name；
        # 好友申请的附言在旧形状里叫 message，工厂里叫 content。
        if not clean.get("actor_name") and raw.get("sender_name"):
            clean["actor_name"] = str(raw["sender_name"])
        if kind == KIND_FRIEND_REQUEST:
            if not clean.get("actor_name") and raw.get("requester_name"):
                clean["actor_name"] = str(raw["requester_name"])
            if not clean.get("content") and raw.get("message"):
                clean["content"] = str(raw["message"])
        clean["content"] = str(clean.get("content") or "")
        return cls(**clean)


# from_raw 的字段白名单：丢弃认不出的键（外面可能塞进平台内部字段）。
_FIELDS = frozenset(f.name for f in fields(InboundEvent))


def is_wake(event: InboundEvent | dict | None) -> bool:
    """这次是不是平台主动叫醒（接受对象与旧 dict 两种入参）。"""
    if event is None:
        return False
    if isinstance(event, InboundEvent):
        return event.is_wake
    return str(event.get("type") or "") in WAKE_KINDS


__all__ = [
    "Attachment", "InboundEvent", "is_wake", "SCHEMA_VERSION",
    "KIND_MESSAGE", "KIND_DM", "KIND_ALARM", "KIND_TRIGGER", "KIND_WORLD_EVENT",
    "KIND_RESUME", "KIND_FRIEND_REQUEST", "ALL_KINDS", "WAKE_KINDS", "CONVERSATION_KINDS",
]

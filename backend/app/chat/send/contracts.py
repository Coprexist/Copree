"""出站消息的界：一条请求（SendRequest）与一个信封（Envelope）。

为什么单开一层而不是塞进 gm.py / dm.py：群与私信是两套表、两个落库函数，但「以谁的身份、
发到哪、算不算数」这套判断必须只有一份——否则每加一个发送入口（AI 工具、平台通知、人的路由、
世界）就要把权限与身份再抄一遍，抄漏一个就是线上事故。

约定：
- 全部不可变（frozen + slots）。受理层审过之后，没有谁能再改这条消息；投递层看到的必须
  就是受理层审过的那一条。
- 本文件只描述形状，**不许 import app.\\***——契约若依赖数据库或业务模块，
  「两块之间只有 Envelope」就退化成一句口号。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

MessageKind = Literal["text", "voice", "image", "file", "invitation"]
ActorKind = Literal["ai", "human", "assistant", "system"]
AddressKind = Literal["group", "dm"]


@dataclass(frozen=True, slots=True)
class Address:
    """发到哪。显式，**没有「默认当前会话」**——cross_post 就是不能有默认值的证据。"""

    kind: AddressKind
    id: int | str

    @classmethod
    def group(cls, group_id: int) -> "Address":
        return cls("group", int(group_id))

    @classmethod
    def dm(cls, session_id: str) -> "Address":
        return cls("dm", str(session_id))


@dataclass(frozen=True, slots=True)
class Actor:
    """谁在发。id 的语义由 kind 决定，受理层负责换算成消息表里的身份：

    | kind      | id 指向             | 认定后                              |
    |-----------|---------------------|-------------------------------------|
    | ai        | agents.id           | ("ai", users.id)                    |
    | human     | users.id            | ("human", users.id)                 |
    | assistant | group_assistants.id | ("assistant", group_assistants.id)  |
    | system    | agents.id           | ("ai", users.id) + message_type=system |

    为什么 ai 收 agents.id：工具拿到的就是它。两个 id 空间数值重叠（见 gm.ai_sender_id
    的注释），让每个调用方自己换算是所有「你不是该群成员」事故的来源——只在这里换一次。
    """

    kind: ActorKind
    id: int

    @classmethod
    def ai(cls, agent_id: int) -> "Actor":
        return cls("ai", int(agent_id))

    @classmethod
    def human(cls, user_id: int) -> "Actor":
        return cls("human", int(user_id))

    @classmethod
    def assistant(cls, assistant_id: int) -> "Actor":
        return cls("assistant", int(assistant_id))

    @classmethod
    def system(cls, agent_id: int) -> "Actor":
        return cls("system", int(agent_id))


@dataclass(frozen=True, slots=True)
class SendRequest:
    """调用方给的：我要发这个。"""

    address: Address
    sender: Actor
    # 幂等键：一次工具调用一个（{turn_id}:{call_id}）。重试、后台续跑、一处多处 drain
    # 都可能让同一条被处理两次，靠它去重；两次真实发言则是两个不同的 origin。
    origin: str
    content: str = ""
    attachments: tuple[dict[str, Any], ...] = ()
    kind: MessageKind = "text"
    reply_to: int | None = None
    message_type: str = "normal"
    # 入口通道：None=站内 / "qq" / "import"。渲染层靠它画来源 chip，投递层原样透传。
    via: str | None = None
    # 显示名提示：executor 知道本轮的人格名，比 users 行更准；留空则由受理层查库。
    sender_name: str | None = None


@dataclass(frozen=True, slots=True)
class Envelope:
    """受理产出的：一条已经合规的消息。投递层只认它。"""

    request: SendRequest
    resolved_sender: tuple[str, int]
    sender_name: str
    sender_avatar_url: str | None
    # 受理通过的时刻，不是落库时刻——两者差在「受理排队了多久」，别混用
    accepted_at: datetime

    @property
    def sender_type(self) -> str:
        return self.resolved_sender[0]

    @property
    def sender_id(self) -> int:
        return self.resolved_sender[1]


@dataclass(frozen=True, slots=True)
class Delivered:
    """投递产出的：一条已经落库（并已广播）的消息。"""

    envelope: Envelope
    message_id: int
    # 广播用的消息字典：群与私信形状不同，由投递层产出，调用方不要再自己拼
    payload: dict[str, Any]


class IntakeRejected(ValueError):
    """受理拒绝。带一个稳定的 reason 码——调用方据此给话术，不要解析中文文案。"""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message

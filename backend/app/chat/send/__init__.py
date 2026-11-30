"""出站发送：受理（intake）与投递（deliver）两块，中间只有一个 Envelope。

设计口径见 docs/dev/outbound.md。外部只需要这几样：契约 + accept/accept_many + deliver，
其余的（落库原语、_seen、代价表）都不该从别处 import：
"""
from app.chat.send.contracts import (
    Actor,
    Address,
    Delivered,
    Envelope,
    IntakeRejected,
    SendRequest,
)
from app.chat.send.deliver import deliver
from app.chat.send.intake import accept, accept_many

__all__ = [
    "Actor",
    "Address",
    "Delivered",
    "Envelope",
    "IntakeRejected",
    "SendRequest",
    "accept",
    "accept_many",
    "deliver",
]

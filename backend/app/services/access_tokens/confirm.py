"""确认票据：把「刚刚验过密码」变成一张 5 分钟、绑定用途的短票。

为什么不在每个写请求里直接传密码：密码一旦进请求体，就会被访问日志、APM、
浏览器 devtools 抄走；拆成「换票 + 用票」两步后，密码只出现在一个端点上。

票据与登录态共用 JWT 密钥，但**不带 `user_id`**：所有既有入口（get_current_user、
ws、world_realtime、外驻 Bearer）认的都是 `user_id`，少这个字段它们自然不认。
get_current_user 另加一条显式拒绝，让错误信息说人话，而不是「令牌数据不完整」。
"""
from __future__ import annotations

from datetime import timedelta

from app.utils.auth import create_access_token, decode_access_token

# 用途即权限：票据只能在签发时声明的那一类写操作里使用
PURPOSES = ("token_write", "device_approve")

# 5 分钟：够用户从输密码走到确认弹层，又短到被截图抄走也没多少机会
TTL_SECONDS = 300

_TYP = "confirm"


def issue(*, user_id: int, purpose: str) -> str:
    """签发一张确认票据。purpose 必须在词表里——这里错了，后面每道校验都跟着错。"""
    if purpose not in PURPOSES:
        raise ValueError(f"未知的确认用途：{purpose}")
    # sub 必须是字符串：python-jose 解码时会校验 `Subject must be a string`，
    # 传 int 出来的票自己都解不开（表现为「token 无效」，很难看出是类型问题）。
    return create_access_token(
        {"typ": _TYP, "sub": str(int(user_id)), "act": purpose},
        expires_delta=timedelta(seconds=TTL_SECONDS),
    )


def read(ticket: str | None, *, purpose: str) -> int | None:
    """校验票据，通过则返回 user_id；任何一项不符都返回 None。

    调用方统一回 403 confirm_required——不区分「过期」「用途不符」「签名不对」，
    否则等于给攻击者一个辨别真伪的探针。
    """
    if not ticket:
        return None
    result = decode_access_token(ticket)
    if result.is_err():
        return None
    payload = result.ok
    if payload.get("typ") != _TYP or payload.get("act") != purpose:
        return None
    subject = payload.get("sub")
    if not isinstance(subject, str):
        return None
    try:
        return int(subject)
    except ValueError:
        return None

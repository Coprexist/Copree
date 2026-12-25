"""send_file 与 send_voice 的目标解析：群聊与私信二选一。

取值规则：
- 显式传 group_id 或 target_user_id 时按显式值判定；空字符串、0、null 视为未填；
- 只显式传 target_user_id 时发私信，不被当前会话的默认群聊 ID 顶掉；
- 只显式传 group_id 时发到该群；
- 两个都未传时，群聊会话默认发到当前群；私信会话要求显式指定目标。
"""
from __future__ import annotations


def _target_id(name: str, value) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{name} 必须是正整数 ID")
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        value = text
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(f"{name} 必须是正整数 ID")
        value = int(value)
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} 必须是正整数 ID") from None
    if number == 0:
        return None
    if number < 0:
        raise ValueError(f"{name} 必须是正整数 ID")
    return number


def resolve_target(
    arguments: dict, default_group_id: int | None,
) -> tuple[int | None, int | None, str | None]:
    """返回 (目标群 ID, 目标用户 ID, 错误消息)；群与用户至多一个非空。"""
    args = arguments or {}
    try:
        group = _target_id("group_id", args.get("group_id"))
        user = _target_id("target_user_id", args.get("target_user_id"))
    except ValueError as exc:
        return None, None, str(exc)
    if group is not None and user is not None:
        return None, None, "不能同时指定 group_id 和 target_user_id，请二选一"
    if user is not None:
        return None, user, None
    if group is not None:
        return group, None, None
    if default_group_id is not None:
        return int(default_group_id), None, None
    return None, None, "请指定 group_id（群聊）或 target_user_id（私信）"


__all__ = ["resolve_target"]

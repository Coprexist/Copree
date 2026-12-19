"""file_fetch 的取数层：按消息取，或「最近一条带附件的消息」

为什么单独一层：**哪条消息算数、attachments 怎么解析**（群聊是 JSONB、私信是 Text 存的
JSON 字符串）是领域事实；工具只该决定「收哪几个、怎么回执」。两件事混在工具类里时，
换个取数口径（比如以后按 file_id 反查所在消息）就得去动工具，而工具是被模型当作契约看的。

编号口径来自 multimodal.attachment_sequence：上下文里给 AI 看的 `- 图片 2` 与
file_fetch(indexes=[2]) 必须是同一个东西，所以两侧都只认这一份函数。
"""
from __future__ import annotations

import json
from typing import Any, Iterable, NamedTuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.utils.multimodal import attachment_sequence, file_id_of, is_file_attachment

# 「最近一条带附件的消息」最多往回看几条，见 message_attachments 的说明
RECENT_SCAN = 200


async def message_attachments(
    db: AsyncSession, *,
    group_id: int | None = None,
    session_id: str | None = None,
    message_id: int | None = None,
) -> list[dict]:
    """两种取数入口：按消息（给了 message_id），或最近一条带附件的消息。

    message_id 是为「用户引用着某条消息说：把那张图再发一遍」——那时"最近一条带附件的
    消息"未必是它（同期 AI 自己可能刚发过语音），只有用户能说清是哪条，取数层就认这个
    标识。它必须属于当前会话：跨会话的 id 一律当不存在，不顺着 id 读到别人的对话里。

    group_id / session_id 只会给一个（工具按上下文决定），与调用方的既有约定一致。
    """
    if session_id:
        table, column, key, params = "dm_messages", "session_id", "sid", {"sid": session_id}
    elif group_id:
        table, column, key, params = "messages", "group_id", "gid", {"gid": group_id}
    else:
        return []

    if message_id:
        sql = (
            f"SELECT attachments FROM {table} "
            f"WHERE {column} = :{key} AND id = :mid AND attachments IS NOT NULL "
            "AND revoked_at IS NULL"
        )
        row = (await db.execute(text(sql), {**params, "mid": int(message_id)})).first()
        return _attachment_list(row[0]) if row else []

    # 为什么不把「有没有附件」交给 SQL 判断：群聊（JSONB）与私信（TEXT）两种存储里，
    # "没有附件"至少有过四种写法（SQL NULL / JSON null / 空数组 / 字符串 "null"）。
    # SQL 里各写一份判据就是同一件事两份口径，换一种方言漏一处；这里只做一次 IS NOT NULL
    # 的粗筛，真正的判定落在 _attachment_list 里，与存储形态无关。
    sql = (
        f"SELECT attachments FROM {table} "
        f"WHERE {column} = :{key} AND attachments IS NOT NULL AND revoked_at IS NULL "
        "ORDER BY id DESC LIMIT :scan"
    )
    rows = (await db.execute(text(sql), {**params, "scan": RECENT_SCAN})).all()
    for (payload,) in rows:
        attachments = _attachment_list(payload)
        if attachments:
            return attachments
    return []


def _is_postgres(db: AsyncSession) -> bool:
    try:
        from app.db_providers import get_provider

        return getattr(get_provider(), "name", "") == "postgres"
    except Exception:  # noqa: BLE001 —— 判不出方言时退回应用层扫描
        return False


def _match_file(rows, fid: int) -> dict | None:
    for (payload,) in rows:
        for att in _attachment_list(payload):
            if is_file_attachment(att) and file_id_of(att) == fid:
                return att
    return None


async def attachment_in_conversation(
    db: AsyncSession, *,
    group_id: int | None = None,
    session_id: str | None = None,
    file_id: int | None = None,
) -> dict | None:
    """在当前会话的可见消息里找 file_id 对应的附件快照；不属于该会话返回 None。

    撤回的消息不算可见（SQL 里过滤 revoked_at）；历史消息不限条数：
    - 群聊在 Postgres 上用 attachments JSONB 包含匹配直接定位（不把整段历史拉进内存）；
    - 私信 attachments 是 TEXT 存 JSON，逐条从新到旧解析（会话消息量小）；
    - SQLite 等非 Postgres 环境退回同样的应用层扫描。
    """
    if not file_id:
        return None
    try:
        fid = int(file_id)
    except (TypeError, ValueError):
        return None
    if session_id:
        sql = (
            "SELECT attachments FROM dm_messages "
            "WHERE session_id = :sid AND attachments IS NOT NULL AND revoked_at IS NULL "
            "ORDER BY id DESC"
        )
        rows = (await db.execute(text(sql), {"sid": session_id})).all()
        return _match_file(rows, fid)
    if not group_id:
        return None
    if _is_postgres(db):
        sql = (
            "SELECT attachments FROM messages "
            "WHERE group_id = :gid AND attachments IS NOT NULL AND revoked_at IS NULL "
            "AND attachments @> CAST(:pattern AS JSONB) "
            "ORDER BY id DESC LIMIT 1"
        )
        row = (await db.execute(text(sql), {
            "gid": group_id, "pattern": json.dumps([{"file_id": fid}]),
        })).first()
        if row:
            return _match_file([row], fid)
        return None
    sql = (
        "SELECT attachments FROM messages "
        "WHERE group_id = :gid AND attachments IS NOT NULL AND revoked_at IS NULL "
        "ORDER BY id DESC"
    )
    rows = (await db.execute(text(sql), {"gid": group_id})).all()
    return _match_file(rows, fid)


def _attachment_list(payload: Any) -> list[dict]:
    """库里的 attachments → 附件列表；"没有附件"的任何形态都归一成空列表。

    归一成"空列表就是没有"之后，上层只需要判一种情况。私信的 TEXT 列要先解一次 JSON，
    群聊的 JSONB 直接给 list；解析失败、类型不对、混进非 dict 的项，一律当没有/丢掉——
    取数层不该抛异常，它只是回答"这条消息有什么可收的"。
    """
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            return []
    if not isinstance(payload, list):
        return []
    return [att for att in payload if isinstance(att, dict)]


class FetchSelection(NamedTuple):
    """一次收取的选区：要收哪些、哪些编号不存在、这条消息可选哪些编号"""

    file_ids: tuple[int, ...] = ()
    missing_indexes: tuple[int, ...] = ()
    available_indexes: tuple[int, ...] = ()

    @property
    def is_empty(self) -> bool:
        """选完一个也不剩，且不是「编号不存在」那种错误"""
        return not self.file_ids and not self.missing_indexes


def select_for_fetch(
    attachments: Iterable[dict],
    *,
    file_ids: Iterable[int] | None = None,
    indexes: Iterable[int] | None = None,
) -> FetchSelection:
    """把两种指认（按 id / 按消息里的编号）收敛成一份选区

    - 给 file_ids：按 id 收，不校验它们属于这条消息（附件可能是历史里的）；
    - 给 indexes：按编号收，编号取自 attachment_sequence，缺号如实报出来；
    - 都不给：收这条消息里**全部**可收附件（旧实现只取第一个，是漏收不是约定）。
    """
    seq = attachment_sequence(list(attachments))
    available = tuple(n for n, _ in seq)

    wanted_ids = _coerce_ids(file_ids)
    if wanted_ids:
        return FetchSelection(file_ids=wanted_ids, available_indexes=available)

    wanted_indexes = _coerce_ids(indexes)
    if not wanted_indexes:
        return FetchSelection(
            file_ids=tuple(int(att["file_id"]) for _, att in seq if att.get("file_id")),
            available_indexes=available,
        )

    by_index = {n: att for n, att in seq}
    picked: list[int] = []
    missing: list[int] = []
    for i in wanted_indexes:
        att = by_index.get(i)
        fid = att.get("file_id") if att else None
        if fid is None:
            missing.append(i)
        else:
            picked.append(int(fid))
    return FetchSelection(
        file_ids=tuple(picked), missing_indexes=tuple(missing), available_indexes=available,
    )


def _coerce_ids(value) -> tuple[int, ...]:
    """入参统一成 int 元组：宽容单值（模型偶尔把 [1] 写成 1），非法值直接丢"""
    if value is None:
        return ()
    if isinstance(value, (int, str)) and not isinstance(value, bool):
        value = [value]
    if not isinstance(value, (list, tuple, set)):
        return ()
    out: list[int] = []
    for v in value:
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            continue
    return tuple(out)

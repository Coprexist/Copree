"""会话内消息搜索与定位窗口。

用户端聊天搜索与 AI 的 search_messages 工具共用这里的匹配口径与片段规则：
关键词按字面匹配（转义 LIKE 通配符），同时匹配消息正文与附件文件名；撤回消息不进入结果。
定位窗口返回目标消息及其前后连续消息，供前端从搜索结果跳转到未加载的历史位置。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Text as SAText, cast, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.dm import _require_session, dm_messages_to_dicts
from app.chat.gm import gm_messages_to_dicts
from app.models.dm import DMMessage
from app.models.message import Message
from app.utils.multimodal import attachment_refs

# 片段：命中词前后各留多少字符，总长上限。与 AI 搜索工具的输出口径一致。
SNIPPET_PAD = 24
SNIPPET_MAX = 120
DEFAULT_LIMIT = 20
MAX_LIMIT = 50
DEFAULT_AROUND_LIMIT = 40
MAX_AROUND_LIMIT = 80
MIN_AROUND_LIMIT = 3
LIKE_ESCAPE = "\\"


def like_escape(query: str) -> str:
    """转义 LIKE 通配符，让关键词按字面匹配。"""
    text = str(query)
    return (
        text.replace(LIKE_ESCAPE, LIKE_ESCAPE * 2)
        .replace("%", LIKE_ESCAPE + "%")
        .replace("_", LIKE_ESCAPE + "_")
    )


def like_pattern(query: str) -> str:
    return f"%{like_escape(query)}%"


def content_condition(content_column, query: str):
    """正文包含关键词（按字面匹配）。"""
    return content_column.ilike(like_pattern(query), escape=LIKE_ESCAPE)


def attachment_candidate_condition(attachments_column, query: str):
    """附件快照粗筛：附件名包含关键词，或命中 JSON 键名等字段（由调用方按附件名精确过滤）。"""
    return cast(attachments_column, SAText).ilike(like_pattern(query), escape=LIKE_ESCAPE)


def match_condition(content_column, attachments_column, query: str):
    """正文或附件快照包含关键词的宽条件（AI 搜索工具用它做候选查询）。"""
    return or_(
        content_condition(content_column, query),
        attachment_candidate_condition(attachments_column, query),
    )


def _attachment_hit_name(attachments, query: str) -> str:
    q = str(query or "").lower()
    if not q:
        return ""
    for item in attachment_refs(attachments):
        name = str(item.get("name") or "")
        if q in name.lower():
            return name
    return ""


def match_snippet(content: str, query: str, attachments=None) -> tuple[str, str]:
    """返回命中片段与命中位置：content 为正文，attachment 为附件文件名。"""
    text = str(content or "").replace("\n", " ").strip()
    q = str(query or "")
    q_low = q.lower()
    pos = text.lower().find(q_low) if q_low else -1
    if pos >= 0:
        start = max(0, pos - SNIPPET_PAD)
        end = min(len(text), pos + len(q_low) + SNIPPET_PAD)
        prefix = "…" if start > 0 else ""
        suffix = "…" if end < len(text) else ""
        return (prefix + text[start:end] + suffix)[:SNIPPET_MAX], "content"
    name = _attachment_hit_name(attachments, query)
    if name:
        return f"[附件] {name}"[:SNIPPET_MAX], "attachment"
    return text[:SNIPPET_MAX], "content"


def snippet_of(content: str, query: str, attachments=None) -> str:
    """纯文本片段（AI 搜索工具用）。"""
    return match_snippet(content, query, attachments)[0]


def _search_hit(row, item: dict, query: str) -> dict:
    snippet, matched_in = match_snippet(row.content, query, row.attachments)
    return {
        "id": int(row.id),
        "created_at": item.get("created_at") or "",
        "sender_type": item.get("sender_type") or getattr(row, "sender_type", None) or "human",
        "sender_id": int(row.sender_id),
        "sender_name": item.get("sender_name") or f"用户{row.sender_id}",
        "sender_avatar_url": item.get("sender_avatar_url"),
        "snippet": snippet,
        "matched_in": matched_in,
        "attachments": attachment_refs(row.attachments),
    }


async def _search_rows(db: AsyncSession, model, content_column, attachments_column,
                          base_conditions: list, query: str, limit: int,
                          before_id: int | None):
    """返回（命中总数、当前页、是否还有更旧命中）。

    正文命中由 SQL 分页与计数；附件名命中先按附件快照粗筛，再在 Python 中按附件名校验，
    避免 JSON 字段名（如 file_id、mime_type）被当作附件名命中。两类结果按消息 id 归并分页。
    """
    content_cond = content_condition(content_column, query)
    all_conditions = [*base_conditions, model.revoked_at.is_(None)]
    total_content = int((await db.execute(
        select(func.count()).select_from(model).where(*all_conditions, content_cond)
    )).scalar() or 0)

    content_conditions = [*all_conditions, content_cond]
    if before_id is not None:
        content_conditions.append(model.id < int(before_id))
    content_rows = list((await db.execute(
        select(model).where(*content_conditions).order_by(model.id.desc()).limit(limit + 1)
    )).scalars().all())

    attachment_candidates = list((await db.execute(
        select(model)
        .where(*all_conditions,
               attachment_candidate_condition(attachments_column, query),
               not_(content_cond))
        .order_by(model.id.desc())
    )).scalars().all())
    attachment_rows = [
        row for row in attachment_candidates if _attachment_hit_name(row.attachments, query)
    ]
    total = total_content + len(attachment_rows)
    if before_id is not None:
        attachment_rows = [row for row in attachment_rows if int(row.id) < int(before_id)]

    merged = sorted([*content_rows, *attachment_rows], key=lambda row: int(row.id), reverse=True)
    return total, merged[:limit], len(merged) > limit


async def search_group_messages(db: AsyncSession, group_id: int, query: str, *,
                                limit: int = DEFAULT_LIMIT, before_id: int | None = None,
                                sender_id: int | None = None,
                                since: datetime | None = None) -> dict:
    """在群聊全部历史中搜索当前关键词（按消息 id 倒序）。"""
    limit = max(1, min(int(limit), MAX_LIMIT))
    base = [Message.group_id == int(group_id)]
    if sender_id is not None:
        base.append(Message.sender_id == int(sender_id))
    if since is not None:
        base.append(Message.created_at >= since)
    total, rows, has_more = await _search_rows(
        db, Message, Message.content, Message.attachments, base, query, limit, before_id,
    )
    serialized = await gm_messages_to_dicts(db, rows, with_reply=False)
    return {
        "query": query,
        "total": total,
        "has_more": has_more,
        "results": [_search_hit(row, item, query) for row, item in zip(rows, serialized)],
    }


async def search_dm_messages(db: AsyncSession, session_id: str, user_id: int, query: str, *,
                             limit: int = DEFAULT_LIMIT, before_id: int | None = None,
                             sender_id: int | None = None,
                             since: datetime | None = None) -> dict:
    """在私信会话全部历史中搜索当前关键词（按消息 id 倒序）。"""
    await _require_session(db, session_id, int(user_id))
    limit = max(1, min(int(limit), MAX_LIMIT))
    base = [DMMessage.session_id == session_id]
    if sender_id is not None:
        base.append(DMMessage.sender_id == int(sender_id))
    if since is not None:
        base.append(DMMessage.created_at >= since)
    total, rows, has_more = await _search_rows(
        db, DMMessage, DMMessage.content, DMMessage.attachments, base, query, limit, before_id,
    )
    serialized = await dm_messages_to_dicts(db, rows, with_reply=False)
    return {
        "query": query,
        "total": total,
        "has_more": has_more,
        "results": [_search_hit(row, item, query) for row, item in zip(rows, serialized)],
    }


async def _around_rows(db: AsyncSession, model, scope_condition, target, limit: int):
    """取目标前后连续消息与两端是否还有更多消息。"""
    limit = max(MIN_AROUND_LIMIT, min(int(limit), MAX_AROUND_LIMIT))
    before_n = (limit - 1) // 2
    after_n = limit - 1 - before_n
    before = list((await db.execute(
        select(model).where(scope_condition, model.id < target.id)
        .order_by(model.id.desc()).limit(before_n)
    )).scalars().all())
    before.reverse()
    after = list((await db.execute(
        select(model).where(scope_condition, model.id > target.id)
        .order_by(model.id).limit(after_n)
    )).scalars().all())
    rows = [*before, target, *after]
    has_more_before = (await db.execute(
        select(model.id).where(scope_condition, model.id < rows[0].id).limit(1)
    )).first() is not None
    has_more_after = (await db.execute(
        select(model.id).where(scope_condition, model.id > rows[-1].id).limit(1)
    )).first() is not None
    return rows, has_more_before, has_more_after


async def get_group_messages_around(db: AsyncSession, group_id: int, message_id: int, *,
                                    limit: int = DEFAULT_AROUND_LIMIT) -> dict:
    """群聊定位窗口：目标消息与前后连续一页。"""
    target = await db.get(Message, int(message_id))
    if target is None or int(target.group_id) != int(group_id):
        raise LookupError("消息不存在")
    rows, has_more_before, has_more_after = await _around_rows(
        db, Message, Message.group_id == int(group_id), target, limit,
    )
    return {
        "messages": await gm_messages_to_dicts(db, rows),
        "has_more_before": has_more_before,
        "has_more_after": has_more_after,
    }


async def get_dm_messages_around(db: AsyncSession, session_id: str, user_id: int, message_id: int, *,
                                 limit: int = DEFAULT_AROUND_LIMIT) -> dict:
    """私信定位窗口：目标消息与前后连续一页。"""
    await _require_session(db, session_id, int(user_id))
    target = await db.get(DMMessage, int(message_id))
    if target is None or target.session_id != session_id:
        raise LookupError("消息不存在")
    rows, has_more_before, has_more_after = await _around_rows(
        db, DMMessage, DMMessage.session_id == session_id, target, limit,
    )
    return {
        "messages": await dm_messages_to_dicts(db, rows),
        "has_more_before": has_more_before,
        "has_more_after": has_more_after,
    }

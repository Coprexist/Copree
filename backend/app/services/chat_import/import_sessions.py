"""导入预览的落库、检索与 TTL —— 「预览即落库，正文按需检索」。

为什么预览就要落库：统一结构动辄几千条、几 MB，apply 时再让前端传一遍既慢又容易丢；
挂到草稿上之后，创建助手还要能按关键词/时间/角色检索原文。落库后正文只有一份，
system 里只放摘要与统计（几百字），细节靠 search_import 现场取。

生命周期（与 services/upload_chunks.py 的临时文件同一套思路）：
- resolve 一被调用就会留下一条，用户放弃预览就成垃圾 → 24 小时内没被任何草稿关联的删掉；
- 被草稿关联的保留，直到草稿删除或 apply 成功（apply 后 promoted_at 转正，不再参与清理）；
- 清理入口挂在 resolve 上惰性扫一遍，不做后台定时任务。
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_creation import AgentCreationDraft
from app.models.chat_import import ImportSession
from app.services.chat_import.schema import Transcript

logger = logging.getLogger(__name__)

# 预览的保鲜期：超过它且没被任何草稿关联 = 用户早就走了
PREVIEW_TTL_HOURS = 24
# 一次检索最多回多少条命中：正文不截断，但命中太多会把一次工具结果顶成几万字
SEARCH_MAX_HITS = 30
# system 里那段摘要的上限：它每轮都进前缀，越长越贵
BRIEF_SUMMARY_MAX = 400


def _now() -> datetime:
    # 与模型里的 DateTime（无时区）同口径：库里存 naive UTC
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _as_datetime(value) -> datetime | None:
    """把 ISO 字符串/日期解析成**带 UTC 时区**的时间；解析不了返回 None。

    transcript 里有的平台给的是带时区的 ISO，有的是没时区的本地时间——比较前统一成 aware UTC，
    没时区的按 UTC 理解（与各解析器写进统一结构时的口径一致）。
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        raw = str(value).strip()
        if not raw:
            return None
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _time_filter(value, *, end_of_day: bool) -> datetime | None:
    """只给日期（YYYY-MM-DD）时补成当天边界：from 取 00:00，to 取 23:59:59.999999。"""
    dt = _as_datetime(value)
    if dt is None:
        return None
    raw = str(value).strip()
    if len(raw) == 10:      # 纯日期
        dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999) if end_of_day \
            else dt.replace(hour=0, minute=0, second=0, microsecond=0)
    return dt


async def save(db: AsyncSession, *, user_id: int, transcript: Transcript, stats: dict) -> ImportSession:
    """把一次解析结果落下（预览用）。调用方负责 commit。"""
    origin = transcript.origin
    row = ImportSession(
        user_id=int(user_id),
        platform=(origin.platform or "unknown")[:32],
        title=((transcript.title or "").strip()[:200] or None),
        source_url=origin.source_url,
        parser=(origin.parser or "unknown")[:64],
        parser_version=int(origin.parser_version or 1),
        transcript=transcript.model_dump(mode="json"),
        stats=stats,
    )
    db.add(row)
    await db.flush()
    return row


async def load(db: AsyncSession, *, user_id: int, import_id: int) -> ImportSession | None:
    """按归属人取：别人的预览对本账号等于不存在。"""
    return (await db.execute(
        select(ImportSession).where(
            ImportSession.id == int(import_id),
            ImportSession.user_id == int(user_id),
        )
    )).scalars().first()


def transcript_of(row: ImportSession) -> Transcript:
    return Transcript.model_validate(row.transcript or {})


def brief(row: ImportSession) -> str:
    """system 里那段「导入资料」说明：摘要 + 统计，**不放正文**。

    正文只在 search_import 命中时按需返回——这是「细节不能看不到」与「别每轮为全文付 token」
    两条要求的交点。
    """
    stats = row.stats or {}
    transcript = row.transcript or {}
    summary = str(transcript.get("summary") or "").strip()
    if len(summary) > BRIEF_SUMMARY_MAX:
        summary = summary[:BRIEF_SUMMARY_MAX] + "…"
    title = (row.title or "").strip() or "未命名对话"
    messages = transcript.get("messages") if isinstance(transcript.get("messages"), list) else []
    total = int(stats.get("messages") or len(messages))
    mine = int(stats.get("user_messages") or 0)
    theirs = int(stats.get("assistant_messages") or 0)
    span = ""
    if stats.get("first_at"):
        span = str(stats["first_at"])[:10]
        if stats.get("last_at") and str(stats["last_at"])[:10] != span:
            span += "~" + str(stats["last_at"])[:10]

    lines = [
        f"【导入资料】用户从「{row.platform or '别处'}」导入了一段与「{title}」的对话"
        f"（共 {total} 条：用户 {mine} 条、对方 {theirs} 条" + (f"，{span}" if span else "") + "）。",
    ]
    if summary:
        lines.append("摘要：" + summary)
    else:
        lines.append("摘要：用户没有留摘要，只能靠检索了解内容。")
    lines.append(
        "正文不在这里：需要具体细节时调用 search_import（可按关键词/时间/角色检索，"
        "命中会返回完整原文）；不要凭印象编造这段对话里没出现过的细节。"
    )
    return "\n".join(lines)


def search(row: ImportSession, *, keyword: str = "", from_at: str = "", to_at: str = "",
           role: str = "", max_hits: int = SEARCH_MAX_HITS) -> dict:
    """在导入的统一结构里检索消息，**命中消息正文原样返回、不截断**。

    只限制「最多回多少条」，不限制「每条多长」：省 token 的代价如果是看不到原文，
    那这个工具就失去意义了（用户原话：细节不能看不到）。
    """
    keyword = (keyword or "").strip()
    role = (role or "").strip().lower()
    if role and role not in ("user", "assistant"):
        raise ValueError("role 只能是 user 或 assistant")
    start = _time_filter(from_at, end_of_day=False)
    end = _time_filter(to_at, end_of_day=True)
    if not keyword and start is None and end is None:
        raise ValueError("至少给一个筛选条件：keyword / from_at / to_at（role 只能与它们一起用）")

    messages = (row.transcript or {}).get("messages")
    if not isinstance(messages, list):
        # 老数据/手写 JSON 可能把 messages 存成字符串或缺失：当空对话处理，别崩
        messages = []
    lowered = keyword.lower()
    hits: list[dict] = []
    for index, msg in enumerate(messages):
        if not isinstance(msg, dict):
            continue
        if role and str(msg.get("role") or "") != role:
            continue
        content = str(msg.get("content") or "")
        if keyword and lowered not in content.lower():
            continue
        if start is not None or end is not None:
            at = _as_datetime(msg.get("at"))
            # 拿不到时间的消息无法判断落在哪个时间窗：给了时间筛选就不算它，
            # 免得把「不知道什么时候」的当成「在那段时间里」
            if at is None:
                continue
            if start is not None and at < start:
                continue
            if end is not None and at > end:
                continue
        hits.append({
            "index": index,
            "role": msg.get("role"),
            "at": msg.get("at"),
            "content": content,
        })

    return {
        "total": len(hits),
        "returned": hits[:max_hits],
        "truncated": len(hits) > max_hits,
        "title": row.title,
        "platform": row.platform,
    }


def render_search_hits(result: dict) -> str:
    """检索结果 → 给模型的文本。正文原样，不截断。"""
    hits = result["returned"]
    if not hits:
        return ("没有命中。可以换更短的关键词、放宽时间范围，或去掉 role 筛选再试；"
                "也可以先用关键词只搜一个专名。")
    head = f"命中 {result['total']} 条"
    if result.get("truncated"):
        head += f"，这里列出最早的前 {len(hits)} 条（总数不止这些，可加更具体的关键词）"
    lines = [head + "："]
    for i, hit in enumerate(hits, start=1):
        at = str(hit.get("at") or "时间未知")
        role = "用户" if hit.get("role") == "user" else "对方"
        lines.append(f"\n[{i}] {at} {role}：\n{hit.get('content') or ''}")
    return "\n".join(lines)


async def mark_promoted(db: AsyncSession, row: ImportSession, *, summary: str | None = None) -> None:
    """apply 成功：这段对话已经落进 AI 私信，不再是「预览垃圾」。

    summary 给了就顺手覆盖统一结构里的摘要（前端允许用户在预览里改那句草稿）。
    """
    if summary is not None:
        row.transcript = {**(row.transcript or {}), "summary": summary.strip() or None}
    row.promoted_at = _now()
    await db.flush()


async def cleanup_stale(db: AsyncSession, *, now: datetime | None = None) -> int:
    """删掉「超期 + 没被任何草稿关联 + 没转正」的预览。调用方负责 commit。"""
    cutoff = (now or _now()) - timedelta(hours=PREVIEW_TTL_HOURS)
    referenced = select(AgentCreationDraft.import_id).where(AgentCreationDraft.import_id.is_not(None))
    result = await db.execute(
        delete(ImportSession).where(
            ImportSession.promoted_at.is_(None),
            ImportSession.created_at < cutoff,
            ImportSession.id.notin_(referenced),
        )
    )
    removed = result.rowcount or 0
    if removed:
        logger.info(f"清理 {removed} 条超期未使用的导入预览（>{PREVIEW_TTL_HOURS}h）")
    return removed

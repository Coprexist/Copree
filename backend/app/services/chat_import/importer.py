"""
把统一结构写进历史 —— 「导入的对话就是那个 AI 的一部分」这句话的落地点。

三条与聊天通道不同的规矩，都写在这里：

1. **不走 send_dm_message。** 那条路会做表情归一、好友校验、实时推送、未读累加，
   一次几千条既慢又会把会话刷成实时消息。导入是一次性补历史，直接批量写行。
2. **时间用原始时间。** 拿不到才退回导入时间；整段缺时间的按 1ms 递增排，
   否则几百条挤在同一秒，翻记录时顺序会随机。
3. **历史算已读。** read_at 置为导入时间，会话双方的已读位推进到最后一条导入消息，
   历史不进入未读计数。
4. **账本只放投影，且水位一次推到底。** 消息全量进 DM，但上下文账本只注入一份有选择的
   投影（第一条完整、其余 user 折 30/20、AI 只留最后 6 条，规则见 projection.py）；
   每条投影都带 ref=DM id，apply 之后 sync_dm_history 不会再把整段补一遍。
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.dm import get_or_create_dm_session
from app.models.chat_import import ChatImport
from app.models.dm import DMMessage, DMSession
from app.models.message import Message
from app.services.chat_import.projection import project
from app.services.chat_import.schema import Transcript

logger = logging.getLogger(__name__)

BATCH = 500
# 一条消息落成站内消息时用的通道标记：与 via='qq' 同一套机制，渲染侧只认这个值
VIA_IMPORT = "import"


def _attachment_payload(ref) -> dict:
    """统一结构的附件 → 站内附件元数据。

    没有原文件的只留元数据，并带 available=False：前端据此显示「无原文件」。
    字段名与平台附件同构（file_id/path/name/size/mime_type），多出来的两个字段
    其他渲染路径不认识也不影响——它们只看 name / mime_type。
    """
    data = {
        "name": ref.name,
        "size": ref.size,
        "mime_type": ref.mime_type,
        "type": ref.type or "file",
    }
    if ref.file_id:
        data["file_id"] = ref.file_id
    if ref.path:
        data["path"] = ref.path
    if not ref.available:
        data["available"] = False
        data["reason"] = ref.reason or "no_source"
    return data


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _inject_initial_summary(db: AsyncSession, agent, session_id: str, transcript: Transcript) -> bool:
    """「初步摘要注入」：往账本落一条 kind="summary"。

    为什么用账本而不是别的地方：用户要的位置就是 compact 摘要那个位置，而账本的
    summary 条目正是它。压缩（rewrite_context）是唯一重写点，它只保留「摘要 + 最近 N 条」，
    这条旧摘要自然被新摘要顶掉——**释放**是既有机制的副作用，压缩逻辑一行没改。

    顺序：这条摘要先写，紧接着 import_transcript 会写导入段投影（见
    _project_import_segment）。所以账本读起来是「先说清我们在别处聊过，下面是投影」。
    """
    text = (transcript.summary or "").strip()
    if not text:
        return False

    from app.services.history.context_sync import append_events, context_ref
    from app.utils.pure.history import make_entry

    await append_events(
        db, agent, context_ref(session_id=session_id),
        [make_entry("summary", text, ref="chat_import")],
    )
    return True


async def _project_import_segment(db: AsyncSession, agent, session_id: str,
                                 transcript: Transcript, rows: list[DMMessage],
                                 creator_user_id: int) -> dict:
    """把导入段投影进**这个 AI 的账本**（apply 时一次写好，规则见 projection.py）。

    为什么必须在这里做、且让 ref 覆盖到最后一条：sync_dm_history 的水位从账本里
    kind=message 的 ref 推（latest_message_ref）。不写投影，下次 AI 说话时这整段会原样
    补进账本；写了但最后一条没带 ref，水位停在导入段之前，同样会重放。
    """
    from app.services.history.context_sync import append_events, context_ref

    items = [
        {"role": turn.role, "content": row.content or "", "id": int(row.id)}
        for turn, row in zip(transcript.messages, rows)
    ]
    result = project(items, creator_user_id=int(creator_user_id))
    if result["entries"]:
        await append_events(db, agent, context_ref(session_id=session_id), result["entries"])
    stats = result["stats"]
    logger.info(
        f"导入段投影：{stats['total']} 条 → 注入 {stats['injected']} 条"
        f"（完整 {stats['full_kept']}、折叠 {stats['folded_user']}、"
        f"省略 AI {stats['omitted_ai']}、预算再折 {stats['budget_shrunk']}、"
        f"省去 {stats['dropped']}）"
    )
    return stats


async def import_transcript(
    db: AsyncSession,
    *,
    agent,
    creator_user_id: int,
    transcript: Transcript,
) -> dict:
    """写入 DM 历史。调用方负责 commit（与创建 AI 的其他写入同一个事务）。"""
    if not agent or not getattr(agent, "user_id", None):
        raise ValueError("这个 AI 还没有自己的账号，无法承载历史")

    session_info = await get_or_create_dm_session(
        db, creator_user_id, int(agent.user_id), skip_friendship_check=True
    )
    session_id = session_info["session_id"]
    session = (await db.execute(
        select(DMSession).where(DMSession.session_id == session_id)
    )).scalar_one()

    now = _now()
    cursor = now
    rows: list[DMMessage] = []
    first_at: datetime | None = None
    last_at: datetime | None = None
    attachment_count = 0
    missing = 0

    for turn in transcript.messages:
        at = turn.at or cursor
        if turn.at:
            cursor = turn.at + timedelta(milliseconds=1)
        else:
            cursor = cursor + timedelta(milliseconds=1)
        first_at = at if first_at is None or at < first_at else first_at
        last_at = at if last_at is None or at > last_at else last_at

        payload = [_attachment_payload(a) for a in turn.attachments]
        attachment_count += len(payload)
        missing += sum(1 for a in payload if a.get("available") is False)

        content = (turn.content or "").strip()
        if not content:
            # DMMessage.content 非空：只有附件的消息给一句能读懂的话，不留空串
            content = "（只有附件，原文不可见）" if payload else "（空）"

        rows.append(DMMessage(
            session_id=session_id,
            sender_id=int(creator_user_id) if turn.role == "user" else int(agent.user_id),
            content=content,
            attachments=json.dumps(payload, ensure_ascii=False) if payload else None,
            message_type="normal",
            via=VIA_IMPORT,
            read_at=now,
            created_at=at,
        ))

    for i in range(0, len(rows), BATCH):
        db.add_all(rows[i:i + BATCH])
        await db.flush()

    # 会话列表的「最后一条」：只有导入的消息比现有记录更晚时才往前推，
    # 否则用户在导入之后又聊了几句，会被这批历史顶回旧消息
    if rows:
        latest = max(rows, key=lambda m: (m.created_at or now))
        if session.last_message_at is None or (latest.created_at or now) > session.last_message_at:
            session.last_message_at = latest.created_at
            session.last_message_id = latest.id
        # 导入的历史消息全部视为已读：会话双方的已读位推进到最后一条导入消息
        latest_id = max(int(m.id) for m in rows)
        for attr in ("user1_last_read_message_id", "user2_last_read_message_id"):
            current = getattr(session, attr)
            if current is None or latest_id > current:
                setattr(session, attr, latest_id)

    # 初步摘要先写，投影紧随其后：读起来是「先说清我们在别处聊过，下面是投影」。
    # 投影会顺带把同步水位推到导入段末尾，下一次 sync_dm_history 不会重放整段。
    summary_injected = await _inject_initial_summary(db, agent, session_id, transcript)
    projected = await _project_import_segment(
        db, agent, session_id, transcript, rows, creator_user_id)

    record = ChatImport(
        agent_id=int(agent.id),
        creator_user_id=int(creator_user_id),
        session_id=session_id,
        platform=transcript.origin.platform or "unknown",
        parser=transcript.origin.parser or "unknown",
        parser_version=int(transcript.origin.parser_version or 1),
        source_url=transcript.origin.source_url,
        title=(transcript.title or None),
        message_count=len(rows),
        attachment_count=attachment_count,
        missing_attachment_count=missing,
        first_at=first_at,
        last_at=last_at,
    )
    db.add(record)
    await db.flush()

    return {
        "import_id": record.id,
        "session_id": session_id,
        "imported": len(rows),
        "attachments": attachment_count,
        "missing_attachments": missing,
        "summary_injected": summary_injected,
        "projected": projected,
    }

"""转发回执：图片被转走后，通知它的来源帧。

来源帧 = 这张图最初出现的那个私信会话。账本按 context_ref 分段（一个会话一段），
所以「通知来源帧」就是往那个 key 追加一条 notice。

不推送、不唤醒：来源帧可能正在休眠，为一条回执把它叫起来要多烧一轮；账本追加不叫醒
任何人，它下次醒来时在自己的上下文里读到。

离场跟随解锁：条目带 drop_on_unlock，flags.seen 由 executor 在请求真的发出去之后写入，
写入它不删条目；下一次解锁（compact / 超时压缩）才按它决定去留
（见 services/history/context_sync.py 的 _survives）。

只认私信来源：群里同一张图对所有成员可见，「被转发的那个帧」不唯一，给每个看过它的 AI
各写一条回执只是噪声。私信里受众只有一个 AI，通知对象唯一。

来源只按 file_id 反查，不接受调用方传入 context_ref：那是模型可控的入参，能传就能往任意
帧里塞通知。
"""
import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


async def notify_forward_source(
    db: AsyncSession,
    *,
    file_ids: list[int],
    from_agent_id: int,
    current_session_id: str | None,
    target_label: str,
) -> list[int]:
    """给每个被转走的文件的来源帧写一条回执，返回实际写入的 file_id 列表。

    一个 file_id 只写一条：同一次转发里重复引用同一个文件（多目标）不必重复通知。
    失败只记日志、不抛——回执是事后知情，不能让它挡住发送本身。
    """
    written: list[int] = []
    seen: set[int] = set()
    for raw in file_ids or []:
        try:
            file_id = int(raw)
        except (TypeError, ValueError):
            continue
        if file_id in seen:
            continue
        seen.add(file_id)
        try:
            source = await _first_dm_message_with_file(db, file_id)
            if source is None:
                continue
            session_id = str(source["session_id"])
            # 同一个帧里转手：AI 刚在这个会话里转走的，它自己知道，不必自我通知
            if current_session_id and session_id == current_session_id:
                continue
            agent_id = await _session_frame_agent(db, session_id, exclude_agent_id=from_agent_id)
            if agent_id is None:
                continue
            frame_ref = _frame_ref(session_id)
            ref = f"forward:{file_id}"
            if await _already_notified(db, agent_id, frame_ref, ref):
                continue
            text = _receipt_text(source["created_at"], file_id, target_label)
            await _append_receipt(db, agent_id, frame_ref, ref, text)
            written.append(file_id)
        except Exception as e:  # noqa: BLE001 —— 一条回执写不进去，不该影响其余文件
            logger.warning(f"转发回执写入失败（file_id={raw}）: {e}", exc_info=True)
    return written


async def _first_dm_message_with_file(db: AsyncSession, file_id: int) -> dict | None:
    """这张图在私信里最早出现的那条消息；已撤回的不算。

    先按文件 id 的字面量粗筛（attachments 是 JSON 文本列，各时期写法可能有空格差异），
    再逐条解析比对——只看粗筛命中的那几十行，不做全表扫描。
    """
    from app.models.dm import DMMessage
    from app.services.content.file_service import normalize_attachments

    rows = (await db.execute(
        select(DMMessage.id, DMMessage.session_id, DMMessage.created_at, DMMessage.attachments)
        .where(DMMessage.attachments.like(f"%{int(file_id)}%"))
        .order_by(DMMessage.id.asc())
        .limit(200)
    )).all()
    for msg_id, session_id, created_at, attachments in rows:
        for att in normalize_attachments(attachments) or []:
            if int(att.get("file_id") or 0) == int(file_id):
                return {"id": int(msg_id), "session_id": session_id, "created_at": created_at}
    return None


async def _session_frame_agent(db: AsyncSession, session_id: str, *, exclude_agent_id: int) -> int | None:
    """这个私信会话是哪个 AI 的帧。

    会话表只有两个 user_id，AI 统一用户 ID 在 agents.user_id 里——所以「哪些 AI 参与了这个
    会话」= 这两个 user_id 对应的 agent。两个都是 AI 时（AI 之间的私信）优先取不是发起转发
    的那一个：回执要投给对面那个帧。
    """
    from app.models.agent import Agent
    from app.models.dm import DMSession

    session = (await db.execute(
        select(DMSession).where(DMSession.session_id == session_id)
    )).scalar_one_or_none()
    if session is None:
        return None
    user_ids = [int(session.user1_id), int(session.user2_id)]
    candidates = [int(x) for x in (await db.execute(
        select(Agent.id).where(Agent.user_id.in_(user_ids))
    )).scalars().all()]
    if not candidates:
        return None
    others = [a for a in candidates if a != int(exclude_agent_id)]
    return (others or candidates)[0]


def _frame_ref(session_id: str) -> str:
    from app.services.history.context_sync import context_ref
    return context_ref(session_id=session_id)


def _receipt_text(created_at: datetime | None, file_id: int, target_label: str) -> str:
    """回执正文：时间 + file_id + 去向。

    时间按 AI 可见口径（MM-DD HH:MM，与账本行一致），时区由环境段统一声明，这里只换算。
    """
    from app.config import settings
    from app.utils.pure.prompting import format_message_time

    when = format_message_time(created_at, settings.display_timezone or "UTC") if created_at else "当时"
    return f"【转发】{when} 的那张图（file_id={file_id}）已被转发到{target_label}。"


async def _already_notified(db: AsyncSession, agent_id: int, frame_ref: str, ref: str) -> bool:
    """这个帧最近有没有写过同一条回执（发送重试时避免重复写）。

    只看最近若干条：回执是刚发生的事，翻整段账本没必要。
    """
    from app.services.history import history_service

    recent = await history_service.tail(db, agent_id, frame_ref, 20)
    return any((e.get("ref") or "") == ref for e in recent)


async def _append_receipt(db: AsyncSession, agent_id: int, frame_ref: str, ref: str, text: str) -> None:
    from app.services.history import history_service
    from app.utils.pure.history import make_entry

    await history_service.append(
        db, agent_id, frame_ref,
        [make_entry("notice", text, ref=ref, flags={"drop_on_unlock": True})],
    )
    logger.info(f"转发回执: agent={agent_id} frame={frame_ref} ref={ref}")

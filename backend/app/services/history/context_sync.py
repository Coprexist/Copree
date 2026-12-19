"""群聊/私信历史 → 账本：请求体里「用户/外界带来了什么」的唯一入口

设计见 docs/dev/conversation_history.md §0/§4：
- 请求体 = [锁定 system 段] + [账本历史] + [尾部读数]，历史段内**只追加**；
- 水位从账本自己推（最后一条 message 条目的 ref = 消息 id），不另立游标；
- 窗口装不下的旧消息折成**缺口条目**，与这批**同一次 append**、排在最前面；
- 幂等：没有新消息就一条不写，渲染出的还是同一份字节（前缀命中）。

旧实现（build_messages 里按"最新 N 条"重建窗口）每轮让前缀前移 → 整段 miss，这里是那条的替代。

本模块只做两件事：**把消息渲染成条目**（group_entries / dm_entries，同步与 compact 重渲染
共用同一处，不许有第二套渲染）和**在唯一合法的解锁点重写账本**（rewrite_context）。
"""
from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.chat import gm
from app.services.history import history_service
from app.utils.pure.history import gap_entry, latest_message_ref, take_newest_within

logger = logging.getLogger(__name__)

# 一次同步最多带多少字符（40000 → 20000）。
# 和"最多 20 条"（max_unread_messages）**谁先到算谁**：都是"从最新往回"的预算，
# 装不下的旧消息折成缺口条目（只报条数，读原文用 read_conversation）。
BATCH_MAX_CHARS = 20_000


def context_ref(*, group_id: int | None = None, session_id: str | None = None) -> str:
    """这个会话在账本里的键——只在这里拼一次，别处别再拼。

    群 = `group:{id}`；私信 = `session_id`（就是 `40_90` 那种，与状态帧的 context_ref 同口径）。
    关键字参数是故意的：调用点必须说清自己在哪个会话，别靠位置参数猜。
    """
    if session_id:
        return session_id
    return f"group:{group_id}"


async def append_events(db: AsyncSession, agent, context_ref: str, events: list[dict]) -> list[dict]:
    """一次性事件（能力变更通知 / 便签撤下 / 建议回复）落成账本条目。

    为什么非要落库：这些事件以前只 append 进当轮 messages，说完就没了——下一轮 AI 又按旧表述办事。
    返回刚写入的条目，调用方要把它们接着渲染进**本轮**请求（账本读过的那段不变，事件永远在末尾）。
    """
    events = [e for e in (events or []) if (e.get("content") or "").strip()]
    if not events:
        return []
    return await history_service.append(db, agent.id, context_ref, events)

# 这里曾经在落账前剔掉「与上一条一字不差」的事件（fold_repeats）。已移除：
# 事件是「发生过一次」的事实，写不写由产生它的人在造条目时就该定，不能靠事后比对正文——
# 正文一样的两条，可能是同一句话投递了两次，也可能是两件不同的事各发生了一次。
# 工具那类「没必要记」的重复由生产侧收口（executor 的 ledger_worthy_tools），不在这里。


# ═══════════════════════════════════════════════════════════════
# 消息 → 条目（同步与 compact 重渲染的唯一装配处）
# ═══════════════════════════════════════════════════════════════

async def _details_of(db: AsyncSession, rows) -> dict[int, str]:
    """这批消息的附件详情（文档索引摘要或文本附件全文/摘要），按 file_id 索引。"""
    from app.services.content.attachment_detail import attachment_details

    return await attachment_details(
        db, [getattr(m, "attachments", None) for m in rows or []]
    )


async def _transcripts_of(db: AsyncSession, rows) -> dict[int, str]:
    """这批消息附件里出现过的文件 → 文稿（一次查完）。

    文稿的家在 `file_metadata.transcript`（唯一来源，见迁移 `0113`）：消息快照只留 file_id，
    渲染账本前补一次，AI 才读得到"这条语音说了什么"。没有语音的批次这里就是一次空查询。
    """
    from app.services.content.file_service import transcripts_for
    from app.utils.message_serializer import normalize_attachments

    ids: set[int] = set()
    for m in rows or []:
        for att in (normalize_attachments(getattr(m, "attachments", None)) or []):
            if isinstance(att, dict) and att.get("file_id"):
                ids.add(int(att["file_id"]))
    return await transcripts_for(db, ids) if ids else {}


async def group_entries(db: AsyncSession, agent, rows, *, max_len: int) -> list[dict]:
    """一批群消息 → 账本条目（顺序与 rows 一致）。

    **compact 重渲染也走这里**：重渲染若另写一套装配，就会和同步慢慢分叉，变成"同一版
    渲染有两个实现"，而这正是这次要收口的东西。
    """
    from app.utils.message_serializer import mention_names as resolve_mention_names

    if not rows:
        return []
    agent_name = getattr(agent, "name", "") or ""
    agent_user_id = getattr(agent, "user_id", None)
    names = await gm.resolve_speaker_names(db, rows)
    # @ 的名字一次查全：正文里是 <@!id>，AI 侧要读成人名（见 docs/dev/mention_ids.md）
    mentioned = await resolve_mention_names(db, [m.content or "" for m in rows])
    transcripts = await _transcripts_of(db, rows)
    details = await _details_of(db, rows)
    replies = await gm.resolve_reply_targets(
        db, rows, agent_name=agent_name, agent_user_id=agent_user_id)
    return [
        gm.gm_message_entry(
            m, agent_name=agent_name, agent_user_id=agent_user_id,
            speaker_name=names.get((m.sender_type, m.sender_id)), max_len=max_len,
            mention_names=mentioned, transcripts=transcripts, details=details,
            reply=replies.get(m.id),
        )
        for m in rows
    ]


async def dm_entries(db: AsyncSession, agent, rows) -> list[dict]:
    """一批私信 → 账本条目（顺序与 rows 一致）。与 group_entries 同一套语义。

    AI 账本中的外部通道用户带通道标记，口径与 group_entries 一致；站内显示不受影响。
    """
    from app.chat import dm as dm_api

    if not rows:
        return []
    agent_name = getattr(agent, "name", "") or ""
    agent_user_id = getattr(agent, "user_id", None)
    names = await dm_api.resolve_dm_sender_names(db, rows, with_channel=True)
    transcripts = await _transcripts_of(db, rows)
    details = await _details_of(db, rows)
    replies = await dm_api.resolve_reply_targets(
        db, rows, agent_name=agent_name, agent_user_id=agent_user_id, with_channel=True)
    return [
        dm_api.dm_message_entry(
            m, agent_name=agent_name, agent_user_id=agent_user_id,
            sender_name=names.get(m.sender_id), transcripts=transcripts,
            details=details, reply=replies.get(m.id),
        )
        for m in rows
    ]


# ═══════════════════════════════════════════════════════════════
# 同步：水位之后的新消息补进账本
# ═══════════════════════════════════════════════════════════════

async def sync_dm_history(db: AsyncSession, agent, session_id: str, *, cap: int) -> list[dict]:
    """把水位之后的新私信补进账本，返回**整段**历史条目（与群聊同一套语义）。

    cap = 一批最多几条（旧窗口的 limit）。私信不按字符二次裁剪（与旧路径同口径）。
    """
    from sqlalchemy import select as sa_select

    from app.models.dm import DMMessage

    ref = context_ref(session_id=session_id)
    entries = await history_service.read(db, agent.id, ref)
    watermark = latest_message_ref(entries)

    rows = (await db.execute(
        sa_select(DMMessage).where(DMMessage.session_id == session_id, DMMessage.id > watermark)
        .order_by(DMMessage.id.desc()).limit(cap)
    )).scalars().all()
    rows = sorted(rows, key=lambda m: m.id)  # 按 id 归正（与群聊同一口径）

    skipped = 0
    if rows:
        from sqlalchemy import func as sa_func
        q = sa_select(sa_func.count(DMMessage.id)).where(
            DMMessage.session_id == session_id, DMMessage.id < rows[0].id)
        if watermark:
            q = q.where(DMMessage.id > watermark)
        skipped = (await db.execute(q)).scalar() or 0

    batch: list[dict] = []
    if skipped:
        batch.append(gap_entry(skipped, ref=str(rows[0].id)))
    batch.extend(await dm_entries(db, agent, rows))
    if batch:
        entries = entries + await history_service.append(db, agent.id, ref, batch)
    return entries


async def sync_group_history(db: AsyncSession, agent, group_id: int, *, cap: int, max_len: int) -> list[dict]:
    """把水位之后的新群消息补进账本，返回**整段**历史条目（供渲染请求体）。

    cap = 一批最多几条（旧窗口的 max_unread），max_len = 单条展示上限（群设置的 max_msg_display_len）。

    字数预算按**渲染后**的长度算：超长消息折成 2048 + 省略标记后，占的就是那么多，
    不是原文那么多——按原文算会把本来装得下的消息白白挤成缺口。
    """
    ref = context_ref(group_id=group_id)
    entries = await history_service.read(db, agent.id, ref)
    watermark = latest_message_ref(entries)

    # 水位之后**最新**的一窗（不是最旧的一页）：见 gm.get_gm_messages_after_watermark
    rows = await gm.get_gm_messages_after_watermark(db, group_id, watermark or None, limit=cap)
    kept = take_newest_within(
        await group_entries(db, agent, rows, max_len=max_len), BATCH_MAX_CHARS)

    # 水位与本批第一条之间被条数/字数预算吃掉的：折成缺口条目（只报条数，
    # 读原文靠 read_conversation），排在这批最前面
    first_id = int(kept[0]["ref"]) if kept else 0
    skipped = await gm.count_messages_between(
        db, group_id, after_id=watermark, before_id=first_id) if first_id else 0
    batch: list[dict] = []
    if skipped:
        batch.append(gap_entry(skipped, ref=str(first_id)))
    batch.extend(kept)
    if batch:
        entries = entries + await history_service.append(db, agent.id, ref, batch)
    return entries


# ═══════════════════════════════════════════════════════════════
# 解锁点：重写账本（唯一允许动中段的地方）
# ═══════════════════════════════════════════════════════════════

async def rewrite_context(db: AsyncSession, agent, context_ref: str, *,
                          summary: str, keep_last: int,
                          group_id: int | None = None,
                          session_id: str | None = None) -> list[dict]:
    """**解锁点**重写整段账本：摘要 + 原样搬运的事件 + 最近 keep_last 条。

    全仓唯一允许动中段的地方（§0：compact / 超时压缩是唯一重写点）；其它路径只能 append。
    事件类（缺口/便签/通知）不揉进摘要，原样搬到摘要之后——它们是契约，不是内容。
    账本空就什么都不做（不动 = 不误清）。

    group_id / session_id 只用来做一件事：把保留的旧排版消息**按当前渲染版本重渲染**
    （见 _rerender_entries）。顺序仍是 seq 顺序，重写后账本从 1 重新领号。
    """
    from app.utils.pure.history import is_compressible, make_entry

    entries = await history_service.read(db, agent.id, context_ref)
    if not entries:
        return []
    kept_seqs = {e["seq"] for e in (entries[-keep_last:] if keep_last > 0 else [])}

    def _survives(e: dict) -> bool:
        # 带 drop_on_unlock 的条目（便签投递、撤下通知）只在解锁点决定去留，判据是 flags.seen：
        # 未投递的原样搬进新账本——解锁发生在某次唤醒内部，条目不一定会落在这一轮，
        # 此时丢掉，它就再不会被看见（轮次之外写入的失败通知即属此类）。
        # flags.seen 是投递信号，写入它不改变账本：条目被投递后仍留在账本里，直到下一次解锁。
        # 锁定态的渲染不改账本，不产生前缀缓存缺口。
        flags = e.get("flags") or {}
        if flags.get("drop_on_unlock"):
            return not flags.get("seen")
        return e["seq"] in kept_seqs or not is_compressible(e)

    events = [e for e in entries if _survives(e)]   # 顺序天然还是 seq 顺序（保留的是后缀）
    events = await _rerender_entries(
        db, agent, events, group_id=group_id, session_id=session_id)
    summary_text = await _with_session_file_index(
        db, entries, summary, group_id=group_id, session_id=session_id)
    head = [make_entry("summary", summary_text)] if summary_text.strip() else []
    await history_service.clear(db, agent.id, context_ref)
    rewritten = await history_service.append(db, agent.id, context_ref, head + events)
    logger.info(
        f"Agent({agent.id}) 会话 {context_ref} 解锁重写：{len(entries)} → {len(rewritten)} 条"
        f"（摘要 {len(head)} + 保留/事件 {len(events)}）"
    )
    return rewritten


async def _message_rows_for_entries(db: AsyncSession, entries: list[dict], *,
                                      group_id: int | None,
                                      session_id: str | None) -> list:
    """账本条目里 message 条目的 ref → 原始消息行（一个会话一次查完）。"""
    from sqlalchemy import select as sa_select

    ids = {
        int(e["ref"]) for e in entries
        if (e.get("kind") or "") == "message" and str(e.get("ref") or "").isdigit()
    }
    if not ids:
        return []
    if session_id:
        from app.models.dm import DMMessage

        rows = (await db.execute(
            sa_select(DMMessage).where(DMMessage.id.in_(ids)))).scalars().all()
    else:
        from app.models.message import Message

        rows = (await db.execute(
            sa_select(Message).where(Message.id.in_(ids)))).scalars().all()
    return sorted(rows, key=lambda m: m.id)


async def _with_session_file_index(
    db: AsyncSession, entries: list[dict], summary: str, *,
    group_id: int | None, session_id: str | None,
) -> str:
    """compact 摘要末尾附会话文档索引：旧文档在压缩后仍可被定位与读取。"""
    from app.services.content.attachment_detail import attachment_details, session_file_index

    try:
        rows = await _message_rows_for_entries(
            db, entries, group_id=group_id, session_id=session_id)
        attachments = [getattr(row, "attachments", None) for row in rows]
        details = await attachment_details(db, attachments)
        index_text = session_file_index(attachments, details)
    except Exception as e:  # noqa: BLE001 —— 索引失败不阻断 compact
        logger.warning("会话文件索引生成失败，按原摘要写入（非致命）：%s", e)
        index_text = ""
    text = (summary or "").strip()
    if not index_text:
        return text
    marker = "【本会话文件索引】"
    if text:
        return f"{text}\n\n{marker}\n{index_text}"
    return f"{marker}\n{index_text}"


async def _rerender_entries(db: AsyncSession, agent, entries: list[dict], *,
                            group_id: int | None = None,
                            session_id: str | None = None) -> list[dict]:
    """把保留的**旧排版**消息条目按当前版本重渲染（compact 是唯一换字节的机会）。

    只碰 `kind=message` 且 `flags.render_version < RENDER_VERSION` 的条目：
    已经是当前版本的字节不动（重渲染一次等于白付一次前缀 miss 的代价）。

    重渲染走与同步**同一处装配**（group_entries / dm_entries），所以结果和"当初按新版落库"
    完全一致；取不到原始消息的（被删了、ref 不是消息 id、渲染抛错）**原样搬运**并记日志——
    迁移失败不该让 compact 失败，旧排版也仍然可读。
    """
    from app.utils.pure.message_block import RENDER_VERSION, entry_render_version

    stale = [e for e in entries
             if (e.get("kind") or "") == "message" and entry_render_version(e) < RENDER_VERSION]
    if not stale:
        return entries
    try:
        fresh = await _rerendered_by_ref(
            db, agent, stale, group_id=group_id, session_id=session_id)
    except Exception as e:
        logger.warning(f"compact 重渲染失败，按原字节搬运（非致命）：{e}")
        return entries
    if not fresh:
        return entries
    out: list[dict] = []
    for entry in entries:
        new = fresh.get(entry.get("ref") or "")
        if new is None:
            out.append(entry)
            continue
        out.append({**entry, "content": new["content"],
                    "flags": {**(entry.get("flags") or {}), **(new.get("flags") or {})}})
    logger.info(f"Agent({agent.id}) 解锁重渲染：{len(fresh)} 条消息条目升到 render v{RENDER_VERSION}")
    return out


async def _rerendered_by_ref(db: AsyncSession, agent, entries: list[dict], *,
                             group_id: int | None, session_id: str | None) -> dict[str, dict]:
    """按 ref（= 消息 id）回表取原始消息，重新渲染成条目，返回 {ref: 条目}。"""
    from sqlalchemy import select as sa_select

    ids = {int(e["ref"]) for e in entries if str(e.get("ref") or "").isdigit()}
    if not ids:
        return {}
    if session_id:
        from app.models.dm import DMMessage
        rows = (await db.execute(
            sa_select(DMMessage).where(DMMessage.id.in_(ids)))).scalars().all()
        fresh = await dm_entries(db, agent, sorted(rows, key=lambda m: m.id))
    else:
        from app.models.group import Group
        from app.models.message import Message
        rows = (await db.execute(
            sa_select(Message).where(Message.id.in_(ids)))).scalars().all()
        max_len = gm.group_max_len(await db.get(Group, group_id) if group_id else None)
        fresh = await group_entries(db, agent, sorted(rows, key=lambda m: m.id), max_len=max_len)
    return {str(e.get("ref") or ""): e for e in fresh}

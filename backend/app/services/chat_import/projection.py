"""导入段 → 上下文账本的投影（apply 时一次写好）。

为什么需要投影：导入的消息可能上千条。全塞进账本，第一次对话就被撑爆；一条不进，
AI 又完全不知道这段历史。用户拍板的口径（比「按预算截断」更具体）：

1. **第 1 条消息完整**注入；
2. **其余 user 消息**折成「前 30 字 + 省略 + 后 20 字」；
3. **AI 消息默认不注入**（私信里查得到）；只保留最后 KEEP_TAIL_AI 条完整；
4. 一条不压缩的 note 说明省略量，并指向 read_conversation；
5. 仍超总预算（极端长会话）就从最老的开始再收缩：先把完整条目折成 30/20，再整条省掉。

**消息本体一条不少地留在私信里**（importer 先落 DM 行），这里只是账本里的选择性投影。
投影的每条 message 都带 ref=DM 消息 id：`sync_dm_history` 的水位从账本 ref 推，
所以 apply 之后下一次同步不会把这段又原样补一遍（否则前面全白做）。
"""
from __future__ import annotations

import logging

from app.utils.pure.history import fold_text, make_entry

logger = logging.getLogger(__name__)

# 用户消息的折叠口径（用户原话：保留前 30 字和后 20 字，中间省略）
HEAD_CHARS = 30
TAIL_CHARS = 20
# AI 消息默认不进投影，只完整保留最后这几条（用来接住最近的语气与关系）
KEEP_TAIL_AI = 6
# 折叠标记必须指向真的存在的工具：导入段的账本里没有 expand_message
FOLD_HINT = "…（中间省略 {omitted} 字；要看原文用 read_conversation 翻这段私信，别凭印象编）"


def _budget() -> int:
    """总预算：与「一批同步进账本多少字」同一量级（context_sync.BATCH_MAX_CHARS）。

    不另立一个新数字：两处都是「一次往账本里放多少字」的预算，分开维护只会漂。
    """
    from app.services.history.context_sync import BATCH_MAX_CHARS
    return int(BATCH_MAX_CHARS)


def project(items: list[dict], *, creator_user_id: int, budget: int | None = None) -> dict:
    """items = [{role, content, id}]（按导入顺序，id 是 DM 消息 id）。

    返回 {"entries": [账本条目...], "stats": {...}}。entries 里 note 在最前，消息按原顺序。
    """
    items = [it for it in (items or []) if isinstance(it, dict)]
    total = len(items)
    if total == 0:
        return {"entries": [], "stats": {"total": 0, "injected": 0, "full_kept": 0,
                                         "folded_user": 0, "omitted_ai": 0,
                                         "budget_shrunk": 0, "dropped": 0}}

    # 规则 1 + 3：第一条完整；AI 只保留最后 KEEP_TAIL_AI 条完整
    full_indices = {0}
    ai_indices = [i for i, it in enumerate(items) if it.get("role") == "assistant"]
    full_indices |= set(ai_indices[-KEEP_TAIL_AI:])

    projected: list[str | None] = []
    for i, it in enumerate(items):
        # 与 importer 的 DM 行同一口径：只有附件的消息已经写成「（只有附件…）」，
        # 这里再兜一次空串——空 content 的条目 append 会丢，最后一条丢了水位就不动
        content = str(it.get("content") or "") or "（空）"
        if i in full_indices:
            projected.append(content)
        elif it.get("role") == "user":
            projected.append(fold_text(
                content, head_chars=HEAD_CHARS, tail_chars=TAIL_CHARS, omitted_hint=FOLD_HINT))
        else:
            projected.append(None)      # AI 消息默认不注入

    budget = _budget() if budget is None else int(budget)
    last_index = total - 1
    budget_shrunk = 0
    dropped = 0

    total_chars = sum(len(text) for text in projected if text)
    if budget > 0 and total_chars > budget:
        # 第一步：把「完整」的那些（第一条 + 最近几条 AI）按用户口径折起来
        for i in sorted(full_indices):
            if total_chars <= budget:
                break
            if i == last_index:
                continue                    # 最后一条必须留着：它是同步水位的锚点
            text = projected[i]
            if text is None:
                continue
            shrunk = fold_text(text, head_chars=HEAD_CHARS, tail_chars=TAIL_CHARS,
                               omitted_hint=FOLD_HINT)
            if len(shrunk) < len(text):
                total_chars -= len(text) - len(shrunk)
                projected[i] = shrunk
                budget_shrunk += 1
        # 第二步：还超就整条省掉——从最老开始，最后一条永远不动
        for i in range(total):
            if total_chars <= budget:
                break
            if i == last_index or projected[i] is None:
                continue
            total_chars -= len(projected[i])
            projected[i] = None
            dropped += 1

    entries: list[dict] = []
    injected = full_kept = folded_user = omitted_ai = 0
    for i, it in enumerate(items):
        text = projected[i]
        if text is None:
            if it.get("role") == "assistant":
                omitted_ai += 1
            continue
        injected += 1
        original = str(it.get("content") or "") or "（空）"
        if text == original:
            if i in full_indices:
                full_kept += 1
            # 其余原样保留的是短消息（折叠不改变它），不单列进统计
        elif i in full_indices:
            pass            # 预算兜底把「完整」的再折了：已计入 budget_shrunk
        elif it.get("role") == "user":
            folded_user += 1
        entries.append(make_entry(
            "message", text,
            actor="user" if it.get("role") == "user" else "self",
            ref=str(it.get("id") or ""),
        ))

    stats = {"total": total, "injected": injected, "full_kept": full_kept,
             "folded_user": folded_user, "omitted_ai": omitted_ai,
             "budget_shrunk": budget_shrunk, "dropped": dropped}

    if omitted_ai or folded_user or budget_shrunk or dropped:
        head = f"【导入投影】这段导入共 {total} 条消息。完整注入 {full_kept} 条"
        if not (budget_shrunk or dropped):
            head += f"（规则：第 1 条 + 最近 {KEEP_TAIL_AI} 条对方消息）"
        lines = [
            head + "；"
            f"{folded_user} 条用户消息按「前 {HEAD_CHARS} 字 + 后 {TAIL_CHARS} 字」折叠；"
            f"{omitted_ai} 条对方消息正文不进上下文（私信里查得到）。",
        ]
        if budget_shrunk or dropped:
            lines.append(f"因长度预算：{budget_shrunk} 条完整消息被再折叠、{dropped} 条更早的消息整条省略。")
        lines.append(
            f"要看原文用 read_conversation（target_user_id={int(creator_user_id)}）翻这段私信；"
            "不要凭印象编造这段对话里没出现过的细节。"
        )
        entries.insert(0, make_entry("note", "\n".join(lines), actor="system",
                                     ref="chat_import:projection"))

    return {"entries": entries, "stats": stats}

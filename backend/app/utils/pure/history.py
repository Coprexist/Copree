"""会话历史账本纯函数 —— 无 IO（见 docs/dev/conversation_history.md）

账本 = 模型看过的上下文的完整账本：**段内只追加，只在 compact / 超时压缩（解锁点）重写**。

- 每条 content 都是"渲染好的最终字节"（渲染即落库）→ 每轮重拼字节一致 → 前缀缓存命中；
- 三类来源按时间交织：self=我干了什么 / user=用户干了什么 / world=外界带来了什么；
- **缺口事件写在这批消息之前、与它们同一批写入**：缺口说的是"这批之前还有 N 条没列出来"，
  事后再插就是改中段 → 断缓存；
- 缺口**只报条数**：要读原文，AI 用 read_conversation 往回翻（补看机制明确不做，2026-09-26）。
"""
from __future__ import annotations

# 谁做的（决定投影成哪种 role）
ACTORS = ("self", "user", "world", "system")

# 这条是什么
KINDS = (
    "message",     # 群/私信里的一条消息
    "gap",         # 缺口：更早还有 N 条没列出来（只报条数；读原文用 read_conversation）
    "tool",        # 工具调用与结果（"我干过什么"）
    "note",        # 便签投递 / 撤下
    "notice",      # 平台通知（能力变更等）
    "handoff",     # 轮末交接：留给后面自己的关键信息（end_turn.key_note）
    "suggestion",  # 给用户的建议回复
    "summary",     # compact 产物
    "thinking",    # 保留的思考（仅 keep_thinking=true 时）
    "memory",      # 记忆投递：想起一条 / 这条改动过（内容指纹在 ref 里，不进请求体）
    "experience",  # 经历投递：想起自己在别处干过什么（ref=exp:<id>，投过就不再投）
    "plan",        # 计划板：这个状态下排了什么 / 板子变了以新的为准（键是会话，不是帧）
)

# actor → LLM role
ROLE_BY_ACTOR = {"self": "assistant", "user": "user", "world": "user", "system": "system"}

# 事件类：压缩时**原样搬运**，不揉进摘要（揉了就等于丢契约/丢"有个洞"）
NEVER_COMPRESSIBLE = ("gap", "note", "notice", "handoff", "memory", "experience", "plan")


def make_entry(kind: str, content: str, *, actor: str = "system",
               ref: str = "", flags: dict | None = None) -> dict:
    """构建一条账本条目（seq 由服务层分配，这里不管）。"""
    return {
        "kind": kind if kind in KINDS else "message",
        "actor": actor if actor in ACTORS else "system",
        "content": content,
        "ref": ref or "",
        "flags": dict(flags or {}),
    }


def revoked_text() -> str:
    """被撤回的消息在账本里长什么样（唯一来源：条目渲染只认它）。

    撤回前的原文只留在库里（审计/排障），**任何渲染都不再显示**——所以"撤回后才进历史"的那些
    条目天然只会是这句占位，不需要另外判断。
    """
    return "（这条消息已被撤回）"


def revoked_notice(speaker: str, message_id: int) -> dict:
    """撤回通知：给**已经看过那条**的 AI 补一条账本条目。

    为什么不重写原来那条：账本段内只追加（改中段就断前缀缓存，§0）。所以"撤回"的语义是
    **再补一条作废通知**——AI 那句话还在它的上下文里，但下一轮它会知道那条不算数了。
    通知里**不重复被撤内容**：撤回本来就是不想让那句话继续传播。
    """
    name = (speaker or "").strip() or "有人"
    return make_entry(
        "notice",
        f"【撤回】「{name}」撤回了 1 条消息（msg_id={message_id}）：你之前看到的那条内容已作废，"
        f"不要再引用、不要追问它。",
        actor="system",
        ref=f"revoked:{message_id}",
    )


# 长消息折叠：超过 limit 时留**前 75% + 后 25%**，中间写明省略了多少、要展开
# 群设置 max_msg_display_len 的默认值（0 = 不折叠）。
# 2026-11-25 从 2048 提到 3840（用户定的「3000 再加一点点」）：图片接入字数判定后，
# 一条消息里「正文 + 图」共用这个额度——3840 够放下约 3000 字正文 + 一张 1024² 的图
# （≈978 字），或两张手机竖图。不动群主自己配过的值，只改「没设过」时的兜底。
FOLD_LIMIT = 3840
FOLD_HEAD_RATIO = 0.75


def fold_text(content: str, *, limit: int = FOLD_LIMIT, expand_id: int | None = None,
              head_chars: int | None = None, tail_chars: int | None = None,
              omitted_hint: str | None = None) -> str:
    """长消息折成「前 75% + 省略标记 + 后 25%」；给 head_chars/tail_chars 时按固定字数折。

    为什么两头都留：AI 常把结论/追问放在最后一段。2026-09-25 线上实测——它自己的回复被截在
    256 字，"你 60 多分"落在 400 字之后，它**真的没看见**，于是反过来否认自己说过这话。
    只留开头会让它对自己的话失忆，只留结尾会丢掉前因，所以两头都给。

    limit<=0 = 不折叠（群设置里 0 就是这个意思）；expand_id 给了才写 [展开 id=N]
    （那个标记由 expand_message 工具负责展开）。

    固定字数这一档是给**导入段的上下文投影**用的（见 services/chat_import/projection.py）：
    那里要的是「前 30 字 + 后 20 字」这种可预测的口径，而不是按群设置的比例。默认路径
    （不传 head_chars）一字未改，群聊/私信的折叠行为不受影响。
    omitted_hint 可以用 {omitted} 占位：导入场景要指向 read_conversation 而不是 expand_message，
    写错工具名等于教 AI 去撞一个不存在的工具（2026-11-25 的坑）。
    """
    if head_chars is not None:
        if not content:
            return content
        head_n = max(0, int(head_chars))
        tail_n = max(0, int(tail_chars or 0))
        if len(content) <= head_n + tail_n:
            return content
        omitted = len(content) - head_n - tail_n
        marker = (omitted_hint or "…（中间省略 {omitted} 字）").replace("{omitted}", str(omitted))
        if expand_id is not None:
            marker += f"[展开 id={expand_id}]"
        tail = content[-tail_n:] if tail_n else ""
        return content[:head_n] + marker + tail

    if limit <= 0 or not content or len(content) <= limit:
        return content
    head_n = int(limit * FOLD_HEAD_RATIO)
    tail_n = limit - head_n
    marker = f"…（中间省略 {len(content) - limit} 字；引用或否认某句话之前，先用 expand_message 展开核对）"
    if expand_id is not None:
        marker += f"[展开 id={expand_id}]"
    return content[:head_n] + "\n" + marker + "\n" + content[-tail_n:]


def unsent_text_entry(text: str, reminder: str = "") -> dict:
    """这一轮只写了文字、没调发送工具：把那段话和平台当时的提醒一起交给下一个自己。

    为什么记进账本而不是替它发出去：正文里可能是它给自己记的过程，也可能是准备发给另一个会话的话，
    平台分不清"这句是给谁的"——代发就是替它说错人。留在账本里，下一轮它自己看得到、自己补发。
    """
    body = (text or "").strip()
    note = "【没发出去的话】上一轮你只写了文字、没有调用 send_gm/send_dm，下面这段没有发给任何人：\n"
    if body:
        note += "\n".join("> " + line for line in body.splitlines()[:8]) + "\n"
    if (reminder or "").strip():
        note += f"平台当时的提醒：{reminder.strip()}"
    # 只活到解锁：它讲的是"上一轮那句话"，compact 之后已经不在近期上下文里，留着只会误导。
    return make_entry("note", note, actor="system", ref="unsent",
                      flags={"drop_on_unlock": True})


def gap_text(count: int) -> str:
    """缺口事件文字（唯一来源：主站群聊截断提示也读这里，避免两处各写一遍）。"""
    return (f"（更早还有 {int(count)} 条未读消息没有列在上面；要看原文用 read_conversation 往回翻"
            "（view_unread 只给未读概览），别当成群里只有这几条。）")


def gap_entry(count: int, *, ref: str = "") -> dict:
    """缺口事件：**必须排在这批消息前面**，与它们同一批 append。

    只活到解锁：compact 之后那一段已经被摘要覆盖，"更早还有 N 条"的指路牌跟着上下文一起走。
    """
    return make_entry("gap", gap_text(count), actor="system", ref=ref,
                      flags={"drop_on_unlock": True})


def take_newest_within(entries: list[dict], max_chars: int) -> list[dict]:
    """按**渲染后的字数**从最旧端丢条目，保留最新的（正序进、正序出）；至少留最新一条。

    为什么按渲染后算：预算说的是"进上下文多少字"——一条 3 万字的原文折成 2048 + 省略标记后
    只占 2100 上下，按原文算（旧口径）会把前面那些本来装得下的消息白白挤成缺口。
    为什么至少留一条：单条就超预算时（群设置 0 = 不折叠、且消息极长）全丢会让水位永远不动、
    同步卡死；多带那一条只多花它一份钱。
    """
    kept: list[dict] = []
    total = 0
    for entry in reversed(entries or []):
        size = len(entry.get("content") or "")
        if kept and total + size > max_chars:
            break
        kept.append(entry)
        total += size
    return list(reversed(kept))


def latest_message_ref(entries: list[dict]) -> int:
    """账本里最后渲染过的**真实消息 id**（水位）——只追加的幂等锚点。

    水位从账本自己推（message 条目的 ref = 消息 id），不另立游标表：
    多一份状态就多一处漂移，而且回滚时游标和账本会不一致。
    """
    latest = 0
    for e in entries or []:
        if (e.get("kind") or "") != "message":
            continue
        try:
            latest = max(latest, int(e.get("ref") or 0))
        except (TypeError, ValueError):
            continue
    return latest


def tool_ledger_note(result: dict | None) -> str:
    """一次工具调用在账本中留下的括注：失败记原因，工具自报 __note 则记该摘要，其余为 ok。

    账本若只记工具名与结果，后续轮次无从判断当时的调用语义：`silence_member(ok)`
    曾被理解为「对方已被禁言」。状态变更类工具因此以 __note 自报一句摘要。
    __note 仅供账本使用，在此一并摘除——返回给模型的工具响应已有 message。
    """
    if not isinstance(result, dict):
        return "ok"
    note = str(result.pop("__note", "") or "").strip()
    if result.get("error") or result.get("success") is False:
        reason = str(result.get("message") or result.get("error") or "失败")[:60]
        return f"失败：{reason}"
    return note or "ok"


def ledger_worthy_tools(items: list[dict], has_effect) -> list[dict]:
    """哪几条工具调用值得进账本（has_effect(name) 由调用方注入，保持本模块无依赖）。

    成功的读类调用只回一个 ok，账本里留「某工具 ok」对下一个自己没有信息量，而压缩时
    这类事件条目是原样搬运的，越积越长。失败必须留（带原因）；有持久副作用的也留结果
    ——账本不存调用参数（参数只落在对话日志里），不写就没人知道闹钟定在几点、记忆写了什么。
    """
    out = []
    for it in items or []:
        if (it.get("note") or "ok").strip() != "ok":
            out.append(it)
        elif has_effect((it.get("name") or "").strip()):
            out.append(it)
    return out


def tools_summary(items: list[dict]) -> str:
    """工具调用的一行总账：`name(note)；name(note)`。账本条目与经历行共用这一份措辞。"""
    parts = []
    for it in items or []:
        name = (it.get("name") or "?").strip()
        note = (it.get("note") or "ok").strip()
        parts.append(f"{name}({note})")
    return "；".join(parts)


def tools_entry(items: list[dict]) -> dict:
    """本轮工具调用一笔总账（**我干了什么**）——一条条目，不是每个调用一条：

    逐个调用落账本会被工具淹没（一轮十几个调用），细节本来就在 ConversationLog 里。
    """
    return make_entry("tool", "[本轮工具] " + tools_summary(items), actor="self")


# 会「同一句话反复落」的事件类：工具总账与平台通知。压缩时事件条目原样搬运、折不掉，
# 一段会话里能积到几十条正文相同的条目（线上实测 [本轮工具] 最多 59 条、channel_mode
# 通知同 ref 9 条），上下文就这么被同一句话撑长。
FOLD_KINDS = ("tool", "notice")


def fold_repeats(entries: list[dict], last_by_key: dict[tuple[str, str], str]) -> list[dict]:
    """剔掉「跟上一次同 kind、同 ref 的条目一字不差」的那些（写入时判，不改老条目）。

    last_by_key 是调用方查来的账本现状 {(kind, ref): 正文}，只判**上一次**：中间夹了别的
    条目不影响——「我上一句已经说过一模一样的话」没有新信息，再说一遍只是噪声。

    只对 FOLD_KINDS 生效。message / summary / handoff / gap 重复就是内容真的重复
    （同一句话发了两次、两次缺口），吞掉会丢东西，不许折。
    """
    out: list[dict] = []
    for entry in entries or []:
        kind = entry.get("kind") or "message"
        if kind not in FOLD_KINDS:
            out.append(entry)
            continue
        key = (kind, entry.get("ref") or "")
        text = (entry.get("content") or "").strip()
        if key in last_by_key and last_by_key[key].strip() == text:
            continue
        last_by_key[key] = text
        out.append(entry)
    return out


def handoff_entry(note: str) -> dict:
    """轮末笔记（end_turn.key_note）：这一轮干了什么、为什么这么定、下一步。

    有两处读它，别只当「留给下一个自己的交接」：
    - 当场：这条条目留给同一段对话里的下一轮，讲的是"这一轮在干什么"；
    - 跨场：同一段文本还会写进经历表（source=key_note），别的会话里的自己能想起它。
      所以笔记里不该出现只在当前会话成立、又不该被别处看到的东西（人名、金额、约定）。

    只活到解锁：压缩后新上下文由摘要接手，不必再背着；经历表那行不受解锁影响。
    """
    return make_entry("handoff", f"[上一轮交接] {note.strip()}", actor="system",
                      flags={"drop_on_unlock": True})


def thinking_entry(text: str) -> dict:
    """保留的思考（end_turn keep_thinking=true）：整段推理进历史，供后面的自己复用。"""
    return make_entry("thinking", f"[本轮思考] {text.strip()}", actor="self")


def cutoff_entry(reason: str) -> dict:
    """轮次用尽被平台收尾的条目：**上一轮不是 AI 自己 end_turn 收的尾**。

    与 handoff 分开：handoff 是 AI 自己写的交接，这条是平台对「怎么结束的」的如实记录。
    少了它，后面的自己只看到一串工具名，会以为那轮已经张口说过、或者只是被打断。
    只活到解锁：它讲的是上一轮的死法，压缩后由摘要接手。
    """
    return make_entry("notice", f"[本轮收尾] {reason.strip()}", actor="system",
                      flags={"drop_on_unlock": True})


def note_entry(note_id: str, text: str) -> dict:
    """一条跨状态便签的**投递条目**——ref 记 note id，账本里有了就不再投（幂等）。

    便签是"只活到解锁"的东西：`drop_on_unlock` 让解锁重写时把它连同副本一起清掉。
    """
    return make_entry("note", text, actor="system", ref=f"note:{note_id}",
                      flags={"drop_on_unlock": True})


def delivered_note_ids(entries: list[dict]) -> set[str]:
    """账本里已经投过的便签 id（投递幂等的唯一依据：AI 看过就算投过）。"""
    ids: set[str] = set()
    for e in entries or []:
        ref = e.get("ref") or ""
        if ref.startswith("note:"):
            ids.add(ref[len("note:"):])
    return ids


def is_compressible(entry: dict) -> bool:
    """这条能不能被摘要吃掉：事件类永不（缺口/便签/通知），其余默认可以。"""
    flags = entry.get("flags") or {}
    if "compressible" in flags:
        return bool(flags["compressible"])
    return entry.get("kind") not in NEVER_COMPRESSIBLE


def undelivered(entries: list[dict]) -> list[dict]:
    """这批账本条目里"还没投出去过"的那些（带 drop_on_unlock 且未 seen）。

    它们等着随下一次请求投出去——投递的判定与解锁丢弃共用同一个 flags.seen（唯一出处）。
    """
    return [e for e in (entries or [])
            if (e.get("flags") or {}).get("drop_on_unlock")
            and not (e.get("flags") or {}).get("seen")]


def entries_to_messages(entries: list[dict]) -> list[dict]:
    """账本 → 发给模型的 messages（投影；顺序就是 seq 顺序）。"""
    out: list[dict] = []
    for e in entries or []:
        content = e.get("content") or ""
        if not content:
            continue
        out.append({"role": ROLE_BY_ACTOR.get(e.get("actor") or "system", "system"), "content": content})
    return out

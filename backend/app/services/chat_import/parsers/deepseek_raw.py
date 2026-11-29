"""
DeepSeek 官方导出包里的原始会话文件（chat_sessions/<uuid>.json）。

它和分享页 JSON 长得很像，但主键不同：原始格式用整数 id + parent_id，顶层给
current_message_id；分享页用 message_id。所以分支还原不能复用分享解析器的
_branch——那套按 message_id 建索引，对 raw 只认得出第一条，整篇对话会缩成一句。

正文在 fragments 里：REQUEST / RESPONSE 是用户看得到的问答；THINK（思考）与
TOOL_SEARCH（联网搜索）用户看不到，导进来只会污染对话，丢弃并把条数记进 warnings；
FILE 只留文件名与大小——导出包里的文件本体在别的目录，我们没有它的字节，不假装能取到。

为什么从 current_message_id 回溯而不是「每个 parent 取最后一条子节点」：后者只是
分享页那种没有「当前分支」信息时的近似；raw 明确告诉我们在看哪条链，就按它走。
导出包里可能还有很多重新生成产生的旁支，混进来会让对话时序错乱。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from app.services.chat_import.parsers import Parser, register
from app.services.chat_import.schema import AttachmentRef, Origin, Transcript, Turn


def _ts(value) -> datetime | None:
    """raw 的 inserted_at 是 ISO 字符串（如 2026-08-16T09:26:19.720Z），不是秒级时间戳。

    3.10 的 fromisoformat 不认结尾的 Z，先换成 +00:00 再解析；带时区的统一折算成
    naive UTC——全仓的 at 都是这个口径（与 deepseek.py 的 _ts 一致），前端按显示时区渲染。
    """
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _is_raw(doc) -> bool:
    """原始导出包的判据：顶层有 current_message_id，消息用整数 id + parent_id。

    必须有 current_message_id：没有它就说不清「用户当时在看哪条分支」，
    强行按最后一条子节点猜，遇到旁支就会导错。
    """
    if not isinstance(doc, dict):
        return False
    msgs = doc.get("messages")
    if not isinstance(msgs, list) or not msgs:
        return False
    if doc.get("current_message_id") is None:
        return False
    probe = next((m for m in msgs if isinstance(m, dict)), None)
    return (isinstance(probe, dict) and "id" in probe and "parent_id" in probe
            and "message_id" not in probe)


def _chain(doc: dict) -> list[dict]:
    """从 current_message_id 沿 parent_id 回溯到根，再反转成时间顺序。"""
    msgs = [m for m in (doc.get("messages") or []) if isinstance(m, dict)]
    by_id = {m.get("id"): m for m in msgs if m.get("id") is not None}
    tip = doc.get("current_message_id")
    if tip not in by_id and msgs:
        # 导出时这条消息被删掉了（或导出器改了字段）：退回文件里的最后一条。
        # 宁可导成旁支，也不整份失败——用户至少还能看到预览再决定要不要导入。
        tip = msgs[-1].get("id")
    chain: list[dict] = []
    seen: set = set()
    cur = tip
    while cur is not None and cur in by_id and cur not in seen:
        seen.add(cur)
        node = by_id[cur]
        chain.append(node)
        cur = node.get("parent_id")
    chain.reverse()
    return chain


def _attachment(raw: dict) -> AttachmentRef:
    """FILE 片段里的一个文件：只有元数据，没有字节（export_path 也不指向我们能读的路径）。"""
    return AttachmentRef(
        name=raw.get("file_name") or "附件",
        size=raw.get("file_size"),
        type="image" if raw.get("is_image") else "file",
        available=False,
        reason="no_source",
    )


def _turn(m: dict, dropped: dict) -> Turn:
    """一条消息 + 它片段里被丢掉的思考/搜索次数（累计到整篇的 warnings）。"""
    text: list[str] = []
    files: list[AttachmentRef] = []
    for f in m.get("fragments") or []:
        if not isinstance(f, dict):
            continue
        kind = f.get("type")
        content = f.get("content")
        if kind in ("REQUEST", "RESPONSE"):
            if isinstance(content, str) and content.strip():
                text.append(content.strip())
        elif kind == "THINK":
            dropped["think"] += 1
        elif kind == "TOOL_SEARCH":
            dropped["search"] += 1
        elif kind == "FILE":
            for raw in f.get("files") or []:
                if isinstance(raw, dict):
                    files.append(_attachment(raw))
        # TOOL_OPEN / TOOL_FIND / CONTENT_RISK 等片段不是对话正文，静默跳过：
        # 它们是元信息（打开过哪些网页、风控提示），写进历史只会变成一堆噪声。
    return Turn(
        role="user" if str(m.get("role") or "").upper() == "USER" else "assistant",
        content="\n\n".join(text),
        at=_ts(m.get("inserted_at")),
        attachments=files,
    )


def _parse(doc: dict) -> Transcript:
    dropped = {"think": 0, "search": 0}
    turns = [_turn(m, dropped) for m in _chain(doc)]
    turns = [t for t in turns if t.content or t.attachments]
    # 与分享解析器同一套处理：只有附件、正文为空的消息给一句占位，否则界面上一片空白
    for t in turns:
        if not t.content and t.attachments:
            t.content = "（只有附件，正文为空）"

    warnings: list[str] = []
    if dropped["think"] or dropped["search"]:
        warnings.append(
            f"另有 {dropped['think']} 条思考、{dropped['search']} 次联网搜索未导入"
        )

    return Transcript(
        origin=Origin(platform="deepseek", parser="deepseek.export_raw", parser_version=1),
        title=doc.get("title"),
        participants={"user": "用户", "assistant": "DeepSeek"},
        messages=turns,
        warnings=warnings,
    )


def detect(payload: str, filename: str | None = None) -> float:
    if not payload.lstrip().startswith("{"):
        return 0.0
    try:
        doc = json.loads(payload)
    except Exception:
        return 0.0
    # 分享页与新解析器都认 0.98/0.98 会打架；靠 _is_share 的判据互斥解决，这里只是如实报分
    return 0.98 if _is_raw(doc) else 0.0


def parse(payload: str, filename: str | None = None) -> Transcript:
    return _parse(json.loads(payload))


register(Parser(name="deepseek.export_raw", platform="DeepSeek", version=1,
                parse=parse, detect=detect))

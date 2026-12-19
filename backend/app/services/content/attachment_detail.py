"""附件详情：文档索引摘要与文本附件摘要，供账本持久化与工具现场渲染。

- 文档走 ``document_text_for`` 的抽取缓存，再由 ``render_document_index`` 生成索引摘要；
- 文本附件：2000 字以内且不超过 64 KB 时全文作为详情，超过时只给摘要与读取提示；
- 结果按附件顺序计算，同一附件与同一抽取器版本得到相同文本。
"""
from __future__ import annotations

import asyncio
import os

from app.config import settings
from app.services.content.document_text import (
    MAX_SOURCE_BYTES,
    document_text_for,
    is_document_attachment,
)
from app.utils.message_serializer import normalize_attachments
from app.utils.multimodal import (
    file_id_of,
    is_audio,
    is_file_attachment,
    is_image,
    is_text_attachment,
)
from app.utils.pure.document_index import render_document_index

TEXT_FULL_MAX_CHARS = 2000
TEXT_FULL_MAX_BYTES = 64 * 1024
TEXT_SUMMARY_CHARS = 300
SESSION_INDEX_MAX_CHARS = 6000
SESSION_INDEX_MAX_FILES = 30
SESSION_INDEX_MARKER = "【本会话文件索引】"


def strip_session_index(text: str) -> str:
    """去掉摘要末尾的会话文件索引段，避免压缩时把旧索引交给模型重写。"""
    value = str(text or "")
    position = value.find(SESSION_INDEX_MARKER)
    return value[:position].rstrip() if position >= 0 else value


def _read_hint(file_id: int) -> str:
    return f"attachment_read(file_id={file_id})"


def _text_detail_sync(att: dict, data_dir: str, fid: int | None) -> str:
    rel = str(att.get("path") or "")
    if not rel:
        return "索引：无法读取正文（附件缺少文件路径）"
    physical = rel if os.path.isabs(rel) else os.path.join(data_dir, rel)
    if not os.path.isfile(physical):
        return "索引：无法读取正文（文件不存在或无法访问）"
    try:
        size = os.path.getsize(physical)
        if size > MAX_SOURCE_BYTES:
            limit_mb = MAX_SOURCE_BYTES // (1024 * 1024)
            return f"索引：无法读取正文（文件过大，上限 {limit_mb} MB）"
        if size > TEXT_FULL_MAX_BYTES:
            with open(physical, "r", encoding="utf-8", errors="replace") as handle:
                head = handle.read(4096)
            head_text = " ".join(head.split())[:TEXT_SUMMARY_CHARS]
            hint = f"（文件共 {size} 字节；全文用 {_read_hint(fid)} 读取）" if fid else "（文件较大）"
            return f"摘要：{head_text}…\n{hint}"
        with open(physical, "r", encoding="utf-8", errors="replace") as handle:
            body = handle.read()
    except OSError as e:
        return f"索引：无法读取正文（读取失败：{e}）"
    if not body.strip():
        return "索引：空文本文件"
    total = len(body)
    if total <= TEXT_FULL_MAX_CHARS:
        return "正文：\n" + body.rstrip("\n")
    head = body[:TEXT_SUMMARY_CHARS]
    hint = f"（全文 {total} 字；用 {_read_hint(fid)} 分页读取）" if fid else f"（全文 {total} 字）"
    return f"摘要：{head}…\n{hint}"


def _collect_file_attachments(attachment_lists) -> dict[int, dict]:
    found: dict[int, dict] = {}
    for attachments in attachment_lists or []:
        for att in normalize_attachments(attachments) or []:
            if not is_file_attachment(att) or is_image(att) or is_audio(att):
                continue
            fid = file_id_of(att)
            if fid is not None and fid not in found:
                found[fid] = att
    return found


async def attachment_details(
    db, attachment_lists, *, data_dir: str | None = None,
) -> dict[int, str]:
    """一批消息的附件 → {file_id: 详情文本}；图片、语音与卡片没有详情。"""
    base = data_dir if data_dir is not None else settings.data_dir
    found = _collect_file_attachments(attachment_lists)
    details: dict[int, str] = {}
    for fid, att in found.items():
        name = str(att.get("name") or att.get("path") or "文件")
        if is_document_attachment(att):
            result = await document_text_for(
                db, fid, name=name, mime_type=att.get("mime_type"),
                path=att.get("path"), data_dir=base,
            )
            details[fid] = render_document_index(result.meta, file_id=fid)
        elif is_text_attachment(att):
            details[fid] = await asyncio.to_thread(_text_detail_sync, att, base, fid)
    return details


def _indent(text: str) -> str:
    return "\n".join("  " + line if line else "  " for line in str(text).splitlines())


async def attachment_index_blocks(db, attachments, *, data_dir: str | None = None) -> str:
    """单条消息的附件索引块（工具展开消息时使用；不内联文档全文）。"""
    details = await attachment_details(db, [attachments], data_dir=data_dir)
    blocks: list[str] = []
    for att in normalize_attachments(attachments) or []:
        if not is_file_attachment(att) or is_image(att) or is_audio(att):
            continue
        fid = file_id_of(att)
        detail = details.get(fid) if fid is not None else None
        if not detail:
            continue
        name = str(att.get("name") or att.get("path") or "文件")
        blocks.append(f"[文件索引] {name}（file_id={fid}）\n{_indent(detail)}")
    return "\n\n".join(blocks)


def session_file_index(
    attachment_lists, details: dict[int, str], *,
    max_chars: int = SESSION_INDEX_MAX_CHARS,
    max_files: int = SESSION_INDEX_MAX_FILES,
) -> str:
    """会话文档索引：compact 后仍能定位旧文档并调用读取工具。"""
    names: dict[int, str] = {}
    order: list[int] = []
    for attachments in attachment_lists or []:
        for att in normalize_attachments(attachments) or []:
            if not is_file_attachment(att) or is_image(att) or is_audio(att):
                continue
            fid = file_id_of(att)
            if fid is None or fid not in details or fid in names:
                continue
            names[fid] = str(att.get("name") or att.get("path") or "文件")
            order.append(fid)
    if not order:
        return ""
    lines: list[str] = []
    used = 0
    shown = 0
    omitted = 0
    for fid in order:
        if shown >= max_files:
            omitted += 1
            continue
        block = f"- 文件 {names[fid]}〔file_id={fid}〕\n{_indent(details[fid])}"
        add = len(block) + (1 if lines else 0)
        if used + add > max_chars:
            omitted += 1
            continue
        lines.append(block)
        used += add
        shown += 1
    if not lines:
        return ""
    text = "\n".join(lines)
    if omitted:
        text += f"\n…（还有 {omitted} 个文件未列出）"
    return text

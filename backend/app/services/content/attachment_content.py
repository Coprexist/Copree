"""附件正文编排：把消息里的文本与文档附件变成 AI 可读的上下文块。

与 ``utils/multimodal.text_attachment_blocks``（同步纯函数，只读纯文本）的分工：
- 纯文本附件的输出保持原样，历史口径与测试不变；
- 文档附件（docx / pptx / xlsx / pdf 与旧格式提示）走 ``document_text`` 的缓存与抽取；
- 这里不做权限判断：调用方给的 attachments 已经来自它有权限的消息快照。
"""
from __future__ import annotations

import os

from app.services.content.document_text import (
    FORMAT_LABELS,
    MAX_SOURCE_BYTES,
    document_text_for,
    is_document_attachment,
)
from app.utils.message_serializer import normalize_attachments
from app.utils.multimodal import (
    INLINE_MAX_BYTES,
    INLINE_MAX_CHARS,
    file_id_of,
    is_audio,
    is_file_attachment,
    is_image,
    is_text_attachment,
    text_attachment_blocks,
)


def has_readable_attachment(attachments) -> bool:
    """这条消息有没有会在最新一条里内联正文的附件（文本类或文档类）。"""
    for att in normalize_attachments(attachments) or []:
        if not is_file_attachment(att) or is_image(att) or is_audio(att):
            continue
        if is_text_attachment(att) or is_document_attachment(att):
            return True
    return False


def latest_readable_attachment_index(attachment_list) -> int | None:
    """附件快照序列里最后一个带可读文本/文档附件的下标；没有返回 None。

    最新消息内联正文的唯一判据：attach 列表与条目顺序一一对应时，用它定位
    需要内联正文的那一条（主站消息、世界对话批次与插入消息共用）。
    """
    latest = None
    for index, attachments in enumerate(attachment_list):
        if has_readable_attachment(attachments):
            latest = index
    return latest


def _describe(meta: dict) -> str:
    """文档抽取元信息 → 一行括号说明（格式 / 页数或张数或工作表数 / 全文总字数）。"""
    parts: list[str] = []
    label = FORMAT_LABELS.get(str(meta.get("format") or ""))
    if label:
        parts.append(label)
    if meta.get("pages"):
        parts.append(f"共 {meta['pages']} 页")
    if meta.get("slides"):
        parts.append(f"共 {meta['slides']} 张幻灯片")
    if meta.get("sheets"):
        parts.append(f"共 {meta['sheets']} 个工作表")
    if meta.get("chars") is not None:
        parts.append(f"全文 {meta['chars']} 字")
    return "，".join(parts)


def _read_hint(file_id: int) -> str:
    return (
        f"完整正文可用 attachment_read(file_id={file_id}, "
        f"start_line=…, end_line=…) 分页读取"
    )


def _document_block(name: str, result, *, max_chars: int, file_id: int | None) -> str:
    """一份文档 → 上下文块。失败或旧格式给出具体原因，不再只剩文件名。"""
    if result.status != "ok":
        reason = result.error or "无法读取正文"
        return f"[文件] {name}：无法读取正文（{reason}）"

    desc = _describe(result.meta)
    header = f"[文件内容] {name}（{desc}）" if desc else f"[文件内容] {name}"
    body = result.text or ""
    clipped = len(body) > max_chars
    head = body[:max_chars] if clipped else body
    lines = [header, head]
    if clipped:
        tail = f"……（已截断，仅内联前 {max_chars} 字"
        if file_id:
            tail += f"；{_read_hint(file_id)}"
        lines.append(tail + "）")
    elif file_id:
        lines.append(f"（{_read_hint(file_id)}）")
    return "\n".join(lines)


async def attachment_content_blocks(
    db, attachments, data_dir: str, *, max_chars: int = INLINE_MAX_CHARS,
) -> str:
    """把一条消息的文本与文档附件读成上下文块（按附件顺序拼接）。

    图片走多模态（``build_content``），语音与表情由段层呈现，这里只处理文本与文档。
    """
    items = normalize_attachments(attachments) or []
    blocks: list[str] = []
    text_atts: list[dict] = []
    doc_atts: list[dict] = []
    for att in items:
        if not is_file_attachment(att) or is_image(att) or is_audio(att):
            continue
        if is_text_attachment(att):
            text_atts.append(att)
        elif is_document_attachment(att):
            doc_atts.append(att)

    if text_atts:
        block = text_attachment_blocks(
            text_atts, data_dir, max_bytes=INLINE_MAX_BYTES, max_chars=max_chars,
        )
        if block:
            blocks.append(block)

    for att in doc_atts:
        name = str(att.get("name") or att.get("path") or "文档")
        file_id = file_id_of(att)
        result = await document_text_for(
            db,
            file_id,
            name=name,
            mime_type=att.get("mime_type"),
            path=att.get("path"),
            data_dir=data_dir,
        )
        blocks.append(
            _document_block(name, result, max_chars=max_chars, file_id=file_id)
        )

    return "\n\n".join(blocks)


async def append_attachment_text(
    db, content, attachments, data_dir: str, *, max_chars: int = INLINE_MAX_CHARS,
) -> str | list:
    """把附件的文本/文档正文块追加到一条消息的 content（字符串或多模态 parts 列表）。"""
    block = await attachment_content_blocks(db, attachments, data_dir, max_chars=max_chars)
    if not block:
        return content
    if isinstance(content, list):
        return [*content, {"type": "text", "text": block}]
    return f"{content}\n\n{block}" if content else block


async def attachment_body(db, att: dict, *, data_dir: str | None = None) -> str:
    """读取一份附件的完整正文（文本类直接读文件，文档类走抽取服务与缓存）。

    失败抛出带可读原因的 ValueError；权限与会话归属由调用方先确认。
    """
    from app.config import settings

    base = data_dir if data_dir is not None else settings.data_dir
    if is_document_attachment(att):
        name = str(att.get("name") or att.get("path") or "文档")
        result = await document_text_for(
            db,
            file_id_of(att),
            name=name,
            mime_type=att.get("mime_type"),
            path=att.get("path"),
            data_dir=base,
        )
        if result.status != "ok":
            raise ValueError(result.error or "无法读取正文")
        return result.text
    if is_text_attachment(att):
        rel = str(att.get("path") or "")
        if not rel:
            raise ValueError("附件缺少文件路径")
        physical = rel if os.path.isabs(rel) else os.path.join(base, rel)
        if not os.path.isfile(physical):
            raise ValueError("文件不存在或无法访问")
        if os.path.getsize(physical) > MAX_SOURCE_BYTES:
            limit_mb = MAX_SOURCE_BYTES // (1024 * 1024)
            raise ValueError(f"文件过大（上限 {limit_mb} MB）")
        try:
            with open(physical, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError as e:
            raise ValueError(f"读取失败：{e}")
    raise ValueError("这个附件不是可读的文本或文档")


"""文档元数据 → 账本里的「索引 + 摘要」文本（纯函数，无 IO）。

元数据由 ``services/content/document_text.py`` 抽取；账本渲染与工具读取共用这里的输出，
同一份元数据得到相同字节。结构列表按固定条数截断，读取提示始终保留在末尾。
"""
from __future__ import annotations

FORMAT_LABELS = {
    "docx": "Word",
    "pptx": "PowerPoint",
    "xlsx": "Excel",
    "pdf": "PDF",
    "legacy-doc": "旧版 Word（.doc）",
    "legacy-ppt": "旧版 PowerPoint（.ppt）",
    "legacy-xls": "旧版 Excel（.xls）",
}

DEFAULT_MAX_CHARS = 1500
_STRUCTURE_PREVIEW = 12
_SHEET_PREVIEW = 8
_IMAGE_PREVIEW = 8


def _structure_lines(meta: dict) -> list[str]:
    fmt = str(meta.get("format") or "")
    if fmt == "docx":
        outline = meta.get("outline") or []
        entries: list[str] = []
        for item in outline[:_STRUCTURE_PREVIEW]:
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            line_no = item.get("line")
            suffix = f"（行 {line_no}）" if line_no else ""
            entries.append(f"{title}{suffix}")
        if not entries:
            return []
        more = "…" if len(outline) > _STRUCTURE_PREVIEW else ""
        return ["标题：" + "｜".join(entries) + more]
    if fmt == "xlsx":
        sheets = meta.get("sheet_index") or []
        entries = []
        for sheet in sheets[:_SHEET_PREVIEW]:
            name = str(sheet.get("name") or "")
            parts = [f"{sheet.get('rows', 0)} 行 × {sheet.get('cols', 0)} 列"]
            header = [h for h in (sheet.get("header") or []) if h][:5]
            if header:
                parts.append("表头：" + "、".join(header))
            if sheet.get("images"):
                parts.append(f"图片 {sheet['images']}")
            if sheet.get("charts"):
                parts.append(f"图表 {sheet['charts']}")
            entries.append(f"{name}（" + "，".join(parts) + "）")
        if not entries:
            return []
        more = "…" if len(sheets) > _SHEET_PREVIEW else ""
        return ["工作表：" + "｜".join(entries) + more]
    paged = meta.get("paged") or []
    unit = "张" if fmt == "pptx" else "页"
    entries = []
    for item in paged[:_STRUCTURE_PREVIEW]:
        page = item.get("page")
        title = str(item.get("title") or item.get("first_line") or "").strip()
        bits: list[str] = []
        if title:
            bits.append(title)
        if item.get("images"):
            bits.append(f"图片 {item['images']}")
        if item.get("tables"):
            bits.append(f"表格 {item['tables']}")
        if item.get("charts"):
            bits.append(f"图表 {item['charts']}")
        entries.append(
            f"第 {page} {unit}" + (" " + "，".join(bits) if bits else "")
        )
    if not entries:
        return []
    total = int(meta.get("pages") or meta.get("slides") or len(paged))
    more = f"…共 {total} {unit}" if total > len(entries) else ""
    return ["分页：" + "｜".join(entries) + more]


def _images_line(meta: dict) -> str:
    images = meta.get("images") or []
    total = int(meta.get("image_count") or len(images))
    if total <= 0:
        return ""
    shown = []
    for image in images[:_IMAGE_PREVIEW]:
        image_id = str(image.get("id") or "")
        if not image_id:
            continue
        page = image.get("page")
        shown.append(image_id + (f"（第 {page} 页）" if page else ""))
    suffix = f"…共 {total} 张" if total > len(shown) else ""
    return "图片：" + "、".join(shown) + suffix


def render_document_index(
    meta: dict, *, file_id: int | None = None, max_chars: int = DEFAULT_MAX_CHARS,
) -> str:
    """文档元数据 → 账本块里的索引摘要文本；失败与缺少组件也给出可读原因。"""
    status = str(meta.get("status") or "")
    if status != "ok":
        error = str(meta.get("error") or "无法读取正文")
        return f"索引：无法读取正文（{error}）"

    fmt = str(meta.get("format") or "")
    label = FORMAT_LABELS.get(fmt, fmt or "文档")
    parts = [label]
    if meta.get("slides"):
        parts.append(f"共 {meta['slides']} 张幻灯片")
    elif meta.get("sheets"):
        parts.append(f"共 {meta['sheets']} 个工作表")
    elif meta.get("pages"):
        parts.append(f"共 {meta['pages']} 页")
    if meta.get("chars"):
        parts.append(f"全文 {meta['chars']} 字")
    if meta.get("tables"):
        parts.append(f"{meta['tables']} 个表格")
    if meta.get("charts"):
        parts.append(f"{meta['charts']} 个图表")
    image_count = int(meta.get("image_count") or len(meta.get("images") or []))
    if image_count:
        parts.append(f"图片 {image_count} 张")
    if meta.get("scanned"):
        parts.append("未提取到文字层（可能是扫描件）")
    lines = ["索引：" + "，".join(parts)]

    summary = str(meta.get("summary") or "").strip()
    if summary:
        lines.append("摘要：" + summary)
    lines.extend(_structure_lines(meta))
    image_line = _images_line(meta)
    if image_line:
        lines.append(image_line)

    hints: list[str] = []
    if file_id:
        if meta.get("scanned"):
            hints.append(f"页图 attachment_render(file_id={file_id}, pages=[页号])")
        else:
            hints.append(f"全文 attachment_read(file_id={file_id})")
            hints.append(f"页图 attachment_render(file_id={file_id}, pages=[页号])")
        if image_count:
            hints.append(
                f'单图 attachment_render(file_id={file_id}, images=["img_1"])'
            )
    body = "\n".join(lines)
    if not hints:
        if len(body) > max_chars:
            body = body[: max_chars - 1].rstrip() + "…"
        return body
    read_line = "读取：" + "；".join(hints)
    budget = max_chars - len(read_line) - 1
    if budget < 40:
        return read_line[:max_chars]
    if len(body) > budget:
        body = body[:budget].rstrip() + "…"
    return body + "\n" + read_line

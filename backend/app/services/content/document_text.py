"""文档正文抽取：Word / PowerPoint / Excel / PDF → 给 AI 阅读的文本与结构元数据。

唯一入口：调用方只认常量和函数表面，不直接 import 抽取库：
- ``detect_document_format`` 判断一段附件是不是文档（含旧格式）；
- ``extract_document`` 同步抽取（不碰数据库，测试直接打这里）；
- ``document_text_for`` 读缓存或懒解析并写回 ``file_metadata``（异步，唯一缓存入口）。

旧格式 ``.doc`` / ``.ppt`` / ``.xls`` 先经 LibreOffice 组件转换为新格式再抽取；组件不可用时
返回 ``needs_component``，不返回「另存为」提示。

约定：
- 抽取结果对同一份字节、同一 ``EXTRACTOR_VERSION`` 保持相同文本与元信息；
- 失败与不支持同样返回结构化结果，不向上抛异常；
- 原文件大小、zip 成员数与解压总大小、抽取字符数都有上限，超限返回具体原因；
- ``document_meta`` 保存结构索引、摘要与图片清单（``img_1``、``img_2``……）。
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from app.utils.multimodal import is_file_attachment
from app.utils.pure.document_index import FORMAT_LABELS

logger = logging.getLogger(__name__)

# 抽取器版本：改了抽取规则就让这个数加一，旧缓存自动失效并重抽
EXTRACTOR_VERSION = 3

MAX_SOURCE_BYTES = 20 * 1024 * 1024        # 原文件大小上限
MAX_TEXT_CHARS = 2_000_000                  # 抽取文本上限（超限拒绝，不截断）
MAX_ZIP_ENTRIES = 2000                      # Office 包成员数上限（防 zip 炸弹）
MAX_ZIP_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
MAX_XLSX_ROWS_PER_SHEET = 500               # 每张工作表最多输出的行数（超出注明总数）
MAX_XLSX_COLS_PER_SHEET = 50                # 每张工作表最多输出的列数
MAX_IMAGES = 500                            # 元数据里最多登记的图片数
MAX_PAGED = 300                             # 元数据里最多登记的页/幻灯片条目数
MAX_OUTLINE = 200                           # 元数据里最多登记的标题数


class DocumentExtractError(ValueError):
    """抽取器主动报出的可读失败原因（加密、空文档等），不走「损坏」兜底。"""


# 扩展名 → 内部格式键
_FORMATS_BY_EXT = {".docx": "docx", ".pptx": "pptx", ".xlsx": "xlsx", ".pdf": "pdf"}
_LEGACY_BY_EXT = {
    ".doc": ("legacy-doc", ".docx", "旧版 .doc 文档"),
    ".ppt": ("legacy-ppt", ".pptx", "旧版 .ppt 演示文稿"),
    ".xls": ("legacy-xls", ".xlsx", "旧版 .xls 工作簿"),
}
_MIME_FORMATS = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/pdf": "pdf",
    "application/msword": "legacy-doc",
    "application/vnd.ms-powerpoint": "legacy-ppt",
    "application/vnd.ms-excel": "legacy-xls",
}
_LEGACY_KEYS = {key: (target, label) for key, target, label in _LEGACY_BY_EXT.values()}
_ZIP_FORMATS = frozenset({"docx", "pptx", "xlsx"})



@dataclass(frozen=True)
class DocumentText:
    """一次抽取或缓存读取的结果。status: ok | failed | unsupported | needs_component。"""

    status: str
    text: str = ""
    meta: dict = field(default_factory=dict)

    @property
    def error(self) -> str:
        return str(self.meta.get("error") or "")


def detect_document_format(name: str | None, mime_type: str | None = None) -> str | None:
    """按文件名扩展名优先、MIME 兜底判断文档格式；不是文档返回 None。"""
    ext = os.path.splitext(str(name or ""))[1].lower()
    if ext in _FORMATS_BY_EXT:
        return _FORMATS_BY_EXT[ext]
    if ext in _LEGACY_BY_EXT:
        return _LEGACY_BY_EXT[ext][0]
    mime = str(mime_type or "").split(";")[0].strip().lower()
    return _MIME_FORMATS.get(mime)


def is_document_attachment(att: dict) -> bool:
    """附件快照是不是平台要解析的文档（含旧格式）。"""
    if not is_file_attachment(att):
        return False
    name = att.get("name") or att.get("path")
    return detect_document_format(name, att.get("mime_type")) is not None


# ── 抽取器注册表 ───────────────────────────────────────────────────────────

# 格式键 → (物理路径) -> (正文, 附加元信息)
_EXTRACTORS: dict[str, Callable[[str], tuple[str, dict]]] = {}


def register_extractor(fmt: str, fn: Callable[[str], tuple[str, dict]]) -> None:
    """注册或替换某格式的抽取器。新增格式只需在这里登记，调用方不用改。"""
    _EXTRACTORS[fmt] = fn


def _clean_cell(value) -> str:
    """单元格文本：空值返回空串，空白压缩为单个空格，转义 Markdown 表格的竖线。"""
    if value is None:
        return ""
    return " ".join(str(value).split()).replace("|", "\\|")


def _markdown_table(rows: list[list[str]]) -> str:
    """二维单元格 → Markdown 表格（首行当表头，空表返回空串）。"""
    if not rows:
        return ""
    width = max((len(row) for row in rows), default=0)
    if width == 0:
        return ""
    norm = [row + [""] * (width - len(row)) for row in rows]
    lines = [
        "| " + " | ".join(norm[0]) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in norm[1:])
    return "\n".join(lines)


def _iter_shapes(shapes):
    """递归遍历形状（组合形状里的子形状也要读）。"""
    for shape in shapes:
        yield shape
        children = getattr(shape, "shapes", None)
        if children is not None:
            yield from _iter_shapes(children)


def _image_dims(blob: bytes) -> tuple[int | None, int | None]:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(blob)) as image:
            return int(image.width), int(image.height)
    except Exception:  # noqa: BLE001 —— 无法读取尺寸不影响图片清单
        return None, None


def _image_mime(blob: bytes, declared: str | None = None) -> str:
    if declared:
        return str(declared).split(";")[0].strip().lower()
    try:
        from PIL import Image

        with Image.open(io.BytesIO(blob)) as image:
            fmt = (image.format or "png").lower()
            return "image/jpeg" if fmt == "jpeg" else f"image/{fmt}"
    except Exception:  # noqa: BLE001
        return "application/octet-stream"


def _first_line(text: str) -> str:
    for line in str(text or "").splitlines():
        line = " ".join(line.split())
        if line:
            return line[:120]
    return ""


# ── 各格式抽取器 ───────────────────────────────────────────────────────────


def _extract_docx(physical_path: str) -> tuple[str, dict]:
    """docx：标题、段落、表格按文档顺序转文本，并登记大纲、表格与内嵌图片。"""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(physical_path)
    blocks: list[str] = []
    outline: list[dict] = []
    table_count = 0
    paragraph_count = 0
    line_cursor = 1
    first_paragraph = ""

    def add_block(text_value: str, heading_level: int | None = None, heading: str = "") -> None:
        nonlocal line_cursor
        if heading_level is not None and len(outline) < MAX_OUTLINE:
            outline.append({
                "level": int(heading_level), "title": heading, "line": line_cursor,
            })
        blocks.append(text_value)
        line_cursor += text_value.count("\n") + 2

    for block in doc.iter_inner_content():
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if not text:
                continue
            paragraph_count += 1
            if not first_paragraph:
                first_paragraph = " ".join(text.split())[:80]
            style = (block.style.name or "") if block.style is not None else ""
            if style.startswith("Heading "):
                try:
                    level = int(style.split()[1])
                except (IndexError, ValueError):
                    level = 1
                level = max(1, min(level, 6))
                add_block("#" * level + " " + text, level, text)
            elif style == "Title":
                add_block("# " + text, 1, text)
            elif style.startswith("List Bullet") or style.startswith("List Number"):
                add_block("- " + text)
            else:
                add_block(text)
        elif isinstance(block, Table):
            rows = [[_clean_cell(cell.text) for cell in row.cells] for row in block.rows]
            table = _markdown_table(rows)
            if table:
                table_count += 1
                add_block(table)

    # 内嵌图片按文档 XML 出现顺序登记；python-docx 的 partname 可用于后续按 id 取原图。
    images: list[dict] = []
    image_total = 0
    a_blip = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
    r_embed = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
    w_p = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"
    w_t = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
    for element in doc.element.body.iter():
        if element.tag != a_blip:
            continue
        rid = element.get(r_embed)
        rel = doc.part.rels.get(rid) if rid else None
        target = getattr(rel, "target_part", None) if rel is not None else None
        blob = getattr(target, "blob", None) if target is not None else None
        if not blob:
            continue
        image_total += 1
        if len(images) >= MAX_IMAGES:
            continue
        width, height = _image_dims(blob)
        node = element.getparent()
        while node is not None and node.tag != w_p:
            node = node.getparent()
        near = ""
        if node is not None:
            near = "".join(t.text or "" for t in node.iter(w_t))[:60]
        images.append({
            "id": f"img_{image_total}",
            "order": image_total,
            "page": None,
            "path": str(getattr(target, "partname", "")).lstrip("/"),
            "mime": _image_mime(blob, getattr(target, "content_type", None)),
            "width": width,
            "height": height,
            "near": near,
        })

    chart_total = sum(
        1 for element in doc.element.body.iter()
        if element.tag == "{http://schemas.openxmlformats.org/drawingml/2006/chart}chart"
    )
    title = outline[0]["title"] if outline else first_paragraph
    extra = {
        "title": title,
        "outline": outline,
        "tables": table_count,
        "paragraphs": paragraph_count,
        "charts": chart_total,
        "images": images,
        "image_count": image_total,
        "images_truncated": image_total > len(images),
    }
    return "\n\n".join(blocks).strip(), extra


def _extract_pptx(physical_path: str) -> tuple[str, dict]:
    """pptx：按幻灯片输出形状文本、表格与备注，并登记每页概要与图片清单。"""
    from pptx import Presentation
    from pptx.shapes.picture import Picture

    prs = Presentation(physical_path)
    slides = list(prs.slides)
    blocks: list[str] = []
    paged: list[dict] = []
    outline: list[dict] = []
    images: list[dict] = []
    image_total = 0
    table_total = 0
    chart_total = 0

    for idx, slide in enumerate(slides, 1):
        lines: list[str] = []
        title = ""
        try:
            title_shape = slide.shapes.title
            if title_shape is not None and getattr(title_shape, "has_text_frame", False):
                title = " ".join((title_shape.text or "").split())[:120]
        except Exception:  # noqa: BLE001 —— 没有标题占位符不影响本页
            title = ""
        img_count = 0
        table_count = 0
        chart_count = 0
        for shape in _iter_shapes(slide.shapes):
            if getattr(shape, "has_text_frame", False):
                for para in shape.text_frame.paragraphs:
                    text = (para.text or "").strip()
                    if text:
                        lines.append(text)
            if getattr(shape, "has_table", False):
                rows = [[_clean_cell(cell.text) for cell in row.cells] for row in shape.table.rows]
                table = _markdown_table(rows)
                if table:
                    lines.append(table)
                    table_count += 1
            if getattr(shape, "has_chart", False):
                chart_count += 1
            if isinstance(shape, Picture):
                try:
                    pic = shape.image
                    blob = pic.blob
                except Exception:  # noqa: BLE001 —— 无法读取的图片不阻断本页
                    blob = b""
                if blob:
                    img_count += 1
                    image_total += 1
                    if len(images) < MAX_IMAGES:
                        width, height = _image_dims(blob)
                        images.append({
                            "id": f"img_{image_total}",
                            "order": image_total,
                            "page": idx,
                            "slide": idx,
                            "mime": _image_mime(blob, getattr(pic, "content_type", None)),
                            "width": width,
                            "height": height,
                            "near": str(getattr(shape, "name", "") or "")[:60],
                        })
        notes = ""
        if slide.has_notes_slide:
            try:
                notes = " ".join((slide.notes_slide.notes_text_frame.text or "").split())
            except Exception:  # noqa: BLE001 —— 备注缺失不影响本页正文
                notes = ""
        if notes:
            lines.append("备注：" + notes)
        body = "\n".join(lines) if lines else "（本页无文字内容）"
        blocks.append(f"## 第 {idx} 张幻灯片\n{body}")
        if len(paged) < MAX_PAGED:
            paged.append({
                "page": idx,
                "title": title or _first_line(body),
                "first_line": _first_line(body),
                "chars": len(body),
                "images": img_count,
                "tables": table_count,
                "charts": chart_count,
            })
        if len(outline) < MAX_OUTLINE:
            outline.append({
                "level": 1,
                "title": title or f"第 {idx} 张幻灯片",
                "page": idx,
            })
        table_total += table_count
        chart_total += chart_count

    extra = {
        "slides": len(slides),
        "outline": outline,
        "paged": paged,
        "paged_truncated": len(slides) > len(paged),
        "tables": table_total,
        "charts": chart_total,
        "images": images,
        "image_count": image_total,
        "images_truncated": image_total > len(images),
    }
    return "\n\n".join(blocks).strip(), extra


def _extract_xlsx(physical_path: str) -> tuple[str, dict]:
    """xlsx：按工作表输出单元格内容，并登记每张表的行列、表头、合并单元格、图片与图表。"""
    from openpyxl import load_workbook

    wb = load_workbook(physical_path, data_only=False)
    try:
        names = list(wb.sheetnames)
        blocks: list[str] = []
        sheet_index: list[dict] = []
        images: list[dict] = []
        image_total = 0
        chart_total = 0
        for name in names:
            ws = wb[name]
            total_rows = int(ws.max_row or 0)
            total_cols = int(ws.max_column or 0)
            limit_rows = min(total_rows, MAX_XLSX_ROWS_PER_SHEET)
            limit_cols = min(total_cols, MAX_XLSX_COLS_PER_SHEET)
            rows_out: list[list[str]] = []
            any_value = False
            if limit_rows > 0 and limit_cols > 0:
                for row in ws.iter_rows(
                    min_row=1, max_row=limit_rows, max_col=limit_cols, values_only=True,
                ):
                    cells = [_clean_cell(v) for v in row]
                    if any(cells):
                        any_value = True
                    rows_out.append(cells)
            while rows_out and not any(rows_out[-1]):
                rows_out.pop()
            header: list[str] = []
            if rows_out:
                header = [cell for cell in rows_out[0][:8] if cell]
            ws_images = list(getattr(ws, "_images", []) or [])
            ws_charts = list(getattr(ws, "_charts", []) or [])
            for idx_in_sheet, sheet_image in enumerate(ws_images):
                blob = b""
                try:
                    blob = sheet_image._data()  # noqa: SLF001 —— openpyxl 只提供内部取数
                except Exception:  # noqa: BLE001
                    blob = b""
                image_total += 1
                if len(images) >= MAX_IMAGES:
                    continue
                width = getattr(sheet_image, "width", None)
                height = getattr(sheet_image, "height", None)
                if blob:
                    probed_w, probed_h = _image_dims(blob)
                    width = probed_w or width
                    height = probed_h or height
                anchor = getattr(sheet_image, "anchor", None)
                start = getattr(anchor, "_from", None)
                row_no = getattr(start, "row", None)
                col_no = getattr(start, "col", None)
                images.append({
                    "id": f"img_{image_total}",
                    "order": image_total,
                    "sheet": name,
                    "sheet_index": idx_in_sheet,
                    "page": None,
                    "cell": (
                        f"{chr(65 + col_no)}{row_no + 1}"
                        if isinstance(row_no, int) and isinstance(col_no, int) and col_no < 26
                        else ""
                    ),
                    "mime": _image_mime(blob) if blob else "application/octet-stream",
                    "width": int(width) if isinstance(width, (int, float)) else None,
                    "height": int(height) if isinstance(height, (int, float)) else None,
                })
            chart_total += len(ws_charts)
            sheet_index.append({
                "name": name,
                "rows": total_rows,
                "cols": total_cols,
                "header": header,
                "merged": len(ws.merged_cells.ranges),
                "images": len(ws_images),
                "charts": len(ws_charts),
                "empty": not any_value,
            })

            header_line = f"## 工作表：{name}"
            if not any_value:
                blocks.append(header_line + "\n（空工作表）")
                continue
            meta_line = f"共 {total_rows} 行 × {total_cols} 列"
            notes: list[str] = []
            if total_rows > MAX_XLSX_ROWS_PER_SHEET:
                notes.append(f"仅显示前 {MAX_XLSX_ROWS_PER_SHEET} 行")
            if total_cols > MAX_XLSX_COLS_PER_SHEET:
                notes.append(f"仅显示前 {MAX_XLSX_COLS_PER_SHEET} 列")
            if notes:
                meta_line += "（" + "，".join(notes) + "）"
            table = _markdown_table(rows_out)
            blocks.append(f"{header_line}\n{meta_line}\n{table}")
        extra = {
            "sheets": len(names),
            "sheet_index": sheet_index,
            "charts": chart_total,
            "images": images,
            "image_count": image_total,
            "images_truncated": image_total > len(images),
        }
        return "\n\n".join(blocks).strip(), extra
    finally:
        wb.close()


def _extract_pdf(physical_path: str) -> tuple[str, dict]:
    """pdf：按页输出文本，并用 PyMuPDF 登记每页首行与图片清单；无文字层仍返回页索引。"""
    from pypdf import PdfReader

    reader = PdfReader(physical_path)
    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except Exception:  # noqa: BLE001 —— 解不开是正常失败路径
            unlocked = 0
        if not unlocked:
            raise DocumentExtractError("PDF 已加密，无法读取")
    pages = list(reader.pages)
    page_texts: list[str] = []
    blocks: list[str] = []
    any_text = False
    for idx, page in enumerate(pages, 1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:  # noqa: BLE001 —— 单页解析失败按无文字处理
            text = ""
        if text:
            any_text = True
            page_texts.append(text)
            blocks.append(f"## 第 {idx} 页\n{text}")
        else:
            page_texts.append("")
            blocks.append(f"## 第 {idx} 页\n（本页无文字）")

    images: list[dict] = []
    image_total = 0
    page_image_counts = [0] * len(pages)
    try:
        import fitz

        with fitz.open(physical_path) as doc:
            seen: set[int] = set()
            for page_no in range(len(doc)):
                try:
                    infos = doc[page_no].get_images(full=True)
                except Exception:  # noqa: BLE001
                    infos = []
                page_image_counts[page_no] = len(infos)
                for info in infos:
                    try:
                        xref = int(info[0])
                    except (TypeError, ValueError):
                        continue
                    if xref in seen:
                        continue
                    seen.add(xref)
                    image_total += 1
                    if len(images) >= MAX_IMAGES:
                        continue
                    try:
                        extracted = doc.extract_image(xref)
                    except Exception:  # noqa: BLE001
                        extracted = None
                    if not extracted:
                        continue
                    ext = str(extracted.get("ext") or "png").lower()
                    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
                    images.append({
                        "id": f"img_{image_total}",
                        "order": image_total,
                        "page": page_no + 1,
                        "xref": xref,
                        "mime": mime,
                        "width": int(extracted.get("width") or 0) or None,
                        "height": int(extracted.get("height") or 0) or None,
                    })
    except ImportError:
        logger.warning("PyMuPDF 未安装：PDF 图片清单为空")

    paged: list[dict] = []
    for idx, text in enumerate(page_texts, 1):
        if len(paged) >= MAX_PAGED:
            break
        paged.append({
            "page": idx,
            "first_line": _first_line(text),
            "chars": len(text),
            "images": page_image_counts[idx - 1],
        })
    extra = {
        "pages": len(pages),
        "paged": paged,
        "paged_truncated": len(pages) > len(paged),
        "images": images,
        "image_count": image_total,
        "images_truncated": image_total > len(images),
        "scanned": not any_text,
    }
    if not any_text:
        return "", extra
    return "\n\n".join(blocks), extra


register_extractor("docx", _extract_docx)
register_extractor("pptx", _extract_pptx)
register_extractor("xlsx", _extract_xlsx)
register_extractor("pdf", _extract_pdf)


# ── 摘要与失败结果 ─────────────────────────────────────────────────────────


def _capped_titles(titles: list[str], limit: int = 6) -> str:
    shown = [title for title in titles if title][:limit]
    text = "、".join(shown)
    if len([t for t in titles if t]) > limit:
        text += " 等"
    return text


def _summarize(fmt: str, chars: int, extra: dict) -> str:
    """按固定规则生成摘要（确定性，不调用模型）。"""
    images = int(extra.get("image_count") or 0)
    if fmt == "docx":
        titles = [item.get("title", "") for item in extra.get("outline", [])]
        parts = [f"Word 文档，正文 {chars:,} 字"]
        if extra.get("tables"):
            parts.append(f"{extra['tables']} 个表格")
        if images:
            parts.append(f"{images} 张图片")
        head = "，".join(parts)
        if titles:
            return f"{head}；标题：{_capped_titles(titles)}。"
        return f"{head}；无标题结构。"
    if fmt == "pptx":
        slides = int(extra.get("slides") or 0)
        titles = [item.get("title", "") for item in extra.get("paged", [])]
        parts = [f"PowerPoint 演示文稿，共 {slides} 张幻灯片"]
        if extra.get("tables"):
            parts.append(f"{extra['tables']} 个表格")
        if extra.get("charts"):
            parts.append(f"{extra['charts']} 个图表")
        if images:
            parts.append(f"{images} 张图片")
        head = "，".join(parts)
        if titles:
            return f"{head}；幻灯片标题：{_capped_titles(titles)}。"
        return f"{head}。"
    if fmt == "xlsx":
        sheets = extra.get("sheet_index", [])
        parts = [f"Excel 工作簿，共 {len(sheets)} 个工作表"]
        sheet_parts: list[str] = []
        for sheet in sheets[:4]:
            detail = f"{sheet.get('name', '')}（{sheet.get('rows', 0)} 行 × {sheet.get('cols', 0)} 列"
            header = [h for h in (sheet.get("header") or []) if h][:4]
            if header:
                detail += "，表头：" + "、".join(header)
            detail += "）"
            sheet_parts.append(detail)
        if len(sheets) > 4:
            sheet_parts.append("等")
        if extra.get("charts"):
            parts.append(f"{extra['charts']} 个图表")
        if images:
            parts.append(f"{images} 张图片")
        head = "，".join(parts)
        return f"{head}；" + "、".join(sheet_parts) + "。" if sheet_parts else f"{head}。"
    if fmt == "pdf":
        pages = int(extra.get("pages") or 0)
        if extra.get("scanned"):
            return (
                f"PDF 文档，共 {pages} 页；未提取到文字层（可能是扫描件），"
                "可用 attachment_render 查看页面截图。"
            )
        parts = [f"PDF 文档，共 {pages} 页，正文 {chars:,} 字"]
        if images:
            parts.append(f"{images} 张图片")
        head = "，".join(parts)
        first_lines = [
            item.get("first_line", "") for item in extra.get("paged", [])[:3]
            if item.get("first_line")
        ]
        if first_lines:
            return f"{head}；各页开头：{'；'.join(first_lines)}。"
        return f"{head}。"
    return f"正文 {chars:,} 字。"


def _failed(error: str, fmt: str | None = None) -> DocumentText:
    meta: dict = {
        "status": "failed",
        "error": error,
        "extractor_version": EXTRACTOR_VERSION,
    }
    if fmt:
        meta["format"] = fmt
    return DocumentText("failed", "", meta)


def _needs_component(fmt: str, label: str) -> DocumentText:
    meta = {
        "status": "needs_component",
        "format": fmt,
        "error": f"读取{label}需要安装文档处理组件；管理员可在「设置 → 文档处理」安装",
        "extractor_version": EXTRACTOR_VERSION,
    }
    return DocumentText("needs_component", "", meta)


def _zip_error(physical_path: str, fmt: str) -> str | None:
    """Office 包安全检查：在此拒绝损坏、成员过多或解压后过大的文件。"""
    try:
        with zipfile.ZipFile(physical_path) as zf:
            infos = zf.infolist()
    except zipfile.BadZipFile:
        return f"文档损坏或不是有效的 {FORMAT_LABELS.get(fmt, fmt)} 文件"
    except OSError:
        return "无法读取文件"
    if len(infos) > MAX_ZIP_ENTRIES:
        return f"文档内部文件过多（{len(infos)} 个，上限 {MAX_ZIP_ENTRIES} 个），已拒绝解析"
    total = sum(info.file_size for info in infos)
    if total > MAX_ZIP_UNCOMPRESSED_BYTES:
        limit_mb = MAX_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)
        return f"文档解压后过大（{total // (1024 * 1024)} MB，上限 {limit_mb} MB），已拒绝解析"
    return None


def _extract_legacy(
    physical_path: str, *, fmt: str, target_ext: str, label: str,
    engine=None, data_dir=None,
) -> DocumentText:
    """旧格式：经 LibreOffice 转换为新格式后按新格式抽取。"""
    from app.services.content import office_engine

    active = engine or office_engine.detect_office_engine(data_dir=data_dir)
    if not active.installed:
        return _needs_component(fmt, label)
    try:
        payload = office_engine.convert_document_sync(
            physical_path, target=target_ext.lstrip("."), engine=active, data_dir=data_dir,
        )
    except office_engine.OfficeEngineError as e:
        return _failed(f"{label}转换失败：{e}", fmt)
    except Exception as e:  # noqa: BLE001 —— 转换失败转为可读原因
        return _failed(f"{label}转换失败：{e}", fmt)
    target_fmt = target_ext.lstrip(".")
    with tempfile.TemporaryDirectory(prefix="copree-legacy-") as tmp:
        converted = os.path.join(tmp, f"converted{target_ext}")
        with open(converted, "wb") as handle:
            handle.write(payload)
        result = extract_document(
            converted, name=f"converted{target_ext}", mime_type=None,
            engine=active, data_dir=data_dir,
        )
    meta = dict(result.meta)
    meta["format"] = target_fmt
    meta["source_format"] = fmt
    meta["converted"] = True
    if meta.get("status") == "ok" and meta.get("summary"):
        meta["summary"] = f"由旧版文件转换读取。{meta['summary']}"
    return DocumentText(result.status, result.text, meta)


def extract_document(
    physical_path: str, *, name: str, mime_type: str | None = None,
    engine=None, data_dir: str | None = None,
) -> DocumentText:
    """同步抽取一份文档；任何失败都返回结构化结果，不抛异常。"""
    fmt = detect_document_format(name, mime_type)
    if fmt is None:
        return _failed("不支持的文档格式")

    if fmt in _LEGACY_KEYS:
        target_ext, label = _LEGACY_KEYS[fmt]
        return _extract_legacy(
            physical_path, fmt=fmt, target_ext=target_ext, label=label,
            engine=engine, data_dir=data_dir,
        )

    extractor = _EXTRACTORS.get(fmt)
    if extractor is None:
        return _failed(f"暂不支持读取 {FORMAT_LABELS.get(fmt, fmt)} 文档", fmt)

    try:
        size = os.path.getsize(physical_path)
    except OSError:
        return _failed("文件不存在或无法访问", fmt)
    if size > MAX_SOURCE_BYTES:
        limit_mb = MAX_SOURCE_BYTES // (1024 * 1024)
        size_mb = size / (1024 * 1024)
        return _failed(f"文件过大（{size_mb:.1f} MB，上限 {limit_mb} MB）", fmt)

    if fmt in _ZIP_FORMATS:
        problem = _zip_error(physical_path, fmt)
        if problem:
            return _failed(problem, fmt)

    try:
        text, extra = extractor(physical_path)
    except DocumentExtractError as e:
        return _failed(str(e), fmt)
    except Exception as e:  # noqa: BLE001 —— 第三方解析库的失败一律降级为可读原因
        logger.warning("文档抽取失败 %s (%s): %s", name, fmt, e, exc_info=True)
        return _failed(f"文档损坏或无法解析（{type(e).__name__}）", fmt)

    scanned = bool(extra.get("scanned"))
    if not text.strip() and not scanned:
        return _failed("未提取到文本内容（空文档或没有文字）", fmt)
    total_chars = len(text)
    if total_chars > MAX_TEXT_CHARS:
        return _failed(
            f"文档正文超过抽取上限（{MAX_TEXT_CHARS} 字，实际 {total_chars} 字），未读取",
            fmt,
        )

    meta: dict = {
        "status": "ok",
        "format": fmt,
        "chars": total_chars,
        "extractor_version": EXTRACTOR_VERSION,
        **extra,
    }
    meta["summary"] = _summarize(fmt, total_chars, extra)
    return DocumentText("ok", text, meta)


# ── 缓存（file_metadata.document_text / document_meta）──────────────────────


def clear_document_cache(row) -> None:
    """文件字节被覆盖写入后调用：旧正文与渲染缓存立即作废，下次读取重新抽取。"""
    row.document_text = None
    row.document_meta = None
    try:
        from app.services.content.document_render import clear_render_cache

        clear_render_cache(getattr(row, "id", None))
    except Exception:  # noqa: BLE001 —— 缓存清理失败不影响文件写入
        pass


def _meta_dict(raw) -> dict | None:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except ValueError:
            return None
        return value if isinstance(value, dict) else None
    return None


def _cached_result(row) -> DocumentText | None:
    """缓存命中判据：结构合法、状态已知、抽取器版本一致。"""
    meta = _meta_dict(getattr(row, "document_meta", None))
    if not meta or meta.get("extractor_version") != EXTRACTOR_VERSION:
        return None
    status = meta.get("status")
    if status not in ("ok", "failed", "unsupported", "needs_component"):
        return None
    return DocumentText(str(status), str(getattr(row, "document_text", None) or ""), dict(meta))


def _pick_name(candidates, mime_type: str | None) -> str:
    """在候选文件名里选一个能识别出格式的：快照显示名可能没有扩展名，存储路径有。"""
    values = [str(c) for c in candidates if c]
    for value in values:
        if detect_document_format(value, mime_type) is not None:
            return value
    return values[0] if values else ""


async def document_text_for(
    db,
    file_id: int | None,
    *,
    name: str | None = None,
    mime_type: str | None = None,
    path: str | None = None,
    data_dir: str | None = None,
) -> DocumentText:
    """读取文档正文：命中缓存直接返回，否则抽取并写回 ``file_metadata``。

    唯一缓存入口。``file_id`` 查不到文件行时仍按 ``path`` + ``data_dir`` 抽取（不缓存）；
    ``data_dir`` 省略时走 ``file_service.disk_path`` 的站内路径拼法。
    失败与不支持结果同样缓存；``needs_component`` 在组件可用后自动重抽。
    写缓存只做 ``flush``，随调用方的事务提交。
    """
    from app.models.file import FileMetadata

    row = None
    if db is not None and file_id:
        try:
            row = await db.get(FileMetadata, int(file_id))
        except (TypeError, ValueError):
            row = None

    if row is not None:
        cached = _cached_result(row)
        if cached is not None and cached.status == "needs_component":
            from app.services.content import office_engine

            if office_engine.detect_office_engine(data_dir=data_dir).installed:
                cached = None
        if cached is not None:
            return cached
        effective_name = _pick_name(
            [name, os.path.basename(str(row.path or "")),
             os.path.basename(str(path or "")) if path else None],
            mime_type,
        )
        effective_rel = str(row.path or path or "")
    else:
        effective_name = _pick_name(
            [name, os.path.basename(str(path or "")) if path else None],
            mime_type,
        )
        effective_rel = str(path or "")

    if not effective_rel:
        meta = {
            "status": "failed",
            "error": "文件不存在或路径缺失",
            "extractor_version": EXTRACTOR_VERSION,
        }
        return DocumentText("failed", "", meta)

    if data_dir is not None:
        physical = (
            effective_rel if os.path.isabs(effective_rel)
            else os.path.join(data_dir, effective_rel)
        )
    else:
        from app.services.content.file_service import disk_path

        physical = disk_path(effective_rel)

    # 第三方解析库是同步 CPU 工作，放在线程中执行，避免阻塞事件循环
    result = await asyncio.to_thread(
        extract_document, physical, name=effective_name, mime_type=mime_type,
        data_dir=data_dir,
    )
    meta = dict(result.meta)
    if row is not None:
        meta["extracted_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        row.document_text = result.text if result.status == "ok" else None
        row.document_meta = meta
        await db.flush()
    return DocumentText(result.status, result.text, meta)

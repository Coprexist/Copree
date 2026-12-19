"""文档正文抽取：Word / PowerPoint / Excel / PDF → 给 AI 阅读的文本。

唯一入口：调用方只认常量和函数表面，不直接 import 抽取库：
- ``detect_document_format`` 判断一段附件是不是文档（含旧格式提示）；
- ``extract_document`` 同步抽取（纯函数，不碰数据库，测试直接打这里）；
- ``document_text_for`` 读缓存或懒解析并写回 ``file_metadata``（异步，唯一缓存入口）。

为什么放平台服务而不是像 DSH 那样让模型跑脚本：Copree 的 AI 工具是服务端注册的，
没有通用 shell 与技能运行环境；抽取结果还必须在同一份字节上保持确定性，供缓存命中。

约定：
- 抽取结果对同一份字节、同一 ``EXTRACTOR_VERSION`` 保持相同文本与元信息；
- 失败与不支持同样返回结构化结果，不向上抛异常；
- 原文件大小、zip 成员数与解压总大小、抽取字符数都有上限，超限返回具体原因。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from app.utils.multimodal import is_file_attachment

logger = logging.getLogger(__name__)

# 抽取器版本：改了抽取规则就让这个数加一，旧缓存自动失效并重抽
EXTRACTOR_VERSION = 1

MAX_SOURCE_BYTES = 20 * 1024 * 1024        # 原文件大小上限
MAX_TEXT_CHARS = 2_000_000                  # 抽取文本上限（超限拒绝，不截断）
MAX_ZIP_ENTRIES = 2000                      # Office 包成员数上限（防 zip 炸弹）
MAX_ZIP_UNCOMPRESSED_BYTES = 200 * 1024 * 1024

# 扩展名 → 内部格式键
_FORMATS_BY_EXT = {".docx": "docx", ".pptx": "pptx", ".xlsx": "xlsx", ".pdf": "pdf"}
_LEGACY_BY_EXT = {
    ".doc": ("legacy-doc", ".docx", "旧版 .doc 格式"),
    ".ppt": ("legacy-ppt", ".pptx", "旧版 .ppt 格式"),
    ".xls": ("legacy-xls", ".xlsx", "旧版 .xls 格式"),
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

FORMAT_LABELS = {
    "docx": "Word",
    "pptx": "PowerPoint",
    "xlsx": "Excel",
    "pdf": "PDF",
}


@dataclass(frozen=True)
class DocumentText:
    """一次抽取或缓存读取的结果。status: ok | failed | unsupported。"""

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
    """附件快照是不是平台要解析的文档（含旧格式提示）。"""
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


def _extract_docx(physical_path: str) -> tuple[str, dict]:
    """docx：标题、段落、表格按文档顺序转 Markdown 风格文本。"""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(physical_path)
    blocks: list[str] = []
    for block in doc.iter_inner_content():
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if not text:
                continue
            style = (block.style.name or "") if block.style is not None else ""
            if style.startswith("Heading "):
                try:
                    level = int(style.split()[1])
                except (IndexError, ValueError):
                    level = 1
                blocks.append("#" * max(1, min(level, 6)) + " " + text)
            elif style == "Title":
                blocks.append("# " + text)
            elif style.startswith("List Bullet") or style.startswith("List Number"):
                blocks.append("- " + text)
            else:
                blocks.append(text)
        elif isinstance(block, Table):
            rows: list[str] = []
            col_count = 0
            for row in block.rows:
                cells = [
                    " ".join(cell.text.split()).replace("|", "\\|")
                    for cell in row.cells
                ]
                col_count = max(col_count, len(cells))
                rows.append("| " + " | ".join(cells) + " |")
            if rows:
                sep = "| " + " | ".join(["---"] * max(col_count, 1)) + " |"
                blocks.append("\n".join([rows[0], sep, *rows[1:]]))
    return "\n\n".join(blocks).strip(), {}


register_extractor("docx", _extract_docx)


def _failed(error: str, fmt: str | None = None) -> DocumentText:
    meta: dict = {
        "status": "failed",
        "error": error,
        "extractor_version": EXTRACTOR_VERSION,
    }
    if fmt:
        meta["format"] = fmt
    return DocumentText("failed", "", meta)


def _zip_error(physical_path: str, fmt: str) -> str | None:
    """Office 包安全检查：损坏、成员过多、解压后过大都在这里拦下。"""
    try:
        with zipfile.ZipFile(physical_path) as zf:
            infos = zf.infolist()
    except zipfile.BadZipFile:
        return f"文档损坏或不是有效的 {FORMAT_LABELS.get(fmt, fmt)} 文件"
    except OSError:
        return "文件无法读取"
    if len(infos) > MAX_ZIP_ENTRIES:
        return f"文档内部文件过多（{len(infos)} 个，上限 {MAX_ZIP_ENTRIES} 个），已拒绝解析"
    total = sum(info.file_size for info in infos)
    if total > MAX_ZIP_UNCOMPRESSED_BYTES:
        limit_mb = MAX_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)
        return f"文档解压后过大（{total // (1024 * 1024)} MB，上限 {limit_mb} MB），已拒绝解析"
    return None


def extract_document(
    physical_path: str, *, name: str, mime_type: str | None = None,
) -> DocumentText:
    """同步抽取一份文档；任何失败都返回结构化结果，不抛异常。"""
    fmt = detect_document_format(name, mime_type)
    if fmt is None:
        return _failed("不支持的文档格式")

    if fmt in _LEGACY_KEYS:
        target, label = _LEGACY_KEYS[fmt]
        meta = {
            "status": "unsupported",
            "format": fmt,
            "error": f"{label}无法直接读取；请另存为 {target} 后再发",
            "extractor_version": EXTRACTOR_VERSION,
        }
        return DocumentText("unsupported", "", meta)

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
    except Exception as e:  # noqa: BLE001 —— 第三方解析库的失败一律降级为可读原因
        logger.warning("文档抽取失败 %s (%s): %s", name, fmt, e, exc_info=True)
        return _failed(f"文档损坏或无法解析（{type(e).__name__}）", fmt)

    if not text.strip():
        return _failed("未提取到文本内容（可能是空文档或没有文字）", fmt)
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
    return DocumentText("ok", text, meta)


# ── 缓存（file_metadata.document_text / document_meta）──────────────────────


def clear_document_cache(row) -> None:
    """文件字节被覆盖写入后调用：旧正文立即作废，下次读取重新抽取。"""
    row.document_text = None
    row.document_meta = None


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
    if status not in ("ok", "failed", "unsupported"):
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
    失败与不支持同样缓存，避免每次请求重复撞同一个坏文件。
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

    # 第三方解析库是同步 CPU 工作：放线程里跑，别卡住事件循环
    result = await asyncio.to_thread(
        extract_document, physical, name=effective_name, mime_type=mime_type,
    )
    meta = dict(result.meta)
    if row is not None:
        meta["extracted_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        row.document_text = result.text if result.status == "ok" else None
        row.document_meta = meta
        await db.flush()
    return DocumentText(result.status, result.text, meta)

"""Markdown 导出 Word 的服务编排。

转换核心保持纯函数（markdown_docx.py）；本模块负责读取文件、按当前用户权限预取本地
图片、计算下载文件名与 Content-Disposition。接口层只做参数与状态码映射。
"""
from __future__ import annotations

import logging
import os
import posixpath
import re
import stat
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.file import FileMetadata
from app.services.content.file_service import check_file_access, disk_path
from app.services.content.markdown_docx import (
    MAX_IMAGE_BYTES,
    MAX_IMAGE_COUNT,
    MAX_IMAGE_TOTAL_BYTES,
    MAX_MARKDOWN_BYTES,
    SUPPORTED_IMAGE_SUFFIXES,
    DocxResult,
    ImageAsset,
    MarkdownDocxError,
    collect_image_targets,
    decode_markdown_bytes,
    markdown_bytes_to_docx,
    markdown_to_docx,
    resolve_local_image_path,
)

logger = logging.getLogger(__name__)

_MARKDOWN_MIME_TYPES = {"text/markdown", "text/x-markdown"}
_ILLEGAL_NAME_CHARS = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]+')


def is_markdown_file(name: str | None, mime_type: str | None = None) -> bool:
    """文件名后缀为 .md/.markdown，或 MIME 类型为 text/markdown。"""
    base_mime = (mime_type or "").split(";", 1)[0].strip().lower()
    if base_mime in _MARKDOWN_MIME_TYPES:
        return True
    lower = (name or "").lower()
    return lower.endswith(".md") or lower.endswith(".markdown")


def _sanitize_name(name: str, fallback: str = "document") -> str:
    cleaned = _ILLEGAL_NAME_CHARS.sub("-", (name or "").strip()).strip(" .")
    return cleaned or fallback


def markdown_word_filename(name: str | None, *, fallback: str = "document") -> str:
    """把源文件名或标题转换为 .docx 文件名。"""
    base = posixpath.basename((name or "").replace("\\", "/")).strip()
    stem = re.sub(r"(?i)\.(md|markdown|docx)$", "", base).strip()
    stem = _sanitize_name(stem, fallback)
    return f"{stem}.docx"


def content_disposition(filename: str) -> str:
    """生成带 RFC 5987 编码的 attachment 响应头。"""
    clean = _sanitize_name(filename, fallback="document.docx")
    if not clean.lower().endswith(".docx"):
        clean += ".docx"
    stem, ext = os.path.splitext(clean)
    ascii_stem = stem.encode("ascii", "ignore").decode("ascii")
    ascii_stem = re.sub(r'["\\\x00-\x1f\x7f]', "_", ascii_stem).strip() or "document"
    ascii_name = f"{ascii_stem}{ext}"
    encoded = quote(clean, safe="")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded}"


def docx_response_headers(filename: str) -> dict[str, str]:
    return {
        "Content-Disposition": content_disposition(filename),
        "Cache-Control": "no-store",
    }


async def resolve_markdown_images(
    db: AsyncSession,
    *,
    source_path: str,
    markdown: str,
    user_id: int,
) -> dict[str, ImageAsset]:
    """按当前用户权限预取 Markdown 引用的本地图片。

    只接受位于源文件目录子树、存在文件元数据行、当前用户可读、格式与大小合规的图片。
    按出现顺序模拟转换器的嵌入数量与总字节预算：超出预算的图片在读取文件内容前跳过，
    由转换器降级为说明文字。其他地址不读取、不返回。
    """
    found: dict[str, ImageAsset] = {}
    targets = collect_image_targets(markdown)
    if not targets:
        return found
    source_rel = posixpath.normpath((source_path or "").replace("\\", "/")).lstrip("/")
    source_dir_rel = posixpath.dirname(source_rel)
    data_root = os.path.realpath(settings.data_dir)
    source_dir_physical = os.path.realpath(disk_path(source_dir_rel)) if source_dir_rel else data_root
    checked: set[str] = set()
    planned_count = 0
    planned_bytes = 0
    for target in targets:
        if target in found:
            size = len(found[target].data)
            if planned_count + 1 <= MAX_IMAGE_COUNT and planned_bytes + size <= MAX_IMAGE_TOTAL_BYTES:
                planned_count += 1
                planned_bytes += size
            continue
        if target in checked:
            continue
        checked.add(target)
        rel = resolve_local_image_path(source_rel, target)
        if rel is None:
            continue
        suffix = posixpath.splitext(rel)[1].lower()
        if suffix not in SUPPORTED_IMAGE_SUFFIXES:
            continue
        physical = os.path.realpath(disk_path(rel))
        if not physical.startswith(data_root + os.sep):
            continue
        if not physical.startswith(source_dir_physical + os.sep):
            continue
        row = (
            await db.execute(
                select(FileMetadata)
                .where(FileMetadata.path == rel)
                .order_by(FileMetadata.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if row is None:
            continue
        permitted = await check_file_access(db, row.id, "human", user_id, "read")
        if permitted is None:
            continue
        try:
            st = os.stat(physical)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode) or st.st_size <= 0 or st.st_size > MAX_IMAGE_BYTES:
            continue
        if planned_count + 1 > MAX_IMAGE_COUNT or planned_bytes + st.st_size > MAX_IMAGE_TOTAL_BYTES:
            continue
        try:
            with open(physical, "rb") as fh:
                data = fh.read(MAX_IMAGE_BYTES + 1)
        except OSError:
            continue
        if not data or len(data) > MAX_IMAGE_BYTES:
            continue
        if planned_bytes + len(data) > MAX_IMAGE_TOTAL_BYTES:
            continue
        found[target] = ImageAsset(data=data)
        planned_count += 1
        planned_bytes += len(data)
    return found


async def export_markdown_file_to_docx(
    db: AsyncSession,
    *,
    metadata: FileMetadata,
    physical_path: str,
    user_id: int,
) -> tuple[DocxResult, str]:
    """读取磁盘上的 Markdown 文件并转换为 docx，返回转换结果与 {原名}.docx。"""
    try:
        with open(physical_path, "rb") as fh:
            raw = fh.read(MAX_MARKDOWN_BYTES + 1)
    except OSError as e:
        raise MarkdownDocxError("无法读取 Markdown 文件", 500) from e
    text = decode_markdown_bytes(raw)
    prefetched = await resolve_markdown_images(
        db, source_path=metadata.path, markdown=text, user_id=user_id,
    )
    result = markdown_to_docx(
        text,
        filename=posixpath.basename(metadata.path),
        image_resolver=prefetched.get if prefetched else None,
    )
    filename = markdown_word_filename(posixpath.basename(metadata.path))
    return result, filename


def export_knowledge_markdown_to_docx(
    *,
    data: bytes,
    title: str,
    path: str,
) -> tuple[DocxResult, str]:
    """知识库 Markdown 字节转换为 docx；不读取本地图片，全部按说明文字降级。"""
    filename = markdown_word_filename(title or posixpath.basename(path or ""), fallback="document")
    result = markdown_bytes_to_docx(
        data,
        filename=posixpath.basename(path or title or ""),
        title=title or "",
        image_resolver=None,
    )
    return result, filename

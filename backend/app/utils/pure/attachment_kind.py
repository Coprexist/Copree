"""附件类别：按文件名与 MIME 得到确定的类别。

归一化层只用这个函数生成 `Attachment.kind`，传输渲染直接输出该值。
类别只描述附件是什么，不包含抽取文本、字节或渲染结果；这些内容由附件服务按查看者读取。

取值与判定顺序：
- image：MIME 以 `image/` 开头；
- audio：MIME 以 `audio/` 开头；
- document：文件名或 MIME 命中 `detect_document_format`（Word、PowerPoint、Excel、PDF 与旧格式）；
- text：MIME 命中文本白名单，或 MIME 未知时文件名命中文本后缀；
- file：其余附件。
"""
from __future__ import annotations

import os

ATTACHMENT_KINDS = frozenset({"image", "audio", "document", "text", "file"})

KIND_IMAGE = "image"
KIND_AUDIO = "audio"
KIND_DOCUMENT = "document"
KIND_TEXT = "text"
KIND_FILE = "file"

# 扩展名 → 内部格式键。
FORMATS_BY_EXT = {".docx": "docx", ".pptx": "pptx", ".xlsx": "xlsx", ".pdf": "pdf"}
# 旧格式扩展名 → (转换目标格式键, 目标扩展名, 展示名)。
LEGACY_BY_EXT = {
    ".doc": ("legacy-doc", ".docx", "旧版 .doc 文档"),
    ".ppt": ("legacy-ppt", ".pptx", "旧版 .ppt 演示文稿"),
    ".xls": ("legacy-xls", ".xlsx", "旧版 .xls 工作簿"),
}
# MIME → 内部格式键。
MIME_FORMATS = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/pdf": "pdf",
    "application/msword": "legacy-doc",
    "application/vnd.ms-powerpoint": "legacy-ppt",
    "application/vnd.ms-excel": "legacy-xls",
}

TEXT_MIMES = frozenset({
    "text/plain", "text/markdown", "text/csv", "text/html", "text/xml",
    "application/json", "application/xml", "application/yaml",
})
TEXT_SUFFIXES = (
    ".txt", ".md", ".csv", ".json", ".log", ".yaml", ".yml", ".xml",
    ".html", ".py", ".js", ".ts", ".sql", ".ini", ".toml",
)


def normalize_mime(mime_type: str | None) -> str:
    """去掉 MIME 参数并转为小写；空值返回空字符串。"""
    return str(mime_type or "").split(";")[0].strip().lower()


def detect_document_format(name: str | None, mime_type: str | None = None) -> str | None:
    """按文件名扩展名优先、MIME 兜底判断文档格式；不是文档返回 None。"""
    ext = os.path.splitext(str(name or ""))[1].lower()
    if ext in FORMATS_BY_EXT:
        return FORMATS_BY_EXT[ext]
    if ext in LEGACY_BY_EXT:
        return LEGACY_BY_EXT[ext][0]
    return MIME_FORMATS.get(normalize_mime(mime_type))


def is_text_attachment_fields(name: str | None, mime_type: str | None) -> bool:
    """按文件名与 MIME 判断附件是否可按文本读取。"""
    mime = normalize_mime(mime_type)
    if mime in TEXT_MIMES:
        return True
    if mime and mime != "application/octet-stream":
        return False
    return str(name or "").lower().endswith(TEXT_SUFFIXES)


def attachment_kind(name: str | None, mime_type: str | None) -> str:
    """由文件名与 MIME 得到附件类别；同一输入始终返回同一值。"""
    mime = normalize_mime(mime_type)
    if mime.startswith("image/"):
        return KIND_IMAGE
    if mime.startswith("audio/"):
        return KIND_AUDIO
    if detect_document_format(name, mime) is not None:
        return KIND_DOCUMENT
    if is_text_attachment_fields(name, mime):
        return KIND_TEXT
    return KIND_FILE

"""附件正文读取：按需读取一条消息附件的完整文本。

账本与上下文里的附件详情由 ``attachment_detail`` 生成；这里只负责工具请求的全文读取，
供 ``attachment_read`` 与 ``file_read`` 共用。失败抛出带可读原因的 ValueError；
权限与会话归属由调用方先确认。
"""
from __future__ import annotations

import os

from app.services.content.document_text import (
    MAX_SOURCE_BYTES,
    document_text_for,
    is_document_attachment,
)
from app.utils.multimodal import file_id_of, is_text_attachment


async def attachment_body(db, att: dict, *, data_dir: str | None = None) -> str:
    """读取一份附件的完整正文（文本类直接读文件，文档类走抽取服务与缓存）。"""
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

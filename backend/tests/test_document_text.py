"""文档正文抽取（services/content/document_text.py）：抽取、降级与缓存。

覆盖用户可见行为：
- docx 的标题、段落、表格转成可读文本；
- 旧格式返回明确提示；损坏、超限、zip 炸弹返回具体原因；
- 抽取结果对同一份字节保持确定性；
- 缓存命中不重复解析，失败同样缓存；文件覆盖写入后缓存失效；收进文件空间时缓存随行复制。
"""
import hashlib
import io
import os
import zipfile

from docx import Document
from sqlalchemy import text

from app.services.content import document_text as dt
from app.services.content.document_text import (
    EXTRACTOR_VERSION,
    MAX_TEXT_CHARS,
    detect_document_format,
    extract_document,
)

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _docx_bytes(blocks) -> bytes:
    """blocks: 字符串段落 / ("heading", 文本, level) / ("table", rows)。"""
    doc = Document()
    for block in blocks:
        if isinstance(block, tuple) and block[0] == "heading":
            doc.add_heading(block[1], level=int(block[2]) if len(block) > 2 else 1)
        elif isinstance(block, tuple) and block[0] == "table":
            rows = block[1]
            table = doc.add_table(rows=len(rows), cols=len(rows[0]))
            for i, row in enumerate(rows):
                for j, cell in enumerate(row):
                    table.cell(i, j).text = cell
        else:
            doc.add_paragraph(str(block))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _write_docx(path: str, blocks) -> None:
    with open(path, "wb") as f:
        f.write(_docx_bytes(blocks))


def test_detect_formats_by_extension_and_mime():
    assert detect_document_format("报告.docx") == "docx"
    assert detect_document_format("汇报.PPTX") == "pptx"
    assert detect_document_format("台账.xlsx") == "xlsx"
    assert detect_document_format("说明.pdf") == "pdf"
    assert detect_document_format("旧.doc") == "legacy-doc"
    assert detect_document_format("旧.ppt") == "legacy-ppt"
    assert detect_document_format("旧.xls") == "legacy-xls"
    assert detect_document_format("无后缀", "application/pdf") == "pdf"
    assert detect_document_format("普通.txt") is None
    assert detect_document_format("压缩包.zip") is None


def test_docx_extracts_headings_paragraphs_and_tables(tmp_path):
    path = str(tmp_path / "报告.docx")
    _write_docx(path, [
        "正文第一段。",
        ("heading", "第一章", 1),
        ("table", [["姓名", "成绩"], ["小明", "90"]]),
        "结尾段落。",
    ])

    result = extract_document(path, name="报告.docx")

    assert result.status == "ok"
    assert "正文第一段。" in result.text
    assert "# 第一章" in result.text
    assert "| 姓名 | 成绩 |" in result.text
    assert "| 小明 | 90 |" in result.text
    assert "结尾段落。" in result.text
    assert result.meta["format"] == "docx"
    assert result.meta["extractor_version"] == EXTRACTOR_VERSION
    assert result.meta["chars"] == len(result.text)


def test_docx_extraction_is_deterministic(tmp_path):
    path = str(tmp_path / "报告.docx")
    _write_docx(path, ["甲", ("heading", "标题", 2), ("table", [["A", "B"], ["1", "2"]])])

    first = extract_document(path, name="报告.docx")
    second = extract_document(path, name="报告.docx")

    assert first.text == second.text
    assert first.meta == second.meta


def test_legacy_formats_return_unsupported_hint(tmp_path):
    for ext, target in ((".doc", ".docx"), (".ppt", ".pptx"), (".xls", ".xlsx")):
        path = str(tmp_path / f"旧文件{ext}")
        with open(path, "wb") as f:
            f.write(b"\xd0\xcf\x11\xe0legacy")
        result = extract_document(path, name=f"旧文件{ext}")
        assert result.status == "unsupported", ext
        assert target in result.error, result.error
        assert result.text == ""


def test_corrupt_docx_fails_cleanly(tmp_path):
    path = str(tmp_path / "坏.docx")
    with open(path, "wb") as f:
        f.write(b"not a zip file")
    result = extract_document(path, name="坏.docx")
    assert result.status == "failed"
    assert result.error
    assert result.text == ""


def test_missing_file_fails_cleanly(tmp_path):
    result = extract_document(str(tmp_path / "不存在.docx"), name="不存在.docx")
    assert result.status == "failed"
    assert "不存在" in result.error


def test_oversized_source_fails(tmp_path, monkeypatch):
    path = str(tmp_path / "大.docx")
    _write_docx(path, ["内容"])
    monkeypatch.setattr(dt, "MAX_SOURCE_BYTES", os.path.getsize(path) - 1)
    result = extract_document(path, name="大.docx")
    assert result.status == "failed"
    assert "过大" in result.error


def test_zip_bomb_is_rejected(tmp_path, monkeypatch):
    path = str(tmp_path / "炸弹.docx")
    _write_docx(path, ["内容"])
    monkeypatch.setattr(dt, "MAX_ZIP_UNCOMPRESSED_BYTES", 1)
    result = extract_document(path, name="炸弹.docx")
    assert result.status == "failed"
    assert "解压" in result.error or "过大" in result.error

    monkeypatch.setattr(dt, "MAX_ZIP_UNCOMPRESSED_BYTES", 1024 * 1024 * 1024)
    monkeypatch.setattr(dt, "MAX_ZIP_ENTRIES", 1)
    zipped = extract_document(path, name="炸弹.docx")
    assert zipped.status == "failed"
    assert "zip" in zipped.error.lower() or "内部文件" in zipped.error


def test_empty_document_is_reported(tmp_path):
    path = str(tmp_path / "空.docx")
    _write_docx(path, [])
    result = extract_document(path, name="空.docx")
    assert result.status == "failed"
    assert "未提取到" in result.error


def test_text_over_limit_fails_with_reason(tmp_path, monkeypatch):
    path = str(tmp_path / "长.docx")
    _write_docx(path, ["字" * 200])
    monkeypatch.setattr(dt, "MAX_TEXT_CHARS", 50)

    result = extract_document(path, name="长.docx")

    assert result.status == "failed"
    assert "上限" in result.error
    assert result.text == ""


def test_zip_members_guard_reads_real_docx(tmp_path):
    """真实 docx 是一个 zip 包；守卫必须放行正常文档。"""
    path = str(tmp_path / "正常.docx")
    _write_docx(path, ["可以读"])
    assert zipfile.is_zipfile(path)
    result = extract_document(path, name="正常.docx")
    assert result.status == "ok"


# ── 缓存（file_metadata.document_text / document_meta）──────────────────────

async def _seed_user_and_agent(db) -> int:
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES (1, '主人', 'x', 'human') "
        "ON CONFLICT (id) DO NOTHING"
    ))
    row = await db.execute(text(
        "INSERT INTO agents (owner_id, name) VALUES (1, '测试AI') RETURNING id"
    ))
    agent_id = int(row.scalar_one())
    await db.flush()
    return agent_id


async def test_document_text_for_caches_and_reuses(migrated_db, tmp_path):
    from app.database import async_session
    from app.models.file import FileMetadata
    from app.services.content.document_text import document_text_for

    rel = "users/1/chat/报告.docx"
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = _docx_bytes(["缓存测试正文"])
    path.write_bytes(blob)

    async with async_session() as db:
        row = FileMetadata(
            path=rel, owner_type="human", owner_id=1, size=len(blob),
            mime_type=DOCX_MIME, content_hash=hashlib.sha256(blob).hexdigest(),
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        fid = row.id

        first = await document_text_for(db, fid, data_dir=str(tmp_path))
        assert first.status == "ok"
        assert "缓存测试正文" in first.text
        await db.commit()

        # 物理文件删掉后仍能返回正文：证明第二次命中缓存，而不是重新读盘
        path.unlink()
        second = await document_text_for(db, fid, data_dir=str(tmp_path))
        assert second.status == "ok"
        assert second.text == first.text

    async with async_session() as db:
        row = await db.get(FileMetadata, fid)
        assert "缓存测试正文" in (row.document_text or "")
        assert row.document_meta["status"] == "ok"
        assert row.document_meta["extractor_version"] == EXTRACTOR_VERSION
        assert row.document_meta.get("extracted_at")


async def test_document_name_without_extension_falls_back_to_path(migrated_db, tmp_path):
    """快照显示名可以没有后缀；存储路径有后缀时仍要识别出格式并抽取。"""
    from app.database import async_session
    from app.models.file import FileMetadata
    from app.services.content.document_text import document_text_for

    rel = "users/1/chat/无后缀存储.docx"
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = _docx_bytes(["靠路径后缀识别"])
    path.write_bytes(blob)

    async with async_session() as db:
        row = FileMetadata(
            path=rel, owner_type="human", owner_id=1, size=len(blob),
            mime_type=DOCX_MIME, content_hash=hashlib.sha256(blob).hexdigest(),
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)

        result = await document_text_for(db, row.id, name="显示名无后缀", data_dir=str(tmp_path))
        assert result.status == "ok"
        assert "靠路径后缀识别" in result.text


async def test_failed_extraction_is_cached(migrated_db, tmp_path):
    from app.database import async_session
    from app.models.file import FileMetadata
    from app.services.content.document_text import document_text_for

    rel = "users/1/chat/坏文档.docx"
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = b"definitely not a docx"
    path.write_bytes(blob)

    async with async_session() as db:
        row = FileMetadata(
            path=rel, owner_type="human", owner_id=1, size=len(blob),
            mime_type=DOCX_MIME, content_hash=hashlib.sha256(blob).hexdigest(),
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        fid = row.id

        first = await document_text_for(db, fid, data_dir=str(tmp_path))
        assert first.status == "failed"
        assert first.error
        await db.commit()

        path.unlink()
        second = await document_text_for(db, fid, data_dir=str(tmp_path))
        assert second.status == "failed"
        assert second.error == first.error
        assert "不存在" not in second.error, "命中失败缓存，不是重新去读盘"

    async with async_session() as db:
        row = await db.get(FileMetadata, fid)
        assert row.document_text is None
        assert row.document_meta["status"] == "failed"


async def test_overwriting_file_clears_document_cache(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.models.file import FileMetadata
    from app.services.content.document_text import document_text_for
    from app.services.content.file_service import upload_file

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        old = await upload_file(
            db, "users/1/chat", "覆盖测试.docx", _docx_bytes(["第一版正文"]),
            DOCX_MIME, "human", 1,
        )
        await db.commit()
        first = await document_text_for(db, old.id)
        assert "第一版正文" in first.text
        await db.commit()

        new = await upload_file(
            db, "users/1/chat", "覆盖测试.docx", _docx_bytes(["第二版正文"]),
            DOCX_MIME, "human", 1, overwrite=True,
        )
        await db.commit()
        assert new.id != old.id

        # 用新的会话读旧行（模拟下一个请求）：同路径旧行的缓存随字节覆盖作废
        async with async_session() as check_db:
            old_row = await check_db.get(FileMetadata, old.id)
            assert old_row.document_text is None, "同路径旧行的缓存随字节覆盖作废"
            assert old_row.document_meta is None

        second = await document_text_for(db, new.id)
        assert "第二版正文" in second.text


async def test_ai_write_file_overwrite_clears_document_cache(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.models.file import FileMetadata
    from app.services.content.document_text import document_text_for
    from app.services.content.file_service import ai_write_file, disk_path

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        agent_id = await _seed_user_and_agent(db)
        await db.commit()

        rel = f"agents/{agent_id}/报告.docx"
        physical = tmp_path / rel
        physical.parent.mkdir(parents=True, exist_ok=True)
        blob = _docx_bytes(["旧正文"])
        physical.write_bytes(blob)
        row = FileMetadata(
            path=rel, owner_type="ai", owner_id=agent_id, size=len(blob),
            mime_type=DOCX_MIME, content_hash=hashlib.sha256(blob).hexdigest(),
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        fid = row.id
        first = await document_text_for(db, fid)
        assert "旧正文" in first.text
        await db.commit()

        # 覆盖写入（ai_write_file 写纯文本内容）：缓存必须作废
        await ai_write_file(db, agent_id, "报告.docx", "新内容")
        await db.commit()
        fresh = await db.get(FileMetadata, fid, populate_existing=True)
        assert fresh.document_text is None
        assert fresh.document_meta is None
        assert disk_path(rel)


async def test_adopting_file_copies_document_cache(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.models.file import FileMetadata
    from app.services.content.document_text import document_text_for
    from app.services.content.file_service import keep_to_my_files, upload_file

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        src = await upload_file(
            db, "users/1/chat", "来源.docx", _docx_bytes(["要复制的正文"]),
            DOCX_MIME, "human", 1, collaboration_mode="open",
        )
        await db.commit()
        await document_text_for(db, src.id)
        await db.commit()

        receipt = await keep_to_my_files(db, 1, src.id)
        await db.commit()
        new_row = await db.get(FileMetadata, receipt["file_id"])
        assert new_row.id != src.id
        assert "要复制的正文" in (new_row.document_text or "")
        assert new_row.document_meta["status"] == "ok"
        assert new_row.document_meta["extractor_version"] == EXTRACTOR_VERSION

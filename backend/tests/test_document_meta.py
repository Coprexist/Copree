"""文档元数据：结构索引、摘要与内嵌图片清单。

钉住的边界：
- docx/pptx/xlsx/pdf 抽取产出可复现的索引字段（outline、paged、sheet_index、images、charts）；
- 图片 id 按出现顺序为 img_1、img_2……并带页码与尺寸；
- 旧格式经 LibreOffice 转换后读取，组件缺失时状态为 needs_component；
- 无文字层 PDF 返回 scanned 标记与页数，不当作失败；
- 同一输入两次抽取得到完全相同的元数据。
"""
from __future__ import annotations

import os

import pytest

from _document_fixtures import (
    DOCX_MIME,
    PDF_MIME,
    PPTX_MIME,
    XLSX_MIME,
    blank_pdf_bytes,
    docx_bytes,
    docx_with_image_bytes,
    pdf_with_image_bytes,
    pptx_with_image_bytes,
    write_bytes,
    xlsx_with_image_chart_bytes,
)

pytestmark = pytest.mark.anyio


def _extract(tmp_path, name, blob, mime=None, **kwargs):
    from app.services.content.document_text import extract_document

    path = str(tmp_path / name)
    write_bytes(path, blob)
    return extract_document(path, name=name, mime_type=mime, **kwargs)


def test_docx_meta_has_outline_tables_and_images(tmp_path):
    result = _extract(tmp_path, "报告.docx", docx_with_image_bytes(), DOCX_MIME)
    assert result.status == "ok"
    meta = result.meta
    assert meta["format"] == "docx"
    assert meta["summary"] and "Word" in meta["summary"]
    titles = [item["title"] for item in meta["outline"]]
    assert titles == ["概述", "结论"]
    assert meta["outline"][0]["level"] == 1
    assert meta["outline"][1]["level"] == 2
    assert meta["outline"][0]["line"] >= 1
    assert meta["tables"] == 1
    assert meta["image_count"] == 1
    image = meta["images"][0]
    assert image["id"] == "img_1"
    assert image["width"] == 4 and image["height"] == 4
    assert image["mime"] == "image/png"
    assert image["path"].endswith(".png")
    assert "# 概述" in result.text


def test_pptx_meta_has_slides_titles_and_images(tmp_path):
    result = _extract(tmp_path, "汇报.pptx", pptx_with_image_bytes(), PPTX_MIME)
    assert result.status == "ok"
    meta = result.meta
    assert meta["slides"] == 2
    assert len(meta["paged"]) == 2
    assert meta["paged"][0]["title"] == "第一页标题"
    assert meta["paged"][0]["first_line"]
    assert meta["paged"][0]["images"] == 1
    assert meta["paged"][1]["tables"] == 1
    assert meta["tables"] == 1
    image = meta["images"][0]
    assert image["id"] == "img_1" and image["page"] == 1
    assert image["width"] == 4 and image["height"] == 4
    assert "PowerPoint" in meta["summary"]


def test_xlsx_meta_has_sheet_index_images_and_charts(tmp_path):
    result = _extract(tmp_path, "台账.xlsx", xlsx_with_image_chart_bytes(), XLSX_MIME)
    assert result.status == "ok"
    meta = result.meta
    assert meta["sheets"] == 1
    sheet = meta["sheet_index"][0]
    assert sheet["name"] == "收入"
    assert sheet["rows"] >= 4 and sheet["cols"] == 2
    assert sheet["header"] == ["月份", "金额"]
    assert sheet["merged"] == 1
    assert sheet["images"] == 1
    assert sheet["charts"] == 1
    image = meta["images"][0]
    assert image["id"] == "img_1" and image["sheet"] == "收入"
    assert image["width"] == 4 and image["height"] == 4
    assert meta["charts"] == 1
    assert "Excel" in meta["summary"]


def test_pdf_meta_has_pages_text_and_images(tmp_path):
    result = _extract(tmp_path, "说明.pdf", pdf_with_image_bytes(), PDF_MIME)
    assert result.status == "ok"
    meta = result.meta
    assert meta["pages"] == 2
    assert len(meta["paged"]) == 2
    assert "Hello Page One" in meta["paged"][0]["first_line"]
    assert meta["paged"][0]["images"] == 1
    assert meta["paged"][1]["images"] == 0
    image = meta["images"][0]
    assert image["id"] == "img_1" and image["page"] == 1
    assert image["xref"] > 0
    assert image["width"] > 0 and image["height"] > 0
    assert "PDF" in meta["summary"]


def test_scanned_pdf_is_readable_with_page_index(tmp_path):
    result = _extract(tmp_path, "扫描件.pdf", blank_pdf_bytes(), PDF_MIME)
    assert result.status == "ok"
    assert result.text == ""
    assert result.meta["scanned"] is True
    assert result.meta["pages"] == 1
    assert "扫描件" in result.meta["summary"] or "页面" in result.meta["summary"]


def test_meta_is_deterministic(tmp_path):
    for name, blob, mime in (
        ("a.docx", docx_with_image_bytes(), DOCX_MIME),
        ("b.pptx", pptx_with_image_bytes(), PPTX_MIME),
        ("c.xlsx", xlsx_with_image_chart_bytes(), XLSX_MIME),
        ("d.pdf", pdf_with_image_bytes(), PDF_MIME),
    ):
        first = _extract(tmp_path, name, blob, mime)
        second = _extract(tmp_path, name, blob, mime)
        assert first.text == second.text
        assert first.meta == second.meta


def test_legacy_formats_convert_through_office_component(tmp_path, monkeypatch):
    from app.services.content import office_engine
    from app.services.content.office_engine import OfficeEngine

    cases = [
        (".doc", "docx", docx_bytes([("heading", "旧文档标题", 1), "旧文档正文"])),
        (".ppt", "pptx", pptx_with_image_bytes()),
        (".xls", "xlsx", xlsx_with_image_chart_bytes()),
    ]
    for ext, target, blob in cases:
        monkeypatch.setattr(
            office_engine, "convert_document_sync",
            lambda src, *, target, _b=blob, **kwargs: _b,
        )
        result = _extract(
            tmp_path, f"旧文件{ext}", b"\xd0\xcf\x11\xe0legacy",
            engine=OfficeEngine(installed=True, source="env", executable="/bin/true"),
        )
        assert result.status == "ok", (ext, result.meta)
        assert result.meta["format"] == target
        assert result.meta["source_format"] == "legacy-" + ext.lstrip(".")
        assert result.meta["converted"] is True


def test_legacy_format_without_component_reports_needs_component(tmp_path):
    from app.services.content.document_text import extract_document
    from app.services.content.office_engine import OfficeEngine

    path = str(tmp_path / "旧文件.doc")
    write_bytes(path, b"\xd0\xcf\x11\xe0legacy")
    result = extract_document(
        path, name="旧文件.doc",
        engine=OfficeEngine(installed=False, source="missing"),
    )
    assert result.status == "needs_component"
    assert "文档处理组件" in result.error
    assert result.meta["format"] == "legacy-doc"

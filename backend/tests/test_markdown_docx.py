"""Markdown 转 Word（.docx）的转换核心测试。

覆盖块与行内元素、字体与页面、超链接、表格、列表编号重启、图片嵌入与降级、
大小与数量限制、非法 UTF-8、以及生成结果可被既有文档抽取器读回。
"""
import base64
import io
import struct
import zlib

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches

from app.services.content import markdown_docx
from app.services.content.markdown_docx import (
    MAX_IMAGE_BYTES,
    MAX_IMAGE_COUNT,
    MAX_IMAGE_TOTAL_BYTES,
    MAX_MARKDOWN_BYTES,
    MAX_MARKDOWN_CHARS,
    ImageAsset,
    MarkdownTooLargeError,
    collect_image_targets,
    markdown_bytes_to_docx,
    markdown_to_docx,
    resolve_local_image_path,
)
from app.services.content.markdown_export import (
    content_disposition,
    is_markdown_file,
    markdown_word_filename,
)


def _png(width: int, height: int, color: tuple[int, int, int] = (220, 40, 40)) -> bytes:
    """生成合法的 RGB PNG，避免测试依赖 Pillow。"""
    row = b"\x00" + bytes(color) * width
    raw = row * height

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(
            ">I", zlib.crc32(tag + data) & 0xFFFFFFFF
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _open(result):
    return Document(io.BytesIO(result.data))


def _doc_text(doc) -> str:
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


def _hyperlink_targets(doc) -> list[str]:
    return [r.target_ref for r in doc.part.rels.values() if "hyperlink" in r.reltype]


def _num_id(paragraph) -> str:
    return paragraph._p.pPr.find(qn("w:numPr")).find(qn("w:numId")).get(qn("w:val"))


def _find_paragraph(doc, text_part: str):
    for p in doc.paragraphs:
        if text_part in p.text:
            return p
    raise AssertionError(f"没有找到包含 {text_part!r} 的段落")


# ── 块与行内元素 ─────────────────────────────────────────────────────────────


def test_headings_use_builtin_styles_and_document_property():
    md = "# 一级\n\n## 二级\n\n### 三级\n\n#### 四级\n\n##### 五级\n\n###### 六级\n"
    result = markdown_to_docx(md, filename="周报.md")
    doc = _open(result)
    texts = [(p.style.name, p.text) for p in doc.paragraphs if p.text]
    assert texts == [
        ("Heading 1", "一级"),
        ("Heading 2", "二级"),
        ("Heading 3", "三级"),
        ("Heading 4", "四级"),
        ("Heading 5", "五级"),
        ("Heading 6", "六级"),
    ]
    assert result.title == "周报"
    assert doc.core_properties.title == "周报"
    assert doc.core_properties.author == "Copree"


def test_setext_headings_and_front_matter_title():
    md = "---\ntitle: 季度总结\n---\n\n大标题\n===\n\n副标题\n---\n"
    result = markdown_to_docx(md, filename="忽略名.md")
    doc = _open(result)
    headings = [(p.style.name, p.text) for p in doc.paragraphs if p.style.name.startswith("Heading")]
    assert headings == [("Heading 1", "大标题"), ("Heading 2", "副标题")]
    assert result.title == "季度总结"
    assert doc.core_properties.title == "季度总结"


def test_paragraphs_and_inline_emphasis():
    md = "这是 **粗体** 与 *斜体* 和 ***粗斜***、~~删除~~、`code` 以及普通文字。\n\n第二段\\*不是斜体\\*。\n"
    result = markdown_to_docx(md)
    doc = _open(result)
    p = _find_paragraph(doc, "普通文字")
    runs = {r.text: r for r in p.runs if r.text}
    assert runs["粗体"].bold is True
    assert runs["斜体"].italic is True
    assert runs["粗斜"].bold is True and runs["粗斜"].italic is True
    assert runs["删除"].font.strike is True
    code_run = runs["code"]
    assert code_run._r.rPr.rFonts.get(qn("w:ascii")) == "Consolas"
    assert code_run._r.rPr.rFonts.get(qn("w:eastAsia")) == "NSimSun"
    shd = code_run._r.rPr.find(qn("w:shd"))
    assert shd is not None and shd.get(qn("w:fill")) == "F2F2F2"
    escaped = _find_paragraph(doc, "不是斜体")
    assert "*不是斜体*" in escaped.text
    assert all(not r.italic for r in escaped.runs)


def test_explicit_east_asia_fonts_on_styles_and_runs():
    result = markdown_to_docx("# 标题\n\n正文 `代码`\n\n```\n块代码\n```\n")
    doc = _open(result)
    normal = doc.styles["Normal"].element.rPr.rFonts
    assert normal.get(qn("w:ascii")) == "Calibri"
    assert normal.get(qn("w:eastAsia")) == "宋体"
    heading = doc.styles["Heading 1"].element.rPr.rFonts
    assert heading.get(qn("w:eastAsia")) == "黑体"
    heading_p = _find_paragraph(doc, "标题")
    assert heading_p.runs[0]._r.rPr.rFonts.get(qn("w:eastAsia")) == "黑体"
    body_p = _find_paragraph(doc, "正文")
    for run in body_p.runs:
        if run.text:
            assert run._r.rPr.rFonts.get(qn("w:eastAsia")) in ("宋体", "NSimSun")
    code_p = _find_paragraph(doc, "块代码")
    code_run = next(r for r in code_p.runs if "块代码" in r.text)
    assert code_run._r.rPr.rFonts.get(qn("w:ascii")) == "Consolas"
    assert code_run._r.rPr.rFonts.get(qn("w:eastAsia")) == "NSimSun"
    shd = code_p._p.pPr.find(qn("w:shd"))
    assert shd is not None and shd.get(qn("w:fill")) == "F5F5F5"


def test_page_is_a4_with_one_inch_margins():
    doc = _open(markdown_to_docx("正文"))
    section = doc.sections[0]
    assert abs(section.page_width.mm - 210) < 0.05
    assert abs(section.page_height.mm - 297) < 0.05
    assert section.left_margin == Inches(1) and section.right_margin == Inches(1)
    assert section.top_margin == Inches(1) and section.bottom_margin == Inches(1)


def test_code_blocks_and_indented_code_keep_lines_and_font():
    md = "```python\ndef f():\n    return 1\n```\n\n    indented line\n\n    第二行\n"
    result = markdown_to_docx(md)
    doc = _open(result)
    fenced = _find_paragraph(doc, "def f")
    assert "return 1" in fenced.text
    assert len(fenced._p.findall(".//" + qn("w:br"))) >= 1
    run = next(r for r in fenced.runs if "def f" in r.text)
    assert run._r.rPr.rFonts.get(qn("w:ascii")) == "Consolas"
    indented = _find_paragraph(doc, "indented line")
    assert "第二行" in indented.text
    run = next(r for r in indented.runs if "indented line" in r.text)
    assert run._r.rPr.rFonts.get(qn("w:eastAsia")) == "NSimSun"


def test_blockquotes_nest_and_increase_indent():
    md = "> 外层引用\n>\n> > 内层引用\n"
    result = markdown_to_docx(md)
    doc = _open(result)
    outer = _find_paragraph(doc, "外层引用")
    inner = _find_paragraph(doc, "内层引用")
    assert outer.style.name == "Quote"
    assert inner.style.name == "Quote"
    assert inner.paragraph_format.left_indent > outer.paragraph_format.left_indent
    assert outer.paragraph_format.left_indent == Inches(0.35)


def test_unordered_ordered_nested_task_and_continuation_lists():
    md = (
        "1. 甲\n2. 乙\n\n中间段落\n\n1. 丙\n2. 丁\n\n"
        "- 一级\n  - 二级\n  - 二级乙\n\n"
        "- [ ] 未完成\n- [x] 已完成\n\n"
        "- 续行第一行\n  续行第二行\n"
    )
    result = markdown_to_docx(md)
    doc = _open(result)
    list_numbers = [p for p in doc.paragraphs if p.style.name.startswith("List Number")]
    assert [p.text for p in list_numbers] == ["甲", "乙", "丙", "丁"]
    first_num_id = _num_id(list_numbers[0])
    assert _num_id(list_numbers[1]) == first_num_id
    second_num_id = _num_id(list_numbers[2])
    assert second_num_id != first_num_id
    assert _num_id(list_numbers[3]) == second_num_id
    # 每个列表实例从 1 开始
    numbering = doc.part.numbering_part.element
    for num_id in (first_num_id, second_num_id):
        num_el = next(
            n for n in numbering.findall(qn("w:num")) if n.get(qn("w:numId")) == num_id
        )
        start = num_el.find(qn("w:lvlOverride")).find(qn("w:startOverride"))
        assert start.get(qn("w:val")) == "1"
    bullets = [p for p in doc.paragraphs if p.style.name.startswith("List Bullet")]
    assert [p.style.name for p in bullets[:3]] == ["List Bullet", "List Bullet 2", "List Bullet 2"]
    assert bullets[3].text == "[ ] 未完成" and bullets[4].text == "[x] 已完成"
    cont = next(p for p in bullets if p.text.startswith("续行第一行"))
    assert "续行第二行" in cont.text


def test_task_list_keeps_markers_visible():
    doc = _open(markdown_to_docx("- [ ] 未完成\n- [x] 已完成\n"))
    texts = [p.text for p in doc.paragraphs if p.text]
    assert texts == ["[ ] 未完成", "[x] 已完成"]


def test_gfm_table_headers_alignment_and_bold_header():
    md = (
        "| 名称 | 数量 | 备注 |\n"
        "| :--- | ---: | :---: |\n"
        "| 苹果 | 3 | **新鲜** |\n"
        "| 梨 | 5 | 常温 |\n"
    )
    result = markdown_to_docx(md)
    doc = _open(result)
    assert result.tables == 1
    assert len(doc.tables) == 1
    table = doc.tables[0]
    assert table.style.name == "Table Grid"
    assert table.cell(0, 0).text == "名称"
    assert table.cell(1, 0).text == "苹果"
    assert table.cell(1, 1).text == "3"
    assert table.cell(1, 2).text == "新鲜"
    header_run = next(r for r in table.cell(0, 0).paragraphs[0].runs if r.text)
    assert header_run.bold is True
    assert table.cell(1, 0).paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert table.cell(1, 1).paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.RIGHT
    assert table.cell(1, 2).paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    body_run = next(
        r for r in table.cell(1, 2).paragraphs[0].runs if r.text == "新鲜"
    )
    assert body_run.bold is True
    tr_pr = table.rows[0]._tr.trPr
    assert tr_pr is not None and tr_pr.find(qn("w:tblHeader")) is not None


def test_escaped_pipe_in_table_cell():
    md = "| 表达式 | 含义 |\n| --- | --- |\n| a \\| b | 或 |\n"
    doc = _open(markdown_to_docx(md))
    assert doc.tables[0].cell(1, 0).text == "a | b"
    assert doc.tables[0].cell(1, 1).text == "或"


def test_horizontal_rule_separator_paragraph():
    doc = _open(markdown_to_docx("上面\n\n---\n\n下面\n"))
    texts = [p.text for p in doc.paragraphs]
    assert texts == ["上面", "", "下面"]
    rule = doc.paragraphs[1]
    pBdr = rule._p.pPr.find(qn("w:pBdr"))
    assert pBdr is not None and pBdr.find(qn("w:bottom")) is not None


def test_links_generate_hyperlink_relationship_and_dangerous_schemes_do_not():
    md = (
        "[正常链接](https://example.com/a) 与 [邮件](mailto:a@example.com) "
        "以及 <https://auto.example.com>。\n\n"
        "[危险](javascript:alert(1)) 与 [相对](docs/a.md)。\n"
    )
    result = markdown_to_docx(md)
    doc = _open(result)
    targets = _hyperlink_targets(doc)
    assert "https://example.com/a" in targets
    assert "mailto:a@example.com" in targets
    assert "https://auto.example.com" in targets
    assert not any("javascript:" in t for t in targets)
    assert all(not t.endswith("docs/a.md") for t in targets)
    dangerous_p = _find_paragraph(doc, "危险")
    assert "危险" in dangerous_p.text
    link_el = _find_paragraph(doc, "正常链接")._p.find(qn("w:hyperlink"))
    assert link_el is not None
    r_pr = link_el.find(qn("w:r")).find(qn("w:rPr"))
    assert r_pr.find(qn("w:color")).get(qn("w:val")) == "0563C1"
    assert r_pr.find(qn("w:u")).get(qn("w:val")) == "single"


def test_inline_break_and_html_br_and_unknown_html_literal():
    md = "第一行<br>第二行<br/>第三行\n第四行\n\n<b>标签</b> 保留\n"
    doc = _open(markdown_to_docx(md))
    p = _find_paragraph(doc, "第一行")
    assert len(p._p.findall(".//" + qn("w:br"))) >= 3
    assert doc.paragraphs[-1].text == "<b>标签</b> 保留"


def test_empty_markdown_produces_openable_docx():
    result = markdown_to_docx("", filename="空.md")
    doc = _open(result)
    assert doc.core_properties.title == "空"


# ── 图片 ─────────────────────────────────────────────────────────────────────


def test_image_resolver_embeds_png_and_scales_large_image_down():
    small = _png(1, 1)
    large = _png(1000, 100)
    assets = {
        "small.png": ImageAsset(data=small, suffix="png"),
        "large.png": ImageAsset(data=large, suffix="png"),
    }
    md = "![小红](small.png)\n\n![大图](large.png)\n"
    result = markdown_to_docx(md, source_path="users/1/files/doc.md", image_resolver=assets.get)
    doc = _open(result)
    assert result.embedded_images == 2
    assert result.degraded_images == 0
    assert len(doc.inline_shapes) == 2
    small_shape, large_shape = doc.inline_shapes
    assert small_shape.width < Inches(1), "小图不放大"
    assert large_shape.width == Inches(6), "大图缩小到 6 英寸宽"
    assert large_shape.height < large_shape.width
    assert any("image" in r.reltype for r in doc.part.rels.values())


def test_external_missing_and_unsupported_images_degrade_to_text():
    def resolver(src):
        if src == "bad.png":
            return ImageAsset(data=b"not an image", suffix="png")
        return None

    md = (
        "![外链](https://example.com/pic.png)\n\n"
        "![缺失](missing.png)\n\n"
        "[文字](https://example.com) ![坏图](bad.png)\n"
    )
    result = markdown_to_docx(md, source_path="users/1/files/doc.md", image_resolver=resolver)
    doc = _open(result)
    assert result.embedded_images == 0
    assert result.degraded_images == 3
    assert len(doc.inline_shapes) == 0
    text = _doc_text(doc)
    assert "[外链](https://example.com/pic.png)" in text
    assert "[缺失](missing.png)" in text
    assert "[坏图](bad.png)" in text
    assert "https://example.com/pic.png" in _hyperlink_targets(doc)


def test_image_without_resolver_degrades_all_images():
    md = "![知识库图](pic.png)\n"
    result = markdown_to_docx(md)
    doc = _open(result)
    assert result.embedded_images == 0 and result.degraded_images == 1
    assert len(doc.inline_shapes) == 0
    assert "[知识库图](pic.png)" in _doc_text(doc)


def test_image_size_count_and_total_limits(monkeypatch):
    assert MAX_IMAGE_BYTES == 5 * 1024 * 1024
    assert MAX_IMAGE_COUNT == 20
    assert MAX_IMAGE_TOTAL_BYTES == 20 * 1024 * 1024
    oversized = ImageAsset(data=b"x" * (MAX_IMAGE_BYTES + 1), suffix="png")
    result = markdown_to_docx(
        "![太大](big.png) ![正常](a.png)",
        image_resolver={"big.png": oversized, "a.png": ImageAsset(data=TINY_PNG, suffix="png")}.get,
    )
    assert result.embedded_images == 1 and result.degraded_images == 1

    many = "\n".join(f"![图{i}](a.png)" for i in range(21))
    result = markdown_to_docx(
        many, image_resolver=lambda _src: ImageAsset(data=TINY_PNG, suffix="png"),
    )
    assert result.embedded_images == 20 and result.degraded_images == 1
    assert len(_open(result).inline_shapes) == 20

    monkeypatch.setattr(markdown_docx, "MAX_IMAGE_TOTAL_BYTES", len(TINY_PNG) * 2)
    result = markdown_to_docx(
        "![1](a.png) ![2](a.png) ![3](a.png)",
        image_resolver=lambda _src: ImageAsset(data=TINY_PNG, suffix="png"),
    )
    assert result.embedded_images == 2 and result.degraded_images == 1


def test_resolve_local_image_path_and_collect_targets():
    assert resolve_local_image_path("users/1/files/report.md", "images/a.png") == "users/1/files/images/a.png"
    assert resolve_local_image_path("users/1/files/report.md", "./images/../a.png") == "users/1/files/a.png"
    assert resolve_local_image_path("users/1/files/report.md", "images/a%20b.png") == "users/1/files/images/a b.png"
    assert resolve_local_image_path("users/1/files/report.md", "../secret.png") is None
    assert resolve_local_image_path("users/1/files/report.md", "/abs/a.png") is None
    assert resolve_local_image_path("users/1/files/report.md", "https://example.com/a.png") is None
    assert resolve_local_image_path("users/1/files/report.md", "//cdn.example.com/a.png") is None
    assert resolve_local_image_path("users/1/files/report.md", "data:image/png;base64,AAAA") is None
    assert resolve_local_image_path("users/1/files/report.md", "C:/Windows/a.png") is None
    assert resolve_local_image_path("users/1/files/report.md", "a.png?x=1#frag") == "users/1/files/a.png"
    assert resolve_local_image_path("report.md", "images/a.png") == "images/a.png"
    assert resolve_local_image_path("report.md", "../a.png") is None

    md = (
        "![真图](images/a.png) ![重复](images/a.png)\n\n"
        "`![行内代码](no.png)`\n\n"
        "```\n![围栏代码](fence.png)\n```\n\n"
        "    ![缩进代码](indent.png)\n\n"
        "![外链](https://example.com/x.png)\n"
    )
    assert collect_image_targets(md) == ["images/a.png", "images/a.png", "https://example.com/x.png"]


# ── 限制、错误与读回 ─────────────────────────────────────────────────────────


def test_limits_reject_with_specific_numbers():
    with pytest.raises(MarkdownTooLargeError) as exc_info:
        markdown_bytes_to_docx(b"a" * (MAX_MARKDOWN_BYTES + 1))
    assert exc_info.value.status_code == 413
    assert "2 MB" in exc_info.value.message
    assert "2,097,153" in exc_info.value.message

    with pytest.raises(MarkdownTooLargeError) as exc_info:
        markdown_to_docx("a" * (MAX_MARKDOWN_CHARS + 1))
    assert exc_info.value.status_code == 413
    assert "500,000" in exc_info.value.message


def test_invalid_utf8_bytes_are_replaced_and_conversion_continues():
    result = markdown_bytes_to_docx(b"# \xff\xfe ok\n\n\xff" + "正文".encode("utf-8"))
    doc = _open(result)
    text = _doc_text(doc)
    assert "ok" in text and "正文" in text
    assert "\ufffd" in text


def test_generated_docx_can_be_read_back_by_extract_document(tmp_path):
    from app.services.content.document_text import extract_document

    md = (
        "# 项目说明\n\n"
        "正文包含**重点**与列表：\n\n"
        "- 第一项\n- 第二项\n\n"
        "| 字段 | 值 |\n| --- | --- |\n| 端口 | 8080 |\n\n"
        "```python\nprint('hello')\n```\n"
    )
    result = markdown_to_docx(md, filename="说明.md")
    target = tmp_path / "说明.docx"
    target.write_bytes(result.data)
    extracted = extract_document(str(target), name="说明.docx")
    assert extracted.status == "ok"
    for expected in ("项目说明", "重点", "第一项", "第二项", "端口", "8080", "print('hello')"):
        assert expected in extracted.text


def test_filename_and_disposition_helpers():
    assert is_markdown_file("报告.md") and is_markdown_file("a.MARKDOWN")
    assert is_markdown_file("x.txt", "text/markdown; charset=utf-8")
    assert not is_markdown_file("报告.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert markdown_word_filename("报告.md") == "报告.docx"
    assert markdown_word_filename("a.markdown") == "a.docx"
    assert markdown_word_filename("周报") == "周报.docx"
    assert markdown_word_filename("周报.docx") == "周报.docx"
    assert markdown_word_filename("dir/报告.md") == "报告.docx"
    assert markdown_word_filename("") == "document.docx"
    assert markdown_word_filename("a/b") == "b.docx"
    header = content_disposition("报告.docx")
    assert 'filename="document.docx"' in header
    assert "filename*=UTF-8''%E6%8A%A5%E5%91%8A.docx" in header
    ascii_header = content_disposition("report.docx")
    assert 'filename="report.docx"' in ascii_header
    unsafe = content_disposition("a\r\nX: y.docx")
    assert "\r" not in unsafe and "\n" not in unsafe

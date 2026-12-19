"""文档抽取测试用的最小样例构造器：docx / pptx / xlsx / pdf 字节。

被 test_document_text、test_attachments_in_context 与群聊上下文测试共用，
避免每个测试文件各写一份同样的小文档。
"""
import base64
import io
import os

from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, StreamObject

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PDF_MIME = "application/pdf"

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def docx_bytes(blocks) -> bytes:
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


def write_bytes(path: str, blob: bytes) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(blob)


def write_docx(path: str, blocks) -> None:
    write_bytes(path, docx_bytes(blocks))


def pptx_bytes() -> bytes:
    """两页：第一页标题+正文+备注，第二页一张表格。"""
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[5])
    s1.shapes.title.text = "第一页标题"
    box = s1.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(1))
    box.text_frame.text = "第一页正文"
    s1.notes_slide.notes_text_frame.text = "第一页备注"
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    table = s2.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(2)).table
    table.cell(0, 0).text = "指标"
    table.cell(0, 1).text = "数值"
    table.cell(1, 0).text = "收入"
    table.cell(1, 1).text = "100"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def xlsx_bytes() -> bytes:
    """两张工作表：收入表 3 行 2 列，说明表一个单元格。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "收入"
    ws.append(["月份", "金额"])
    ws.append(["1月", 100])
    ws.append(["2月", 200])
    ws2 = wb.create_sheet("说明")
    ws2["A1"] = "备注说明"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def xlsx_rows_bytes(sheet_title: str, rows: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def pdf_bytes(pages=("Hello Page One", "Second Page")) -> bytes:
    """每页一行 Helvetica 文本的最小 PDF。

    用 pypdf 的间接对象注册入口拼内容流（pypdf 无公开写文本 API；版本已钉在 requirements）。
    """
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    }))
    for text in pages:
        page = writer.add_blank_page(width=300, height=200)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = StreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def blank_pdf_bytes() -> bytes:
    """一页空白 PDF（模拟没有文字层的扫描件）。"""
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def encrypted_pdf_bytes(password: str = "secret") -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=200)
    writer.encrypt(password)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def png_bytes(width: int = 4, height: int = 4, color=(220, 30, 30)) -> bytes:
    """最小有效 PNG；用于构造含图片的文档样例。"""
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def docx_with_image_bytes() -> bytes:
    """带标题、段落、表格与一张内嵌图片的 docx。"""
    doc = Document()
    doc.add_heading("概述", level=1)
    doc.add_paragraph("这是引言段落。")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "指标"
    table.cell(0, 1).text = "数值"
    table.cell(1, 0).text = "收入"
    table.cell(1, 1).text = "100"
    doc.add_picture(io.BytesIO(png_bytes()), width=Inches(1))
    doc.add_paragraph("图片之后的说明。")
    doc.add_heading("结论", level=2)
    doc.add_paragraph("结论段落。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def pptx_with_image_bytes() -> bytes:
    """两张幻灯片：第一张标题、正文、备注与图片，第二张表格。"""
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[5])
    s1.shapes.title.text = "第一页标题"
    box = s1.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(1))
    box.text_frame.text = "第一页正文"
    s1.notes_slide.notes_text_frame.text = "第一页备注"
    s1.shapes.add_picture(io.BytesIO(png_bytes()), Inches(5), Inches(1), width=Inches(1))
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    table = s2.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(2)).table
    table.cell(0, 0).text = "指标"
    table.cell(0, 1).text = "数值"
    table.cell(1, 0).text = "收入"
    table.cell(1, 1).text = "100"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def xlsx_with_image_chart_bytes() -> bytes:
    """一张工作表：表头、数据、合并单元格、一张图片与一个图表。"""
    from openpyxl.chart import BarChart, Reference
    from openpyxl.drawing.image import Image as XLImage

    wb = Workbook()
    ws = wb.active
    ws.title = "收入"
    ws.append(["月份", "金额"])
    ws.append(["1月", 100])
    ws.append(["2月", 200])
    ws.merge_cells("A4:B4")
    ws["A4"] = "合计"
    ws.add_image(XLImage(io.BytesIO(png_bytes())), "B6")
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    ws.add_chart(chart, "D2")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def pdf_with_image_bytes() -> bytes:
    """两页 PDF：第一页有文字与一张图片，第二页只有文字。"""
    import fitz

    doc = fitz.open()
    page = doc.new_page(width=300, height=200)
    page.insert_text((20, 40), "Hello Page One")
    page.insert_image(fitz.Rect(20, 60, 120, 160), stream=png_bytes())
    page2 = doc.new_page(width=300, height=200)
    page2.insert_text((20, 40), "Second Page")
    data = doc.tobytes()
    doc.close()
    return data

"""Markdown 转 Word（.docx）的转换核心。

只依赖 python-docx：解析 Markdown 块与行内元素，写入默认 Word 模板样式，显式设置
中文字体，通过回调解析本地图片。模块不调用 LibreOffice 或 pandoc，不发起网络请求，
不写临时文件；文件权限与读取由调用方通过图片解析回调完成。

转换结果供下载接口与后续 AI 写文档工具复用。
"""
from __future__ import annotations

import io
import logging
import posixpath
import re
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import unquote, urlsplit

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.image.image import Image as DocxImage
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Mm, RGBColor

logger = logging.getLogger(__name__)

MAX_MARKDOWN_BYTES = 2 * 1024 * 1024
MAX_MARKDOWN_CHARS = 500_000
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_COUNT = 20
MAX_IMAGE_TOTAL_BYTES = 20 * 1024 * 1024
MAX_IMAGE_WIDTH = Inches(6)
SUPPORTED_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".bmp"})

DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

BODY_LATIN_FONT = "Calibri"
BODY_EAST_ASIA_FONT = "宋体"
HEADING_EAST_ASIA_FONT = "黑体"
CODE_LATIN_FONT = "Consolas"
CODE_EAST_ASIA_FONT = "NSimSun"
LINK_COLOR = "0563C1"
CODE_FILL = "F2F2F2"
CODE_BLOCK_FILL = "F5F5F5"
PAGE_WIDTH = Mm(210)
PAGE_HEIGHT = Mm(297)
PAGE_MARGIN = Inches(1)

_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_ESCAPABLE = set("\\!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
_SAFE_URL_RE = re.compile(r"^(?:https?://[^\s]+|mailto:[^\s]+)$", re.IGNORECASE)
_FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
_ATX_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
_SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
_HR_RE = re.compile(r"^ {0,3}(?:(\*[ \t]*){3,}|(-[ \t]*){3,}|(_[ \t]*){3,})$")
_QUOTE_RE = re.compile(r"^ {0,3}> ?(.*)$")
_LIST_RE = re.compile(
    r"^(?P<indent>[ \t]*)(?P<marker>[-*+]|\d{1,9}[.)])(?P<sep>[ \t]+|$)(?P<content>.*)$"
)
_TABLE_SEP_CELL_RE = re.compile(r"^:?-+:?$")
_TASK_RE = re.compile(r"^\[([ xX])\][ \t]+")


class MarkdownDocxError(Exception):
    """转换错误。status_code 供接口层映射 HTTP 状态码。"""

    status_code = 500

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code


class MarkdownTooLargeError(MarkdownDocxError):
    """Markdown 源文件或正文超过上限。"""

    status_code = 413


@dataclass
class ImageAsset:
    """回调解析出的一张可读图片字节。"""

    data: bytes


ImageResolver = Callable[[str], ImageAsset | None]


@dataclass
class DocxResult:
    data: bytes
    title: str
    embedded_images: int = 0
    degraded_images: int = 0
    paragraphs: int = 0
    tables: int = 0


class _RunStyle:
    __slots__ = ("bold", "italic", "strike", "code")

    def __init__(self, bold: bool = False, italic: bool = False, strike: bool = False, code: bool = False):
        self.bold = bold
        self.italic = italic
        self.strike = strike
        self.code = code

    def with_flags(self, **flags: bool) -> "_RunStyle":
        return _RunStyle(
            bold=flags.get("bold", self.bold),
            italic=flags.get("italic", self.italic),
            strike=flags.get("strike", self.strike),
            code=flags.get("code", self.code),
        )


@dataclass
class _Context:
    doc: Document
    image_resolver: ImageResolver | None = None
    embedded_images: int = 0
    degraded_images: int = 0
    total_image_bytes: int = 0
    paragraphs: int = 0
    tables: int = 0


# ── 文本与路径工具 ───────────────────────────────────────────────────────────


def is_safe_link_url(url: str | None) -> bool:
    """只有 http、https、mailto 地址生成超链接。"""
    return bool(url and _SAFE_URL_RE.match(url.strip()))


def resolve_local_image_path(source_rel_path: str, target: str) -> str | None:
    """把图片地址解析为站内相对路径。

    只接受位于 Markdown 文件所在目录子树内的相对路径。外链、绝对路径、其他协议、
    穿越到上层目录的路径返回 None。解析结果不检查文件是否存在或可读。
    """
    raw = (target or "").strip()
    if raw.startswith("<") and raw.endswith(">"):
        raw = raw[1:-1].strip()
    if not raw or raw.startswith("#") or "\x00" in raw:
        return None
    raw = raw.replace("\\", "/")
    parsed = urlsplit(raw)
    if parsed.scheme or parsed.netloc:
        return None
    path = unquote(parsed.path)
    if not path or path.startswith("/") or "\x00" in path:
        return None
    source_rel = posixpath.normpath((source_rel_path or "").replace("\\", "/")).lstrip("/")
    base_dir = posixpath.dirname(source_rel)
    candidate = posixpath.normpath(posixpath.join(base_dir, path))
    if base_dir:
        if candidate == base_dir or not candidate.startswith(base_dir + "/"):
            return None
    else:
        if candidate in ("", ".", "..") or candidate.startswith("../") or candidate.startswith("/"):
            return None
    return candidate


def _strip_front_matter(text: str) -> tuple[str, str]:
    """返回 (front matter 标题, 去掉 front matter 的正文)。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return "", text
    for idx in range(1, min(len(lines), 200)):
        if lines[idx].strip() in ("---", "..."):
            title = ""
            for line in lines[1:idx]:
                m = re.match(r"""^title\s*:\s*(.*)$""", line.strip())
                if m:
                    value = m.group(1).strip()
                    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                        value = value[1:-1]
                    title = value
                    break
            return title, "\n".join(lines[idx + 1:])
    return "", text


def _inline_unescape(text: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text) and text[i + 1] in _ESCAPABLE:
            out.append(text[i + 1])
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def _find_label_end(text: str, open_pos: int) -> int | None:
    """从 '[' 位置找闭合 ']'，跳过反斜杠转义的字符与行内代码。"""
    i = open_pos + 1
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            i += 2
            continue
        if ch == "`":
            j = i
            while j < len(text) and text[j] == "`":
                j += 1
            ticks = text[i:j]
            end = text.find(ticks, j)
            i = end + len(ticks) if end != -1 else j
            continue
        if ch == "]":
            return i
        i += 1
    return None


def _read_link_dest(text: str, pos: int) -> tuple[str, int] | None:
    """pos 指向 '(' 之后；返回 (地址, 闭括号后一位) 或 None。"""
    n = len(text)
    i = pos
    while i < n and text[i] in " \t":
        i += 1
    if i < n and text[i] == "<":
        end = text.find(">", i + 1)
        if end == -1:
            return None
        url = text[i + 1:end]
        i = end + 1
    else:
        start = i
        depth = 0
        while i < n:
            ch = text[i]
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "(":
                depth += 1
            elif ch == ")":
                if depth == 0:
                    break
                depth -= 1
            elif ch in " \t\n":
                break
            i += 1
        url = text[start:i]
        if not url:
            return None
    while i < n and text[i] in " \t\n":
        i += 1
    if i < n and text[i] in "\"'":
        quote = text[i]
        end = text.find(quote, i + 1)
        if end == -1:
            return None
        i = end + 1
        while i < n and text[i] in " \t\n":
            i += 1
    if i >= n or text[i] != ")":
        return None
    return url, i + 1


def _parse_bracket_link(text: str, bracket_pos: int) -> tuple[str, str, int] | None:
    """解析从 '[' 开始的 [文字](地址)，返回 (文字, 地址, 结束后索引)。"""
    end = _find_label_end(text, bracket_pos)
    if end is None or end + 1 >= len(text) or text[end + 1] != "(":
        return None
    dest = _read_link_dest(text, end + 2)
    if dest is None:
        return None
    url, after = dest
    return text[bracket_pos + 1:end], url, after


def collect_image_targets(markdown: str) -> list[str]:
    """列出 Markdown 中的图片地址，供接口层预取权限与图片字节。

    扫描跳过围栏代码块、缩进代码块行与行内代码。与转换器使用同一链接解析函数。
    """
    _, body = _strip_front_matter(markdown or "")
    targets: list[str] = []
    fence_char: str | None = None
    fence_len = 0
    for line in body.splitlines():
        fence = _FENCE_RE.match(line)
        if fence:
            char = fence.group(2)[0]
            length = len(fence.group(2))
            if fence_char is None:
                fence_char, fence_len = char, length
                continue
            if char == fence_char and length >= fence_len:
                fence_char = None
                continue
        if fence_char is not None:
            continue
        if line.startswith("    ") or line.startswith("\t"):
            continue
        i = 0
        while i < len(line):
            ch = line[i]
            if ch == "\\" and i + 1 < len(line):
                i += 2
                continue
            if ch == "`":
                j = i
                while j < len(line) and line[j] == "`":
                    j += 1
                ticks = line[i:j]
                end = line.find(ticks, j)
                i = end + len(ticks) if end != -1 else j
                continue
            if ch == "!" and i + 1 < len(line) and line[i + 1] == "[":
                parsed = _parse_bracket_link(line, i + 1)
                if parsed is not None:
                    targets.append(parsed[1])
                    i = parsed[2]
                    continue
                i += 2
                continue
            i += 1
    return targets


# ── 字体与 run 构造 ──────────────────────────────────────────────────────────


def _font_pair(font_kind: str) -> tuple[str | None, str]:
    """返回 (西文字体, 中文字体)；标题西文字体返回 None，沿用默认模板样式。"""
    if font_kind == "heading":
        return None, HEADING_EAST_ASIA_FONT
    if font_kind == "code":
        return CODE_LATIN_FONT, CODE_EAST_ASIA_FONT
    return BODY_LATIN_FONT, BODY_EAST_ASIA_FONT


def _append_xml_run(
    parent,
    text: str,
    *,
    font_kind: str = "body",
    style: _RunStyle | None = None,
    hyperlink: bool = False,
) -> None:
    """构造并追加一个 run：显式设置 rFonts 与行内样式，换行写成 w:br。"""
    style = style or _RunStyle()
    if style.code:
        font_kind = "code"
    latin, east_asia = _font_pair(font_kind)
    r = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")
    rFonts = OxmlElement("w:rFonts")
    if latin:
        rFonts.set(qn("w:ascii"), latin)
        rFonts.set(qn("w:hAnsi"), latin)
        rFonts.set(qn("w:cs"), latin)
    rFonts.set(qn("w:eastAsia"), east_asia)
    rPr.append(rFonts)
    if style.bold:
        rPr.append(OxmlElement("w:b"))
    if style.italic:
        rPr.append(OxmlElement("w:i"))
    if style.strike:
        rPr.append(OxmlElement("w:strike"))
    if hyperlink:
        color = OxmlElement("w:color")
        color.set(qn("w:val"), LINK_COLOR)
        rPr.append(color)
        underline = OxmlElement("w:u")
        underline.set(qn("w:val"), "single")
        rPr.append(underline)
    if style.code:
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), CODE_FILL)
        rPr.append(shd)
    r.append(rPr)
    parts = text.split("\n")
    for idx, part in enumerate(parts):
        if idx > 0:
            r.append(OxmlElement("w:br"))
        if part:
            t = OxmlElement("w:t")
            t.set(_XML_SPACE, "preserve")
            t.text = part
            r.append(t)
    parent.append(r)


def _append_hyperlink(
    paragraph,
    parent,
    url: str,
    label_text: str,
    ctx: _Context,
    *,
    font_kind: str = "body",
    style: _RunStyle | None = None,
) -> None:
    r_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    parent.append(link)
    _emit_inline(paragraph, link, label_text, ctx, font_kind=font_kind, style=style, in_link=True)


def _emit_degraded_image(
    paragraph,
    parent,
    alt: str,
    src: str,
    ctx: _Context,
    *,
    font_kind: str,
    style: _RunStyle,
    in_link: bool,
) -> None:
    """图片不能嵌入时输出 [说明](地址)，安全地址生成可点击链接。"""
    ctx.degraded_images += 1
    label = _inline_unescape(alt).strip() or "图片"
    _append_xml_run(parent, "[", font_kind=font_kind, style=style, hyperlink=in_link)
    _append_xml_run(parent, label, font_kind=font_kind, style=style, hyperlink=in_link)
    _append_xml_run(parent, "](", font_kind=font_kind, style=style, hyperlink=in_link)
    if in_link or not is_safe_link_url(src):
        _append_xml_run(parent, src, font_kind=font_kind, style=style, hyperlink=in_link)
    else:
        _append_hyperlink(paragraph, parent, src, src, ctx, font_kind=font_kind, style=style)
    _append_xml_run(parent, ")", font_kind=font_kind, style=style, hyperlink=in_link)


def _emit_image(
    paragraph,
    parent,
    alt: str,
    src: str,
    ctx: _Context,
    *,
    font_kind: str = "body",
    style: _RunStyle | None = None,
    allow_images: bool = True,
    in_link: bool = False,
) -> None:
    style = style or _RunStyle()
    if not allow_images or in_link or ctx.image_resolver is None:
        _emit_degraded_image(paragraph, parent, alt, src, ctx, font_kind=font_kind, style=style, in_link=in_link)
        return
    asset = ctx.image_resolver(src)
    if asset is None or not asset.data:
        _emit_degraded_image(paragraph, parent, alt, src, ctx, font_kind=font_kind, style=style, in_link=in_link)
        return
    if len(asset.data) > MAX_IMAGE_BYTES:
        _emit_degraded_image(paragraph, parent, alt, src, ctx, font_kind=font_kind, style=style, in_link=in_link)
        return
    if ctx.embedded_images + 1 > MAX_IMAGE_COUNT or ctx.total_image_bytes + len(asset.data) > MAX_IMAGE_TOTAL_BYTES:
        _emit_degraded_image(paragraph, parent, alt, src, ctx, font_kind=font_kind, style=style, in_link=in_link)
        return
    try:
        DocxImage.from_blob(asset.data)
        run = paragraph.add_run()
        shape = run.add_picture(io.BytesIO(asset.data))
    except Exception:  # noqa: BLE001 —— 无法被 python-docx 识别的图片按降级处理
        logger.debug("Markdown 图片无法写入 docx，按文字降级: %s", src, exc_info=True)
        _emit_degraded_image(paragraph, parent, alt, src, ctx, font_kind=font_kind, style=style, in_link=in_link)
        return
    if shape.width > MAX_IMAGE_WIDTH:
        ratio = MAX_IMAGE_WIDTH / shape.width
        shape.width = MAX_IMAGE_WIDTH
        shape.height = int(shape.height * ratio)
    try:
        doc_pr = shape._inline.find(qn("wp:docPr"))
        if doc_pr is not None:
            doc_pr.set("descr", _inline_unescape(alt).strip())
    except Exception:  # noqa: BLE001 —— 替代文字只影响辅助技术，不影响文档生成
        pass
    ctx.embedded_images += 1
    ctx.total_image_bytes += len(asset.data)


def _emit_inline(
    paragraph,
    parent,
    text: str,
    ctx: _Context,
    *,
    font_kind: str = "body",
    style: _RunStyle | None = None,
    allow_images: bool = True,
    in_link: bool = False,
) -> None:
    """解析一段行内 Markdown，并把 run 追加到 parent（w:p 或 w:hyperlink）。"""
    style = style or _RunStyle()
    text = text or ""
    n = len(text)
    i = 0
    buf: list[str] = []

    def flush() -> None:
        if buf:
            _append_xml_run(parent, "".join(buf), font_kind=font_kind, style=style, hyperlink=in_link)
            buf.clear()

    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n and text[i + 1] in _ESCAPABLE:
            buf.append(text[i + 1])
            i += 2
            continue
        if ch == "`":
            j = i
            while j < n and text[j] == "`":
                j += 1
            ticks = text[i:j]
            end = text.find(ticks, j)
            if end != -1:
                code = text[j:end]
                if len(code) >= 2 and code[0] == " " and code[-1] == " " and code.strip():
                    code = code[1:-1]
                flush()
                _append_xml_run(
                    parent, code, font_kind="code",
                    style=style.with_flags(code=True), hyperlink=in_link,
                )
                i = end + len(ticks)
                continue
            buf.append(ticks)
            i = j
            continue
        if ch == "<":
            lower = text[i:i + 6].lower()
            if lower.startswith("<br>"):
                buf.append("\n")
                i += 4
                continue
            if lower.startswith("<br/>"):
                buf.append("\n")
                i += 5
                continue
            if lower.startswith("<br />"):
                buf.append("\n")
                i += 6
                continue
            m = re.match(r"<(https?://[^\s<>]+|mailto:[^\s<>]+)>", text[i:], re.IGNORECASE)
            if m:
                flush()
                url = m.group(1)
                if in_link:
                    _append_xml_run(parent, url, font_kind=font_kind, style=style, hyperlink=True)
                else:
                    _append_hyperlink(paragraph, parent, url, url, ctx, font_kind=font_kind, style=style)
                i += m.end()
                continue
            buf.append(ch)
            i += 1
            continue
        if ch == "!" and i + 1 < n and text[i + 1] == "[":
            parsed = _parse_bracket_link(text, i + 1)
            if parsed is not None:
                alt, src, after = parsed
                flush()
                _emit_image(
                    paragraph, parent, alt, src, ctx,
                    font_kind=font_kind, style=style, allow_images=allow_images, in_link=in_link,
                )
                i = after
                continue
            buf.append(ch)
            i += 1
            continue
        if ch == "[":
            parsed = _parse_bracket_link(text, i)
            if parsed is not None:
                label, url, after = parsed
                flush()
                if in_link:
                    _emit_inline(
                        paragraph, parent, label, ctx,
                        font_kind=font_kind, style=style, allow_images=allow_images, in_link=True,
                    )
                elif is_safe_link_url(url):
                    _append_hyperlink(paragraph, parent, url, label, ctx, font_kind=font_kind, style=style)
                else:
                    _emit_inline(
                        paragraph, parent, label, ctx,
                        font_kind=font_kind, style=style, allow_images=allow_images, in_link=False,
                    )
                i = after
                continue
            buf.append(ch)
            i += 1
            continue
        if ch in "*_~":
            if ch == "~":
                if not text.startswith("~~", i):
                    buf.append(ch)
                    i += 1
                    continue
                marker = "~~"
            elif text.startswith("***", i):
                marker = "***"
            elif text.startswith("**", i):
                marker = "**"
            elif ch == "_" and text.startswith("__", i):
                marker = "__"
            else:
                marker = ch
            close = _find_emphasis_close(text, i, marker, ch == "_")
            if close is not None:
                inner_start = i + len(marker)
                inner = text[inner_start:close]
                flush()
                if marker in ("***",):
                    child_style = style.with_flags(bold=True, italic=True)
                elif marker in ("**", "__"):
                    child_style = style.with_flags(bold=True)
                elif marker == "~~":
                    child_style = style.with_flags(strike=True)
                else:
                    child_style = style.with_flags(italic=True)
                _emit_inline(
                    paragraph, parent, inner, ctx,
                    font_kind=font_kind, style=child_style, allow_images=allow_images, in_link=in_link,
                )
                i = close + len(marker)
                continue
            buf.append(ch)
            i += 1
            continue
        buf.append(ch)
        i += 1
    flush()


def _find_emphasis_close(text: str, start: int, marker: str, underscore: bool) -> int | None:
    """找强调标记的闭合位置；限制边界，减少把普通符号认成强调。"""
    inner_start = start + len(marker)
    if inner_start >= len(text):
        return None
    if marker == "~~":
        end = text.find("~~", inner_start)
        if end == -1 or end == inner_start:
            return None
        return end
    if text[inner_start] in " \t\n":
        return None
    if underscore:
        before = text[start - 1] if start > 0 else ""
        if before.isalnum():
            return None
    search = inner_start
    while True:
        end = text.find(marker, search)
        if end == -1:
            return None
        if end == inner_start:
            search = end + len(marker)
            continue
        if text[end - 1] in " \t\n":
            search = end + len(marker)
            continue
        if underscore:
            after = text[end + len(marker)] if end + len(marker) < len(text) else ""
            if after.isalnum():
                search = end + len(marker)
                continue
        if marker == "*" and text.startswith("**", end) and end + 1 < len(text):
            # 单个 '*' 的闭合不匹配 '**' 的开头
            search = end + len(marker)
            continue
        return end


# ── 块级解析与渲染 ───────────────────────────────────────────────────────────


def _indent_width(line: str) -> int:
    width = 0
    for ch in line:
        if ch == " ":
            width += 1
        elif ch == "\t":
            width += 4 - (width % 4)
        else:
            break
    return width


def _dedent(line: str, columns: int) -> str:
    width = 0
    i = 0
    while i < len(line) and width < columns:
        ch = line[i]
        if ch == " ":
            width += 1
        elif ch == "\t":
            width += 4 - (width % 4)
        else:
            break
        i += 1
    return line[i:]


def _configure_styles(doc: Document) -> None:
    """设置默认模板中正文与标题的中文字体；标题西文字体沿用模板。"""
    def set_fonts(style, east_asia: str, latin: str | None = None) -> None:
        rPr = style.element.get_or_add_rPr()
        rFonts = rPr.get_or_add_rFonts()
        if latin:
            style.font.name = latin
            rFonts.set(qn("w:ascii"), latin)
            rFonts.set(qn("w:hAnsi"), latin)
            rFonts.set(qn("w:cs"), latin)
        rFonts.set(qn("w:eastAsia"), east_asia)

    set_fonts(doc.styles["Normal"], BODY_EAST_ASIA_FONT, latin=BODY_LATIN_FONT)
    for level in range(1, 7):
        name = f"Heading {level}"
        if name in [s.name for s in doc.styles]:
            set_fonts(doc.styles[name], HEADING_EAST_ASIA_FONT)


def _configure_page(doc: Document) -> None:
    for section in doc.sections:
        section.page_width = PAGE_WIDTH
        section.page_height = PAGE_HEIGHT
        section.left_margin = PAGE_MARGIN
        section.right_margin = PAGE_MARGIN
        section.top_margin = PAGE_MARGIN
        section.bottom_margin = PAGE_MARGIN


def _new_paragraph(doc: Document, ctx: _Context, *, quote_depth: int = 0):
    style_name = "Quote" if quote_depth > 0 else None
    p = doc.add_paragraph(style=style_name)
    if quote_depth > 0:
        p.paragraph_format.left_indent = Inches(0.35 * quote_depth)
    ctx.paragraphs += 1
    return p


def _add_heading(doc: Document, ctx: _Context, level: int, text: str, quote_depth: int = 0):
    p = doc.add_paragraph(style=f"Heading {level}")
    if quote_depth > 0:
        p.paragraph_format.left_indent = Inches(0.35 * quote_depth)
    ctx.paragraphs += 1
    _emit_inline(p, p._p, text, ctx, font_kind="heading", allow_images=False)
    return p


def _add_paragraph(doc: Document, ctx: _Context, text: str, quote_depth: int = 0):
    p = _new_paragraph(doc, ctx, quote_depth=quote_depth)
    _emit_inline(p, p._p, text, ctx)
    return p


def _add_hr(doc: Document, ctx: _Context, quote_depth: int = 0) -> None:
    p = _new_paragraph(doc, ctx, quote_depth=quote_depth)
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "BFBFBF")
    pBdr.append(bottom)
    pPr.append(pBdr)


def _add_code_block(doc: Document, ctx: _Context, code: str, quote_depth: int = 0) -> None:
    p = doc.add_paragraph()
    ctx.paragraphs += 1
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), CODE_BLOCK_FILL)
    pPr.append(shd)
    if quote_depth > 0:
        p.paragraph_format.left_indent = Inches(0.35 * quote_depth)
    _append_xml_run(p._p, code if code else "", font_kind="code")


def _new_ordered_num_id(doc: Document, style_name: str) -> int | None:
    """为有序列表克隆独立编号实例，使每个列表从 1 开始。"""
    style = doc.styles[style_name]
    pPr = style.element.find(qn("w:pPr"))
    if pPr is None:
        return None
    numPr = pPr.find(qn("w:numPr"))
    if numPr is None:
        return None
    num_id_el = numPr.find(qn("w:numId"))
    if num_id_el is None:
        return None
    base_num_id = num_id_el.get(qn("w:val"))
    numbering = doc.part.numbering_part.element
    abstract_id = None
    existing: list[int] = []
    for num_el in numbering.findall(qn("w:num")):
        nid = num_el.get(qn("w:numId"))
        if nid and nid.isdigit():
            existing.append(int(nid))
        if nid == base_num_id:
            abstract = num_el.find(qn("w:abstractNumId"))
            if abstract is not None:
                abstract_id = abstract.get(qn("w:val"))
    if abstract_id is None:
        return None
    new_id = max(existing, default=0) + 1
    num_el = OxmlElement("w:num")
    num_el.set(qn("w:numId"), str(new_id))
    abs_el = OxmlElement("w:abstractNumId")
    abs_el.set(qn("w:val"), abstract_id)
    num_el.append(abs_el)
    override = OxmlElement("w:lvlOverride")
    override.set(qn("w:ilvl"), "0")
    start = OxmlElement("w:startOverride")
    start.set(qn("w:val"), "1")
    override.append(start)
    num_el.append(override)
    insert_at = len(numbering)
    for idx, child in enumerate(numbering):
        if child.tag == qn("w:numIdMacAtCleanup"):
            insert_at = idx
            break
    numbering.insert(insert_at, num_el)
    return new_id


def _set_paragraph_num_id(paragraph, num_id: int) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    numPr = pPr.find(qn("w:numPr"))
    if numPr is None:
        numPr = OxmlElement("w:numPr")
        pPr.append(numPr)
    for child in list(numPr):
        numPr.remove(child)
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    num_id_el = OxmlElement("w:numId")
    num_id_el.set(qn("w:val"), str(num_id))
    numPr.append(ilvl)
    numPr.append(num_id_el)


def _render_list_region(
    doc: Document,
    lines: list[str],
    ctx: _Context,
    *,
    base_indent: int,
    quote_depth: int,
    depth: int,
) -> None:
    i = 0
    while i < len(lines):
        line = lines[i]
        m = _LIST_RE.match(line)
        if not m or _indent_width(line) != base_indent:
            i += 1
            continue
        ordered = m.group("marker")[0].isdigit()
        level = min(depth + 1, 3)
        style_name = ("List Number" if ordered else "List Bullet") + ("" if level == 1 else f" {level}")
        num_id = _new_ordered_num_id(doc, style_name) if ordered else None
        while i < len(lines):
            line = lines[i]
            m = _LIST_RE.match(line)
            if not m or _indent_width(line) != base_indent:
                break
            if m.group("marker")[0].isdigit() != ordered:
                break
            content = m.group("content")
            i += 1
            rest: list[str] = []
            while i < len(lines):
                nxt = lines[i]
                m2 = _LIST_RE.match(nxt)
                if m2 and _indent_width(nxt) == base_indent:
                    break
                rest.append(nxt)
                i += 1
            text_lines = [content]
            child_regions: list[list[str]] = []
            k = 0
            while k < len(rest):
                item_line = rest[k]
                if not item_line.strip():
                    k += 1
                    continue
                m2 = _LIST_RE.match(item_line)
                ind = _indent_width(item_line)
                if m2 and ind > base_indent:
                    sub: list[str] = []
                    child_base = ind
                    while k < len(rest):
                        sub_line = rest[k]
                        if not sub_line.strip():
                            sub.append(sub_line)
                            k += 1
                            continue
                        if _indent_width(sub_line) >= child_base:
                            sub.append(sub_line)
                            k += 1
                            continue
                        break
                    child_regions.append(sub)
                else:
                    text_lines.append(item_line.strip())
                    k += 1
            p = doc.add_paragraph(style=style_name)
            ctx.paragraphs += 1
            if ordered and num_id is not None:
                _set_paragraph_num_id(p, num_id)
            if quote_depth > 0 and depth > 0:
                p.paragraph_format.left_indent = Inches(0.35 * quote_depth)
            _emit_inline(p, p._p, "\n".join(text_lines), ctx)
            for sub in child_regions:
                sub_base = min(
                    (_indent_width(sl) for sl in sub if sl.strip() and _LIST_RE.match(sl)),
                    default=child_base,
                )
                _render_list_region(
                    doc, sub, ctx,
                    base_indent=sub_base, quote_depth=quote_depth, depth=depth + 1,
                )


def _collect_list_region(lines: list[str], start: int) -> tuple[list[str], int]:
    first = lines[start]
    m0 = _LIST_RE.match(first)
    base = _indent_width(first)
    assert m0 is not None
    ordered0 = m0.group("marker")[0].isdigit()
    region: list[str] = []
    j = start
    n = len(lines)
    while j < n:
        line = lines[j]
        if not line.strip():
            k = j + 1
            while k < n and not lines[k].strip():
                k += 1
            if k >= n:
                break
            nxt = lines[k]
            mn = _LIST_RE.match(nxt)
            if mn and _indent_width(nxt) == base:
                if mn.group("marker")[0].isdigit() != ordered0:
                    break
                region.append(line)
                j += 1
                continue
            if _indent_width(nxt) > base:
                region.append(line)
                j += 1
                continue
            break
        m = _LIST_RE.match(line)
        ind = _indent_width(line)
        if ind < base:
            break
        if m and ind == base:
            if m.group("marker")[0].isdigit() != ordered0:
                break
            region.append(line)
            j += 1
            continue
        if ind == base and not m:
            break
        region.append(line)
        j += 1
    return region, j


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith("\\|"):
        stripped = stripped[:-1]
    cells: list[str] = []
    buf: list[str] = []
    i = 0
    while i < len(stripped):
        ch = stripped[i]
        if ch == "\\" and i + 1 < len(stripped) and stripped[i + 1] == "|":
            buf.append("|")
            i += 2
            continue
        if ch == "|":
            cells.append("".join(buf).strip())
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def _parse_alignments(sep_line: str, columns: int) -> list[str]:
    cells = _split_table_row(sep_line)
    aligns: list[str] = []
    for idx in range(columns):
        cell = cells[idx] if idx < len(cells) else "---"
        cell = cell.strip()
        if cell.startswith(":") and cell.endswith(":"):
            aligns.append("center")
        elif cell.endswith(":"):
            aligns.append("right")
        else:
            aligns.append("left")
    return aligns


def _looks_like_table(lines: list[str], i: int) -> bool:
    if i + 1 >= len(lines):
        return False
    header = lines[i]
    sep = lines[i + 1]
    if "|" not in header or "|" not in sep:
        return False
    cells = _split_table_row(sep)
    return bool(cells) and all(_TABLE_SEP_CELL_RE.match(cell.strip()) for cell in cells)


def _add_table(doc: Document, ctx: _Context, header_line: str, sep_line: str, body_lines: list[str]) -> None:
    header_cells = _split_table_row(header_line)
    columns = max(len(header_cells), len(_split_table_row(sep_line)))
    aligns = _parse_alignments(sep_line, columns)
    rows = [header_cells] + [_split_table_row(row) for row in body_lines]
    table = doc.add_table(rows=len(rows), cols=columns)
    table.style = "Table Grid"
    ctx.tables += 1
    align_map = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
    }
    for r_idx, row in enumerate(rows):
        for c_idx in range(columns):
            cell = table.cell(r_idx, c_idx)
            text = row[c_idx] if c_idx < len(row) else ""
            p = cell.paragraphs[0]
            p.alignment = align_map[aligns[c_idx]]
            _emit_inline(
                p, p._p, text, ctx,
                style=_RunStyle(bold=(r_idx == 0)),
            )
    tr_pr = table.rows[0]._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:tblHeader"))


def _starts_block(lines: list[str], j: int) -> bool:
    line = lines[j]
    if _FENCE_RE.match(line):
        return True
    if _ATX_RE.match(line):
        return True
    if _HR_RE.match(line):
        return True
    if _QUOTE_RE.match(line):
        return True
    if _indent_width(line) <= 3 and _LIST_RE.match(line):
        return True
    if _looks_like_table(lines, j):
        return True
    return False


def _render_blocks(doc: Document, lines: list[str], ctx: _Context, quote_depth: int = 0) -> None:
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        quote = _QUOTE_RE.match(line)
        if quote:
            sub: list[str] = []
            j = i
            while j < n:
                q = _QUOTE_RE.match(lines[j])
                if not q:
                    break
                sub.append(q.group(1))
                j += 1
            _render_blocks(doc, sub, ctx, quote_depth + 1)
            i = j
            continue

        fence = _FENCE_RE.match(line)
        if fence:
            char = fence.group(2)[0]
            length = len(fence.group(2))
            code_lines: list[str] = []
            j = i + 1
            while j < n:
                close = _FENCE_RE.match(lines[j])
                if close and close.group(2)[0] == char and len(close.group(2)) >= length:
                    j += 1
                    break
                code_lines.append(lines[j])
                j += 1
            _add_code_block(doc, ctx, "\n".join(code_lines), quote_depth=quote_depth)
            i = j
            continue

        if line.startswith("    ") or line.startswith("\t"):
            code_lines = []
            j = i
            while j < n:
                if not lines[j].strip():
                    code_lines.append("")
                    j += 1
                    continue
                if lines[j].startswith("    ") or lines[j].startswith("\t"):
                    code_lines.append(_dedent(lines[j], 4))
                    j += 1
                    continue
                break
            while code_lines and code_lines[-1] == "":
                code_lines.pop()
            _add_code_block(doc, ctx, "\n".join(code_lines), quote_depth=quote_depth)
            i = j
            continue

        atx = _ATX_RE.match(line)
        if atx:
            level = len(atx.group(1))
            content = atx.group(2) or ""
            content = re.sub(r"[ \t]+#+[ \t]*$", "", content)
            _add_heading(doc, ctx, level, content, quote_depth=quote_depth)
            i += 1
            continue

        if _HR_RE.match(line):
            _add_hr(doc, ctx, quote_depth=quote_depth)
            i += 1
            continue

        if _indent_width(line) <= 3 and _LIST_RE.match(line):
            region, j = _collect_list_region(lines, i)
            base_indent = _indent_width(region[0])
            _render_list_region(
                doc, region, ctx,
                base_indent=base_indent, quote_depth=quote_depth, depth=0,
            )
            i = j
            continue

        if _looks_like_table(lines, i):
            sep_line = lines[i + 1]
            body: list[str] = []
            j = i + 2
            while j < n and lines[j].strip() and "|" in lines[j]:
                body.append(lines[j])
                j += 1
            _add_table(doc, ctx, line, sep_line, body)
            i = j
            continue

        if i + 1 < n:
            setext = _SETEXT_RE.match(lines[i + 1])
            if setext:
                level = 1 if setext.group(1).startswith("=") else 2
                _add_heading(doc, ctx, level, line.strip(), quote_depth=quote_depth)
                i += 2
                continue

        para_lines = [line]
        j = i + 1
        while j < n and lines[j].strip() and not _starts_block(lines, j):
            if j + 1 < n and _SETEXT_RE.match(lines[j + 1]) and lines[j + 1].strip().startswith("-"):
                break
            para_lines.append(lines[j])
            j += 1
        text_value = "\n".join(item.strip() for item in para_lines)
        _add_paragraph(doc, ctx, text_value, quote_depth=quote_depth)
        i = j


def _resolve_title(title: str, front_title: str, filename: str) -> str:
    if title.strip():
        return title.strip()
    if front_title.strip():
        return front_title.strip()
    name = (filename or "").replace("\\", "/").split("/")[-1]
    stem = re.sub(r"(?i)\.(md|markdown)$", "", name).strip()
    return stem or "document"


def markdown_to_docx(
    markdown: str,
    *,
    filename: str = "",
    title: str = "",
    image_resolver: ImageResolver | None = None,
) -> DocxResult:
    """把 Markdown 文本转换为 docx 字节。"""
    text = markdown or ""
    if len(text) > MAX_MARKDOWN_CHARS:
        raise MarkdownTooLargeError(
            f"Markdown 正文超过 {MAX_MARKDOWN_CHARS:,} 字符上限（当前 {len(text):,} 字符）"
        )
    front_title, body = _strip_front_matter(text)
    document_title = _resolve_title(title, front_title, filename)

    doc = Document()
    _configure_page(doc)
    _configure_styles(doc)
    ctx = _Context(
        doc=doc,
        image_resolver=image_resolver,
    )
    _render_blocks(doc, body.splitlines(), ctx)
    props = doc.core_properties
    props.title = document_title
    props.author = "Copree"

    buf = io.BytesIO()
    doc.save(buf)
    return DocxResult(
        data=buf.getvalue(),
        title=document_title,
        embedded_images=ctx.embedded_images,
        degraded_images=ctx.degraded_images,
        paragraphs=ctx.paragraphs,
        tables=ctx.tables,
    )


def decode_markdown_bytes(data: bytes) -> str:
    """检查源文件字节上限并按 UTF-8 解码；非法字节替换为 U+FFFD。"""
    raw = data or b""
    if len(raw) > MAX_MARKDOWN_BYTES:
        raise MarkdownTooLargeError(
            f"Markdown 文件超过 {MAX_MARKDOWN_BYTES // (1024 * 1024)} MB 上限（当前 {len(raw):,} 字节）"
        )
    return raw.decode("utf-8", errors="replace")


def markdown_bytes_to_docx(
    data: bytes,
    *,
    filename: str = "",
    title: str = "",
    image_resolver: ImageResolver | None = None,
) -> DocxResult:
    """检查字节上限、按 UTF-8 解码后转换；非法字节替换为 U+FFFD。"""
    text = decode_markdown_bytes(data)
    return markdown_to_docx(
        text,
        filename=filename,
        title=title,
        image_resolver=image_resolver,
    )

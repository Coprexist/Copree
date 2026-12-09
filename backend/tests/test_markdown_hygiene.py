"""被程序当文档读的 Markdown 卫生守卫：转义残留、围栏配对、BOM。

为什么归测试管：`services/world/api_docs/` 的 md 会被世界 AI 读到（view_api_doc）并在管理页渲染，
`docs/` 的 md 经 services/docs/library 检索后交给 AI（read_manual）。它们不是「只给人看、
坏了没人报错」的文件——出问题时没有异常，只有渲染塌掉和 AI 读到一串反斜杠。

**转义残留**是最常见的一类：整篇被当成字符串字面量处理过，于是每个反引号都写成「反斜杠+反引号」、
模板串插值（美元 + 花括号）写成「反斜杠+美元+花括号」、反斜杠自己写成两个。编辑器里不刺眼，
渲染出来却是「行内代码变裸文本、围栏代码块不成块」；围栏一旦被转义，整段排版跟着塌。
Markdown 里反引号**不需要**转义：真要显示一个反引号字符，用双反引号包起来，别写反斜杠。

**围栏配对**按 CommonMark 计：闭合围栏字符相同、长度不小于开围栏。少一个闭合会把后面整篇
吞进代码块，页面看起来像「文档突然没了」。

扫描范围 = 程序实际读的那两个根，路径用各自的解析函数取（不另抄一份），
所以挂载位置或打包布局变了，守卫跟着变。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from _sourcefiles import read_text
from app.services.docs import library
from app.services.world import world_api_docs

#: 「反斜杠 + 反引号」两个字符。用拼接而不是字面量：非 raw 串里的这个组合是 W605，
#: raw 串里又容易看错层数——拼接两个来源各自的普通字符最不容易错。
ESCAPED_BACKTICK = "\\" + "`"

#: UTF-8 BOM 的字节序列
BOM = "\ufeff".encode("utf-8")

#: 例外：(「根标签/相对路径」, 为什么它不该被修)。值是理由，不是「以后再说」。
EXEMPT: dict[str, str] = {}

#: 围栏开：行首（最多 3 空格缩进）+ 至少 3 个同字符
_FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def _roots() -> list[tuple[str, Path]]:
    """被程序当文档读的两个根：(标签, 路径)。

    docs 根解析不到时只校验 api_docs——那种部署下 AI 本来也读不到 docs，报在这里只是噪音。
    """
    roots = [("api_docs", world_api_docs.DOCS_ROOT)]
    docs = library.resolve_root()
    if docs is not None:
        roots.append(("docs", docs))
    return roots


def _files() -> Iterable[tuple[str, Path]]:
    """遍历两个根下未被豁免的 markdown，产出 (根标签/相对路径, 绝对路径)。"""
    for label, root in _roots():
        for path in sorted(root.rglob("*.md")):
            rel = f"{label}/{path.relative_to(root).as_posix()}"
            if rel in EXEMPT:
                continue
            yield rel, path


def _fences_balanced(text: str) -> bool:
    """按 CommonMark 计围栏是否配对。

    反引号围栏的信息串里不能再出现反引号（原文如此），出现就不是围栏——所以
    「用反引号围栏示范反引号」这种段落不会被误判成开围栏。
    """
    open_fence: tuple[str, int] | None = None
    for line in text.splitlines():
        if open_fence is None:
            m = _FENCE_OPEN.match(line)
            if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
                open_fence = (m.group(1)[0], len(m.group(1)))
            continue
        char, length = open_fence
        close = re.compile(r"^ {0,3}" + re.escape(char) + "{" + str(length) + r",}\s*$")
        if close.match(line):
            open_fence = None
    return open_fence is None


def test_doc_roots_found():
    """守卫自己也要被守卫：根解析不到时下面几条会「零文件通过」，那比没有守卫更坏。"""
    assert world_api_docs.SECTIONS_DIR.is_dir(), (
        f"接口文档分区目录不存在：{world_api_docs.SECTIONS_DIR}（view_api_doc 与 /kb 都读它）"
    )
    sections = sorted(world_api_docs.SECTIONS_DIR.glob("[0-9][0-9]-*.md"))
    assert sections, f"{world_api_docs.SECTIONS_DIR} 下一个分区文件都没有，扫描会静默零命中"


def test_markdown_has_no_escaped_backtick():
    """反引号不写成「反斜杠+反引号」：否则行内代码变裸文本、围栏代码块不成块。"""
    bad: list[str] = []
    for rel, path in _files():
        for no, line in enumerate(read_text(path).removeprefix("\ufeff").splitlines(), 1):
            if ESCAPED_BACKTICK in line:
                bad.append(f"  {rel}:{no}  {line.strip()[:100]}")
    assert not bad, (
        "以下 markdown 把反引号写成了「反斜杠+反引号」：行内代码会变裸文本，围栏代码块不成块，"
        "而围栏被转义时整段排版跟着塌。\n"
        "Markdown 里反引号不需要转义——要显示一个反引号字符就用双反引号包起来。\n"
        "同一批文件常常还带着「反斜杠+美元+花括号」、双反斜杠、「反斜杠+双引号」（同一次多转义的产物），\n"
        "修的时候一并看——但那三个不在这里断言：JSON / Mermaid 例子里本来就是那么写的，"
        "只有 Python 调用这类示例里的反斜杠才是残留。\n"
        + "\n".join(bad)
    )


def test_markdown_code_fences_balanced():
    """代码围栏必须配对：少一个闭合会把后面整篇吞进代码块。"""
    bad = [
        f"  {rel}"
        for rel, path in _files()
        if not _fences_balanced(read_text(path).removeprefix("\ufeff"))
    ]
    assert not bad, (
        "以下 markdown 的代码围栏没配平（少一个闭合会把后面整篇吞进代码块）：\n" + "\n".join(bad)
    )


def test_markdown_has_no_utf8_bom():
    """markdown 一律 UTF-8 无 BOM：BOM 在渲染结果与 AI 上下文里都是一个看不见的字符。"""
    bad = [f"  {rel}" for rel, path in _files() if path.read_bytes().startswith(BOM)]
    assert not bad, "以下 markdown 带 UTF-8 BOM（用 UTF-8 无 BOM 重存）：\n" + "\n".join(bad)

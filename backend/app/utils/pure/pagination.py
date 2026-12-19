"""按行分页纯函数：file_read 与 attachment_read 共用的行切片口径。

不碰 IO、不读时钟：同样的正文与参数永远得到同样的返回形状：
``{content, total_lines, start_line, end_line, truncated}``。
"""
from __future__ import annotations

MAX_READ_CHARS = 12000  # 工具按需读取的默认单次字符上限（max_chars=None 表示不限）


def parse_line_range(
    arguments: dict | None, *, start_default: int = 1, end_default: int = -1,
) -> tuple[int, int]:
    """从工具参数里取 start_line / end_line（空白按默认值）；非法值抛 ValueError。"""
    args = arguments or {}
    start = args.get("start_line", start_default)
    end = args.get("end_line", end_default)
    start_line = start_default if start in (None, "") else int(start)
    end_line = end_default if end in (None, "") else int(end)
    return start_line, end_line


def paginate_text(
    text: str, *, start_line: int = 1, end_line: int = -1,
    max_chars: int | None = MAX_READ_CHARS,
) -> dict:
    """按行分页读取正文。

    行号 1 起；``end_line <= 0`` 表示读到末尾。设置了 ``max_chars`` 时，累计字符超过上限
    就停在上一行（第一行即使超长也返回，不丢内容），``truncated=True`` 提示继续读；
    ``max_chars=None`` 不限制字符数（按指定行范围全给）。
    """
    lines = (text or "").split("\n")
    total = len(lines)
    start = max(1, int(start_line))
    if start > total:
        return {"content": "", "total_lines": total, "start_line": start,
                "end_line": start - 1, "truncated": False}
    stop = total if int(end_line) <= 0 else min(total, int(end_line))
    if stop < start:
        return {"content": "", "total_lines": total, "start_line": start,
                "end_line": start - 1, "truncated": False}
    picked: list[str] = []
    used = 0
    last = start - 1
    truncated = False
    for lineno in range(start, stop + 1):
        line = lines[lineno - 1]
        cost = len(line) + (1 if picked else 0)
        if max_chars is not None and picked and used + cost > max_chars:
            truncated = True
            break
        picked.append(line)
        used += cost
        last = lineno
    return {"content": "\n".join(picked), "total_lines": total, "start_line": start,
            "end_line": last, "truncated": truncated}

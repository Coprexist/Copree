"""
主题插件 theme.css 校验与作用域改写。

输入是一段主题 CSS，输出是作用域限定在 [data-theme] 下的 CSS 与问题列表。
约束：
- 允许普通样式规则、@media、@supports（可嵌套一层）与顶层 @keyframes；其他 at-rule 一律拒绝。
- 选择器统一加 [data-theme] 前缀；以 & 开头的选择器把 & 替换为 [data-theme]，用于命中根元素。
- 禁止 url()、image-set()、expression()、javascript:、@import、@font-face、behavior 与 !important。
- 关键帧名统一加 tw-theme- 前缀，避免与页面关键帧冲突；动画只允许 animation-* 长写属性。
- 动画属性统一包进 @media (prefers-reduced-motion: no-preference)，用户开启减少动态效果时动画不启动。
- 关键帧只允许 transform、opacity 与 filter；过渡与静态样式允许。
- 限制单文件大小、规则数、选择器数、声明数、关键帧与动画规则数，避免主题样式增加页面解析开销。
"""
from __future__ import annotations

import re

MAX_THEME_CSS_BYTES = 64 * 1024
MAX_SCOPED_CSS_BYTES = 96 * 1024
MAX_RULES = 300
MAX_SELECTORS = 400
MAX_DECLARATIONS = 3000
MAX_DECLARATION_VALUE_LEN = 600
MAX_KEYFRAMES = 12
MAX_KEYFRAME_STEPS = 48
MAX_ANIMATED_RULES = 24
MIN_ANIMATION_MS = 200
MAX_ANIMATION_MS = 120_000

_ANIMATION_PREFIX = "tw-theme-"
_ANIMATION_PROPERTIES = frozenset({
    "animation-name",
    "animation-duration",
    "animation-timing-function",
    "animation-delay",
    "animation-iteration-count",
    "animation-direction",
    "animation-fill-mode",
    "animation-play-state",
})
_KEYFRAME_PROPERTIES = frozenset({"transform", "opacity", "filter"})
_ANIMATION_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
_RESERVED_ANIMATION_NAMES = frozenset({"none", "initial", "inherit", "unset", "revert", "revert-layer"})
_KEYFRAME_SELECTOR_RE = re.compile(r"^(\d+(?:\.\d+)?)%$")
_TIME_RE = re.compile(r"^(\d+(?:\.\d+)?)(ms|s)$", re.IGNORECASE)
_PROPERTY_RE = re.compile(r"^(?:--[a-zA-Z0-9_-]+|[a-zA-Z-][a-zA-Z0-9-]*)$")
_AT_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")
_FORBIDDEN_FUNCTIONS_RE = re.compile(
    r"(?:url|image-set|-webkit-image-set|element|-moz-element|cross-fade|expression|paint)\s*\(",
    re.IGNORECASE,
)
_FORBIDDEN_SUBSTRINGS = (
    "@import", "@font-face", "javascript:", "behavior", "-moz-binding", "!important",
    "<", ">", "\\", "{", "}",
)
_IMPORTANT_RE = re.compile(r"!\s*important", re.IGNORECASE)
_VAR_OPEN_RE = re.compile(r"var\s*\(", re.IGNORECASE)


class _CssError(ValueError):
    """解析过程中的错误，带原始字符位置。"""

    def __init__(self, message: str, position: int):
        super().__init__(message)
        self.message = message
        self.position = position


def _line_of(text: str, position: int) -> int:
    return text.count("\n", 0, max(0, min(position, len(text)))) + 1


def _strip_comments(text: str) -> str:
    """去掉注释但保留换行与字符位置，便于错误信息给出准确行号。"""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in ('"', "'"):
            quote = c
            j = i + 1
            while j < n and text[j] != quote:
                if text[j] in "\r\n":
                    raise _CssError("字符串未闭合", i)
                j += 1
            if j >= n:
                raise _CssError("字符串未闭合", i)
            out.append(text[i:j + 1])
            i = j + 1
        elif c == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            if end < 0:
                raise _CssError("注释未闭合", i)
            comment = text[i:end + 2]
            out.append("".join("\n" if ch == "\n" else " " for ch in comment))
            i = end + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _split_top_level(text: str, separator: str, base_position: int) -> list[tuple[str, int]]:
    """按顶层分隔符切分，尊重括号、方括号与字符串。返回 (片段, 起始位置)。"""
    parts: list[tuple[str, int]] = []
    start = 0
    depth_paren = 0
    depth_bracket = 0
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in ('"', "'"):
            quote = c
            i += 1
            while i < n and text[i] != quote:
                i += 1
            if i >= n:
                raise _CssError("字符串未闭合", base_position + start)
            i += 1
            continue
        if c == "(":
            depth_paren += 1
        elif c == ")":
            if depth_paren == 0:
                raise _CssError("括号不匹配", base_position + i)
            depth_paren -= 1
        elif c == "[":
            depth_bracket += 1
        elif c == "]":
            if depth_bracket == 0:
                raise _CssError("方括号不匹配", base_position + i)
            depth_bracket -= 1
        elif c == separator and depth_paren == 0 and depth_bracket == 0:
            parts.append((text[start:i], base_position + start))
            start = i + 1
        i += 1
    if depth_paren or depth_bracket:
        raise _CssError("括号或方括号未闭合", base_position + start)
    parts.append((text[start:], base_position + start))
    return parts


def _animation_key(name: str) -> str:
    """关键帧与引用统一加命名空间前缀。"""
    if name.startswith(_ANIMATION_PREFIX):
        return name
    return _ANIMATION_PREFIX + name


def _validate_value(prop: str, value: str, position: int) -> str:
    text = " ".join(value.split())
    if not text:
        raise _CssError(f"{prop} 缺少值", position)
    if len(text) > MAX_DECLARATION_VALUE_LEN:
        raise _CssError(f"{prop} 的值超过长度上限 {MAX_DECLARATION_VALUE_LEN} 字符", position)
    lowered = text.lower()
    for bad in _FORBIDDEN_SUBSTRINGS:
        if bad in lowered:
            raise _CssError(f"{prop} 的值不允许包含 {bad}", position)
    if _FORBIDDEN_FUNCTIONS_RE.search(text):
        raise _CssError(f"{prop} 的值包含不允许的函数", position)
    if _IMPORTANT_RE.search(text):
        raise _CssError(f"{prop} 的值不允许使用 !important", position)
    if ";" in text:
        raise _CssError(f"{prop} 的值不允许包含分号", position)
    for match in _VAR_OPEN_RE.finditer(text):
        if not text[match.end():].lstrip().startswith("--"):
            raise _CssError(f"{prop} 的 var() 只允许引用自定义属性", position)
    return text


def _parse_animation_names(value: str, position: int) -> tuple[str, list[str]]:
    """解析 animation-name：返回改写后的值与原始动画名列表。"""
    names = [part.strip() for part in value.split(",")]
    if not names or any(not name for name in names):
        raise _CssError("animation-name 的名称列表不能为空", position)
    resolved: list[str] = []
    raw_names: list[str] = []
    for name in names:
        if name.lower() == "none":
            resolved.append("none")
            continue
        if not _ANIMATION_NAME_RE.match(name) or name.lower() in _RESERVED_ANIMATION_NAMES:
            raise _CssError(f"animation-name 的名称不合法：{name[:40]}", position)
        raw_names.append(name)
        resolved.append(_animation_key(name))
    return ", ".join(resolved), raw_names


def _parse_durations(value: str, position: int) -> str:
    parts = [part.strip() for part in value.split(",")]
    if not parts or any(not part for part in parts):
        raise _CssError("animation-duration 的时间列表不能为空", position)
    for part in parts:
        match = _TIME_RE.match(part)
        if not match:
            raise _CssError("animation-duration 只允许毫秒或秒值，例如 24s 或 800ms", position)
        number = float(match.group(1))
        milliseconds = number * 1000 if match.group(2).lower() == "s" else number
        if milliseconds < MIN_ANIMATION_MS or milliseconds > MAX_ANIMATION_MS:
            raise _CssError(
                f"animation-duration 必须在 {MIN_ANIMATION_MS}ms 到 {MAX_ANIMATION_MS // 1000}s 之间",
                position,
            )
    return ", ".join(parts)


def _parse_iteration_counts(value: str, position: int) -> str:
    parts = [part.strip() for part in value.split(",")]
    if not parts or any(not part for part in parts):
        raise _CssError("animation-iteration-count 的列表不能为空", position)
    for part in parts:
        lowered = part.lower()
        if lowered == "infinite":
            continue
        try:
            number = float(part)
        except ValueError:
            raise _CssError("animation-iteration-count 只允许 infinite 或 0 到 100 的数字", position) from None
        if number < 0 or number > 100:
            raise _CssError("animation-iteration-count 只允许 infinite 或 0 到 100 的数字", position)
    return ", ".join(parts)


def _scope_selector(selector: str, position: int) -> str:
    text = selector.strip()
    if not text:
        raise _CssError("选择器不能为空", position)
    if any(ch in text for ch in ("@", "{", "}", "!", ";", "<")):
        raise _CssError(f"选择器含不允许的字符：{text[:40]}", position)
    if ":has(" in text.lower():
        raise _CssError("选择器不允许使用 :has()", position)
    if text.startswith("&"):
        rest = text[1:]
        if "&" in rest:
            raise _CssError("& 只能出现在选择器开头", position)
        return "[data-theme]" + rest
    if "&" in text:
        raise _CssError("& 只能出现在选择器开头", position)
    return "[data-theme] " + text


def _validate_keyframe_selector(selector: str, position: int) -> str:
    text = selector.strip()
    lowered = text.lower()
    if lowered in ("from", "to"):
        return lowered
    match = _KEYFRAME_SELECTOR_RE.match(text)
    if not match:
        raise _CssError("关键帧选择器只能是 from、to 或 0% 到 100%", position)
    if float(match.group(1)) > 100:
        raise _CssError("关键帧百分比不能超过 100%", position)
    return text


class _Parser:
    def __init__(self, text: str):
        self.text = text
        self.n = len(text)
        self.i = 0
        self.rules = 0
        self.selectors = 0
        self.declarations = 0
        self.animated_rules = 0
        self.keyframes = 0
        self.keyframe_steps = 0
        self.defined_keyframes: set[str] = set()
        self.animation_refs: list[tuple[str, int]] = []

    def _skip_ws(self) -> None:
        while self.i < self.n and self.text[self.i].isspace():
            self.i += 1

    def _skip_string(self) -> None:
        quote = self.text[self.i]
        start = self.i
        self.i += 1
        while self.i < self.n and self.text[self.i] != quote:
            if self.text[self.i] in "\r\n":
                raise _CssError("字符串未闭合", start)
            self.i += 1
        if self.i >= self.n:
            raise _CssError("字符串未闭合", start)
        self.i += 1

    def _read_until(self, stop_chars: str) -> tuple[str, str]:
        """读取到顶层停止字符，返回 (内容, 停止字符)；停止字符留在当前位置。"""
        start = self.i
        depth_paren = 0
        depth_bracket = 0
        while self.i < self.n:
            c = self.text[self.i]
            if c in ('"', "'"):
                self._skip_string()
                continue
            if c == "(":
                depth_paren += 1
            elif c == ")":
                if depth_paren == 0:
                    raise _CssError("括号不匹配", self.i)
                depth_paren -= 1
            elif c == "[":
                depth_bracket += 1
            elif c == "]":
                if depth_bracket == 0:
                    raise _CssError("方括号不匹配", self.i)
                depth_bracket -= 1
            elif depth_paren == 0 and depth_bracket == 0 and c in stop_chars:
                return self.text[start:self.i], c
            elif depth_paren == 0 and depth_bracket == 0 and c == "}" and "}" not in stop_chars:
                raise _CssError("多余的 }", self.i)
            self.i += 1
        if depth_paren or depth_bracket:
            raise _CssError("括号或方括号未闭合", start)
        raise _CssError("规则未闭合", start)

    def _parse_declaration(self, raw: str, position: int, *, keyframe: bool = False) -> tuple[str | None, bool]:
        """解析一条声明。返回 (改写后的声明, 是否为动画属性)。"""
        text = raw.strip()
        if not text:
            return None, False
        if ":" not in text:
            raise _CssError(f"声明缺少冒号：{text[:40]}", position)
        prop, value = text.split(":", 1)
        prop = prop.strip()
        if not prop or not _PROPERTY_RE.match(prop):
            raise _CssError(f"属性名不合法：{prop[:40]}", position)
        lowered = prop.lower()
        if lowered in ("behavior", "-moz-binding"):
            raise _CssError(f"不允许使用属性 {prop}", position)
        if keyframe:
            if lowered not in _KEYFRAME_PROPERTIES:
                raise _CssError(f"关键帧不允许属性 {prop}（只允许 transform、opacity 与 filter）", position)
            cleaned = _validate_value(prop, value, position)
            self.declarations += 1
            if self.declarations > MAX_DECLARATIONS:
                raise _CssError(f"声明数量超过上限 {MAX_DECLARATIONS}", position)
            return f"{prop}: {cleaned};", False
        if lowered == "will-change":
            raise _CssError("不允许使用属性 will-change", position)
        is_animation = lowered in _ANIMATION_PROPERTIES
        if lowered.startswith("animation") or lowered.startswith("-webkit-animation"):
            if not is_animation:
                raise _CssError(
                    f"不允许使用属性 {prop}；动画使用 animation-name、animation-duration 等长写属性",
                    position,
                )
            cleaned = _validate_value(prop, value, position)
            if lowered == "animation-name":
                normalized, raw_names = _parse_animation_names(cleaned, position)
                self.animation_refs.extend((name, position) for name in raw_names)
                cleaned = normalized
            elif lowered == "animation-duration":
                cleaned = _parse_durations(cleaned, position)
            elif lowered == "animation-iteration-count":
                cleaned = _parse_iteration_counts(cleaned, position)
        else:
            cleaned = _validate_value(prop, value, position)
        self.declarations += 1
        if self.declarations > MAX_DECLARATIONS:
            raise _CssError(f"声明数量超过上限 {MAX_DECLARATIONS}", position)
        return f"{prop}: {cleaned};", is_animation

    def _read_declarations(self, rule_start: int, *, keyframe: bool = False) -> list[tuple[str, bool]]:
        items: list[tuple[str, bool]] = []
        while True:
            self._skip_ws()
            if self.i >= self.n:
                raise _CssError("规则缺少 }", rule_start)
            if self.text[self.i] == "}":
                self.i += 1
                break
            if self.text[self.i] == ";":
                self.i += 1
                continue
            raw, stop = self._read_until(";}")
            if stop == "}":
                self.i += 1
                cleaned, is_animation = self._parse_declaration(raw, rule_start, keyframe=keyframe)
                if cleaned:
                    items.append((cleaned, is_animation))
                break
            self.i += 1
            cleaned, is_animation = self._parse_declaration(raw, rule_start, keyframe=keyframe)
            if cleaned:
                items.append((cleaned, is_animation))
        return items

    def _parse_style_rule(self) -> str:
        rule_start = self.i
        prelude, stop = self._read_until("{")
        if stop != "{":
            raise _CssError("样式规则缺少 {", rule_start)
        if not prelude.strip():
            raise _CssError("缺少选择器", rule_start)
        self.i += 1
        selector_parts = _split_top_level(prelude, ",", rule_start)
        scoped: list[str] = []
        for part, position in selector_parts:
            scoped.append(_scope_selector(part, position))
            self.selectors += 1
            if self.selectors > MAX_SELECTORS:
                raise _CssError(f"选择器数量超过上限 {MAX_SELECTORS}", position)
        self.rules += 1
        if self.rules > MAX_RULES:
            raise _CssError(f"规则数量超过上限 {MAX_RULES}", rule_start)

        items = self._read_declarations(rule_start)
        if not items:
            raise _CssError("规则缺少声明", rule_start)
        plain = [item for item, is_animation in items if not is_animation]
        animated = [item for item, is_animation in items if is_animation]
        if animated:
            self.animated_rules += 1
            if self.animated_rules > MAX_ANIMATED_RULES:
                raise _CssError(f"动画规则数量超过上限 {MAX_ANIMATED_RULES}", rule_start)
        selector_text = ", ".join(scoped)
        out = ""
        if plain:
            body = "\n".join(f"  {item}" for item in plain)
            out += f"{selector_text} {{\n{body}\n}}\n"
        if animated:
            body = "\n".join(f"  {item}" for item in animated)
            out += f"@media (prefers-reduced-motion: no-preference) {{\n{selector_text} {{\n{body}\n}}\n}}\n"
        return out

    def _parse_keyframes(self, start: int, depth: int) -> str:
        if depth > 0:
            raise _CssError("不支持嵌套 @keyframes 规则", start)
        self._skip_ws()
        prelude, stop = self._read_until("{;")
        if stop != "{":
            raise _CssError("@keyframes 缺少块", start)
        name = prelude.strip()
        if not _ANIMATION_NAME_RE.match(name) or name.lower() in _RESERVED_ANIMATION_NAMES:
            raise _CssError(f"@keyframes 名称不合法：{name[:40]}", start)
        key = _animation_key(name)
        if key in self.defined_keyframes:
            raise _CssError(f"@keyframes 名称重复：{name}", start)
        self.keyframes += 1
        if self.keyframes > MAX_KEYFRAMES:
            raise _CssError(f"@keyframes 数量超过上限 {MAX_KEYFRAMES}", start)
        self.defined_keyframes.add(key)
        self.i += 1
        frames: list[str] = []
        frame_count = 0
        while True:
            self._skip_ws()
            if self.i >= self.n:
                raise _CssError("@keyframes 缺少 }", start)
            if self.text[self.i] == "}":
                self.i += 1
                break
            if self.text[self.i] == "@":
                raise _CssError("关键帧内不允许 @ 规则", self.i)
            frame_start = self.i
            frame_prelude, frame_stop = self._read_until("{")
            if frame_stop != "{":
                raise _CssError("关键帧缺少 {", frame_start)
            if not frame_prelude.strip():
                raise _CssError("缺少关键帧选择器", frame_start)
            self.i += 1
            selector_parts = _split_top_level(frame_prelude, ",", frame_start)
            frame_selectors: list[str] = []
            for part, position in selector_parts:
                frame_selectors.append(_validate_keyframe_selector(part, position))
            frame_items = self._read_declarations(frame_start, keyframe=True)
            if not frame_items:
                raise _CssError("关键帧缺少声明", frame_start)
            frame_count += 1
            self.keyframe_steps += 1
            if self.keyframe_steps > MAX_KEYFRAME_STEPS:
                raise _CssError(f"关键帧总数超过上限 {MAX_KEYFRAME_STEPS}", frame_start)
            body = "\n".join(f"    {item}" for item, _ in frame_items)
            frames.append(f"  {', '.join(frame_selectors)} {{\n{body}\n  }}\n")
        if frame_count < 2:
            raise _CssError("@keyframes 至少需要两帧", start)
        return f"@keyframes {key} {{\n{''.join(frames)}}}\n"

    def _parse_at_rule(self, depth: int) -> str:
        start = self.i
        self.i += 1
        name_start = self.i
        while self.i < self.n and (self.text[self.i].isalnum() or self.text[self.i] == "-"):
            self.i += 1
        name = self.text[name_start:self.i].lower()
        if not _AT_NAME_RE.match(name):
            raise _CssError("at-rule 名称不合法", start)
        if name == "keyframes":
            return self._parse_keyframes(start, depth)
        if name not in ("media", "supports"):
            raise _CssError(f"不支持 @{name} 规则（只允许 @media、@supports 与 @keyframes）", start)
        if depth >= 2:
            raise _CssError("at-rule 嵌套层数超过上限 2", start)
        prelude, stop = self._read_until("{;")
        if stop != "{":
            raise _CssError(f"@{name} 缺少块", start)
        prelude_text = " ".join(prelude.split())
        if not prelude_text:
            raise _CssError(f"@{name} 缺少条件", start)
        if any(ch in prelude_text for ch in ("@", "{", "}", ";", "<", ">")):
            raise _CssError(f"@{name} 条件含不允许的字符", start)
        if _FORBIDDEN_FUNCTIONS_RE.search(prelude_text) or _IMPORTANT_RE.search(prelude_text):
            raise _CssError(f"@{name} 条件含不允许的内容", start)
        self.i += 1
        inner = self._parse_rules(stop_char="}", depth=depth + 1)
        return f"@{name} {prelude_text} {{\n{inner}}}\n"

    def _parse_rules(self, stop_char: str | None, depth: int) -> str:
        out: list[str] = []
        while True:
            self._skip_ws()
            if self.i >= self.n:
                if stop_char:
                    raise _CssError("at-rule 缺少 }", self.i)
                return "".join(out)
            c = self.text[self.i]
            if stop_char and c == stop_char:
                self.i += 1
                return "".join(out)
            if c == "}":
                raise _CssError("多余的 }", self.i)
            if c == "@":
                out.append(self._parse_at_rule(depth))
            else:
                out.append(self._parse_style_rule())

    def parse(self) -> str:
        result = self._parse_rules(stop_char=None, depth=0)
        for name, position in self.animation_refs:
            if _animation_key(name) not in self.defined_keyframes:
                raise _CssError(f"animation-name 引用了未定义的 @keyframes：{name}", position)
        return result


def validate_theme_css(raw: object) -> tuple[str, list[str]]:
    """校验并改写主题 CSS。返回 (作用域化 CSS, 问题列表)；有问题时 CSS 为空字符串。"""
    if not isinstance(raw, str):
        return "", ["theme.css 必须是文本"]
    text = raw.lstrip("\ufeff")
    if len(text.encode("utf-8")) > MAX_THEME_CSS_BYTES:
        return "", [f"theme.css 大小超过上限 {MAX_THEME_CSS_BYTES // 1024}KB"]
    if any(ch == "\x00" or (ord(ch) < 32 and ch not in "\n\r\t") for ch in text):
        return "", ["theme.css 含控制字符"]
    if "\\" in text:
        return "", ["theme.css 不允许反斜杠转义"]
    stripped = text
    try:
        stripped = _strip_comments(text)
        if not stripped.strip():
            return "", []
        scoped = _Parser(stripped).parse()
        if len(scoped.encode("utf-8")) > MAX_SCOPED_CSS_BYTES:
            return "", [f"theme.css 作用域化后大小超过上限 {MAX_SCOPED_CSS_BYTES // 1024}KB"]
        return scoped, []
    except _CssError as exc:
        line = _line_of(stripped, exc.position)
        return "", [f"theme.css 第 {line} 行：{exc.message}"]

"""
外观插件协议 — 主题（style.json）、配色（palette.json）、特效（effect.json）载荷解析与校验。

本模块只做纯数据校验：输入来自插件目录或 API 请求，输出是清洗后的结构，不读写磁盘与数据库。
校验失败时给出中文问题列表，调用方保留清洗结果并携带问题列表；前端只在问题列表为空时应用载荷。
界面与文档称主题插件；协议类别标识 skin 与入口文件名 style.json 为兼容已有插件保留。

约定：
- 主题载荷提供结构色、角色色映射、材质、排版与可选推荐配色；结构色必须同时给出浅色与深色两套。
- 材质覆盖气泡背景、边框、阴影、圆角与界面阴影档位；排版覆盖气泡正文字色、字体、字号、字重与行高。
- 滚动条覆盖滑块、悬停滑块、轨道、宽度与滑块圆角；列表覆盖行内边距、分隔线与选中指示条宽度。
- 页面覆盖按页面标识设置结构色与表面色；页面标识与前端 pageIdFromPath 的输出一致。
- 美术资源 art 按浅色与深色声明键名到包内 assets/ 相对路径的映射，键名写入 --theme-art-<key> 变量；
  路径只接受 webp、png、jpg、jpeg，不开放 SVG；图片是否存在与大小由插件目录层校验。
- 配色载荷只提供颜色组；未给出的色组沿用核心默认值。
- 特效载荷提供事件动画（CSS keyframes）与可选运行配置（filter / select 字段）。
- 所有 CSS 值走字符白名单与函数白名单；禁止 url()、@import、expression 与白名单之外的 var()。
- 颜色引用支持两种写法：$css-key（如 $primary-600、$text-primary，展开为 rgb(var(--tw-primary-600))）与 rgb(var(--tw-primary-600) / alpha)。
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterator
from typing import Any

# 颜色组：key 与前端 tailwind.config.js 的色板键一致（下划线对应 CSS 变量连字符）。
_STEPS_FULL = (50, 100, 200, 300, 400, 500, 600, 700, 800, 900)
_STEPS_SHORT = (50, 100, 200, 300, 400, 500, 600, 700)
COLOR_GROUPS: dict[str, tuple[int, ...]] = {
    "primary": _STEPS_FULL,
    "accent": _STEPS_SHORT,
    "mint": _STEPS_FULL,
    "azure": _STEPS_SHORT,
    "cyan": _STEPS_SHORT,
    "rose": _STEPS_FULL,
}
COLOR_KEYS: tuple[str, ...] = tuple(
    f"{name}_{step}" for name, steps in COLOR_GROUPS.items() for step in steps
) + ("bubble", "bubble_ink", "bubble_glow")
COLOR_KEY_SET = frozenset(COLOR_KEYS)

STRUCT_KEYS: tuple[str, ...] = (
    "canvas",
    "surface",
    "elevated",
    "border",
    "text_primary",
    "text_secondary",
    "text_muted",
)

# 角色色：值必须是颜色引用（$key）或 hex。focus_ring 用于全局焦点环。
ROLE_KEYS: tuple[str, ...] = (
    "action_bg", "action_hover", "action_ink",
    "danger_bg", "danger_hover", "danger_ink",
    "success_bg", "success_hover", "success_ink",
    "accent_bg", "accent_hover", "accent_ink",
    "focus_ring",
)

# 材质：气泡背景/边框/阴影/圆角与阴影档位。除圆角外，值是受限 CSS 片段。
MATERIAL_KEYS: tuple[str, ...] = (
    "bubble_face_bg", "bubble_face_border", "bubble_face_shadow", "bubble_face_radius",
    "bubble_self_bg", "bubble_self_border", "bubble_self_shadow", "bubble_self_radius",
    "elev_sm", "elev_md", "elev_lg", "elev_xl", "elev_2xl",
)
_MATERIAL_RADIUS_KEYS = ("bubble_face_radius", "bubble_self_radius")
MATERIAL_VALUE_MAX_LEN = 400
RADIUS_VALUE_MAX_LEN = 64
_MATERIAL_MAX_LEN: dict[str, int] = {
    "bubble_face_bg": 300, "bubble_self_bg": 300,
    "bubble_face_border": 160, "bubble_self_border": 160,
    "bubble_face_shadow": MATERIAL_VALUE_MAX_LEN, "bubble_self_shadow": MATERIAL_VALUE_MAX_LEN,
    "bubble_face_radius": RADIUS_VALUE_MAX_LEN, "bubble_self_radius": RADIUS_VALUE_MAX_LEN,
    "elev_sm": MATERIAL_VALUE_MAX_LEN, "elev_md": MATERIAL_VALUE_MAX_LEN, "elev_lg": MATERIAL_VALUE_MAX_LEN,
    "elev_xl": MATERIAL_VALUE_MAX_LEN, "elev_2xl": MATERIAL_VALUE_MAX_LEN,
}

# 排版：按浅色与深色主题分别设置。颜色字段取 $颜色键 或 hex；字体取枚举，前端映射为固定字体栈。
TYPOGRAPHY_KEYS: tuple[str, ...] = (
    "bubble_face_ink", "bubble_self_ink",
    "bubble_font_family", "bubble_font_size", "bubble_font_weight", "bubble_line_height",
)
FONT_FAMILIES: tuple[str, ...] = ("inherit", "sans", "serif", "mono", "rounded")
FONT_SIZE_RANGE = (11.0, 24.0)
FONT_WEIGHT_VALUES = (300, 400, 500, 600, 700, 800)
LINE_HEIGHT_RANGE = (1.2, 2.2)

# 表面：侧栏、会话/通讯录列表、列表悬停与选中、表格。值取 $颜色键、hex 或 transparent。
# 表格字段按浅色与深色分别写入两套变量，深色气泡沿用深色主题的表格配色。
SURFACE_KEYS: tuple[str, ...] = (
    "sidebar", "chatlist", "contacts",
    "list_hover", "list_active", "list_active_border", "list_active_ink",
    "table_head", "table_zebra", "table_hover", "table_border",
)
TABLE_SURFACE_KEYS: tuple[str, ...] = ("table_head", "table_zebra", "table_hover", "table_border")

# 形状：全局圆角覆盖；值语法与气泡圆角一致，未声明时回退核心圆角。
SHAPE_KEYS: tuple[str, ...] = ("control_radius", "card_radius", "dialog_radius")

# 滚动条：滑块与悬停滑块取 #RRGGBB，以 RGB 三元组写入 --tw-scrollbar-thumb 与 --tw-scrollbar-thumb-hover；
# 轨道取 $颜色键、#RRGGBB 或 transparent；width 与 thumb_radius 为 0 或数字加 px。
# 未声明的键回退 index.css 的核心默认值。
SCROLLBAR_KEYS: tuple[str, ...] = ("thumb", "thumb_hover", "track", "width", "thumb_radius")
SCROLLBAR_WIDTH_RANGE = (2.0, 16.0)
SCROLLBAR_RADIUS_RANGE = (0.0, 16.0)

# 列表：row_padding_x、row_padding_y 与 active_bar_width 为 0 或数字加 px；divider 为颜色引用、hex 或 transparent。
# 列表颜色由 surfaces 的 list_hover、list_active、list_active_border 与 list_active_ink 控制。
LIST_KEYS: tuple[str, ...] = ("row_padding_x", "row_padding_y", "divider", "active_bar_width")
LIST_PADDING_RANGE = (0.0, 32.0)
LIST_ACTIVE_BAR_RANGE = (0.0, 8.0)

# 美术资源：art 按浅色与深色把键名映射到包内 assets/ 下的相对路径。
# 键名限制为小写字母开头，写入 --theme-art-<key> 变量；路径只接受位图文件，SVG 不开放。
ART_ASSET_DIR = "assets"
ART_ASSET_SUFFIXES = (".webp", ".png", ".jpg", ".jpeg")
ART_MAX_KEYS = 24
ART_MAX_PATH_LEN = 160
ART_MAX_FILE_BYTES = 2 * 1024 * 1024
ART_MAX_TOTAL_BYTES = 16 * 1024 * 1024
ART_KEY_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
ART_PATH_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# 页面级主题：页面标识与前端 utils/appearance/pages.ts 的 PAGE_IDS 一致。
# 结构色只接受 hex；表面色取 $颜色键、hex 或 transparent。表格表面不参与页面级覆盖。
PAGE_KEYS: tuple[str, ...] = (
    "chat", "contacts", "agents", "me", "settings",
    "worlds", "world-design", "market", "study", "manual",
    "admin", "setup", "world-view",
)
PAGE_KEY_SET = frozenset(PAGE_KEYS)
PAGE_TOKEN_KEYS: tuple[str, ...] = STRUCT_KEYS
PAGE_SURFACE_KEYS: tuple[str, ...] = (
    "sidebar", "chatlist", "contacts",
    "list_hover", "list_active", "list_active_border", "list_active_ink",
)

# 主题区块：tokens、roles、material、colors、typography、scrollbar 与 lists 都按浅色与深色两套组织。
THEME_MODES: tuple[str, str] = ("light", "dark")

# 圆角：值是 0 或带单位的长度；每个单位有独立上限，0 可省略单位。
_RADIUS_UNIT_LIMITS: dict[str, float] = {"px": 999.0, "rem": 62.0, "em": 62.0, "%": 50.0}
_RADIUS_UNIT_LABELS: dict[str, str] = {"%": "百分比"}
_RADIUS_TOKEN_RE = re.compile(r"^(?:(0)|(\d+(?:\.\d+)?)(px|rem|em|%))$")

COLOR_TOKEN_SET = COLOR_KEY_SET | frozenset(STRUCT_KEYS)

# 事件名：与前端 utils/events.ts 的表现事件表一致。
EFFECT_EVENTS: tuple[str, ...] = (
    "message:appear",
    "message:reply",
    "message:mention",
    "message:revoke",
    "message:send",
    "unread:locate",
    "typing",
)

# 滤镜 id 与取值范围：与前端 utils/cssFilters.ts 的 FILTER_DEFS 一致。
# 元组顺序：最小值、最大值、步长、默认值、单位。
FILTER_SPECS: dict[str, tuple[float, float, float, float, str]] = {
    "blur": (0, 20, 0.5, 0, "px"),
    "brightness": (0, 300, 1, 100, "%"),
    "contrast": (0, 300, 1, 100, "%"),
    "drop-shadow": (0, 30, 1, 0, "px"),
    "grayscale": (0, 100, 1, 0, "%"),
    "hue-rotate": (0, 360, 1, 0, "deg"),
    "invert": (0, 100, 1, 0, "%"),
    "opacity": (0, 100, 1, 100, "%"),
    "saturate": (0, 500, 1, 100, "%"),
    "sepia": (0, 100, 1, 0, "%"),
}

EFFECT_RUNTIME_CSS_FILTERS = "css-filters"
EFFECT_RUNTIMES: tuple[str, ...] = ("", EFFECT_RUNTIME_CSS_FILTERS)

TOOL_KEYS: tuple[str, ...] = ("palette-studio", "appearance-studio")

# 动画允许的属性与函数白名单。颜色与长度可引用 $key 或 rgb(var(--tw-key) / alpha)。
ANIMATION_PROPS = frozenset({
    "transform", "opacity", "filter", "box-shadow", "text-shadow",
    "outline", "outline-color", "outline-offset",
    "background-color", "color", "border-color", "border-radius",
    "background", "letter-spacing", "scale", "translate", "rotate",
})
ANIMATION_FUNCTIONS = frozenset({
    "translate", "translatex", "translatey", "translatez", "translate3d",
    "scale", "scalex", "scaley", "scalez", "scale3d",
    "rotate", "rotatex", "rotatey", "rotatez", "rotate3d",
    "skew", "skewx", "skewy",
    "blur", "brightness", "contrast", "drop-shadow", "grayscale",
    "hue-rotate", "invert", "opacity", "saturate", "sepia",
    "matrix", "matrix3d", "calc", "min", "max", "clamp",
    "linear-gradient", "radial-gradient", "conic-gradient",
})
ANIMATION_TIMINGS = frozenset({
    "linear", "ease", "ease-in", "ease-out", "ease-in-out", "step-start", "step-end",
})
ANIMATION_FILLS = frozenset({"both", "forwards", "none"})

MAX_EVENT_KEYFRAMES_LEN = 4000
MAX_EVENT_ANIMATION_LEN = 200
MAX_EVENTS_TOTAL_LEN = 16000
MAX_MATERIAL_TOTAL_LEN = 4000
MAX_SCHEMA_FIELDS = 20
MAX_SCHEMA_TEXT_LEN = 60

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
HEX_SHORT_RE = re.compile(r"^#[0-9a-fA-F]{3}$")
IDENT_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]*$")
KEYFRAMES_NAME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]{0,39}$")
FIELD_KEY_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
TOOL_KEY_RE = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
TOKEN_REF_RE = re.compile(r"\$([a-z0-9_-]+)")
VAR_REF_RE = re.compile(r"var\(--tw-([a-z0-9-]+)\)")
FUNCTION_RE = re.compile(r"([a-zA-Z-]+)\s*\(")
FRAME_RE = re.compile(r"([^{}]+?)\s*\{([^{}]*)\}")
# 材质与动画值的字符白名单：字母、数字、空白与常用符号；不含引号、尖括号、花括号、分号、冒号、反斜杠、@、!。
CSS_VALUE_CHARS_RE = re.compile(r"^[A-Za-z0-9#%(),.\-+/*_\s$]+$")
ANIMATION_RE = re.compile(
    r"^\s*([a-zA-Z][a-zA-Z0-9_-]*)\s+"
    r"(\d+(?:\.\d+)?)(ms|s)\s+"
    r"(linear|ease|ease-in|ease-out|ease-in-out|step-start|step-end"
    r"|cubic-bezier\(\s*[0-9.,\s-]+\)"
    r"|steps\(\s*\d+\s*(?:,\s*(?:start|end|jump-start|jump-end|jump-none|jump-both)\s*)?\))"
    r"(?:\s+(both|forwards|none))?\s*$"
)
SELECTOR_RE = re.compile(r"^(from|to|\d{1,3}%)$")


def normalize_hex(value: Any) -> str | None:
    """把 #RGB 或 #RRGGBB 规范为小写 #rrggbb；非法值返回 None。"""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if HEX_SHORT_RE.match(text):
        text = "#" + "".join(ch * 2 for ch in text[1:])
    if HEX_RE.match(text):
        return text.lower()
    return None


def _check_schema_version(raw: dict[str, Any], errors: list[str], where: str) -> None:
    """校验可选的 schema_version：只接受整数 1；布尔值与非整数进入问题列表。"""
    if "schema_version" not in raw:
        return
    version = raw.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int) or version != 1:
        errors.append(f"{where} 的 schema_version 只支持 1")


def _check_css_value(value: str, errors: list[str], where: str, *, allow_bare_none: bool = True) -> bool:
    """校验受限 CSS 值：字符白名单、颜色引用与禁止项。返回是否通过。"""
    if not isinstance(value, str):
        errors.append(f"{where} 必须是字符串")
        return False
    text = value.strip()
    if not text:
        errors.append(f"{where} 不能为空")
        return False
    if len(text) > 400:
        errors.append(f"{where} 超过长度上限 400 字符")
        return False
    if "\\" in text or "/*" in text or "*/" in text:
        errors.append(f"{where} 不允许注释或转义序列")
        return False
    lowered = text.lower()
    if allow_bare_none and lowered == "none":
        return True
    for bad in ("url(", "expression", "javascript:", "@import", "!important"):
        if bad in lowered:
            errors.append(f"{where} 不允许包含 {bad}")
            return False
    # 占位引用与 var() 引用：先校验 key，再剔除合法片段检查剩余字符。
    if text.count("$") != len(TOKEN_REF_RE.findall(text)):
        errors.append(f"{where} 含无法识别的 $ 引用")
        return False
    for ref in TOKEN_REF_RE.findall(text):
        if ref.replace("-", "_") not in COLOR_TOKEN_SET:
            errors.append(f"{where} 引用了未知颜色 ${ref}")
            return False
    for css_key in VAR_REF_RE.findall(text):
        key = css_key.replace("-", "_")
        if key not in COLOR_TOKEN_SET:
            errors.append(f"{where} 引用了未知颜色变量 --tw-{css_key}")
            return False
    remainder = VAR_REF_RE.sub("var", text)
    if "var(" in remainder.lower():
        errors.append(f"{where} 只允许引用 --tw- 颜色变量")
        return False
    if not CSS_VALUE_CHARS_RE.match(text):
        errors.append(f"{where} 含有不允许的字符")
        return False
    for func in FUNCTION_RE.findall(remainder.lower()):
        if func not in ANIMATION_FUNCTIONS and func not in ("rgb", "rgba", "hsl", "hsla"):
            errors.append(f"{where} 使用了不允许的函数 {func}()")
            return False
    return True


def _parse_color_value(raw: Any, errors: list[str], where: str, *, allow_transparent: bool = False) -> str | None:
    """角色色、颜色组、表面、列表分隔线与滚动条轨道颜色：$key 引用（颜色 token）、hex，allow_transparent 时另允许 transparent。"""
    if not isinstance(raw, str):
        errors.append(f"{where} 必须是颜色引用 $key 或 hex")
        return None
    text = raw.strip()
    if allow_transparent and text.lower() == "transparent":
        return "transparent"
    if text.startswith("$"):
        key = text[1:]
        if key.replace("-", "_") not in COLOR_TOKEN_SET:
            errors.append(f"{where} 引用了未知颜色 {text}")
            return None
        return "$" + key
    hex_value = normalize_hex(text)
    if hex_value is None:
        suffix = "、#RRGGBB 或 transparent" if allow_transparent else " 或 #RRGGBB"
        errors.append(f"{where} 必须是 $key{suffix}")
        return None
    return hex_value


def _parse_tokens(raw: Any, errors: list[str]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {"light": {}, "dark": {}}
    if raw is None:
        errors.append("tokens 缺失：必须提供 light 与 dark 两套结构色")
        return result
    if not isinstance(raw, dict):
        errors.append("tokens 必须是对象")
        return result
    for key in raw:
        if key not in ("light", "dark"):
            errors.append(f"tokens 含未知字段 {key}")
    for mode in ("light", "dark"):
        src = raw.get(mode)
        if not isinstance(src, dict):
            errors.append(f"tokens.{mode} 缺失：必须提供 {', '.join(STRUCT_KEYS)}")
            continue
        for key in src:
            if key not in STRUCT_KEYS:
                errors.append(f"tokens.{mode} 含未知字段 {key}")
        for key in STRUCT_KEYS:
            if key not in src:
                errors.append(f"tokens.{mode} 缺少 {key}")
                continue
            hex_value = normalize_hex(src[key])
            if hex_value is None:
                errors.append(f"tokens.{mode}.{key} 必须是 #RRGGBB")
                continue
            result[mode][key] = hex_value
    return result


def _parse_roles(raw: Any, errors: list[str]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {"light": {}, "dark": {}}
    if raw is None:
        return result
    if not isinstance(raw, dict):
        errors.append("roles 必须是对象")
        return result
    for key in raw:
        if key not in ("light", "dark"):
            errors.append(f"roles 含未知字段 {key}")
    for mode in ("light", "dark"):
        src = raw.get(mode)
        if src is None:
            continue
        if not isinstance(src, dict):
            errors.append(f"roles.{mode} 必须是对象")
            continue
        for key, value in src.items():
            if key not in ROLE_KEYS:
                errors.append(f"roles.{mode} 含未知字段 {key}")
                continue
            cleaned = _parse_color_value(value, errors, f"roles.{mode}.{key}")
            if cleaned is not None:
                result[mode][key] = cleaned
    return result


def _parse_material_value(raw: Any, errors: list[str], where: str) -> str | None:
    if not isinstance(raw, str):
        errors.append(f"{where} 必须是字符串")
        return None
    text = raw.strip()
    if not text:
        errors.append(f"{where} 不能为空")
        return None
    if len(text) > MATERIAL_VALUE_MAX_LEN:
        errors.append(f"{where} 超过长度上限 {MATERIAL_VALUE_MAX_LEN} 字符")
        return None
    if not _check_css_value(text, errors, where):
        return None
    return text


def _clean_radius(value: Any, errors: list[str], where: str) -> str | None:
    """校验气泡圆角：0 或 1 到 4 个长度值，顺序为 CSS border-radius 的左上、右上、右下、左下。"""
    if not isinstance(value, str):
        errors.append(f"{where} 必须是字符串")
        return None
    text = " ".join(value.split())
    if not text:
        errors.append(f"{where} 不能为空")
        return None
    if len(text) > RADIUS_VALUE_MAX_LEN:
        errors.append(f"{where} 超过长度上限 {RADIUS_VALUE_MAX_LEN} 字符")
        return None
    parts = text.split(" ")
    if not 1 <= len(parts) <= 4:
        errors.append(f"{where} 必须是 0 或 1 到 4 个圆角长度")
        return None
    for part in parts:
        match = _RADIUS_TOKEN_RE.match(part)
        if not match:
            errors.append(f"{where} 的圆角值不合法：{part}（只允许 0 或数字加 px、rem、em、%）")
            return None
        if match.group(1) == "0":
            continue
        unit = match.group(3)
        limit = _RADIUS_UNIT_LIMITS[unit]
        if float(match.group(2)) > limit:
            label = _RADIUS_UNIT_LABELS.get(unit, unit)
            errors.append(f"{where} 的 {label} 圆角不能超过 {limit:g}{unit}")
            return None
    return text


def _empty_theme_map() -> dict[str, dict[str, Any]]:
    """返回浅色与深色两个空主题区块。"""
    return {mode: {} for mode in THEME_MODES}


def _iter_theme_sections(raw: Any, errors: list[str], where: str) -> Iterator[tuple[str, dict[str, Any]]]:
    """校验主题区块的外层结构，逐主题产出字段；未知顶层字段与非对象内容进入问题列表。"""
    if raw is None:
        return
    if not isinstance(raw, dict):
        errors.append(f"{where} 必须是对象")
        return
    for key in raw:
        if key not in THEME_MODES:
            errors.append(f"{where} 含未知字段 {key}")
    for mode in THEME_MODES:
        src = raw.get(mode)
        if src is None:
            continue
        if not isinstance(src, dict):
            errors.append(f"{where}.{mode} 必须是对象")
            continue
        yield mode, src


def _parse_material(raw: Any, errors: list[str]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = _empty_theme_map()
    total = 0
    for mode, src in _iter_theme_sections(raw, errors, "material"):
        for key, value in src.items():
            if key not in MATERIAL_KEYS:
                errors.append(f"material.{mode} 含未知字段 {key}")
                continue
            limit = _MATERIAL_MAX_LEN[key]
            if isinstance(value, str) and len(value.strip()) > limit:
                errors.append(f"material.{mode}.{key} 超过长度上限 {limit} 字符")
                continue
            if key in _MATERIAL_RADIUS_KEYS:
                cleaned = _clean_radius(value, errors, f"material.{mode}.{key}")
            else:
                cleaned = _parse_material_value(value, errors, f"material.{mode}.{key}")
            if cleaned is not None:
                result[mode][key] = cleaned
                total += len(cleaned)
    if total > MAX_MATERIAL_TOTAL_LEN:
        errors.append(f"material 总长度超过上限 {MAX_MATERIAL_TOTAL_LEN} 字符")
    return result


def _parse_color_groups(raw: Any, errors: list[str], where: str) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = _empty_theme_map()
    for mode, src in _iter_theme_sections(raw, errors, where):
        for key, value in src.items():
            if key not in COLOR_KEY_SET:
                errors.append(f"{where}.{mode} 含未知颜色组 {key}")
                continue
            hex_value = normalize_hex(value)
            if hex_value is None:
                errors.append(f"{where}.{mode}.{key} 必须是 #RRGGBB")
                continue
            result[mode][key] = hex_value
    return result


def _is_finite_number(value: Any) -> bool:
    """判断是否为有限数字；布尔值不算数字，NaN 与 Infinity 一律拒绝。"""
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _parse_bounded_number(
    value: Any, errors: list[str], where: str, bounds: tuple[float, float],
) -> int | float | None:
    """解析闭区间内的有限数字；整数值规范为 int。"""
    if not _is_finite_number(value):
        errors.append(f"{where} 必须是数字")
        return None
    low, high = bounds
    if value < low or value > high:
        errors.append(f"{where} 必须在 {low:g} 到 {high:g} 之间")
        return None
    return int(value) if float(value).is_integer() else float(value)


def _parse_font_weight(value: Any, errors: list[str], where: str) -> int | None:
    """字体权重只接受 300 到 800 的整百值。"""
    if not _is_finite_number(value) or int(value) != value or int(value) not in FONT_WEIGHT_VALUES:
        errors.append(f"{where} 必须是 {'、'.join(str(v) for v in FONT_WEIGHT_VALUES)} 之一")
        return None
    return int(value)


def _parse_typography_value(key: str, value: Any, errors: list[str], where: str) -> Any:
    """解析单个排版字段；不合法时记录问题并返回 None。"""
    if key in ("bubble_face_ink", "bubble_self_ink"):
        return _parse_color_value(value, errors, where)
    if key == "bubble_font_family":
        if isinstance(value, str) and value in FONT_FAMILIES:
            return value
        errors.append(f"{where} 必须是 {'、'.join(FONT_FAMILIES)} 之一")
        return None
    if key == "bubble_font_size":
        return _parse_bounded_number(value, errors, where, FONT_SIZE_RANGE)
    if key == "bubble_font_weight":
        return _parse_font_weight(value, errors, where)
    if key == "bubble_line_height":
        return _parse_bounded_number(value, errors, where, LINE_HEIGHT_RANGE)
    return None


def _parse_typography(raw: Any, errors: list[str]) -> dict[str, dict[str, Any]]:
    """校验排版区块：每个主题可设置气泡文字色、字体、字号、字重与行高。"""
    result: dict[str, dict[str, Any]] = _empty_theme_map()
    for mode, src in _iter_theme_sections(raw, errors, "typography"):
        for key, value in src.items():
            if key not in TYPOGRAPHY_KEYS:
                errors.append(f"typography.{mode} 含未知字段 {key}")
                continue
            cleaned = _parse_typography_value(key, value, errors, f"typography.{mode}.{key}")
            if cleaned is not None:
                result[mode][key] = cleaned
    return result


def _parse_surfaces(raw: Any, errors: list[str]) -> dict[str, dict[str, str]]:
    """校验表面区块：按主题设置侧栏、列表与表格颜色。"""
    result: dict[str, dict[str, str]] = _empty_theme_map()
    for mode, src in _iter_theme_sections(raw, errors, "surfaces"):
        for key, value in src.items():
            if key not in SURFACE_KEYS:
                errors.append(f"surfaces.{mode} 含未知字段 {key}")
                continue
            cleaned = _parse_color_value(value, errors, f"surfaces.{mode}.{key}", allow_transparent=True)
            if cleaned is not None:
                result[mode][key] = cleaned
    return result


def _parse_shapes(raw: Any, errors: list[str]) -> dict[str, str]:
    """校验全局形状区块：按钮/控件、卡片与弹窗的圆角。"""
    result: dict[str, str] = {}
    if raw is None:
        return result
    if not isinstance(raw, dict):
        errors.append("shapes 必须是对象")
        return result
    for key, value in raw.items():
        if key not in SHAPE_KEYS:
            errors.append(f"shapes 含未知字段 {key}")
            continue
        cleaned = _clean_radius(value, errors, f"shapes.{key}")
        if cleaned is not None:
            result[key] = cleaned
    return result


def _parse_px(value: Any, errors: list[str], where: str, bounds: tuple[float, float]) -> str | None:
    """校验单个像素长度：0、有限数字或数字加 px；输出规范文本，整数值省略小数。"""
    number: float | None = None
    if _is_finite_number(value):
        number = float(value)
    elif isinstance(value, str):
        text = value.strip()
        if text == "0":
            number = 0.0
        elif text.endswith("px"):
            body = text[:-2].strip()
            if body:
                try:
                    parsed = float(body)
                except ValueError:
                    parsed = math.nan
                if math.isfinite(parsed):
                    number = parsed
    if number is None:
        errors.append(f"{where} 必须是 0 或数字加 px")
        return None
    low, high = bounds
    if number < low or number > high:
        errors.append(f"{where} 必须在 {low:g}px 到 {high:g}px 之间")
        return None
    return "0" if number == 0 else f"{number:g}px"


def _parse_scrollbar(raw: Any, errors: list[str]) -> dict[str, dict[str, str]]:
    """校验滚动条区块：滑块、悬停滑块、轨道、宽度与滑块圆角。"""
    result: dict[str, dict[str, str]] = _empty_theme_map()
    for mode, src in _iter_theme_sections(raw, errors, "scrollbar"):
        for key, value in src.items():
            if key not in SCROLLBAR_KEYS:
                errors.append(f"scrollbar.{mode} 含未知字段 {key}")
                continue
            where = f"scrollbar.{mode}.{key}"
            if key in ("thumb", "thumb_hover"):
                cleaned = normalize_hex(value)
                if cleaned is None:
                    errors.append(f"{where} 必须是 #RRGGBB")
            elif key == "track":
                cleaned = _parse_color_value(value, errors, where, allow_transparent=True)
            elif key == "width":
                cleaned = _parse_px(value, errors, where, SCROLLBAR_WIDTH_RANGE)
            else:
                cleaned = _parse_px(value, errors, where, SCROLLBAR_RADIUS_RANGE)
            if cleaned is not None:
                result[mode][key] = cleaned
    return result


def _parse_lists(raw: Any, errors: list[str]) -> dict[str, dict[str, str]]:
    """校验列表区块：行内边距、分隔线颜色与选中指示条宽度。"""
    result: dict[str, dict[str, str]] = _empty_theme_map()
    for mode, src in _iter_theme_sections(raw, errors, "lists"):
        for key, value in src.items():
            if key not in LIST_KEYS:
                errors.append(f"lists.{mode} 含未知字段 {key}")
                continue
            where = f"lists.{mode}.{key}"
            if key == "divider":
                cleaned = _parse_color_value(value, errors, where, allow_transparent=True)
            elif key in ("row_padding_x", "row_padding_y"):
                cleaned = _parse_px(value, errors, where, LIST_PADDING_RANGE)
            else:
                cleaned = _parse_px(value, errors, where, LIST_ACTIVE_BAR_RANGE)
            if cleaned is not None:
                result[mode][key] = cleaned
    return result


def normalize_art_path(raw: Any) -> str | None:
    """校验主题美术资源路径：只接受包内 assets/ 下、无隐藏段与 .. 的位图相对路径。"""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text or len(text) > ART_MAX_PATH_LEN or "\\" in text or text.startswith("/"):
        return None
    parts = text.split("/")
    if len(parts) < 2 or parts[0] != ART_ASSET_DIR:
        return None
    if any(part in ("", ".", "..") or part.startswith(".") for part in parts):
        return None
    if any(not ART_PATH_SEGMENT_RE.match(part) for part in parts):
        return None
    if not text.lower().endswith(ART_ASSET_SUFFIXES):
        return None
    return text


def _parse_art(raw: Any, errors: list[str]) -> dict[str, dict[str, str]]:
    """校验主题美术声明：按浅色与深色分别记录键名到资源路径的映射。"""
    result: dict[str, dict[str, str]] = _empty_theme_map()
    if raw is None:
        return result
    if not isinstance(raw, dict):
        errors.append("art 必须是对象")
        return result
    for key in raw:
        if key not in THEME_MODES:
            errors.append(f"art 含未知字段 {key}")
    for mode in THEME_MODES:
        src = raw.get(mode)
        if src is None:
            continue
        if not isinstance(src, dict):
            errors.append(f"art.{mode} 必须是对象")
            continue
        if len(src) > ART_MAX_KEYS:
            errors.append(f"art.{mode} 最多 {ART_MAX_KEYS} 张图片")
        for key, value in src.items():
            where = f"art.{mode}.{key}"
            if not isinstance(key, str) or not ART_KEY_RE.match(key):
                errors.append(f"{where} 的键名不合法：小写字母开头，仅含小写字母、数字、下划线与连字符，最长 32 字符")
                continue
            if len(result[mode]) >= ART_MAX_KEYS:
                continue
            path = normalize_art_path(value)
            if path is None:
                errors.append(f"{where} 必须是 assets/ 下的相对图片路径，支持 webp、png、jpg、jpeg")
                continue
            result[mode][key] = path
    return result


def _parse_pages(raw: Any, errors: list[str]) -> dict[str, dict[str, dict[str, str]]]:
    """校验页面级主题：页面标识、浅色与深色两套字段，以及结构色与表面色的取值规则。"""
    result: dict[str, dict[str, dict[str, str]]] = {}
    if raw is None:
        return result
    if not isinstance(raw, dict):
        errors.append("pages 必须是对象")
        return result
    for page_id, section in raw.items():
        if page_id not in PAGE_KEY_SET:
            errors.append(f"pages 含未知页面 {page_id}")
            continue
        if not isinstance(section, dict):
            errors.append(f"pages.{page_id} 必须是对象")
            continue
        page: dict[str, dict[str, str]] = _empty_theme_map()
        for key in section:
            if key not in THEME_MODES:
                errors.append(f"pages.{page_id} 含未知字段 {key}")
        for mode in THEME_MODES:
            src = section.get(mode)
            if src is None:
                continue
            if not isinstance(src, dict):
                errors.append(f"pages.{page_id}.{mode} 必须是对象")
                continue
            for key, value in src.items():
                where = f"pages.{page_id}.{mode}.{key}"
                if key in PAGE_TOKEN_KEYS:
                    hex_value = normalize_hex(value)
                    if hex_value is None:
                        errors.append(f"{where} 必须是 #RRGGBB")
                        continue
                    page[mode][key] = hex_value
                elif key in PAGE_SURFACE_KEYS:
                    cleaned = _parse_color_value(value, errors, where, allow_transparent=True)
                    if cleaned is not None:
                        page[mode][key] = cleaned
                else:
                    errors.append(f"{where} 含未知字段 {key}")
        result[page_id] = page
    return result


def parse_style_payload(raw: Any) -> dict[str, Any]:
    """解析主题载荷。返回结构始终包含 tokens/roles/material/colors/typography/surfaces/shapes/scrollbar/lists/pages/art 与 errors。"""
    errors: list[str] = []
    result: dict[str, Any] = {
        "tokens": _empty_theme_map(),
        "roles": _empty_theme_map(),
        "material": _empty_theme_map(),
        "colors": _empty_theme_map(),
        "typography": _empty_theme_map(),
        "surfaces": _empty_theme_map(),
        "shapes": {},
        "scrollbar": _empty_theme_map(),
        "lists": _empty_theme_map(),
        "pages": {},
        "art": _empty_theme_map(),
        "errors": errors,
    }
    if not isinstance(raw, dict):
        errors.append("style.json 必须是 JSON 对象")
        return result
    for key in raw:
        if key not in (
            "tokens", "roles", "material", "colors", "typography",
            "surfaces", "shapes", "scrollbar", "lists", "pages", "art", "schema_version",
        ):
            errors.append(f"style.json 含未知顶层字段 {key}")
    _check_schema_version(raw, errors, "style.json")
    result["tokens"] = _parse_tokens(raw.get("tokens"), errors)
    result["roles"] = _parse_roles(raw.get("roles"), errors)
    result["material"] = _parse_material(raw.get("material"), errors)
    result["colors"] = _parse_color_groups(raw.get("colors"), errors, "colors")
    result["typography"] = _parse_typography(raw.get("typography"), errors)
    result["surfaces"] = _parse_surfaces(raw.get("surfaces"), errors)
    result["shapes"] = _parse_shapes(raw.get("shapes"), errors)
    result["scrollbar"] = _parse_scrollbar(raw.get("scrollbar"), errors)
    result["lists"] = _parse_lists(raw.get("lists"), errors)
    result["pages"] = _parse_pages(raw.get("pages"), errors)
    result["art"] = _parse_art(raw.get("art"), errors)
    return result


def parse_palette_payload(raw: Any) -> dict[str, Any]:
    """解析配色载荷。返回 light/dark 两份颜色组与 errors。"""
    errors: list[str] = []
    result: dict[str, Any] = {"light": {}, "dark": {}, "errors": errors}
    if not isinstance(raw, dict):
        errors.append("palette.json 必须是 JSON 对象")
        return result
    for key in raw:
        if key not in ("light", "dark", "schema_version"):
            errors.append(f"palette.json 含未知顶层字段 {key}")
    _check_schema_version(raw, errors, "palette.json")
    groups = _parse_color_groups(
        {"light": raw.get("light"), "dark": raw.get("dark")}, errors, "palette"
    )
    result["light"] = groups["light"]
    result["dark"] = groups["dark"]
    if not result["light"] and not result["dark"]:
        errors.append("palette.json 至少提供一个颜色组")
    return result


def _localized_text(raw: Any, errors: list[str], where: str, *, required: bool = True) -> Any:
    """多语言文案：字符串，或同时包含 zh/en/ja 的对象。"""
    if raw is None:
        if required:
            errors.append(f"{where} 缺失")
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            errors.append(f"{where} 不能为空")
            return None
        if len(text) > MAX_SCHEMA_TEXT_LEN:
            errors.append(f"{where} 超过长度上限 {MAX_SCHEMA_TEXT_LEN} 字符")
            return None
        return text
    if isinstance(raw, dict):
        out: dict[str, str] = {}
        for lang in ("zh", "en", "ja"):
            value = raw.get(lang)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{where}.{lang} 缺失")
                continue
            text = value.strip()
            if len(text) > MAX_SCHEMA_TEXT_LEN:
                errors.append(f"{where}.{lang} 超过长度上限 {MAX_SCHEMA_TEXT_LEN} 字符")
                continue
            out[lang] = text
        for key in raw:
            if key not in ("zh", "en", "ja"):
                errors.append(f"{where} 含未知语言 {key}")
        if required and len(out) != 3:
            return None
        return out
    errors.append(f"{where} 必须是字符串或 {{zh, en, ja}} 对象")
    return None


def _parse_config_schema(raw: Any, errors: list[str]) -> dict[str, Any]:
    """解析运行配置字段：type=select（选项）或 type=filter（内置滤镜参数）。"""
    result: dict[str, Any] = {}
    if raw is None:
        return result
    if not isinstance(raw, dict):
        errors.append("config_schema 必须是对象")
        return result
    if len(raw) > MAX_SCHEMA_FIELDS:
        errors.append(f"config_schema 最多 {MAX_SCHEMA_FIELDS} 个字段")
        return result
    for key, field in raw.items():
        where = f"config_schema.{key}"
        if not isinstance(key, str) or not FIELD_KEY_RE.match(key):
            errors.append(f"{where} 字段名不合法：小写字母开头，仅含小写字母、数字与下划线，最长 32 字符")
            continue
        if not isinstance(field, dict):
            errors.append(f"{where} 必须是对象")
            continue
        kind = field.get("type")
        if kind == "select":
            for attr in field:
                if attr not in ("type", "title", "options", "default"):
                    errors.append(f"{where} 含未知字段 {attr}")
            title = _localized_text(field.get("title"), errors, f"{where}.title")
            options_raw = field.get("options")
            if not isinstance(options_raw, list) or not options_raw:
                errors.append(f"{where}.options 必须是非空数组")
                continue
            if len(options_raw) > 12:
                errors.append(f"{where}.options 最多 12 项")
                continue
            options: list[dict[str, Any]] = []
            values: list[str] = []
            for index, option in enumerate(options_raw):
                if not isinstance(option, dict):
                    errors.append(f"{where}.options[{index}] 必须是对象")
                    continue
                for attr in option:
                    if attr not in ("value", "label"):
                        errors.append(f"{where}.options[{index}] 含未知字段 {attr}")
                value = option.get("value")
                if not isinstance(value, str) or not value.strip() or len(value) > 40:
                    errors.append(f"{where}.options[{index}].value 必须是 1 到 40 字符的字符串")
                    continue
                if value in values:
                    errors.append(f"{where}.options[{index}].value 重复：{value}")
                    continue
                label = _localized_text(option.get("label"), errors, f"{where}.options[{index}].label")
                if label is None:
                    continue
                values.append(value)
                options.append({"value": value, "label": label})
            if not options:
                continue
            default = field.get("default", values[0])
            if default not in values:
                errors.append(f"{where}.default 必须是 options 中的 value")
                continue
            if title is None:
                continue
            result[key] = {"type": "select", "title": title, "default": default, "options": options}
        elif kind == "filter":
            for attr in field:
                if attr not in ("type", "title", "default"):
                    errors.append(f"{where} 含未知字段 {attr}")
            if key not in FILTER_SPECS:
                errors.append(f"{where} 不是内置滤镜：可选 {', '.join(FILTER_SPECS)}")
                continue
            title = _localized_text(field.get("title"), errors, f"{where}.title")
            minimum, maximum, step, default_value, unit = FILTER_SPECS[key]
            default = field.get("default", default_value)
            if not isinstance(default, (int, float)) or isinstance(default, bool):
                errors.append(f"{where}.default 必须是数字")
                continue
            if default < minimum or default > maximum:
                errors.append(f"{where}.default 必须在 {minimum} 到 {maximum} 之间")
                continue
            if title is None:
                continue
            result[key] = {
                "type": "filter",
                "title": title,
                "default": default,
                "min": minimum,
                "max": maximum,
                "step": step,
                "unit": unit,
            }
        else:
            errors.append(f"{where}.type 必须是 select 或 filter")
    return result


def _parse_animation_effect(raw: Any, errors: list[str], event: str) -> dict[str, Any] | None:
    """校验单个事件的 keyframes 与 animation，返回清洗后的效果。"""
    where = f"events.{event}"
    if not isinstance(raw, dict):
        errors.append(f"{where} 必须是对象")
        return None
    for attr in raw:
        if attr not in ("keyframes", "animation", "duration_ms"):
            errors.append(f"{where} 含未知字段 {attr}")
    keyframes = raw.get("keyframes")
    animation = raw.get("animation")
    if not isinstance(keyframes, str) or not keyframes.strip():
        errors.append(f"{where}.keyframes 缺失")
        return None
    if not isinstance(animation, str) or not animation.strip():
        errors.append(f"{where}.animation 缺失")
        return None
    keyframes = keyframes.strip()
    animation = animation.strip()
    if len(keyframes) > MAX_EVENT_KEYFRAMES_LEN:
        errors.append(f"{where}.keyframes 超过长度上限 {MAX_EVENT_KEYFRAMES_LEN} 字符")
        return None
    if len(animation) > MAX_EVENT_ANIMATION_LEN:
        errors.append(f"{where}.animation 超过长度上限 {MAX_EVENT_ANIMATION_LEN} 字符")
        return None
    # keyframes 结构：只允许一个顶层 @keyframes 块，块内只有标准帧选择器与属性声明。
    match = re.fullmatch(r"@keyframes\s+([a-zA-Z][a-zA-Z0-9_-]{0,39})\s*\{([\s\S]*)\}", keyframes)
    if not match:
        errors.append(f"{where}.keyframes 必须是单个 @keyframes 块，形式为 @keyframes name {{ ... }}")
        return None
    kf_name, body = match.group(1), match.group(2)
    if "@" in body:
        errors.append(f"{where}.keyframes 不允许嵌套 @ 规则")
        return None
    frames: list[tuple[str, str]] = []
    parts: list[str] = []
    position = 0
    for frame_match in FRAME_RE.finditer(body):
        frames.append((frame_match.group(1).strip(), frame_match.group(2)))
        parts.append(body[position:frame_match.start()])
        position = frame_match.end()
    parts.append(body[position:])
    if "".join(parts).strip():
        errors.append(f"{where}.keyframes 含无法解析的内容")
        return None
    if len(frames) < 2:
        errors.append(f"{where}.keyframes 至少需要两帧")
        return None
    declarations = 0
    for selector_raw, declaration_raw in frames:
        selectors = [s.strip() for s in selector_raw.split(",")]
        if not selectors or any(not SELECTOR_RE.match(s) for s in selectors):
            errors.append(f"{where}.keyframes 帧选择器只能是 from、to 或 0% 到 100%")
            return None
        for percent in [s for s in selectors if s.endswith("%")]:
            if int(percent[:-1]) > 100:
                errors.append(f"{where}.keyframes 百分比超过 100%")
                return None
        for statement in declaration_raw.split(";"):
            statement = statement.strip()
            if not statement:
                continue
            if ":" not in statement:
                errors.append(f"{where}.keyframes 声明缺少冒号：{statement[:40]}")
                return None
            prop, value = statement.split(":", 1)
            prop = prop.strip()
            value = value.strip()
            if prop not in ANIMATION_PROPS:
                errors.append(f"{where}.keyframes 不允许属性 {prop}")
                return None
            if "{" in value or "}" in value or ";" in value or "!" in value:
                errors.append(f"{where}.keyframes 属性 {prop} 的值含非法字符")
                return None
            # 动画值允许颜色引用与函数，复用通用 CSS 值校验的白名单。
            check_errors: list[str] = []
            if not _check_css_value(value, check_errors, f"{where}.keyframes {prop}", allow_bare_none=False):
                errors.extend(check_errors)
                return None
            if len(value) > 160:
                errors.append(f"{where}.keyframes 属性 {prop} 的值超过 160 字符")
                return None
            declarations += 1
    if declarations == 0:
        errors.append(f"{where}.keyframes 至少需要一条声明")
        return None
    if declarations > 40:
        errors.append(f"{where}.keyframes 声明超过 40 条")
        return None
    # animation：固定顺序 name duration timing [fill]，只允许一次播放。
    am = ANIMATION_RE.match(animation)
    if not am:
        errors.append(f"{where}.animation 必须是 name duration timing [fill] 形式，且只允许一次播放与白名单缓动")
        return None
    anim_name, amount, unit_name, _timing, _fill = am.groups()
    if anim_name != kf_name:
        errors.append(f"{where}.animation 的动画名必须与 keyframes 一致：{kf_name}")
        return None
    duration_ms = float(amount) * (1000.0 if unit_name == "s" else 1.0)
    if duration_ms < 200 or duration_ms > 800:
        errors.append(f"{where}.animation 的时长必须在 200 到 800 毫秒之间")
        return None
    declared_duration = raw.get("duration_ms")
    if declared_duration is not None:
        if not isinstance(declared_duration, (int, float)) or isinstance(declared_duration, bool):
            errors.append(f"{where}.duration_ms 必须是数字")
            return None
        if abs(float(declared_duration) - duration_ms) > 0.5:
            errors.append(f"{where}.duration_ms 必须与 animation 中的时长一致")
            return None
    return {"keyframes": keyframes, "animation": animation, "duration_ms": int(round(duration_ms))}


def parse_effect_payload(raw: Any) -> dict[str, Any]:
    """解析特效载荷。返回 events/runtime/config_schema/errors。"""
    errors: list[str] = []
    result: dict[str, Any] = {"events": {}, "runtime": "", "config_schema": {}, "errors": errors}
    if not isinstance(raw, dict):
        errors.append("effect.json 必须是 JSON 对象")
        return result
    for key in raw:
        if key not in ("events", "runtime", "config_schema", "schema_version"):
            errors.append(f"effect.json 含未知顶层字段 {key}")
    _check_schema_version(raw, errors, "effect.json")
    events_raw = raw.get("events")
    events: dict[str, Any] = {}
    if events_raw is not None:
        if not isinstance(events_raw, dict):
            errors.append("events 必须是对象")
        else:
            total = 0
            for event, effect_raw in events_raw.items():
                if event not in EFFECT_EVENTS:
                    errors.append(f"events 含未知事件 {event}")
                    continue
                effect = _parse_animation_effect(effect_raw, errors, event)
                if effect is not None:
                    events[event] = effect
                    total += len(effect["keyframes"])
            if total > MAX_EVENTS_TOTAL_LEN:
                errors.append(f"events.keyframes 总长度超过上限 {MAX_EVENTS_TOTAL_LEN} 字符")
                events = {}
    runtime = raw.get("runtime") or ""
    if runtime not in EFFECT_RUNTIMES:
        errors.append(f"runtime 不支持：{runtime}（可选 {', '.join(r for r in EFFECT_RUNTIMES if r) or '空'}）")
        runtime = ""
    schema = _parse_config_schema(raw.get("config_schema"), errors)
    if not events and not schema and not errors:
        errors.append("effect.json 至少提供 events 或 config_schema 之一")
    result["events"] = events
    result["runtime"] = runtime
    result["config_schema"] = schema
    return result


def parse_tool_key(raw: Any) -> str:
    """把 manifest 的 tool_key 清洗为已知工具标识；未知值返回空字符串。"""
    if not isinstance(raw, str):
        return ""
    value = raw.strip()
    if not TOOL_KEY_RE.match(value):
        return ""
    return value if value in TOOL_KEYS else ""

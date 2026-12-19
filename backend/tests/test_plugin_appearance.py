"""外观插件协议：样式、配色、特效载荷的校验，以及列表视图、偏好、互斥与导出。

纯函数用例覆盖协议边界；路由与商店用例使用临时插件目录，不触碰真实插件目录与真实数据。
内置样式用例校验对比度阈值：正文与背景不低于 4.5，高对比样式不低于 7，按钮文字与角色底色不低于 4.5。
"""
import io
import json
import shutil
import tempfile
import zipfile
from pathlib import Path


# ── 纯函数：样式 / 配色 / 特效 ──────────────────────────────────────────

def _style(**overrides) -> dict:
    base = {
        "tokens": {
            "light": {
                "canvas": "#F6F6F7", "surface": "#FFFFFF", "elevated": "#F1F1F2",
                "border": "#D4D4D8", "text_primary": "#111827",
                "text_secondary": "#4B5563", "text_muted": "#6B7280",
            },
            "dark": {
                "canvas": "#0E0E10", "surface": "#18181B", "elevated": "#232327",
                "border": "#34343A", "text_primary": "#F4F4F5",
                "text_secondary": "#A1A1AA", "text_muted": "#8B8B94",
            },
        },
    }
    base.update(overrides)
    return base


def _effect_event(extra: dict | None = None) -> dict:
    event = {
        "keyframes": "@keyframes soft-in { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }",
        "animation": "soft-in 280ms cubic-bezier(0.22, 1, 0.36, 1) both",
    }
    if extra:
        event.update(extra)
    return event


def test_style_payload_accepts_valid_and_normalizes():
    from app.utils.pure import appearance

    payload = _style(
        roles={"light": {"action_bg": "$primary-600", "action_ink": "#FFF", "focus_ring": "$text-primary"}},
        material={"light": {
            "bubble_face_bg": "$surface",
            "bubble_face_border": "1px solid $border",
            "bubble_face_shadow": "0 2px 10px -6px rgb(var(--tw-text-primary) / 0.18)",
            "bubble_self_bg": "linear-gradient(to bottom right, $primary-500, $bubble-glow)",
            "bubble_face_radius": "18px 18px 4px 18px",
            "bubble_self_radius": "0",
            "elev_md": "none",
        }},
        colors={"light": {"primary_500": "#B05F3B", "bubble": "#9A4E30"}},
        typography={
            "light": {
                "bubble_face_ink": "$text-primary", "bubble_self_ink": "#fff",
                "bubble_font_family": "serif", "bubble_font_size": 15,
                "bubble_font_weight": 500, "bubble_line_height": 1.7,
            },
            "dark": {"bubble_self_ink": "$bubble-ink"},
        },
    )
    parsed = appearance.parse_style_payload(payload)
    assert parsed["errors"] == [], parsed["errors"]
    assert parsed["tokens"]["light"]["canvas"] == "#f6f6f7"
    assert parsed["roles"]["light"] == {
        "action_bg": "$primary-600", "action_ink": "#ffffff", "focus_ring": "$text-primary",
    }
    assert parsed["material"]["light"]["bubble_face_bg"] == "$surface"
    assert parsed["material"]["light"]["elev_md"] == "none"
    assert parsed["material"]["light"]["bubble_self_bg"] == "linear-gradient(to bottom right, $primary-500, $bubble-glow)"
    assert parsed["material"]["light"]["bubble_face_radius"] == "18px 18px 4px 18px"
    assert parsed["material"]["light"]["bubble_self_radius"] == "0"
    assert parsed["typography"]["light"] == {
        "bubble_face_ink": "$text-primary", "bubble_self_ink": "#ffffff",
        "bubble_font_family": "serif", "bubble_font_size": 15,
        "bubble_font_weight": 500, "bubble_line_height": 1.7,
    }
    assert parsed["typography"]["dark"] == {"bubble_self_ink": "$bubble-ink"}
    assert parsed["colors"]["light"] == {"primary_500": "#b05f3b", "bubble": "#9a4e30"}


def test_style_payload_accepts_surfaces_and_shapes():
    from app.utils.pure import appearance

    payload = _style(
        surfaces={
            "light": {
                "sidebar": "$surface", "list_active_border": "transparent",
                "table_head": "#EDE9FE", "table_zebra": "#F3F0FF",
            },
            "dark": {"sidebar": "#111111", "list_active_ink": "#ddd"},
        },
        shapes={"control_radius": "8px", "card_radius": "0", "dialog_radius": "16px 16px 0 0"},
    )
    parsed = appearance.parse_style_payload(payload)
    assert parsed["errors"] == [], parsed["errors"]
    assert parsed["surfaces"]["light"] == {
        "sidebar": "$surface", "list_active_border": "transparent",
        "table_head": "#ede9fe", "table_zebra": "#f3f0ff",
    }
    assert parsed["surfaces"]["dark"] == {"sidebar": "#111111", "list_active_ink": "#dddddd"}
    assert parsed["shapes"] == {
        "control_radius": "8px", "card_radius": "0", "dialog_radius": "16px 16px 0 0",
    }

    bad_cases = [
        ({"surfaces": {"light": {"nope": "#111111"}}}, "surfaces.light 含未知字段 nope"),
        ({"surfaces": {"light": {"sidebar": "blue"}}}, "必须是 $key、#RRGGBB 或 transparent"),
        ({"surfaces": {"light": []}}, "surfaces.light 必须是对象"),
        ({"surfaces": "x"}, "surfaces 必须是对象"),
        ({"shapes": {"nope": "8px"}}, "shapes 含未知字段 nope"),
        ({"shapes": {"card_radius": "8"}}, "圆角值不合法"),
        ({"shapes": "x"}, "shapes 必须是对象"),
    ]
    for overrides, expected in bad_cases:
        failed = appearance.parse_style_payload(_style(**overrides))
        assert any(expected in error for error in failed["errors"]), (overrides, failed["errors"])


def test_style_payload_accepts_scrollbar_lists_and_pages():
    from app.utils.pure import appearance

    payload = _style(
        scrollbar={
            "light": {
                "thumb": "#abc", "thumb_hover": "#ddd",
                "track": "$surface", "width": "6px", "thumb_radius": 3,
            },
            "dark": {"thumb": "#123456", "thumb_hover": "#444444", "width": 8, "track": "transparent"},
        },
        lists={
            "light": {
                "row_padding_x": "16px", "row_padding_y": 12,
                "divider": "$border", "active_bar_width": "0",
            },
            "dark": {"divider": "transparent", "active_bar_width": 3},
        },
        pages={
            "chat": {
                "light": {
                    "canvas": "#F5F0E6", "surface": "#FFFCF5",
                    "sidebar": "#EFE7D8", "chatlist": "#F8F3EA",
                },
                "dark": {"canvas": "#171310", "sidebar": "$surface"},
            },
            "settings": {"light": {"list_hover": "transparent"}},
        },
    )
    parsed = appearance.parse_style_payload(payload)
    assert parsed["errors"] == [], parsed["errors"]
    assert parsed["scrollbar"]["light"] == {
        "thumb": "#aabbcc", "thumb_hover": "#dddddd",
        "track": "$surface", "width": "6px", "thumb_radius": "3px",
    }
    assert parsed["scrollbar"]["dark"] == {
        "thumb": "#123456", "thumb_hover": "#444444", "track": "transparent", "width": "8px",
    }
    assert parsed["lists"]["light"] == {
        "row_padding_x": "16px", "row_padding_y": "12px",
        "divider": "$border", "active_bar_width": "0",
    }
    assert parsed["lists"]["dark"] == {"divider": "transparent", "active_bar_width": "3px"}
    assert parsed["pages"]["chat"]["light"] == {
        "canvas": "#f5f0e6", "surface": "#fffcf5",
        "sidebar": "#efe7d8", "chatlist": "#f8f3ea",
    }
    assert parsed["pages"]["chat"]["dark"] == {"canvas": "#171310", "sidebar": "$surface"}
    assert parsed["pages"]["settings"]["light"] == {"list_hover": "transparent"}

    bad_cases = [
        ({"scrollbar": {"light": {"thumb": "$primary-500"}}}, "必须是 #RRGGBB"),
        ({"scrollbar": {"light": {"thumb": "transparent"}}}, "必须是 #RRGGBB"),
        ({"scrollbar": {"light": {"thumb_hover": "blue"}}}, "必须是 #RRGGBB"),
        ({"scrollbar": {"light": {"track": "blue"}}}, "必须是 $key、#RRGGBB 或 transparent"),
        ({"scrollbar": {"light": {"width": "1px"}}}, "必须在 2px 到 16px 之间"),
        ({"scrollbar": {"light": {"thumb_radius": "20px"}}}, "必须在 0px 到 16px 之间"),
        ({"scrollbar": {"light": {"width": "6"}}}, "必须是 0 或数字加 px"),
        ({"scrollbar": {"light": {"nope": "1px"}}}, "scrollbar.light 含未知字段 nope"),
        ({"scrollbar": {"light": []}}, "scrollbar.light 必须是对象"),
        ({"scrollbar": "x"}, "scrollbar 必须是对象"),
        ({"lists": {"light": {"row_padding_x": "40px"}}}, "必须在 0px 到 32px 之间"),
        ({"lists": {"light": {"active_bar_width": "9px"}}}, "必须在 0px 到 8px 之间"),
        ({"lists": {"light": {"divider": "blue"}}}, "必须是 $key、#RRGGBB 或 transparent"),
        ({"lists": {"dark": {"nope": "0"}}}, "lists.dark 含未知字段 nope"),
        ({"lists": "x"}, "lists 必须是对象"),
        ({"pages": {"unknown": {"light": {"canvas": "#FFFFFF"}}}}, "pages 含未知页面 unknown"),
        ({"pages": {"chat": {"light": {"canvas": "$primary-500"}}}}, "必须是 #RRGGBB"),
        ({"pages": {"chat": {"light": {"table_head": "#FFFFFF"}}}}, "含未知字段 table_head"),
        ({"pages": {"chat": {"light": {"nope": "#FFFFFF"}}}}, "含未知字段 nope"),
        ({"pages": {"chat": {"light": []}}}, "pages.chat.light 必须是对象"),
        ({"pages": {"chat": {"other": {}}}}, "pages.chat 含未知字段 other"),
        ({"pages": "x"}, "pages 必须是对象"),
    ]
    for overrides, expected in bad_cases:
        failed = appearance.parse_style_payload(_style(**overrides))
        assert any(expected in error for error in failed["errors"]), (overrides, failed["errors"])


def test_page_fields_are_subsets_of_theme_fields():
    from app.utils.pure import appearance

    assert appearance.PAGE_TOKEN_KEYS == appearance.STRUCT_KEYS
    assert set(appearance.PAGE_SURFACE_KEYS) <= set(appearance.SURFACE_KEYS)
    assert "table_head" not in appearance.PAGE_SURFACE_KEYS


def test_style_payload_defaults_include_scrollbar_lists_and_pages():
    from app.utils.pure import appearance

    parsed = appearance.parse_style_payload(_style())
    assert parsed["scrollbar"] == {"light": {}, "dark": {}}
    assert parsed["lists"] == {"light": {}, "dark": {}}
    assert parsed["pages"] == {}


def test_theme_css_cache_tracks_file_changes(tmp_path):
    """主题样式缓存按 theme.css 的文件戳复用；修改文件后重新校验，显式失效后清空。"""
    import os

    from app.services.plugin import catalog

    directory = tmp_path / "skin-css"
    directory.mkdir()
    css_file = directory / "theme.css"
    css_file.write_text(".top-bar { box-shadow: none; }", encoding="utf-8")
    manifest = {"id": "skin-css", "category": "skin", "css": "theme.css", "_dir": str(directory)}
    try:
        catalog.invalidate_caches()
        first = catalog.get_theme_css(manifest)
        assert first["errors"] == [] and first["hash"]
        assert "[data-theme] .top-bar" in first["css"]

        css_file.write_text(".top-bar { box-shadow: none; } .x { color: red; }", encoding="utf-8")
        before = css_file.stat()
        os.utime(css_file, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000))
        second = catalog.get_theme_css(manifest)
        assert second["hash"] and second["hash"] != first["hash"]
        assert "[data-theme] .x" in second["css"]

        css_file.write_text(".x { background: url(x); }", encoding="utf-8")
        before = css_file.stat()
        os.utime(css_file, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000))
        third = catalog.get_theme_css(manifest)
        assert third["hash"] == "" and third["css"] == "" and third["errors"]
    finally:
        catalog.invalidate_caches()


def test_style_payload_reports_invalid_fields():
    from app.utils.pure import appearance

    cases = [
        ({"tokens": _style()["tokens"] | {"light": {"canvas": "#fff"}}}, "缺少 surface"),
        (_style(tokens={"light": {}, "dark": {}}), "tokens.light 缺少 canvas"),
        (_style(unknown=1), "未知顶层字段 unknown"),
        (_style(tokens={"light": {**_style()["tokens"]["light"], "canvas": "#zzzzzz"}, "dark": _style()["tokens"]["dark"]}), "#RRGGBB"),
        (_style(roles={"light": {"action_bg": "$primary-999"}}), "未知颜色 $primary-999"),
        (_style(roles={"light": {"bogus": "#fff"}}), "未知字段 bogus"),
        (_style(material={"light": {"bubble_face_bg": "url(https://example.com/a.png)"}}), "url("),
        (_style(material={"light": {"bubble_face_shadow": "var(--evil)"}}), "--tw-"),
        (_style(material={"light": {"elev_sm": "0 0 0 red; } body { display: none;"}}), "不允许的字符"),
        (_style(colors={"light": {"primary_999": "#123456"}}), "未知颜色组 primary_999"),
        (_style(colors={"light": {"primary_500": "rgb(1,2,3)"}}), "#RRGGBB"),
        (_style(material={"light": {"bubble_face_radius": "18"}}), "圆角值不合法"),
        (_style(material={"light": {"bubble_face_radius": "1px 2px 3px 4px 5px"}}), "1 到 4 个圆角长度"),
        (_style(material={"light": {"bubble_self_radius": "9999px"}}), "不能超过 999px"),
        (_style(material={"light": {"bubble_self_radius": "$surface"}}), "圆角值不合法"),
        (_style(typography={"light": {"bubble_font_family": "comic"}}), "inherit、sans、serif、mono、rounded 之一"),
        (_style(typography={"light": {"bubble_font_size": 40}}), "11 到 24 之间"),
        (_style(typography={"light": {"bubble_font_weight": 450}}), "300、400、500、600、700、800 之一"),
        (_style(typography={"light": {"bubble_line_height": 3}}), "1.2 到 2.2 之间"),
        (_style(typography={"light": {"bubble_face_ink": "$nope"}}), "未知颜色 $nope"),
        (_style(typography={"light": {"font_style": "italic"}}), "含未知字段 font_style"),
        (_style(typography={"dark": "x"}), "typography.dark 必须是对象"),
    ]
    for payload, expected in cases:
        parsed = appearance.parse_style_payload(payload)
        assert any(expected in message for message in parsed["errors"]), (expected, parsed["errors"])


def test_payloads_check_schema_version():
    from app.utils.pure import appearance

    valid = [
        (appearance.parse_style_payload, _style(schema_version=1)),
        (appearance.parse_palette_payload, {"light": {"primary_500": "#112233"}, "schema_version": 1}),
        (appearance.parse_effect_payload, {"events": {"message:appear": _effect_event()}, "schema_version": 1}),
    ]
    for parser, payload in valid:
        assert parser(payload)["errors"] == []

    invalid = [
        (appearance.parse_style_payload, _style(schema_version=2)),
        (appearance.parse_palette_payload, {"light": {"primary_500": "#112233"}, "schema_version": "1"}),
        (appearance.parse_effect_payload, {"events": {"message:appear": _effect_event()}, "schema_version": True}),
        (appearance.parse_palette_payload, {"light": {"primary_500": "#112233"}, "schema_version": 1.0}),
    ]
    for parser, payload in invalid:
        errors = parser(payload)["errors"]
        assert any("schema_version 只支持 1" in error for error in errors), errors


def test_palette_payload_checks_color_groups():
    from app.utils.pure import appearance

    parsed = appearance.parse_palette_payload({
        "light": {"primary_500": "#123456", "bubble": "#ABCDEF"},
        "dark": {"accent_700": "#111"},
    })
    assert parsed["errors"] == [], parsed["errors"]
    assert parsed["light"] == {"primary_500": "#123456", "bubble": "#abcdef"}
    assert parsed["dark"] == {"accent_700": "#111111"}

    empty = appearance.parse_palette_payload({})
    assert any("至少提供一个颜色组" in e for e in empty["errors"])
    unknown = appearance.parse_palette_payload({"light": {"primary_999": "#123456"}})
    assert any("未知颜色组" in e for e in unknown["errors"])
    extra = appearance.parse_palette_payload({"light": {"bubble": "#123456"}, "extra": {}})
    assert any("未知顶层字段" in e for e in extra["errors"])
    bad_theme = appearance.parse_palette_payload({"light": []})
    assert any("palette.light 必须是对象" in e for e in bad_theme["errors"])


def test_effect_payload_accepts_events_and_config_schema():
    from app.utils.pure import appearance

    parsed = appearance.parse_effect_payload({
        "events": {
            "message:appear": _effect_event(),
            "message:mention": _effect_event({
                "keyframes": "@keyframes pulse { 0% { box-shadow: 0 0 0 0 rgb(var(--tw-primary-500) / 0); } 40% { box-shadow: 0 0 0 3px rgb(var(--tw-primary-500) / 0.35); } 100% { box-shadow: 0 0 0 0 rgb(var(--tw-primary-500) / 0); } }",
                "animation": "pulse 0.6s ease-out both",
            }),
        },
        "runtime": "css-filters",
        "config_schema": {
            "scope": {
                "type": "select",
                "title": {"zh": "范围", "en": "Scope", "ja": "適用範囲"},
                "default": "ui",
                "options": [
                    {"value": "ui", "label": {"zh": "界面", "en": "Interface", "ja": "画面"}},
                    {"value": "all", "label": {"zh": "全部", "en": "All", "ja": "すべて"}},
                ],
            },
            "blur": {"type": "filter", "title": "模糊"},
            "hue-rotate": {"type": "filter", "title": {"zh": "色相", "en": "Hue", "ja": "色相"}, "default": 4},
        },
    })
    assert parsed["errors"] == [], parsed["errors"]
    assert list(parsed["events"]) == ["message:appear", "message:mention"]
    assert parsed["events"]["message:mention"]["duration_ms"] == 600
    assert parsed["runtime"] == "css-filters"
    assert parsed["config_schema"]["blur"]["max"] == 20
    assert parsed["config_schema"]["hue-rotate"]["default"] == 4


def test_effect_payload_rejects_unsafe_or_invalid_content():
    from app.utils.pure import appearance

    def errors_for(effect: dict) -> list[str]:
        return appearance.parse_effect_payload(effect)["errors"]

    bad_events = [
        ({"keyframes": "@keyframes soft-in { from { background: url(https://example.com/a.png); } to { opacity: 1; } }", "animation": "soft-in 280ms ease-out both"}, "url("),
        ({"keyframes": "@keyframes soft-in { from { content: 'x'; } to { opacity: 1; } }", "animation": "soft-in 280ms ease-out both"}, "不允许属性 content"),
        ({"keyframes": "@keyframes soft-in { from { transform: wobble(90deg); } to { transform: none; } }", "animation": "soft-in 280ms ease-out both"}, "使用了不允许的函数 wobble"),
        ({"keyframes": "@keyframes soft-in { from { opacity: 0; } }", "animation": "soft-in 280ms ease-out both"}, "至少需要两帧"),
        ({"keyframes": "@keyframes soft-in { from { opacity 0; } to { opacity: 1; } }", "animation": "soft-in 280ms ease-out both"}, "缺少冒号"),
        ({"keyframes": "@keyframes soft-in { from { opacity: 0; } to { opacity: 1; } }", "animation": "other 280ms ease-out both"}, "动画名必须与 keyframes 一致"),
        ({"keyframes": "@keyframes soft-in { from { opacity: 0; } to { opacity: 1; } }", "animation": "soft-in 1200ms ease-out both"}, "200 到 800 毫秒"),
        ({"keyframes": "@keyframes soft-in { from { opacity: 0; } to { opacity: 1; } }", "animation": "soft-in 280ms ease-out infinite"}, "name duration timing"),
        ({"keyframes": "@keyframes soft-in { from { opacity: 0; } to { opacity: 1; } }", "animation": "soft-in 280ms ease-out both", "duration_ms": 300}, "duration_ms 必须与 animation"),
        ({"keyframes": "@keyframes soft-in { from { box-shadow: 0 0 0 4px var(--evil); } to { opacity: 1; } }", "animation": "soft-in 280ms ease-out both"}, "--tw-"),
        ({"keyframes": "@keyframes soft-in { from { opacity: 0; } to { opacity: 1; } } @keyframes x { from { opacity: 0; } to { opacity: 1; } }", "animation": "soft-in 280ms ease-out both"}, "不允许嵌套 @ 规则"),
    ]
    for event, expected in bad_events:
        errors = errors_for({"events": {"message:appear": event}})
        assert any(expected in message for message in errors), (expected, errors)

    assert any("未知事件" in e for e in errors_for({"events": {"message:explode": _effect_event()}}))
    assert any("runtime 不支持" in e for e in errors_for({"runtime": "python"}))
    assert any("至少提供 events 或 config_schema" in e for e in errors_for({}))
    assert any("未知顶层字段" in e for e in errors_for({"events": {"message:appear": _effect_event()}, "script": 1}))

    bad_schema = [
        ({"mode": {"type": "select", "options": [], "title": "模式"}}, "options 必须是非空数组"),
        ({"mode": {"type": "select", "title": "模式", "default": "x", "options": [{"value": "a", "label": "A"}]}}, "default 必须是 options 中的 value"),
        ({"mode": {"type": "select", "title": {"zh": "模式"}, "options": [{"value": "a", "label": "A"}]}}, "title.en 缺失"),
        ({"unknown": {"type": "filter", "title": "滤镜"}}, "不是内置滤镜"),
        ({"blur": {"type": "filter", "title": "模糊", "default": 99}}, "default 必须在 0 到 20 之间"),
        ({"blur": {"type": "toggle", "title": "模糊"}}, "type 必须是 select 或 filter"),
        ({"BadKey": {"type": "filter", "title": "模糊"}}, "字段名不合法"),
    ]
    for schema, expected in bad_schema:
        errors = errors_for({"config_schema": schema})
        assert any(expected in message for message in errors), (expected, errors)


def test_tool_key_parser():
    from app.utils.pure import appearance

    assert appearance.parse_tool_key("palette-studio") == "palette-studio"
    assert appearance.parse_tool_key("appearance-studio") == "appearance-studio"
    assert appearance.parse_tool_key("evil-tool") == ""
    assert appearance.parse_tool_key(None) == ""


# ── 内置插件与对比度 ───────────────────────────────────────────────────

def _builtin_root() -> Path:
    import app.services.plugin.catalog as catalog

    return catalog.BACKEND_ROOT / "plugins"


def _hex_lum(value: str) -> float:
    raw = value.lstrip("#")
    channels = [int(raw[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(foreground: str, background: str) -> float:
    first, second = sorted((_hex_lum(foreground), _hex_lum(background)), reverse=True)
    return (first + 0.05) / (second + 0.05)


# 核心默认色组中角色引用的键：取自 frontend/src/index.css 的 :root 与 .dark。
_CORE_COLORS = {
    "light": {
        "primary_300": "#C4B5FD", "primary_400": "#6D28D9", "primary_500": "#8B5CF6",
        "primary_600": "#6D28D9", "primary_700": "#5B21B6",
        "rose_500": "#E84A69", "rose_600": "#BE123C", "rose_700": "#9F1239", "rose_800": "#881337",
        "mint_500": "#34D399", "mint_600": "#047857", "mint_700": "#065F46", "mint_800": "#064E3B",
        "accent_400": "#FBBF24", "accent_500": "#B45309", "accent_600": "#B45309", "accent_700": "#92400E",
        "bubble": "#8B5CF6", "bubble_ink": "#FFFFFF", "bubble_glow": "#A78BFA",
    },
    "dark": {
        "primary_300": "#C4B5FD", "primary_400": "#A78BFA", "primary_500": "#8B5CF6",
        "primary_600": "#7C3AED", "primary_700": "#6D28D9",
        "rose_500": "#E84A69", "rose_600": "#D63655", "rose_700": "#B22C46", "rose_800": "#8C2236",
        "mint_500": "#10B981", "mint_600": "#059669", "mint_700": "#047857", "mint_800": "#065F46",
        "accent_400": "#FBBF24", "accent_500": "#F59E0B", "accent_600": "#D97706", "accent_700": "#B45309",
        "bubble": "#4C2E82", "bubble_ink": "#FFFFFF", "bubble_glow": "#A78BFA",
    },
}


def test_builtin_appearance_plugins_are_valid_and_complete():
    from app.services.plugin import catalog
    from app.utils.pure import appearance, theme_css

    root = _builtin_root()
    styles, palettes, effects, tools = {}, {}, {}, {}
    themed: set[str] = set()
    for manifest_file in sorted(root.glob("*/plugin.json")):
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        directory = manifest_file.parent
        category = manifest.get("category")
        if category == "skin":
            payload = json.loads((directory / "style.json").read_text(encoding="utf-8"))
            parsed = appearance.parse_style_payload(payload)
            assert parsed["errors"] == [], (manifest["id"], parsed["errors"])
            styles[manifest["id"]] = parsed
            if parsed["art"]["light"] or parsed["art"]["dark"]:
                art_manifest = {"category": "skin", "_dir": str(directory)}
                assets, art_errors = catalog.get_theme_art_assets(art_manifest, parsed["art"])
                assert art_errors == [], (manifest["id"], art_errors)
                for mode in ("light", "dark"):
                    assert set(assets[mode]) == set(parsed["art"][mode]), (manifest["id"], mode)
                    for item in assets[mode].values():
                        assert item["bytes"] > 0 and len(item["hash"]) == 16
            css_name = manifest.get("css")
            if css_name:
                css_file = directory / css_name
                assert css_file.is_file(), (manifest["id"], css_name)
                scoped, css_errors = theme_css.validate_theme_css(css_file.read_text(encoding="utf-8"))
                assert css_errors == [], (manifest["id"], css_errors)
                assert "[data-theme]" in scoped
                themed.add(manifest["id"])
        elif category == "palette":
            payload = json.loads((directory / "palette.json").read_text(encoding="utf-8"))
            parsed = appearance.parse_palette_payload(payload)
            assert parsed["errors"] == [], (manifest["id"], parsed["errors"])
            palettes[manifest["id"]] = parsed
        elif category == "effect":
            payload = json.loads((directory / "effect.json").read_text(encoding="utf-8"))
            parsed = appearance.parse_effect_payload(payload)
            assert parsed["errors"] == [], (manifest["id"], parsed["errors"])
            effects[manifest["id"]] = parsed
        elif category == "tool":
            assert appearance.parse_tool_key(manifest.get("tool_key")), manifest["id"]
            tools[manifest["id"]] = manifest["tool_key"]

    assert {
        "skin-minimal", "skin-contrast", "skin-paper", "skin-ink",
        "skin-sakura", "skin-grove", "skin-tide", "skin-nebula", "skin-letterpress", "skin-terminal",
    } <= set(styles)
    assert {
        "palette-clay", "palette-indigo", "palette-berry", "palette-moss", "palette-tide", "palette-violet",
    } <= set(palettes)
    assert {"effect-motion", "effect-magic-vision", "effect-spring"} <= set(effects)
    assert set(tools.values()) == {"palette-studio", "appearance-studio"}
    assert "skin-terminal" in themed
    ink_art = styles["skin-ink"]["art"]
    assert set(ink_art["light"]) == set(ink_art["dark"]) == {
        "scene",
    }
    assert set(effects["effect-motion"]["events"]) == set(appearance.EFFECT_EVENTS)
    assert effects["effect-magic-vision"]["runtime"] == "css-filters"
    assert len(effects["effect-magic-vision"]["config_schema"]) == 11


def test_style_payload_rejects_non_finite_and_out_of_range_numbers():
    from app.utils.pure import appearance

    cases = [
        ({"bubble_font_size": float("nan")}, "必须是数字"),
        ({"bubble_font_size": float("inf")}, "必须是数字"),
        ({"bubble_font_size": -float("inf")}, "必须是数字"),
        ({"bubble_line_height": float("nan")}, "必须是数字"),
        ({"bubble_font_weight": float("nan")}, "300、400、500、600、700、800 之一"),
        ({"bubble_font_weight": float("inf")}, "300、400、500、600、700、800 之一"),
        ({"bubble_font_weight": "500"}, "300、400、500、600、700、800 之一"),
        ({"bubble_font_size": 10.9}, "11 到 24 之间"),
        ({"bubble_font_size": 24.1}, "11 到 24 之间"),
        ({"bubble_line_height": 1.19}, "1.2 到 2.2 之间"),
        ({"bubble_line_height": 2.21}, "1.2 到 2.2 之间"),
    ]
    for field, expected in cases:
        parsed = appearance.parse_style_payload(_style(typography={"light": field}))
        assert parsed["errors"], (field, "必须进入问题列表")
        assert any(expected in error for error in parsed["errors"]), (field, parsed["errors"])


def test_typography_and_radius_accept_boundaries_and_normalize():
    from app.utils.pure import appearance

    parsed = appearance.parse_style_payload(_style(
        material={"light": {
            "bubble_face_radius": "999px", "bubble_self_radius": "62rem 50% 0 1em",
            "bubble_face_bg": "none", "bubble_face_border": "none", "bubble_face_shadow": "none",
        }},
        typography={"light": {
            "bubble_font_family": "mono", "bubble_font_size": 11.0,
            "bubble_font_weight": 300, "bubble_line_height": 1.2,
            "bubble_face_ink": "$bubble-ink", "bubble_self_ink": "#FFF",
        }, "dark": {"bubble_font_family": "rounded", "bubble_font_size": 24, "bubble_line_height": 2.2}},
    ))
    assert parsed["errors"] == []
    assert parsed["material"]["light"]["bubble_face_radius"] == "999px"
    assert parsed["material"]["light"]["bubble_self_radius"] == "62rem 50% 0 1em"
    assert parsed["material"]["light"]["bubble_face_bg"] == "none"
    assert parsed["typography"]["light"] == {
        "bubble_font_family": "mono", "bubble_font_size": 11,
        "bubble_font_weight": 300, "bubble_line_height": 1.2,
        "bubble_face_ink": "$bubble-ink", "bubble_self_ink": "#ffffff",
    }
    assert isinstance(parsed["typography"]["light"]["bubble_font_size"], int)
    assert parsed["typography"]["dark"] == {
        "bubble_font_family": "rounded", "bubble_font_size": 24, "bubble_line_height": 2.2,
    }
    for bad_radius, expected in (("63rem", "62rem"), ("50.1%", "50%"), ("62.1em", "62em")):
        failed = appearance.parse_style_payload(_style(material={"light": {"bubble_face_radius": bad_radius}}))
        assert any(expected in error for error in failed["errors"]), (bad_radius, failed["errors"])


def test_builtin_styles_meet_contrast_thresholds():
    from app.utils.pure import appearance

    root = _builtin_root()
    for manifest_file in sorted(root.glob("*/plugin.json")):
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        if manifest.get("category") != "skin":
            continue
        payload = json.loads((manifest_file.parent / "style.json").read_text(encoding="utf-8"))
        parsed = appearance.parse_style_payload(payload)
        is_high = manifest["id"] == "skin-contrast"
        text_threshold = 7.0 if is_high else 4.5
        for mode in ("light", "dark"):
            tokens = parsed["tokens"][mode]
            colors = {**_CORE_COLORS[mode], **parsed["colors"][mode]}
            surfaces = (tokens["surface"], tokens["canvas"], tokens["elevated"]) if is_high else (tokens["surface"], tokens["canvas"])

            def resolve(value: str) -> str:
                if value.startswith("$"):
                    key = value[1:].replace("-", "_")
                    return tokens.get(key) or colors[key]
                return value

            for key in ("text_primary", "text_secondary", "text_muted"):
                for background in surfaces:
                    ratio = _contrast(tokens[key], background)
                    assert ratio >= text_threshold, (manifest["id"], mode, key, background, round(ratio, 2))
            if is_high:
                for background in (tokens["surface"], tokens["canvas"]):
                    assert _contrast(tokens["border"], background) >= 3.0, (manifest["id"], mode, "border")

            for mode_roles in (parsed["roles"][mode],):
                for family in ("action", "danger", "success", "accent"):
                    background = resolve(mode_roles[family + "_bg"])
                    ink = resolve(mode_roles[family + "_ink"])
                    ratio = _contrast(ink, background)
                    assert ratio >= 4.5, (manifest["id"], mode, family, background, ink, round(ratio, 2))
                    hover = resolve(mode_roles[family + "_hover"])
                    assert _contrast(ink, hover) >= 4.5, (manifest["id"], mode, family + "_hover", round(_contrast(ink, hover), 2))
                focus = resolve(mode_roles["focus_ring"])
                assert _contrast(focus, tokens["surface"]) >= 3.0, (manifest["id"], mode, "focus_ring")

            if is_high:
                for color_key in ("primary_500", "rose_500", "mint_500"):
                    color_hex = parsed["colors"][mode].get(color_key)
                    if color_hex:
                        ratio = _contrast("#FFFFFF", color_hex)
                        assert ratio >= 4.5, (manifest["id"], mode, color_key, round(ratio, 2))

            material = parsed["material"][mode]
            self_bg = material.get("bubble_self_bg", "")
            if self_bg.startswith("$"):
                self_hex = colors[self_bg[1:].replace("-", "_")]
                ink = colors.get("bubble_ink", "#FFFFFF")
                ratio = _contrast(ink, self_hex)
                assert ratio >= 4.5, (manifest["id"], mode, "bubble_self_bg", round(ratio, 2))


def test_builtin_styles_declare_bubble_shape_typography_and_ink_contrast():
    """内置样式必须写全气泡圆角与排版，并保证气泡正文字色对实际背景达到阈值。"""
    import re

    from app.utils.pure import appearance

    def refs(value: str) -> list[str]:
        found = re.findall(r"\$([a-z0-9_-]+)", value)
        found += re.findall(r"var\(--tw-([a-z0-9-]+)\)", value)
        found += re.findall(r"#[0-9a-fA-F]{6}", value)
        return list(dict.fromkeys(found))

    def resolve(value: str, tokens: dict[str, str], colors: dict[str, str]) -> str:
        text = value.strip()
        key = text[1:] if text.startswith("$") else text
        if key.startswith("#"):
            return key.lower()
        key = key.replace("-", "_")
        return tokens.get(key) or colors[key]

    def background_colors(value: str, tokens: dict[str, str], colors: dict[str, str]) -> list[str]:
        return [resolve(ref, tokens, colors) for ref in refs(value)]

    root = _builtin_root()
    for manifest_file in sorted(root.glob("*/plugin.json")):
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        if manifest.get("category") != "skin":
            continue
        payload = json.loads((manifest_file.parent / "style.json").read_text(encoding="utf-8"))
        parsed = appearance.parse_style_payload(payload)
        is_high = manifest["id"] == "skin-contrast"
        ink_threshold = 7.0 if is_high else 4.5
        for mode in ("light", "dark"):
            tokens = parsed["tokens"][mode]
            colors = {**_CORE_COLORS[mode], **parsed["colors"][mode]}
            material = parsed["material"][mode]
            for key in ("bubble_face_radius", "bubble_self_radius"):
                assert material.get(key), (manifest["id"], mode, key)
            typography = parsed["typography"][mode]
            assert set(appearance.TYPOGRAPHY_KEYS) <= set(typography), (manifest["id"], mode, typography)
            face_bg = background_colors(material["bubble_face_bg"], tokens, colors)
            self_bg = background_colors(material["bubble_self_bg"], tokens, colors)
            assert face_bg and self_bg, (manifest["id"], mode, "气泡背景缺少可解析的颜色引用")
            face_ink = resolve(typography["bubble_face_ink"], tokens, colors)
            self_ink = resolve(typography["bubble_self_ink"], tokens, colors)
            for background in face_bg:
                ratio = _contrast(face_ink, background)
                assert ratio >= ink_threshold, (
                    manifest["id"], mode, "bubble_face_ink", face_ink, background, round(ratio, 2),
                )
            for background in self_bg:
                ratio = _contrast(self_ink, background)
                assert ratio >= ink_threshold, (
                    manifest["id"], mode, "bubble_self_ink", self_ink, background, round(ratio, 2),
                )


def test_appearance_payload_cache_reuses_parse_and_tracks_file_changes(tmp_path):
    """载荷缓存按 entry 文件戳复用；返回副本，文件变更后重新解析，显式失效能清空。"""
    import os

    from app.services.plugin import catalog

    directory = tmp_path / "skin-cache"
    directory.mkdir()
    payload = _style()
    payload_file = directory / "style.json"
    payload_file.write_text(json.dumps(payload), encoding="utf-8")
    manifest = {"id": "skin-cache", "category": "skin", "entry": "style.json", "_dir": str(directory)}
    original_load = catalog.load_entry_payload
    calls = {"count": 0}

    def counting_load(item):
        calls["count"] += 1
        return original_load(item)

    try:
        catalog.load_entry_payload = counting_load
        catalog.invalidate_caches()
        first = catalog.get_style_payload(manifest)
        assert first["errors"] == []
        assert calls["count"] == 1
        first["tokens"]["light"]["canvas"] = "#000000"
        second = catalog.get_style_payload(manifest)
        assert second["tokens"]["light"]["canvas"] == "#f6f6f7"
        assert calls["count"] == 1

        payload["tokens"]["light"]["canvas"] = "#111111"
        payload_file.write_text(json.dumps(payload), encoding="utf-8")
        before = payload_file.stat()
        os.utime(payload_file, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000))
        third = catalog.get_style_payload(manifest)
        assert third["tokens"]["light"]["canvas"] == "#111111"
        assert calls["count"] == 2

        catalog.invalidate_caches()
        fourth = catalog.get_style_payload(manifest)
        assert fourth["tokens"]["light"]["canvas"] == "#111111"
        assert calls["count"] == 3
    finally:
        catalog.load_entry_payload = original_load
        catalog.invalidate_caches()


# ── 路由与商店行为 ─────────────────────────────────────────────────────

class _Sandbox:
    """把插件扫描根与安装包仓库换到临时目录，测试结束恢复。"""

    def __enter__(self):
        from app.services.plugin import catalog, store

        self.root = Path(tempfile.mkdtemp(prefix="appearance-"))
        self.catalog, self.store = catalog, store
        self.old = (catalog.BUILTIN_PLUGIN_DIR, catalog.USER_PLUGIN_DIR, store.PACKAGE_DIR)
        catalog.BUILTIN_PLUGIN_DIR = self.root / "builtin"
        catalog.USER_PLUGIN_DIR = self.root / "plugins"
        store.PACKAGE_DIR = self.root / "packages"
        (self.root / "builtin").mkdir()
        (self.root / "plugins").mkdir()
        (self.root / "packages").mkdir()
        catalog.invalidate_caches()
        return self

    def add(self, plugin_id: str, manifest: dict, files: dict | None = None) -> Path:
        directory = self.catalog.BUILTIN_PLUGIN_DIR / plugin_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "plugin.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        for name, data in (files or {}).items():
            target = directory / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(data, bytes):
                target.write_bytes(data)
            elif isinstance(data, str):
                target.write_text(data, encoding="utf-8")
            else:
                target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.catalog.invalidate_caches()
        return directory

    def __exit__(self, *exc):
        self.catalog.BUILTIN_PLUGIN_DIR, self.catalog.USER_PLUGIN_DIR, self.store.PACKAGE_DIR = self.old
        self.catalog.invalidate_caches()
        shutil.rmtree(self.root, ignore_errors=True)
        return False


def _zip(files: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            if isinstance(data, (str, bytes)):
                archive.writestr(name, data)
            else:
                archive.writestr(name, json.dumps(data, ensure_ascii=False))
    return buffer.getvalue()


async def test_appearance_list_defaults_validate_and_exclusivity(migrated_db):
    from fastapi import HTTPException
    from app.database import async_session
    from app.routers import plugins as router
    from app.services.plugin import catalog

    with _Sandbox() as box:
        box.add("skin-demo-a", {"id": "skin-demo-a", "name": "样式 A", "category": "skin", "version": "1.0.0", "author": "test"}, {"style.json": _style()})
        box.add("skin-demo-b", {"id": "skin-demo-b", "name": "样式 B", "category": "skin", "version": "1.0.0", "author": "test"}, {"style.json": _style()})
        box.add("skin-themed", {"id": "skin-themed", "name": "主题演示", "category": "skin", "version": "1.0.0", "author": "test", "css": "theme.css"}, {
            "style.json": _style(),
            "theme.css": ".top-bar { box-shadow: none; }\n& .btn { border-radius: 4px; }",
        })
        box.add("palette-demo-a", {"id": "palette-demo-a", "name": "配色 A", "category": "palette", "version": "1.0.0", "author": "test"}, {"palette.json": {"light": {"primary_500": "#123456"}, "dark": {}}})
        box.add("palette-demo-b", {"id": "palette-demo-b", "name": "配色 B", "category": "palette", "version": "1.0.0", "author": "test"}, {"palette.json": {"light": {"primary_500": "#654321"}, "dark": {}}})
        box.add("tool-demo", {"id": "tool-demo", "name": "工具", "category": "tool", "tool_key": "palette-studio", "version": "1.0.0", "author": "test"})
        box.add("other-demo", {"id": "other-demo", "name": "其它", "category": "other", "version": "1.0.0", "author": "test"})
        box.add("effect-broken", {"id": "effect-broken", "name": "坏特效", "category": "effect", "version": "1.0.0", "author": "test"}, {
            "effect.json": {"events": {"message:appear": {"keyframes": "@keyframes x { from { background: url(a); } to { opacity: 1; } }", "animation": "x 300ms ease-out both"}}},
        })

        async with async_session() as db:
            from _seed import reset_and_seed_users
            from db_reset import clear

            await clear(db, "plugins", "user_plugin_prefs")
            await reset_and_seed_users(db, [(987654, "外观测试用户")])
            await db.commit()
            # 列表接口只读：目录同步由启动、安装、卸载与重扫负责
            await catalog.sync_plugins_to_db(db)
            user = {"user_id": 987654}
            listed = (await router.list_plugins(current_user=user, db=db))["plugins"]
            views = {view["id"]: view for view in listed}

            assert views["skin-demo-a"]["global_enabled"] is True
            assert views["skin-demo-a"]["user_enabled"] is False and views["skin-demo-a"]["effective"] is False
            assert views["palette-demo-a"]["user_enabled"] is False
            assert views["other-demo"]["user_enabled"] is True and views["other-demo"]["effective"] is True
            assert views["tool-demo"]["tool_key"] == "palette-studio"
            assert views["skin-demo-a"]["style"]["tokens"]["light"]["surface"] == "#ffffff"
            assert "skin_vars" not in views["skin-demo-a"]
            assert views["skin-demo-a"]["theme_css_hash"] == ""
            assert views["skin-themed"]["theme_css_hash"]
            assert views["palette-demo-a"]["palette"]["light"]["primary_500"] == "#123456"
            assert any("url(" in e for e in views["effect-broken"]["effect"]["errors"])

            # 管理员全局关闭后不下发载荷
            from app.models.plugin import Plugin

            row = await db.get(Plugin, "skin-demo-a")
            row.enabled = False
            await db.commit()
            disabled = {v["id"]: v for v in (await router.list_plugins(current_user=user, db=db))["plugins"]}
            assert disabled["skin-demo-a"]["style"] is None
            row.enabled = True
            await db.commit()

            # 同类别互斥：启用 skin-demo-a 后 skin-demo-b 的用户偏好落为 False
            await router.set_plugin_pref("skin-demo-a", router.PrefRequest(enabled=True), current_user=user, db=db)
            after = {v["id"]: v for v in (await router.list_plugins(current_user=user, db=db))["plugins"]}
            assert after["skin-demo-a"]["effective"] is True
            assert after["skin-demo-b"]["user_enabled"] is False

            await router.set_plugin_pref("palette-demo-a", router.PrefRequest(enabled=True), current_user=user, db=db)
            await router.set_plugin_pref("palette-demo-b", router.PrefRequest(enabled=True), current_user=user, db=db)
            after = {v["id"]: v for v in (await router.list_plugins(current_user=user, db=db))["plugins"]}
            assert after["palette-demo-a"]["user_enabled"] is False
            assert after["palette-demo-b"]["effective"] is True
            # 停用后恢复默认（false）但不影响其它类别
            await router.set_plugin_pref("palette-demo-b", router.PrefRequest(enabled=False), current_user=user, db=db)
            after = {v["id"]: v for v in (await router.list_plugins(current_user=user, db=db))["plugins"]}
            assert after["palette-demo-b"]["effective"] is False
            assert after["skin-demo-a"]["effective"] is True

            # 校验接口：合法与非法载荷
            parsed = await router.validate_appearance_payload(
                router.AppearanceValidateRequest(category="skin", payload=_style()), _user=user,
            )
            assert parsed["ok"] is True and parsed["errors"] == []
            broken = await router.validate_appearance_payload(
                router.AppearanceValidateRequest(category="effect", payload={"events": {"message:appear": {"keyframes": "nope", "animation": "x 300ms ease-out both"}}}),
                _user=user,
            )
            assert broken["ok"] is False and broken["errors"]

            scoped = await router.validate_appearance_payload(
                router.AppearanceValidateRequest(category="skin", payload=_style(), css=".x { color: red; }"),
                _user=user,
            )
            assert scoped["ok"] is True and scoped["css_errors"] == []
            assert "[data-theme] .x" in scoped["css"]
            bad_css = await router.validate_appearance_payload(
                router.AppearanceValidateRequest(category="skin", payload=_style(), css=".x { background: url(x); }"),
                _user=user,
            )
            assert bad_css["ok"] is False and bad_css["css_errors"]
            wrong_css = await router.validate_appearance_payload(
                router.AppearanceValidateRequest(category="palette", payload={"light": {"primary_500": "#123456"}}, css=".x { color: red; }"),
                _user=user,
            )
            assert wrong_css["ok"] is False and wrong_css["css_errors"] == ["只有 skin 类插件支持 theme.css"]

            from types import SimpleNamespace

            served = await router.serve_theme_css(
                "skin-themed",
                SimpleNamespace(query_params={"v": views["skin-themed"]["theme_css_hash"]}),
            )
            served_css = served.body.decode("utf-8")
            assert "[data-theme] .top-bar" in served_css
            assert "[data-theme] .btn" in served_css
            assert "immutable" in served.headers["cache-control"]
            try:
                await router.serve_theme_css("skin-demo-a", SimpleNamespace(query_params={}))
                raise AssertionError("没有 theme.css 的样式插件必须返回 404")
            except HTTPException as exc:
                assert exc.status_code == 404
            try:
                await router.validate_appearance_payload(
                    router.AppearanceValidateRequest(category="world", payload={}), _user=user,
                )
                raise AssertionError("未知类别必须返回 400")
            except HTTPException as exc:
                assert exc.status_code == 400

            await clear(db, "plugins", "user_plugin_prefs", "users")
            await db.commit()
            catalog.invalidate_caches()


async def test_store_package_checks_appearance_payload_and_export(migrated_db):
    from app.services.plugin import store

    with _Sandbox() as box:
        manifest = {"id": "skin-pack-demo", "name": "演示样式", "category": "skin", "version": "1.0.0", "author": "test"}
        good = _zip({"plugin.json": manifest, "style.json": _style()})
        info = store.inspect_package(good)
        assert info["manifest"]["category"] == "skin"
        assert info["manifest"]["entry"] == "style.json"

        bad = _zip({"plugin.json": manifest, "style.json": {"tokens": {"light": {}, "dark": {}}}})
        try:
            store.inspect_package(bad)
            raise AssertionError("缺少结构色的样式包必须被拒绝")
        except store.PackageError as exc:
            assert "校验失败" in str(exc)

        missing = _zip({"plugin.json": manifest})
        try:
            store.inspect_package(missing)
            raise AssertionError("缺少 style.json 的样式包必须被拒绝")
        except store.PackageError as exc:
            assert "缺少 style.json" in str(exc)

        bad_tool = _zip({"plugin.json": {"id": "tool-demo", "name": "工具", "category": "tool", "version": "1.0.0", "author": "test"}})
        try:
            store.inspect_package(bad_tool)
            raise AssertionError("缺少 tool_key 的 tool 包必须被拒绝")
        except store.PackageError as exc:
            assert "tool_key" in str(exc)

        css_manifest = {**manifest, "css": "theme.css"}
        good_css = _zip({
            "plugin.json": css_manifest,
            "style.json": _style(),
            "theme.css": ".top-bar { box-shadow: none; }",
        })
        css_info = store.inspect_package(good_css)
        assert css_info["manifest"]["css"] == "theme.css"
        bad_css = _zip({
            "plugin.json": css_manifest,
            "style.json": _style(),
            "theme.css": ".a { background: url(x); }",
        })
        try:
            store.inspect_package(bad_css)
            raise AssertionError("非法主题 CSS 必须被拒绝")
        except store.PackageError as exc:
            assert "theme.css 校验失败" in str(exc)
        missing_css = _zip({"plugin.json": css_manifest, "style.json": _style()})
        try:
            store.inspect_package(missing_css)
            raise AssertionError("缺少 theme.css 的包必须被拒绝")
        except store.PackageError as exc:
            assert "缺少 theme.css" in str(exc)
        wrong_css_owner = _zip({
            "plugin.json": {"id": "palette-css", "name": "配色", "category": "palette", "css": "theme.css"},
            "palette.json": {"light": {"primary_500": "#123456"}, "dark": {}},
            "theme.css": ".x { color: red; }",
        })
        try:
            store.inspect_package(wrong_css_owner)
            raise AssertionError("非 skin 插件不能声明主题 CSS")
        except store.PackageError as exc:
            assert "只有 skin 类插件" in str(exc)

        result = store.install_package(good_css)
        assert result["manifest"]["id"] == "skin-pack-demo"
        assert result["manifest"]["css"] == "theme.css"
        file_name, data = store.export_plugin("skin-pack-demo")
        assert file_name == "skin-pack-demo-1.0.0.zip"
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            assert {"plugin.json", "style.json", "theme.css"} <= names
            exported = json.loads(archive.read("plugin.json").decode("utf-8"))
            assert exported["id"] == "skin-pack-demo"
            assert exported["css"] == "theme.css"

        try:
            store.export_plugin("../outside")
            raise AssertionError("非法插件 id 必须被拒绝")
        except store.PackageError:
            pass
        try:
            store.export_plugin("not-installed")
            raise AssertionError("未安装插件必须被拒绝")
        except store.PackageError:
            pass


def test_style_payload_accepts_art_assets_and_rejects_unsafe_paths():
    from app.utils.pure import appearance

    parsed = appearance.parse_style_payload(_style(art={
        "light": {"far": "assets/far.webp", "portrait": "assets/people/portrait.png"},
        "dark": {"far": "assets/dark-far.jpg"},
    }))
    assert parsed["errors"] == []
    assert parsed["art"] == {
        "light": {"far": "assets/far.webp", "portrait": "assets/people/portrait.png"},
        "dark": {"far": "assets/dark-far.jpg"},
    }

    bad_sections = [
        {"Far": "assets/a.webp"},
        {"9far": "assets/a.webp"},
        {"far": "https://example.com/a.webp"},
        {"far": "assets/../secret.webp"},
        {"far": "assets/.hidden.webp"},
        {"far": "assets/a.svg"},
        {"far": "other/a.webp"},
        {"far": "assets/a.webp?x=1"},
        {"far": "assets/"},
        {"far": 12},
    ]
    for section in bad_sections:
        invalid = appearance.parse_style_payload(_style(art={"light": section}))
        assert invalid["errors"], section
        assert invalid["art"] == {"light": {}, "dark": {}}

    too_many = appearance.parse_style_payload(_style(art={
        "light": {f"k{index}": "assets/a.webp" for index in range(appearance.ART_MAX_KEYS + 1)},
    }))
    assert any("最多 24 张图片" in error for error in too_many["errors"])
    assert len(too_many["art"]["light"]) == appearance.ART_MAX_KEYS

    unknown_mode = appearance.parse_style_payload(_style(art={"auto": {"far": "assets/a.webp"}}))
    assert any("art 含未知字段 auto" in error for error in unknown_mode["errors"])
    wrong_shape = appearance.parse_style_payload(_style(art={"light": ["assets/a.webp"]}))
    assert any("art.light 必须是对象" in error for error in wrong_shape["errors"])


def test_theme_art_assets_are_validated_hashed_and_cached(tmp_path):
    from app.services.plugin import catalog

    directory = tmp_path / "skin-art"
    (directory / "assets").mkdir(parents=True)
    (directory / "assets" / "far.webp").write_bytes(b"RIFF-far")
    (directory / "assets" / "dark-far.webp").write_bytes(b"RIFF-dark-far")
    (directory / "style.json").write_text(json.dumps(_style(art={
        "light": {"far": "assets/far.webp"},
        "dark": {"far": "assets/dark-far.webp"},
    })), encoding="utf-8")
    manifest = {"id": "skin-art", "category": "skin", "entry": "style.json", "_dir": str(directory)}
    try:
        payload = catalog.get_style_payload(manifest)
        assert payload["errors"] == []
        assert payload["art"]["light"]["far"]["path"] == "assets/far.webp"
        assert payload["art"]["light"]["far"]["bytes"] == 8
        assert len(payload["art"]["light"]["far"]["hash"]) == 16
        assert payload["art"]["dark"]["far"]["hash"] != payload["art"]["light"]["far"]["hash"]

        first_path = catalog.theme_art_asset_path(manifest, "assets/far.webp")
        assert first_path is not None and first_path.read_bytes() == b"RIFF-far"
        assert catalog.theme_art_asset_path(manifest, "assets/missing.webp") is None
        assert catalog.theme_art_asset_path(manifest, "assets/../style.json") is None
        assert catalog.theme_art_asset_path(manifest, "style.json") is None
        assert catalog.theme_art_asset_path({"category": "skin", "_dir": str(directory)}, "assets/far.webp") is None

        first_hash = payload["art"]["light"]["far"]["hash"]
        (directory / "assets" / "far.webp").write_bytes(b"RIFF-far-updated")
        updated = catalog.get_style_payload(manifest)
        assert updated["errors"] == []
        assert updated["art"]["light"]["far"]["bytes"] == 16
        assert updated["art"]["light"]["far"]["hash"] != first_hash

        (directory / "assets" / "dark-far.webp").unlink()
        missing = catalog.get_style_payload(manifest)
        assert any("dark.far" in error and "不存在" in error for error in missing["errors"])
        assert catalog.theme_art_asset_path(manifest, "assets/dark-far.webp") is None
    finally:
        catalog.invalidate_caches()


def test_theme_art_assets_enforce_size_limits(tmp_path):
    from app.services.plugin import catalog
    from app.utils.pure import appearance

    directory = tmp_path / "skin-art"
    (directory / "assets").mkdir(parents=True)
    (directory / "assets" / "big.webp").write_bytes(b"x" * 16)
    manifest = {"id": "skin-art", "category": "skin", "entry": "style.json", "_dir": str(directory)}
    declared = {"light": {"big": "assets/big.webp"}, "dark": {"big": "assets/big.webp"}}
    original_file = appearance.ART_MAX_FILE_BYTES
    original_total = appearance.ART_MAX_TOTAL_BYTES
    try:
        appearance.ART_MAX_FILE_BYTES = 8
        catalog.invalidate_caches()
        assets, errors = catalog.get_theme_art_assets(manifest, declared)
        assert any("单张大小上限" in error for error in errors)
        assert set(assets["light"]) == {"big"}
        appearance.ART_MAX_FILE_BYTES = original_file
        appearance.ART_MAX_TOTAL_BYTES = 12
        catalog.invalidate_caches()
        _, errors = catalog.get_theme_art_assets(manifest, declared)
        assert any("总大小超过上限" in error for error in errors)
    finally:
        appearance.ART_MAX_FILE_BYTES = original_file
        appearance.ART_MAX_TOTAL_BYTES = original_total
        catalog.invalidate_caches()


async def test_theme_art_route_serves_only_declared_assets():
    from types import SimpleNamespace

    from fastapi import HTTPException
    from app.routers import plugins as router

    with _Sandbox() as box:
        box.add("skin-art", {"id": "skin-art", "name": "美术主题", "category": "skin", "version": "1.0.0", "author": "test"}, {
            "style.json": _style(art={"light": {"far": "assets/far.webp"}, "dark": {"far": "assets/far.webp"}}),
            "assets/far.webp": b"RIFF-far",
            "assets/undeclared.webp": b"RIFF-undeclared",
        })
        served = await router.serve_theme_art(
            "skin-art", "assets/far.webp", SimpleNamespace(query_params={"v": "abc"}),
        )
        assert Path(served.path).read_bytes() == b"RIFF-far"
        assert served.media_type == "image/webp"
        assert "immutable" in served.headers["cache-control"]
        no_cache = await router.serve_theme_art("skin-art", "assets/far.webp", SimpleNamespace(query_params={}))
        assert no_cache.headers["cache-control"] == "no-cache"
        for path in ("assets/undeclared.webp", "assets/../style.json", "style.json"):
            try:
                await router.serve_theme_art("skin-art", path, SimpleNamespace(query_params={}))
                raise AssertionError("未声明的资源必须返回 404：" + path)
            except HTTPException as exc:
                assert exc.status_code == 404
        try:
            await router.serve_theme_art("skin-missing", "assets/far.webp", SimpleNamespace(query_params={}))
            raise AssertionError("未知插件的美术资源必须返回 404")
        except HTTPException as exc:
            assert exc.status_code == 404

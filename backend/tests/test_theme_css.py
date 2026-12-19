"""主题 CSS 校验与作用域改写：纯函数用例。"""
import json
from pathlib import Path

from app.utils.pure import theme_css


def _validate(source: str):
    return theme_css.validate_theme_css(source)


def test_theme_css_scopes_selectors_and_root():
    css, errors = _validate(
        ".top-bar { box-shadow: none; }\n"
        ".a, .b:hover { color: red; }\n"
        "& { --x: 1; }\n"
        "&:hover .btn { color: blue; }"
    )
    assert errors == []
    assert "[data-theme] .top-bar {" in css
    assert "[data-theme] .a, [data-theme] .b:hover {" in css
    assert "[data-theme] {" in css
    assert "[data-theme]:hover .btn {" in css


def test_theme_css_strips_comments_and_handles_at_rules():
    css, errors = _validate(
        "/* 注释 */\n"
        "@media (max-width: 600px) { .sidebar { display: none; } }\n"
        "@supports (display: grid) { .x { display: grid; } }"
    )
    assert errors == []
    assert "注释" not in css
    assert "@media (max-width: 600px) {" in css
    assert "[data-theme] .sidebar {" in css
    assert "@supports (display: grid) {" in css


def test_theme_css_allows_vars_and_transparent():
    css, errors = _validate(".x { background: transparent; border-color: var(--tw-primary-500); }")
    assert errors == []
    assert "background: transparent;" in css
    assert "border-color: var(--tw-primary-500);" in css


def test_theme_css_rejects_forbidden_rules_and_values():
    cases = [
        ("@import url(x);", "不支持 @import"),
        ("@font-face { font-family: x; }", "不支持 @font-face"),
        (".a { background: url(x); }", "包含不允许的函数"),
        (".a { background: image-set(x); }", "包含不允许的函数"),
        (".a { width: expression(1); }", "包含不允许的函数"),
        (".a { color: red !important; }", "!important"),
        (".a { animation: spin 1s; }", "不允许使用属性 animation"),
        (".a { animation-name: missing; animation-duration: 10s; }", "未定义"),
        (".a { color: red; } .b {", "规则缺少 }"),
        (".a:has(.b) { color: red; }", ":has()"),
        (".a { content: \"}\" ; }", "不允许包含 }"),
        (".a { color: var(foo); }", "只允许引用自定义属性"),
        (".a { color: red; } }", "多余的 }"),
    ]
    for source, expected in cases:
        _, errors = _validate(source)
        assert errors, source
        assert expected in errors[0], (source, errors)


def test_theme_css_errors_include_line_number():
    _, errors = _validate(".a { color: red; }\n\n.b { color: red !important; }")
    assert errors and "第 3 行" in errors[0]


def test_theme_css_limits_size_rules_and_selectors():
    _, errors = _validate("/*" + "x" * theme_css.MAX_THEME_CSS_BYTES + "*/")
    assert errors and "大小超过上限" in errors[0]

    rules = "".join(f".r{i} {{ color: red; }}" for i in range(theme_css.MAX_RULES + 1))
    _, errors = _validate(rules)
    assert errors and "规则数量超过上限" in errors[0]

    selectors = ", ".join(f".s{i}" for i in range(theme_css.MAX_SELECTORS + 1))
    _, errors = _validate(selectors + " { color: red; }")
    assert errors and "选择器数量超过上限" in errors[0]


def test_theme_css_scopes_page_component_and_pseudo_selectors():
    css, errors = _validate(
        '& .top-bar { box-shadow: none; }\n'
        '[data-page="chat"] .top-bar { border-bottom: 1px solid red; }\n'
        '[data-page="contacts"] .list-divide > * + * { border-top-style: dashed; }\n'
        '& .list-active-bar.is-active { border-left-color: red; }\n'
        '& .card::-webkit-scrollbar-thumb { border-radius: 2px; }\n'
    )
    assert errors == []
    assert '[data-theme] [data-page="chat"] .top-bar {' in css
    assert '[data-theme] [data-page="contacts"] .list-divide > * + * {' in css
    assert '[data-theme] .list-active-bar.is-active {' in css
    assert '[data-theme] .card::-webkit-scrollbar-thumb {' in css


def test_theme_css_keyframes_and_animation_wrap_reduced_motion():
    css, errors = _validate(
        "@keyframes drift {\n"
        "  from { transform: translate3d(0, 0, 0); opacity: 0; }\n"
        "  to { transform: translate3d(12px, 0, 0); opacity: 1; }\n"
        "}\n"
        "& .theme-scene::before {\n"
        "  display: block;\n"
        "  animation-name: drift;\n"
        "  animation-duration: 24s;\n"
        "  animation-timing-function: linear;\n"
        "  animation-iteration-count: infinite;\n"
        "}\n"
    )
    assert errors == []
    assert "@keyframes tw-theme-drift {" in css
    assert "[data-theme] .theme-scene::before {\n  display: block;\n}" in css
    assert "[data-theme] .theme-scene::before {\n  animation-name: tw-theme-drift;" in css
    assert "@media (prefers-reduced-motion: no-preference) {" in css


def test_theme_css_animation_inside_media_rule_keeps_static_part():
    css, errors = _validate(
        "@media (max-width: 600px) {\n"
        "  .x { color: red; animation-name: drift; animation-duration: 10s; }\n"
        "}\n"
        "@keyframes drift { from { opacity: 0; } to { opacity: 1; } }"
    )
    assert errors == []
    assert "@media (max-width: 600px) {\n[data-theme] .x {\n  color: red;\n}" in css
    assert "@media (prefers-reduced-motion: no-preference) {" in css
    assert "[data-theme] .x {\n  animation-name: tw-theme-drift;" in css


def test_theme_css_rejects_invalid_animation_and_keyframes():
    cases = [
        (".a { animation: drift 1s linear infinite; }", "不允许使用属性 animation"),
        (".a { -webkit-animation-name: drift; }", "不允许使用属性 -webkit-animation-name"),
        (".a { animation-timeline: view(); }", "不允许使用属性 animation-timeline"),
        (".a { will-change: transform; }", "不允许使用属性 will-change"),
        (".a { animation-name: drift; animation-duration: 10s; }", "未定义"),
        (".a { animation-name: drift, drift2; animation-duration: 10s; }", "未定义"),
        (".a { animation-name: \"drift\"; animation-duration: 10s; }", "animation-name 的名称不合法"),
        (".a { animation-duration: var(--x); }", "animation-duration 只允许毫秒或秒值"),
        ("@keyframes x { from { opacity: 0; } to { opacity: 1; } } .a { animation-name: x; animation-duration: 100ms; }", "animation-duration 必须在"),
        ("@keyframes x { from { opacity: 0; } to { opacity: 1; } } .a { animation-name: x; animation-iteration-count: 101; }", "animation-iteration-count"),
        ("@keyframes x { from { background-color: red; } to { opacity: 1; } }", "关键帧不允许属性"),
        ("@keyframes x { from { opacity: 0; } }", "至少需要两帧"),
        ("@keyframes x { from { opacity: 0; } 101% { opacity: 1; } }", "不能超过 100%"),
        ("@keyframes x { from { opacity: 0; } middle { opacity: 1; } }", "关键帧选择器只能是"),
        ("@keyframes x { from { opacity: 0; } to { animation-name: y; } }", "关键帧不允许属性"),
        ("@media (min-width: 600px) { @keyframes x { from { opacity: 0; } to { opacity: 1; } } }", "不支持嵌套 @keyframes"),
        ("@keyframes x { from { opacity: 0; } to { opacity: 1; } } @keyframes x { from { opacity: 0; } to { opacity: 1; } }", "名称重复"),
        ("@keyframes x { from { opacity: 0; } to { opacity: 1; } } .a { animation-name: x; animation-duration: 10s; animation-timing-function: url(x); }", "包含不允许的函数"),
    ]
    for source, expected in cases:
        _, errors = _validate(source)
        assert errors, source
        assert expected in errors[0], (source, errors)


def test_theme_css_limits_animation_budget():
    blocks = "".join(
        f"@keyframes k{i} {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}"
        for i in range(theme_css.MAX_KEYFRAMES + 1)
    )
    _, errors = _validate(blocks)
    assert errors and "数量超过上限" in errors[0]

    frames = "from { opacity: 0; } " * (theme_css.MAX_KEYFRAME_STEPS + 1)
    _, errors = _validate("@keyframes many { " + frames + " }")
    assert errors and "关键帧总数超过上限" in errors[0]

    keyframes = "@keyframes pulse { from { opacity: 0; } to { opacity: 1; } }"
    rules = "".join(
        f".a{i} {{ animation-name: pulse; animation-duration: 8s; }}"
        for i in range(theme_css.MAX_ANIMATED_RULES + 1)
    )
    _, errors = _validate(keyframes + rules)
    assert errors and "动画规则数量超过上限" in errors[0]


def test_theme_css_empty_and_non_text():
    assert _validate("  \n /* 只有注释 */ ") == ("", [])
    _, errors = _validate(123)
    assert errors == ["theme.css 必须是文本"]


def test_builtin_theme_packages_declare_valid_scene_css():
    root = Path(__file__).resolve().parents[1] / "plugins"
    themes = sorted(root.glob("skin-*"))
    assert len(themes) == 10
    for theme_dir in themes:
        manifest = json.loads((theme_dir / "plugin.json").read_text(encoding="utf-8"))
        assert manifest.get("css") == "theme.css", theme_dir.name
        raw = (theme_dir / "theme.css").read_text(encoding="utf-8")
        css, errors = theme_css.validate_theme_css(raw)
        assert errors == [], (theme_dir.name, errors)
        assert "& .theme-scene {" in raw and "display: block;" in raw, theme_dir.name
        assert "@keyframes" not in raw, theme_dir.name
        assert "animation-name:" not in raw, theme_dir.name

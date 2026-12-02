"""品牌资产与打包脚本的守卫 —— 品牌是数据，一致性靠这条闸，不靠记性。

管四件事：

1. 图标产物齐全。branding.json 里每个图标集声明要产出什么（png / ico / icns），这里按
   档位表逐项核对。ICO 必须按档内嵌 16~256：缺档时 Windows 自己缩，糊得更多。
2. 图标集可以各用各的主图。site（站点 favicon）、app（启动器 exe / dmg / 任务栏）、
   installer（Windows 安装器界面）是三个独立集合，换其中一张不会牵动另外两张——
   这是「以后可能都不一样」那个需求的具体落点。
3. 源码部署的安装脚本跟得上改名。install.bat 与 create-shortcuts.ps1 读不了 JSON，
   只能靠这里比对；历史品牌名出现在任何一处都算失败。
4. Windows 快捷方式名不能乱码。.bat 必须纯 ASCII + CRLF（cmd 按控制台代码页读批处理，
   中文字面量落进 .lnk 就成了乱码）；中文只待在 .ps1 里，且该文件必须是 UTF-8 with BOM；
   快捷方式要显式指向图标，换图标后才不用等缓存过期。

用法（仓库根目录，CI 或发版前）：
    python scripts/check_brand_assets.py
"""
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRANDING_FILE = ROOT / "branding.json"
BAT = ROOT / "scripts" / "install.bat"
PS1 = ROOT / "scripts" / "create-shortcuts.ps1"

PNG_SIZES = (32, 180, 192, 288)
ICO_SIZES = {16, 20, 24, 32, 40, 48, 64, 128, 256}

# 改过名的历史品牌：脚本里只要还留着，安装出来就是两套名字
_LEGACY_NAMES = ("AIsChat",)


def _branding() -> dict:
    if not BRANDING_FILE.is_file():
        return {}
    try:
        return json.loads(BRANDING_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _ico_sizes(path: Path) -> set[int]:
    raw = path.read_bytes()
    count = struct.unpack("<H", raw[4:6])[0]
    sizes = set()
    for i in range(count):
        off = 6 + i * 16
        sizes.add(raw[off] or 256)
        sizes.add(raw[off + 1] or 256)
    return sizes


def check_icon_set(name: str, spec: dict) -> list[str]:
    master = ROOT / str(spec.get("master", ""))
    if not master.is_file():
        return [f"图标集 {name} 的主图不存在：{spec.get('master')}"]
    out_dir = master.parent
    stem = spec.get("stem") or master.stem.replace("-512", "")
    rel_dir = out_dir.relative_to(ROOT)
    errors: list[str] = []

    for target in spec.get("targets") or []:
        if target == "png":
            errors += [f"缺少 PNG：{rel_dir / f'{stem}-{size}.png'}（图标集 {name}）"
                       for size in PNG_SIZES
                       if not (out_dir / f"{stem}-{size}.png").is_file()]
        elif target == "ico":
            ico = out_dir / f"{stem}.ico"
            if not ico.is_file():
                errors.append(f"缺少 ICO：{rel_dir / f'{stem}.ico'}（图标集 {name}）")
            elif len(ico.read_bytes()) < 6 or struct.unpack("<H", ico.read_bytes()[2:4])[0] != 1:
                errors.append(f"ICO 文件头不对：{rel_dir / f'{stem}.ico'}")
            else:
                missing = sorted(ICO_SIZES - _ico_sizes(ico))
                if missing:
                    errors.append(
                        f"{rel_dir / f'{stem}.ico'} 缺这些档位：{missing}"
                        f"（桌面/任务栏缺档会被系统缩放成糊图）"
                    )
        elif target == "icns":
            icns = out_dir / f"{stem}.icns"
            if not icns.is_file():
                errors.append(f"缺少 ICNS：{rel_dir / f'{stem}.icns'}（图标集 {name}）")
            elif not icns.read_bytes().startswith(b"icns"):
                errors.append(f"ICNS 文件头不对：{rel_dir / f'{stem}.icns'}")
        else:
            errors.append(f"图标集 {name} 声明了不认识的产物类型：{target}")
    return errors


def check_brand_strings(branding: dict) -> list[str]:
    errors: list[str] = []
    product = str(branding.get("product", ""))
    label = str(branding.get("product_label", ""))

    for path in (BAT, PS1):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        for legacy in _LEGACY_NAMES:
            if legacy in text:
                errors.append(f"{path.name} 还留着旧品牌名 {legacy}：改名要同步这份脚本")

    if PS1.is_file() and label:
        text = PS1.read_text(encoding="utf-8-sig", errors="replace")
        match = re.search(r'$LinkNames*=s*"([^"]*)"', text)
        if match and match.group(1) != label:
            errors.append(
                f"create-shortcuts.ps1 的快捷方式名是「{match.group(1)}」，而 branding.json 的"
                f" product_label 是「{label}」：改一个漏一个，桌面上就会留下两套名字"
            )

    if BAT.is_file() and product:
        text = BAT.read_text(encoding="utf-8", errors="replace")
        if f"%LOCALAPPDATA%\\{product}" not in text:
            errors.append(
                f"install.bat 的安装目录不是 %LOCALAPPDATA%\\{product}：与 branding.json 的"
                f" product 不一致"
            )
        if f"{product}.exe" not in text:
            errors.append(f"install.bat 里没有 {product}.exe：与 branding.json 的 product 不一致")
    return errors


def check_bat() -> list[str]:
    if not BAT.is_file():
        return [f"缺少 {BAT.relative_to(ROOT)}"]
    raw = BAT.read_bytes()
    errors: list[str] = []
    bad = [(i, line) for i, line in enumerate(raw.split(b"\r\n"), 1)
           if any(byte > 127 for byte in line)]
    if bad:
        lines = "、".join(str(i) for i, _ in bad[:6])
        errors.append(f"{BAT.name} 第 {lines} 行有非 ASCII 字符：cmd 会按代码页解码，"
                      f"中文落进快捷方式就是乱码。请把中文字面量搬进 create-shortcuts.ps1")
    bare_lf = raw.count(b"\n") - raw.count(b"\r\n")
    if bare_lf:
        errors.append(f"{BAT.name} 有 {bare_lf} 处裸 LF：批处理必须是 CRLF，"
                      f"否则 if (...) 块和 goto 会解析错")
    return errors


def check_ps1() -> list[str]:
    if not PS1.is_file():
        return [f"缺少 {PS1.relative_to(ROOT)}"]
    raw = PS1.read_bytes()
    errors: list[str] = []
    if not raw.startswith(b"\xef\xbb\xbf"):
        errors.append(f"{PS1.name} 必须带 UTF-8 BOM：Windows PowerShell 5.1 没有 BOM 时会按 ANSI 读，"
                      f"中文照样乱码")
    if raw.count(b"\n") - raw.count(b"\r\n"):
        errors.append(f"{PS1.name} 必须用 CRLF 换行")
    text = raw.decode("utf-8-sig", errors="replace")
    if "IconLocation" not in text:
        errors.append(f"{PS1.name} 没设 IconLocation：快捷方式会跟着 exe 图标走，换图标后要等缓存过期")
    return errors


def main() -> int:
    branding = _branding()
    errors: list[str] = []

    if not branding:
        errors.append("缺少 branding.json：产品名与图标主图是唯一来源，不能没有")
    else:
        icon_sets = branding.get("icons") or {}
        if "app" not in icon_sets:
            errors.append("branding.json 里没有 app 图标集：启动器 exe 与 dmg 都靠它")
        for name, spec in icon_sets.items():
            errors.extend(check_icon_set(name, spec))
        errors.extend(check_brand_strings(branding))

    errors.extend(check_bat())
    errors.extend(check_ps1())

    if errors:
        print("品牌/安装脚本检查未通过：")
        for err in errors:
            print("  ✘", err)
        return 1
    print("品牌/安装脚本检查通过：图标集齐全、档位完整、安装脚本与品牌定义一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())

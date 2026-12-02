"""从品牌主图重新生成站点与桌面端需要的图标。

品牌是数据，不是散落在脚本里的字面量：产品名、图标主图、派生出来的文件名、发布资产名
全部写在仓库根的 branding.json 里。这个脚本只认那份定义，不认文件名。

    python scripts/make_app_icons.py            # 在仓库根目录跑
    python scripts/make_app_icons.py <root>     # 指定仓库根（打包流水线用）

一张主图派生一整套产物（PNG / ICO / ICNS），而且**同类产物可以各用各的主图**：
app（exe、任务栏、dmg）与 installer（Windows 安装器界面）目前共用一张，
哪天要分开，只改 branding.json 里 installer.master 指向另一张图，不必动代码。

母图通常是矢量 SVG：每个尺寸都按目标尺寸直接渲染，不下采样、不进位图，也就没有
banding 可谈。也支持位图母图作回落——那种情况下必须**逐级二分之一下采样**：从 2048 一次
缩到 16 是 128 倍下采样，滤波核的负瓣会在圆环边缘振铃、在渐变上留下条纹。

两条都不能做：一次缩到底（振铃），给小尺寸补锐化（UnsharpMask 会把渐变的每一级台阶都
加强，条纹更明显；2026-12-02 用户反馈的「大图上还有线」就是位图母图的 banding 加上
一次缩到底）。所有产物仍然**逐档**写进 ICO，不让 Pillow 从 256 再缩一遍。

依赖：位图母图只用 Pillow；矢量母图需要 cairosvg（python -m pip install cairosvg），
只有重新生成图标时要用，构建流水线不跑这个脚本。
"""
import io
import json
import struct
import sys
from pathlib import Path

# Windows 的控制台代码页是 cp1252/cp936，直接 print 中文会 UnicodeEncodeError——
# 在 CI 里表现为「脚本跑一半 traceback」，看起来像逻辑坏了。统一把标准流转成 UTF-8。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from PIL import Image

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
BRANDING_FILE = ROOT / "branding.json"

# 512 也在里面：母图是 2048，站点的 512 和桌面用的各档一样，都从母图派生——
# 母图与产物分开，才不会出现「512 是手放的、其它尺寸是算出来的」这种两套来源。
PNG_SIZES = (32, 180, 192, 288, 512)

# Windows 会按显示场景自己挑档：16（列表）、20/24（Explorer 中图标）、32（桌面/任务栏）、
# 48（大图标）、64/128/256（属性页、超高 DPI）。缺哪档它就自己缩放，糊得更多。
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

# macOS 图标包里每种尺寸都有自己的类型码，全部内嵌 PNG。
ICNS_ENTRIES = (
    (b"icp4", 16),
    (b"icp5", 32),
    (b"ic07", 128),
    (b"ic08", 256),
    (b"ic09", 512),
    (b"ic10", 1024),
)


def _branding() -> dict:
    if not BRANDING_FILE.is_file():
        raise SystemExit(f"缺少品牌定义：{BRANDING_FILE}")
    try:
        return json.loads(BRANDING_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{BRANDING_FILE} 不是合法 JSON：{exc}") from exc


def _load_source(path: Path):
    """母图可以是 SVG（矢量，最精确）或位图（PNG）。

    返回 (kind, data)：kind 为 "svg" 时 data 是路径，为 "raster" 时 data 是 Image。
    """
    if not path.is_file():
        raise SystemExit(f"缺少品牌主图：{path}")
    if path.suffix.lower() == ".svg":
        return "svg", path
    return "raster", Image.open(path).convert("RGBA")


def _render_svg(svg_path: Path, size: int) -> Image.Image:
    """矢量渲染到目标尺寸：每个像素都由矢量重算，没有「先缩到底再放大」这回事。"""
    try:
        import cairosvg
    except ImportError as exc:
        raise SystemExit(
            "渲染 SVG 主图需要 cairosvg：python -m pip install cairosvg\n"
            "（只有重新生成图标时需要；产物已提交，构建流水线不跑这个脚本）"
        ) from exc
    png = cairosvg.svg2png(url=str(svg_path), output_width=size, output_height=size)
    return Image.open(io.BytesIO(png)).convert("RGBA")


def _frame(source, size: int) -> Image.Image:
    """一档尺寸的成品图。所有输出都走它，口径只有一处。

    SVG 源：直接按目标尺寸矢量渲染，每个像素都是精确算出来的。
    位图源：逐级二分之一下采样——一次缩到底的振铃就是图标「看不清」的来源。
    """
    kind, data = source
    if kind == "svg":
        return _render_svg(data, size)
    out = data
    while out.width // 2 > size * 2:
        out = out.resize((out.width // 2, out.height // 2), Image.LANCZOS)
    return out.resize((size, size), Image.LANCZOS)


def write_pngs(source, out_dir: Path, stem: str) -> list[Path]:
    written = []
    for size in PNG_SIZES:
        path = out_dir / f"{stem}-{size}.png"
        _frame(source, size).save(path, format="PNG", optimize=True)
        written.append(path)
    return written


def write_ico(source, out_dir: Path, stem: str) -> Path:
    """逐档写 ICO（每帧都是自己生成的 PNG）。

    不用 Image.save(format="ICO", sizes=...)：那样 Pillow 只留一份主图，读的时候按尺寸现缩，
    我们为小档做的锐化会全部丢掉——这正是一个图标"看着糊"却查不出原因的地方。
    """
    frames = []
    for size in ICO_SIZES:
        buf = io.BytesIO()
        _frame(source, size).save(buf, format="PNG", optimize=True)
        frames.append((size, buf.getvalue()))

    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries, blobs = b"", b""
    for size, payload in frames:
        dim = 0 if size >= 256 else size        # 256 在目录里记作 0
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(payload), offset)
        offset += len(payload)
        blobs += payload
    path = out_dir / f"{stem}.ico"
    path.write_bytes(header + entries + blobs)
    return path


def write_icns(source, out_dir: Path, stem: str) -> Path:
    chunks = []
    for type_code, size in ICNS_ENTRIES:
        buf = io.BytesIO()
        _frame(source, size).save(buf, format="PNG")
        payload = buf.getvalue()
        chunks.append(type_code + struct.pack(">I", len(payload) + 8) + payload)
    body = b"".join(chunks)
    data = b"icns" + struct.pack(">I", len(body) + 8) + body
    path = out_dir / f"{stem}.icns"
    path.write_bytes(data)
    return path


WRITERS = {"png": write_pngs, "ico": write_ico, "icns": write_icns}


def _icon_sets(branding: dict) -> dict:
    sets = branding.get("icons") or {}
    if not sets:
        raise SystemExit(f"{BRANDING_FILE} 里没有 icons 定义（至少要有一个 app 图标集）")
    return sets


def main() -> None:
    written = []
    for name, spec in _icon_sets(_branding()).items():
        master_path = ROOT / spec["master"]
        out_dir = master_path.parent
        stem = spec.get("stem") or master_path.stem.replace("-512", "")
        targets = spec.get("targets") or ["png", "ico", "icns"]
        source = _load_source(master_path)
        for target in targets:
            writer = WRITERS.get(target)
            if writer is None:
                raise SystemExit(f"图标集 {name} 指定了不认识的产物类型：{target}")
            produced = writer(source, out_dir, stem)
            written.extend(produced if isinstance(produced, list) else [produced])

    for path in written:
        print(f"{path.relative_to(ROOT)} {path.stat().st_size} B")


if __name__ == "__main__":
    main()
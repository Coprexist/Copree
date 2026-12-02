"""从品牌主图重新生成站点与桌面端需要的图标。

品牌是数据，不是散落在脚本里的字面量：产品名、图标主图、派生出来的文件名、发布资产名
全部写在仓库根的 branding.json 里。这个脚本只认那份定义，不认文件名。

    python scripts/make_app_icons.py            # 在仓库根目录跑
    python scripts/make_app_icons.py <root>     # 指定仓库根（打包流水线用）

一张主图派生一整套产物（PNG / ICO / ICNS），而且**同类产物可以各用各的主图**：
app（exe、任务栏、dmg）与 installer（Windows 安装器界面）目前共用一张，
哪天要分开，只改 branding.json 里 installer.master 指向另一张图，不必动代码。

为什么下采样要逐级：资源管理器、任务栏、Alt-Tab 实际取的是 16/24/32/48 这几档，从 512
一次 LANCZOS 缩到 16 是 32 倍下采样，滤波核的负瓣会在圆环边缘振铃、在渐变上留下条纹——
2026-12-02 用户反馈「快捷方式图标看不清」，根因就是 48px 帧上一道道竖条。每次只缩一半，
每一级都做一次低通，振铃叠加不起来。

为什么不再锐化：上一版对小尺寸加 UnsharpMask 想补描边，实际把源图渐变的每一级台阶都
加强了，条纹更明显。逐级下采样后边缘已经够干净；16px 的清楚程度是物理极限，锐化只会
变成毛刺。所有产物仍然**逐档**写进 ICO，不让 Pillow 从 256 再缩一遍。

Pillow 已在 backend/requirements.txt 里，构建流水线直接复用，不用额外依赖。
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


def _load_master(path: Path) -> Image.Image:
    if not path.is_file():
        raise SystemExit(f"缺少品牌主图：{path}")
    return Image.open(path).convert("RGBA")


def _frame(master: Image.Image, size: int) -> Image.Image:
    """一档尺寸的成品图：逐级二分之一下采样到目标尺寸。所有输出都走它，口径只有一处。

    逐级而不是一次到位，见模块说明：一次 32 倍下采样的振铃就是图标"看不清"的来源。
    """
    out = master
    while out.width // 2 > size * 2:
        out = out.resize((out.width // 2, out.height // 2), Image.LANCZOS)
    return out.resize((size, size), Image.LANCZOS)


def write_pngs(master: Image.Image, out_dir: Path, stem: str) -> list[Path]:
    written = []
    for size in PNG_SIZES:
        path = out_dir / f"{stem}-{size}.png"
        _frame(master, size).save(path, format="PNG", optimize=True)
        written.append(path)
    return written


def write_ico(master: Image.Image, out_dir: Path, stem: str) -> Path:
    """逐档写 ICO（每帧都是自己生成的 PNG）。

    不用 Image.save(format="ICO", sizes=...)：那样 Pillow 只留一份主图，读的时候按尺寸现缩，
    我们为小档做的锐化会全部丢掉——这正是一个图标"看着糊"却查不出原因的地方。
    """
    frames = []
    for size in ICO_SIZES:
        buf = io.BytesIO()
        _frame(master, size).save(buf, format="PNG", optimize=True)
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


def write_icns(master: Image.Image, out_dir: Path, stem: str) -> Path:
    chunks = []
    for type_code, size in ICNS_ENTRIES:
        buf = io.BytesIO()
        _frame(master, size).save(buf, format="PNG")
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
        master = _load_master(master_path)
        for target in targets:
            writer = WRITERS.get(target)
            if writer is None:
                raise SystemExit(f"图标集 {name} 指定了不认识的产物类型：{target}")
            produced = writer(master, out_dir, stem)
            written.extend(produced if isinstance(produced, list) else [produced])

    for path in written:
        print(f"{path.relative_to(ROOT)} {path.stat().st_size} B")


if __name__ == "__main__":
    main()

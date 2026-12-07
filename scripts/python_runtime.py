"""
随包 Python 运行时 —— 桌面产物里脚本沙箱使用的解释器。

为什么需要它
------------
桌面端用 PyInstaller 打包，frozen 后 sys.executable 指向 Copree 产品本身，不是解释器。
拿它执行脚本等于再启动一个完整应用。另一个选择是要求用户自己装 Python，但桌面用户
不该被这个前提卡住。所以产物里随包带一份独立解释器，位置固定、版本固定、校验和固定。

为什么单独一个脚本而不是写进 Copree.spec
--------------------------------------
spec 只声明「产物里有哪些文件」，下载与校验是构建步骤。把两者混在一起会让 spec 承担
网络与供应链职责，且本地无法单独验证。这里提供三个可独立运行的子命令：

    python scripts/python_runtime.py fetch     # 下载 → 校验 SHA256 → 解压到 runtime/python
    python scripts/python_runtime.py verify     # 只检查完整性，不联网
    python scripts/python_runtime.py clean

发布仓的打包流程在调用 PyInstaller 之前跑一次 fetch 即可，主仓与发布仓之间只有这一条约定。

来源：python-build-standalone（Astral 维护，uv 的 python install 也用它）。
版本与校验和锁在本文件里，升级时同步改 PYTHON_VERSION / RELEASE / ASSETS 三处。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = REPO_ROOT / "runtime" / "python"
CACHE_DIR = REPO_ROOT / ".cache" / "python-runtime"

PYTHON_VERSION = "3.12.16"
RELEASE = "20261201"
BASE_URL = f"https://github.com/astral-sh/python-build-standalone/releases/download/{RELEASE}"


@dataclass(frozen=True)
class Asset:
    """一个平台的解释器归档：文件名与校验和都锁死，不从远端文件里读。"""
    name: str
    sha256: str


# 取 install_only_stripped：install_only 还带着 test 套件、头文件与静态库，而这里只需要
# 一个能跑脚本的解释器。同一版本同一天，Windows 归档 47.5 MB → 22.4 MB，Linux 68.2 MB →
# 34.8 MB；macOS 两个架构几乎不变（25.4 → 25.3 MB），收益集中在 Windows 与 Linux。
# stripped 只删符号、头文件、测试与静态库，标准库与 lib-dynload 扩展一个不少。
ASSETS: dict[str, Asset] = {
    "windows-x64": Asset(
        "cpython-3.12.16+20261201-x86_64-pc-windows-msvc-install_only_stripped.tar.gz",
        "952f83b16f7e8023bac5e1c48dba9e4c1b9a14d63341eb5433c05869093acb97",
    ),
    "linux-x64": Asset(
        "cpython-3.12.16+20261201-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz",
        "9c494efad4224aa6f6ed2e0083ff26abd2a743c6698451fd99758974b453a617",
    ),
    "macos-arm64": Asset(
        "cpython-3.12.16+20261201-aarch64-apple-darwin-install_only_stripped.tar.gz",
        "36a3944fac60849b70a557f7b3ae6bbe71ffd8776a903b836e9517067de83f65",
    ),
    "macos-x64": Asset(
        "cpython-3.12.16+20261201-x86_64-apple-darwin-install_only_stripped.tar.gz",
        "67787e702e1deee0e5b718668371b122ae3df669298890c47a5a1b03874b1607",
    ),
}


def interpreter_path() -> Path:
    """产物里的解释器路径（与 sandbox/host.py 的候选位置对齐）"""
    if os.name == "nt":
        return RUNTIME_DIR / "python.exe"
    return RUNTIME_DIR / "bin" / "python3"


def current_target() -> str:
    """当前机器对应的 asset key；不支持的组合直接报错，不猜。"""
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else ("x64" if machine in ("x86_64", "amd64") else "")
    if sys.platform.startswith("win") and arch == "x64":
        return "windows-x64"
    if sys.platform == "darwin":
        return f"macos-{arch}" if arch in ("arm64", "x64") else ""
    if sys.platform.startswith("linux") and arch:
        return f"linux-{arch}"
    return ""


def verify_quiet() -> bool:
    """完整性判定：解释器文件在，且标准库目录在。"""
    exe = interpreter_path()
    if not exe.is_file():
        return False
    stdlib = RUNTIME_DIR / "Lib" if os.name == "nt" else RUNTIME_DIR / "lib"
    return stdlib.is_dir()


def _safe_extract(tf: tarfile.TarFile, dest: Path) -> None:
    """防路径穿越：3.12 有 filter='data'，3.11 及更早手动校验后逐条解。"""
    try:
        tf.extractall(dest, filter="data")
        return
    except TypeError:
        pass
    dest_resolved = dest.resolve()
    for member in tf.getmembers():
        target = (dest / member.name).resolve()
        if not str(target).startswith(str(dest_resolved) + os.sep) and target != dest_resolved:
            raise RuntimeError(f"归档里有越界路径，拒绝解压：{member.name}")
        if member.issym() or member.islnk():
            raise RuntimeError(f"归档里有链接成员，拒绝解压：{member.name}")
    tf.extractall(dest)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, dest: Path, attempts: int = 3) -> None:
    """下载带重试：三个平台的归档都在几十 MB 量级，慢链路下一次超时很常见。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(url, timeout=300) as resp, tmp.open("wb") as fh:
                shutil.copyfileobj(resp, fh)
            tmp.replace(dest)
            return
        except Exception as e:  # noqa: BLE001 —— 重试后仍失败才算失败
            last = e
            tmp.unlink(missing_ok=True)
            if attempt < attempts:
                delay = 2 ** attempt
                print(f"· 下载中断（第 {attempt} 次）：{e}；{delay}s 后重试")
                time.sleep(delay)
    raise RuntimeError(f"下载失败：{url}：{last}")


def fetch(target: str | None = None, url_base: str | None = None) -> int:
    target = target or current_target()
    if not target:
        print(f"✘ 不支持的平台：{sys.platform} / {platform.machine()}；可用：{', '.join(ASSETS)}")
        return 1
    asset = ASSETS.get(target)
    if asset is None:
        print(f"✘ 未知目标 {target}；可用：{', '.join(ASSETS)}")
        return 1

    if verify_quiet():
        print(f"✔ 运行时已就位：{interpreter_path()}")
        return 0

    base = (url_base or os.environ.get("COPREE_RUNTIME_BASE") or BASE_URL).rstrip("/")
    cache = CACHE_DIR / asset.name
    if not cache.is_file():
        print(f"· 下载 {asset.name}")
        try:
            _download(f"{base}/{asset.name}", cache)
        except RuntimeError as e:
            print(f"✘ {e}")
            print("  内网或慢链路可用 --url-base 或 COPREE_RUNTIME_BASE 指向镜像目录")
            return 1
    actual = _sha256(cache)
    if actual != asset.sha256:
        cache.unlink(missing_ok=True)
        print(f"✘ 校验和不符，已删除缓存\n  期望 {asset.sha256}\n  实际 {actual}")
        return 1
    print("✔ 校验和通过")

    RUNTIME_DIR.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=RUNTIME_DIR.parent) as tmp:
        with tarfile.open(cache, "r:gz") as tf:
            _safe_extract(tf, Path(tmp))
        extracted = Path(tmp) / "python"
        if not extracted.is_dir():
            print("✘ 归档里没有 python/ 目录，布局与预期不符")
            return 1
        if RUNTIME_DIR.exists():
            shutil.rmtree(RUNTIME_DIR)
        shutil.move(str(extracted), str(RUNTIME_DIR))

    if not verify_quiet():
        print("✘ 解压后校验失败：解释器或标准库缺失")
        return 1
    print(f"✔ 就位：{interpreter_path()}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="随包 Python 运行时（桌面产物用）")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_fetch = sub.add_parser("fetch", help="下载并校验后解压到 runtime/python")
    p_fetch.add_argument("--target", choices=sorted(ASSETS), default=None,
                         help="目标平台（默认按当前机器推断）")
    p_fetch.add_argument("--url-base", default=None,
                         help="归档下载目录（默认 GitHub release；内网镜像用）")
    sub.add_parser("verify", help="检查运行时完整性，不联网")
    sub.add_parser("clean", help="删除运行时与下载缓存")
    args = parser.parse_args()

    if args.cmd == "fetch":
        return fetch(args.target, args.url_base)
    if args.cmd == "verify":
        ok = verify_quiet()
        print(("✔ 运行时完整：" if ok else "✘ 运行时缺失或不完整：") + str(interpreter_path()))
        return 0 if ok else 1
    if args.cmd == "clean":
        for path in (RUNTIME_DIR, CACHE_DIR):
            if path.exists():
                shutil.rmtree(path)
                print(f"· 已删除 {path}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""LibreOffice 可选组件的清单、安装、卸载与状态。

部署形态：
- Docker 镜像内置系统 LibreOffice，探测为 system，可在设置页停用；
- 桌面与源码部署按需下载对应平台的官方安装包到数据目录组件，可卸载；
- 离线部署可手动放置组件目录，或通过 LIBREOFFICE_PATH 指向已有安装。

安装包下载后校验 SHA-256，解压到临时目录；找到 soffice 可执行文件后才替换现有组件目录，
任何一步失败都保留现有组件。
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import io
import logging
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
from pathlib import Path

from app.services.content.office_engine import (
    OfficeEngine,
    _system_candidates,
    component_root,
    detect_office_engine,
    find_component_executable,
    office_engine_version,
    system_disabled_marker,
)

logger = logging.getLogger(__name__)

COMPONENT_VERSION = "25.8.7"
DOWNLOAD_BASE = (
    "https://download.documentfoundation.org/libreoffice/stable/"
    f"{COMPONENT_VERSION}"
)

_MANIFEST: dict[str, dict] = {
    "windows-x86_64": {
        "version": COMPONENT_VERSION,
        "filename": f"LibreOffice_{COMPONENT_VERSION}_Win_x86-64.msi",
        "url": f"{DOWNLOAD_BASE}/win/x86_64/LibreOffice_{COMPONENT_VERSION}_Win_x86-64.msi",
        "sha256": "ecdb65e76f5e91dc198b8c8dce5b5d6e1eb12fea6023553e52b591afd10b619d",
        "kind": "msi",
    },
    "macos-x86_64": {
        "version": COMPONENT_VERSION,
        "filename": f"LibreOffice_{COMPONENT_VERSION}_MacOS_x86-64.dmg",
        "url": f"{DOWNLOAD_BASE}/mac/x86_64/LibreOffice_{COMPONENT_VERSION}_MacOS_x86-64.dmg",
        "sha256": "110439f207b5e420d7c8e441180c8374431761d549a1c14b584045ac56cd71c5",
        "kind": "dmg",
    },
    "macos-aarch64": {
        "version": COMPONENT_VERSION,
        "filename": f"LibreOffice_{COMPONENT_VERSION}_MacOS_aarch64.dmg",
        "url": f"{DOWNLOAD_BASE}/mac/aarch64/LibreOffice_{COMPONENT_VERSION}_MacOS_aarch64.dmg",
        "sha256": "e7556aa61e282f89578ebaf35afdb09c94dcf9d6ee7c137004377bee81a6e900",
        "kind": "dmg",
    },
    "linux-x86_64": {
        "version": COMPONENT_VERSION,
        "filename": f"LibreOffice_{COMPONENT_VERSION}_Linux_x86-64_deb.tar.gz",
        "url": f"{DOWNLOAD_BASE}/deb/x86_64/LibreOffice_{COMPONENT_VERSION}_Linux_x86-64_deb.tar.gz",
        "sha256": "7f4d7b2e36921eec5122c655249a24cc88935ee357e8261fd3bccd15aa1f7b9f",
        "kind": "deb_tar",
    },
    "linux-aarch64": {
        "version": COMPONENT_VERSION,
        "filename": f"LibreOffice_{COMPONENT_VERSION}_Linux_aarch64_deb.tar.gz",
        "url": f"{DOWNLOAD_BASE}/deb/aarch64/LibreOffice_{COMPONENT_VERSION}_Linux_aarch64_deb.tar.gz",
        "sha256": "67e9b7dcdeae72c7aa1357345307e67376fc2b729a7f9ebfafb372b010e22ffa",
        "kind": "deb_tar",
    },
}

# 安装/卸载的进程内状态；同一时刻只允许一个安装任务。
_STATE: dict = {
    "installing": False,
    "phase": "idle",
    "downloaded": 0,
    "total": 0,
    "error": "",
    "platform": "",
    "version": "",
}
_INSTALL_TASK: asyncio.Task | None = None
_SIZE_CACHE: dict[tuple[str, int], int] = {}
_CHUNK = 64 * 1024
_DOWNLOAD_TIMEOUT = 300.0
_UNPACK_TIMEOUT = 300.0


class OfficeComponentError(RuntimeError):
    """组件安装、卸载或校验失败；message 可直接展示给管理员。"""


def component_manifest() -> dict[str, dict]:
    return {key: dict(value) for key, value in _MANIFEST.items()}


def platform_key(system: str | None = None, machine: str | None = None) -> str | None:
    """当前平台对应的清单键；不支持的平台返回 None。"""
    system = (system or sys.platform).lower()
    machine = (machine or platform.machine() or "").lower()
    if system.startswith("win"):
        return "windows-x86_64" if machine in ("amd64", "x86_64") else None
    if system == "darwin":
        if machine in ("arm64", "aarch64"):
            return "macos-aarch64"
        if machine in ("x86_64", "amd64"):
            return "macos-x86_64"
        return None
    if system.startswith("linux"):
        if machine in ("x86_64", "amd64"):
            return "linux-x86_64"
        if machine in ("aarch64", "arm64"):
            return "linux-aarch64"
        return None
    return None


def platform_entry(system: str | None = None, machine: str | None = None) -> dict | None:
    key = platform_key(system, machine)
    if key is None:
        return None
    return {**_MANIFEST[key], "platform": key}


def _dir_size(root: Path) -> int:
    try:
        stat = root.stat()
    except OSError:
        return 0
    key = (str(root), stat.st_mtime_ns)
    cached = _SIZE_CACHE.get(key)
    if cached is not None:
        return cached
    total = 0
    for path in root.rglob("*"):
        try:
            if path.is_file():
                total += path.stat().st_size
        except OSError:
            continue
    _SIZE_CACHE[key] = total
    return total


def _pymupdf_available() -> bool:
    try:
        import fitz  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def _data_dir(data_dir: str | os.PathLike | None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    from app.config import settings

    return Path(settings.data_dir)


def component_status(*, data_dir: str | os.PathLike | None = None) -> dict:
    """组件状态：探测结果、来源、组件目录占用、平台安装包与能力。"""
    base = _data_dir(data_dir)
    root = component_root(base)
    engine = detect_office_engine(data_dir=base)
    version = office_engine_version(engine.executable) if engine.installed else ""
    entry = platform_entry()
    try:
        system_detected = any(Path(c).is_file() for c in _system_candidates())
    except Exception:  # noqa: BLE001
        system_detected = False
    return {
        "installed": engine.installed,
        "source": engine.source,
        "version": version,
        "component_version": COMPONENT_VERSION,
        "error": engine.error,
        "component": {
            "installed": root.exists(),
            "path": str(root),
            "size_bytes": _dir_size(root) if root.exists() else 0,
        },
        "system": {
            "detected": system_detected,
            "disabled": system_disabled_marker(base).exists(),
        },
        "platform": {
            "key": platform_key(),
            "supported": entry is not None,
            "entry": entry,
        },
        "capabilities": {
            "text_extract": True,
            "legacy_convert": engine.installed,
            "pdf_render": _pymupdf_available(),
            "office_render": engine.installed and _pymupdf_available(),
        },
        "state": dict(_STATE),
    }


# ── 下载与解包 ─────────────────────────────────────────────────────────────


async def _download(url: str, dest: str, progress) -> None:
    import httpx

    done = 0
    total = 0
    timeout = httpx.Timeout(_DOWNLOAD_TIMEOUT, connect=20.0)
    async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            total = int(response.headers.get("content-length") or 0)
            progress("downloading", done, total)
            with open(dest, "wb") as handle:
                async for chunk in response.aiter_bytes(_CHUNK):
                    if not chunk:
                        continue
                    handle.write(chunk)
                    done += len(chunk)
                    progress("downloading", done, total)
    progress("downloading", done, total)


def _sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_dest(dest: Path, name: str) -> Path | None:
    """解包目标路径必须落在 dest 内；拒绝绝对路径、父目录与空名。"""
    cleaned = str(name or "").replace("\\", "/").lstrip("./")
    if not cleaned or cleaned.startswith("/") or ".." in Path(cleaned).parts:
        return None
    target = dest / cleaned
    try:
        resolved = target.resolve()
        base = dest.resolve()
    except OSError:
        return None
    if resolved != base and base not in resolved.parents:
        return None
    return target


def extract_deb(deb_path: Path, dest_dir: Path) -> None:
    """解开一个 .deb（ar 归档）里的 data.tar.* 到 dest_dir；不依赖 dpkg。"""
    raw = deb_path.read_bytes()
    if not raw.startswith(b"!<arch>\n"):
        raise OfficeComponentError("deb 包格式无效")
    offset = 8
    found = False
    while offset + 60 <= len(raw):
        header = raw[offset:offset + 60]
        try:
            name = header[0:16].decode("ascii", "replace").strip().rstrip("/")
            size = int(header[48:58].decode("ascii", "replace").strip() or "0")
        except ValueError as e:
            raise OfficeComponentError("deb 包头无效") from e
        offset += 60
        data = raw[offset:offset + size]
        offset += size + (size % 2)
        if not name.startswith("data.tar"):
            continue
        found = True
        try:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tf:
                for member in tf.getmembers():
                    target = _safe_dest(dest_dir, member.name)
                    if target is None:
                        continue
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                    elif member.isfile():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        source = tf.extractfile(member)
                        if source is None:
                            continue
                        with open(target, "wb") as handle:
                            shutil.copyfileobj(source, handle)
                        try:
                            os.chmod(target, member.mode & 0o777)
                        except OSError:
                            pass
                    # 符号链接与硬链接跳过：组件只执行真实二进制，链接可能指向宿主路径。
        except (tarfile.TarError, OSError) as e:
            raise OfficeComponentError(f"deb 数据解压失败：{e}") from e
        break
    if not found:
        raise OfficeComponentError("deb 包里没有 data.tar 成员")


def unpack_linux_deb_tarball(archive_path: str | os.PathLike, dest_dir: str | os.PathLike) -> None:
    """解开官方 Linux deb 合集 tar.gz 里的所有 .deb 到 dest_dir。"""
    target = Path(dest_dir)
    target.mkdir(parents=True, exist_ok=True)
    try:
        tf = tarfile.open(archive_path, "r:gz")
    except (tarfile.TarError, OSError) as e:
        raise OfficeComponentError(f"安装包解压失败：{e}") from e
    with tf:
        deb_count = 0
        with tempfile.TemporaryDirectory(prefix="copree-office-deb-") as tmp:
            for member in tf.getmembers():
                if not member.isfile() or not member.name.lower().endswith(".deb"):
                    continue
                source = tf.extractfile(member)
                if source is None:
                    continue
                deb_path = Path(tmp) / f"{deb_count}-{Path(member.name).name}"
                with open(deb_path, "wb") as handle:
                    shutil.copyfileobj(source, handle)
                extract_deb(deb_path, target)
                deb_path.unlink(missing_ok=True)
                deb_count += 1
        if deb_count == 0:
            raise OfficeComponentError("安装包里没有 deb 文件")


def _run_checked(command: list[str], *, timeout: float = _UNPACK_TIMEOUT) -> None:
    try:
        proc = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout,
        )
    except FileNotFoundError as e:
        raise OfficeComponentError(f"系统缺少解包工具：{command[0]}") from e
    except subprocess.TimeoutExpired as e:
        raise OfficeComponentError(f"解包命令超时（{int(timeout)} 秒）") from e
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[:300]
        raise OfficeComponentError(
            f"解包命令失败（退出码 {proc.returncode}）" + (f"：{detail}" if detail else "")
        )


def unpack_windows_msi(archive_path: str | os.PathLike, dest_dir: str | os.PathLike) -> None:
    """用 msiexec 管理安装把 MSI 解包到组件目录，不写系统注册表与系统目录。"""
    target = Path(dest_dir)
    target.mkdir(parents=True, exist_ok=True)
    _run_checked([
        "msiexec", "/a", str(archive_path), "/qn", f"TARGETDIR={target}",
    ])


def unpack_macos_dmg(archive_path: str | os.PathLike, dest_dir: str | os.PathLike) -> None:
    """挂载官方 dmg 并复制 LibreOffice.app 到组件目录。"""
    target = Path(dest_dir)
    target.mkdir(parents=True, exist_ok=True)
    mount = Path(tempfile.mkdtemp(prefix="copree-office-dmg-"))
    attached = False
    try:
        _run_checked([
            "hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mount),
            str(archive_path),
        ])
        attached = True
        app = mount / "LibreOffice.app"
        if not app.is_dir():
            raise OfficeComponentError("dmg 里没有 LibreOffice.app")
        shutil.copytree(app, target / "LibreOffice.app", symlinks=True)
    finally:
        if attached:
            try:
                subprocess.run(
                    ["hdiutil", "detach", str(mount), "-quiet"],
                    capture_output=True, timeout=_UNPACK_TIMEOUT,
                )
            except Exception:  # noqa: BLE001 —— 卸载挂载点失败不应掩盖复制结果
                pass
        shutil.rmtree(mount, ignore_errors=True)


def _unpacker_for(entry: dict):
    kind = entry.get("kind")
    if kind == "deb_tar":
        return lambda archive, dest: unpack_linux_deb_tarball(archive, dest)
    if kind == "msi":
        return lambda archive, dest: unpack_windows_msi(archive, dest)
    if kind == "dmg":
        return lambda archive, dest: unpack_macos_dmg(archive, dest)
    raise OfficeComponentError(f"不支持的组件包类型：{kind}")


def _mark_state(**values) -> None:
    _STATE.update(values)


async def install_component(
    *,
    data_dir: str | os.PathLike | None = None,
    entry: dict | None = None,
    downloader=None,
    unpacker=None,
    root: str | os.PathLike | None = None,
) -> dict:
    """下载、校验、解包并原子替换数据目录组件；失败保留现有组件并记录原因。"""
    base = _data_dir(data_dir)
    selected = entry or platform_entry()
    if selected is None:
        raise OfficeComponentError("当前平台没有可用的 LibreOffice 组件包")
    target_root = Path(root) if root is not None else component_root(base)
    components_dir = target_root.parent
    downloads = components_dir / ".downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    archive = downloads / selected["filename"]
    staging = components_dir / f".libreoffice.tmp-{uuid.uuid4().hex[:8]}"

    def report(phase: str, downloaded: int = 0, total: int = 0) -> None:
        _mark_state(phase=phase, downloaded=int(downloaded), total=int(total))

    _mark_state(
        installing=True, phase="starting", downloaded=0, total=0, error="",
        platform=str(selected.get("platform") or platform_key() or ""),
        version=str(selected.get("version") or ""),
    )
    try:
        report("downloading")
        download_fn = downloader or _download
        result = download_fn(selected["url"], str(archive), report)
        if inspect.isawaitable(result):
            await result
        report("verifying")
        actual = _sha256_of_file(archive)
        expected = str(selected.get("sha256") or "").lower()
        if actual != expected:
            raise OfficeComponentError("组件包校验失败（SHA-256 不匹配），已保留现有组件")
        report("extracting")
        staging.mkdir(parents=True, exist_ok=True)
        unpack_fn = unpacker or _unpacker_for(selected)
        result = unpack_fn(str(archive), staging)
        if inspect.isawaitable(result):
            await result
        if find_component_executable(staging) is None:
            raise OfficeComponentError("组件包解压后未找到 soffice 可执行文件，已保留现有组件")
        backup = components_dir / f".libreoffice.old-{uuid.uuid4().hex[:8]}"
        if target_root.exists():
            target_root.rename(backup)
        staging.rename(target_root)
        shutil.rmtree(backup, ignore_errors=True)
        archive.unlink(missing_ok=True)
        report("done")
        return component_status(data_dir=base)
    except OfficeComponentError as e:
        shutil.rmtree(staging, ignore_errors=True)
        _mark_state(phase="failed", error=str(e))
        raise
    except Exception as e:  # noqa: BLE001 —— 网络与系统调用失败统一转为可读原因
        shutil.rmtree(staging, ignore_errors=True)
        _mark_state(phase="failed", error=f"组件安装失败：{e}")
        raise OfficeComponentError(f"组件安装失败：{e}") from e
    finally:
        _mark_state(installing=False)


async def uninstall_component(*, data_dir: str | os.PathLike | None = None) -> dict:
    """删除数据目录组件；系统或镜像内置组件不在卸载范围，显示为随部署提供。"""
    if _STATE.get("installing"):
        raise OfficeComponentError("组件正在安装中，请等待安装结束后再卸载")
    base = _data_dir(data_dir)
    root = component_root(base)
    if root.exists():
        shutil.rmtree(root)
    _mark_state(phase="idle", downloaded=0, total=0, error="")
    return component_status(data_dir=base)


def set_system_component_enabled(enabled: bool, *, data_dir: str | os.PathLike | None = None) -> dict:
    """停用或启用系统来源的 LibreOffice；只写数据目录标记，不改系统安装。"""
    base = _data_dir(data_dir)
    marker = system_disabled_marker(base)
    if enabled:
        marker.unlink(missing_ok=True)
    else:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("1", encoding="utf-8")
    return component_status(data_dir=base)


def start_install(*, data_dir: str | os.PathLike | None = None) -> dict:
    """在后台启动安装任务并返回当前状态；同一时刻只允许一个安装任务。"""
    global _INSTALL_TASK
    if _STATE.get("installing"):
        raise OfficeComponentError("组件正在安装中，请等待安装结束")
    entry = platform_entry()
    if entry is None:
        raise OfficeComponentError("当前平台没有可用的 LibreOffice 组件包")
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError as e:
        raise OfficeComponentError("组件安装需要在事件循环内启动") from e
    _mark_state(
        installing=True, phase="starting", downloaded=0, total=0, error="",
        platform=entry["platform"], version=entry["version"],
    )

    async def _job() -> None:
        try:
            await install_component(data_dir=data_dir, entry=entry)
        except Exception as e:  # noqa: BLE001 —— 失败原因已写入状态
            logger.warning("LibreOffice 组件安装失败: %s", e)

    _INSTALL_TASK = loop.create_task(_job())
    return component_status(data_dir=data_dir)

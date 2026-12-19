"""LibreOffice 可选组件：探测与转换入口。

探测顺序固定为环境变量、数据目录组件、系统安装；系统来源可停用，停用只影响系统来源，
不影响环境变量与数据目录组件。未安装时调用方得到带安装提示的错误，不抛底层异常。

转换在独立子进程中执行：输入复制到临时目录、使用独立用户配置目录、超时后终止进程组、
并发数由进程内信号量限制为 2。
"""
from __future__ import annotations

import asyncio
import logging
import os
import platform
import shutil
import signal
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

ENV_VAR = "LIBREOFFICE_PATH"
SYSTEM_DISABLED_MARKER = ".libreoffice-system.disabled"
MAX_CONCURRENCY = 2
CONVERT_TIMEOUT_SECONDS = 90
_VERSION_TIMEOUT_SECONDS = 10

_SEMAPHORE = threading.BoundedSemaphore(MAX_CONCURRENCY)
_VERSION_CACHE: dict[tuple[str, int], str] = {}


class OfficeEngineError(RuntimeError):
    """LibreOffice 组件不可用或转换失败；message 可直接展示给管理员与用户。"""


@dataclass(frozen=True)
class OfficeEngine:
    installed: bool
    source: str                      # env | component | system | disabled | missing
    executable: str = ""
    version: str = ""
    error: str = ""


def _data_dir(data_dir: str | os.PathLike | None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    from app.config import settings

    return Path(settings.data_dir)


def component_root(data_dir: str | os.PathLike | None = None) -> Path:
    return _data_dir(data_dir) / "components" / "libreoffice"


def system_disabled_marker(data_dir: str | os.PathLike | None = None) -> Path:
    return _data_dir(data_dir) / "components" / SYSTEM_DISABLED_MARKER


def _is_executable(path: Path) -> bool:
    if not path.is_file():
        return False
    if os.name == "nt":
        return True
    return os.access(path, os.X_OK)


def find_component_executable(root: str | os.PathLike) -> Path | None:
    """在组件目录里找出 soffice 可执行文件，兼容三种桌面布局与 Linux deb 解包布局。"""
    base = Path(root)
    if not base.exists():
        return None
    direct = [
        base / "program" / "soffice",
        base / "program" / "soffice.exe",
        base / "LibreOffice.app" / "Contents" / "MacOS" / "soffice",
        base / "usr" / "lib" / "libreoffice" / "program" / "soffice",
        base / "usr" / "bin" / "soffice",
        base / "soffice",
        base / "soffice.exe",
    ]
    for candidate in direct:
        if _is_executable(candidate):
            return candidate
    for pattern in ("opt/libreoffice*/program/soffice", "*/program/soffice.exe"):
        for candidate in sorted(base.glob(pattern)):
            if _is_executable(candidate):
                return candidate
    for name in ("soffice", "soffice.exe"):
        for candidate in sorted(base.rglob(name)):
            if _is_executable(candidate):
                return candidate
    return None


def _system_candidates() -> list[str]:
    """系统上可能安装的 LibreOffice 可执行文件（不保证存在）。"""
    found: list[str] = []
    for name in ("soffice", "libreoffice"):
        path = shutil.which(name)
        if path and path not in found:
            found.append(path)
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if base:
                found.append(str(Path(base) / "LibreOffice" / "program" / "soffice.exe"))
    elif platform.system() == "Darwin":
        found.append("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    else:
        found.extend([
            "/usr/lib/libreoffice/program/soffice",
            "/usr/bin/soffice",
            "/usr/bin/libreoffice",
            "/opt/libreoffice/program/soffice",
        ])
        found.extend(str(p) for p in sorted(Path("/opt").glob("libreoffice*/program/soffice")))
    return found


def _resolve_configured_path(value: str) -> tuple[Path | None, str]:
    raw = Path(os.path.expanduser(str(value).strip()))
    if not raw.exists():
        return None, f"{ENV_VAR} 指向的路径不存在：{raw}"
    if raw.is_dir():
        found = find_component_executable(raw)
        if found is None:
            return None, f"{ENV_VAR} 指向的目录里没有 soffice 可执行文件：{raw}"
        return found, ""
    if not _is_executable(raw):
        return None, f"{ENV_VAR} 指向的文件不可执行：{raw}"
    return raw, ""


def detect_office_engine(
    *,
    data_dir: str | os.PathLike | None = None,
    env: dict | None = None,
    system_candidates: list[str] | None = None,
) -> OfficeEngine:
    """按固定顺序探测 LibreOffice；env 显式传入时只在其中查找，用于测试与离线覆盖。"""
    env_map = os.environ if env is None else env
    configured = str(env_map.get(ENV_VAR) or "").strip()
    if configured:
        path, error = _resolve_configured_path(configured)
        if path is None:
            return OfficeEngine(installed=False, source="env", error=error)
        return OfficeEngine(installed=True, source="env", executable=str(path))

    component = find_component_executable(component_root(data_dir))
    if component is not None:
        return OfficeEngine(installed=True, source="component", executable=str(component))

    if system_disabled_marker(data_dir).exists():
        return OfficeEngine(installed=False, source="disabled")

    candidates = _system_candidates() if system_candidates is None else system_candidates
    for raw in candidates:
        candidate = Path(raw)
        if _is_executable(candidate):
            return OfficeEngine(installed=True, source="system", executable=str(candidate))
    return OfficeEngine(installed=False, source="missing")


def _version_of(executable: str) -> str:
    path = Path(executable)
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        key = (str(path), 0)
    cached = _VERSION_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        proc = subprocess.run(
            [str(path), "--version"],
            capture_output=True, text=True, timeout=_VERSION_TIMEOUT_SECONDS,
        )
    except Exception:  # noqa: BLE001 —— 版本探测失败不阻断能力判断
        _VERSION_CACHE[key] = ""
        return ""
    line = next((ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()), "")
    _VERSION_CACHE[key] = line
    return line


def office_engine_version(executable: str) -> str:
    return _version_of(executable) if executable else ""


def _missing_error(engine: OfficeEngine) -> OfficeEngineError:
    if engine.source == "disabled":
        return OfficeEngineError(
            "系统 LibreOffice 组件已停用；管理员可在「设置 → 文档处理」启用或安装组件。"
        )
    if engine.error:
        return OfficeEngineError(
            f"LibreOffice 组件配置无效：{engine.error}。管理员可在「设置 → 文档处理」修正。"
        )
    return OfficeEngineError(
        "未安装文档处理组件（LibreOffice）；管理员可在「设置 → 文档处理」安装。"
    )


def _run_convert(executable: str, source: Path, target: str, timeout: float) -> tuple[bool, bytes, str]:
    """在独立进程里转换；返回 (是否超时, 输出字节, 错误文本)。"""
    from urllib.parse import quote

    work = Path(tempfile.mkdtemp(prefix="copree-office-"))
    try:
        suffix = source.suffix or ".bin"
        input_copy = work / f"source{suffix}"
        shutil.copyfile(source, input_copy)
        out_dir = work / "out"
        out_dir.mkdir()
        profile = work / "profile"
        profile.mkdir()
        profile_uri = "file:///" + quote(profile.as_posix().lstrip("/"), safe="/:")
        command = [
            executable,
            "--headless",
            "--norestore",
            "--nolockcheck",
            "--nodefault",
            "--nofirststartwizard",
            f"-env:UserInstallation={profile_uri}",
            "--convert-to",
            target,
            "--outdir",
            str(out_dir),
            str(input_copy),
        ]
        env = dict(os.environ)
        env["HOME"] = str(work)
        env["TMPDIR"] = str(work)
        if os.name == "nt":
            env["USERPROFILE"] = str(work)
        else:
            env.setdefault("SAL_USE_VCLPLUGIN", "svp")
        proc = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(work),
            env=env,
            start_new_session=(os.name != "nt"),
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name != "nt":
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    proc.kill()
            else:
                proc.kill()
            try:
                proc.communicate(timeout=5)
            except Exception:  # noqa: BLE001
                pass
            return True, b"", ""
        if proc.returncode != 0:
            detail = (stderr or b"").decode("utf-8", "replace").strip()
            detail = detail.splitlines()[-1][:200] if detail else ""
            return False, b"", f"退出码 {proc.returncode}" + (f"：{detail}" if detail else "")
        outputs = sorted(
            p for p in out_dir.iterdir()
            if p.is_file() and p.suffix.lower() == f".{target.lower()}"
        )
        if not outputs:
            detail = (stderr or b"").decode("utf-8", "replace").strip()[:200]
            return False, b"", "转换未生成输出文件" + (f"：{detail}" if detail else "")
        return False, outputs[0].read_bytes(), ""
    finally:
        shutil.rmtree(work, ignore_errors=True)


def convert_document_sync(
    src_path: str | os.PathLike,
    *,
    target: str,
    timeout: float = CONVERT_TIMEOUT_SECONDS,
    engine: OfficeEngine | None = None,
    data_dir: str | os.PathLike | None = None,
    env: dict | None = None,
) -> bytes:
    """同步转换入口（供线程与抽取器调用）。"""
    source = Path(src_path)
    if not source.is_file():
        raise OfficeEngineError("源文件不存在或无法访问")
    active = engine or detect_office_engine(data_dir=data_dir, env=env)
    if not active.installed:
        raise _missing_error(active)
    with _SEMAPHORE:
        timed_out, payload, error = _run_convert(active.executable, source, target, timeout)
    if timed_out:
        raise OfficeEngineError(f"LibreOffice 转换超时（{int(timeout)} 秒）")
    if error:
        raise OfficeEngineError(f"LibreOffice 转换失败：{error}")
    return payload


async def convert_document(
    src_path: str | os.PathLike,
    *,
    target: str,
    timeout: float = CONVERT_TIMEOUT_SECONDS,
    engine: OfficeEngine | None = None,
    data_dir: str | os.PathLike | None = None,
    env: dict | None = None,
) -> bytes:
    """异步转换入口：同步实现放进线程，避免阻塞事件循环。"""
    return await asyncio.to_thread(
        convert_document_sync,
        src_path, target=target, timeout=timeout,
        engine=engine, data_dir=data_dir, env=env,
    )

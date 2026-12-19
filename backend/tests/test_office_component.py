"""LibreOffice 可选组件：探测、转换、安装与卸载。

钉住的边界：
- 探测顺序是环境变量、数据目录组件、系统安装；系统来源可停用，停用不影响组件；
- 缺失或配置错误的组件给出可读原因，不回退到另一个来源掩盖错误；
- 转换走独立子进程，超时与失败有明确错误；
- 有组件时旧格式转换与页图渲染可用；没有组件时旧格式返回 needs_component；
- 组件安装校验 SHA-256，校验失败不改动已安装目录，卸载删除组件目录；
- Linux deb 包用纯 Python 解包，Windows/macOS 用系统命令解包。
"""
from __future__ import annotations

import hashlib
import io
import os
import stat
import tarfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.anyio


def _write_exe(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _touch_exe(path: Path) -> Path:
    return _write_exe(path, "#!/bin/sh\nexit 0\n")


# ═══════════════════════════════════════════════════════════════
# 探测
# ═══════════════════════════════════════════════════════════════


def _detect(tmp_path, monkeypatch, **kwargs):
    from app.services.content.office_engine import detect_office_engine

    monkeypatch.delenv("LIBREOFFICE_PATH", raising=False)
    return detect_office_engine(data_dir=str(tmp_path), **kwargs)


def test_engine_prefers_env_over_component_and_system(tmp_path, monkeypatch):
    env_exe = _touch_exe(tmp_path / "env" / "soffice")
    comp_exe = _touch_exe(tmp_path / "components" / "libreoffice" / "program" / "soffice")
    sys_exe = _touch_exe(tmp_path / "system" / "soffice")
    engine = _detect(
        tmp_path, monkeypatch,
        env={"LIBREOFFICE_PATH": str(env_exe)}, system_candidates=[str(sys_exe)],
    )
    assert engine.installed and engine.source == "env"
    assert Path(engine.executable) == env_exe
    assert Path(comp_exe).exists()


def test_engine_uses_component_then_system(tmp_path, monkeypatch):
    comp_exe = _touch_exe(tmp_path / "components" / "libreoffice" / "program" / "soffice")
    sys_exe = _touch_exe(tmp_path / "system" / "soffice")
    engine = _detect(tmp_path, monkeypatch, env={}, system_candidates=[str(sys_exe)])
    assert engine.installed and engine.source == "component"
    assert Path(engine.executable) == comp_exe

    comp_exe.unlink()
    engine = _detect(tmp_path, monkeypatch, env={}, system_candidates=[str(sys_exe)])
    assert engine.installed and engine.source == "system"
    assert Path(engine.executable) == sys_exe


def test_engine_ignores_system_when_disabled_but_keeps_component(tmp_path, monkeypatch):
    sys_exe = _touch_exe(tmp_path / "system" / "soffice")
    marker = tmp_path / "components" / ".libreoffice-system.disabled"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("1")

    engine = _detect(tmp_path, monkeypatch, env={}, system_candidates=[str(sys_exe)])
    assert not engine.installed and engine.source == "disabled"

    comp_exe = _touch_exe(tmp_path / "components" / "libreoffice" / "program" / "soffice")
    engine = _detect(tmp_path, monkeypatch, env={}, system_candidates=[str(sys_exe)])
    assert engine.installed and engine.source == "component"
    assert Path(engine.executable) == comp_exe


def test_engine_invalid_env_reports_error_and_does_not_fall_back(tmp_path, monkeypatch):
    sys_exe = _touch_exe(tmp_path / "system" / "soffice")
    missing = tmp_path / "no-such-soffice"
    engine = _detect(
        tmp_path, monkeypatch,
        env={"LIBREOFFICE_PATH": str(missing)}, system_candidates=[str(sys_exe)],
    )
    assert not engine.installed and engine.source == "env"
    assert "不存在" in engine.error


def test_engine_env_directory_points_to_executable(tmp_path, monkeypatch):
    exe = _touch_exe(tmp_path / "libreoffice" / "program" / "soffice")
    engine = _detect(
        tmp_path, monkeypatch,
        env={"LIBREOFFICE_PATH": str(exe.parent.parent)}, system_candidates=[],
    )
    assert engine.installed and Path(engine.executable) == exe


def test_component_layouts_are_found(tmp_path):
    from app.services.content.office_engine import find_component_executable

    win = _touch_exe(tmp_path / "win" / "program" / "soffice.exe")
    assert find_component_executable(tmp_path / "win") == win

    mac = _touch_exe(tmp_path / "mac" / "LibreOffice.app" / "Contents" / "MacOS" / "soffice")
    assert find_component_executable(tmp_path / "mac") == mac

    linux = _touch_exe(tmp_path / "linux" / "opt" / "libreoffice25.8" / "program" / "soffice")
    assert find_component_executable(tmp_path / "linux") == linux

    assert find_component_executable(tmp_path / "empty") is None


async def test_convert_document_runs_libreoffice_and_returns_bytes(tmp_path):
    from app.services.content.office_engine import convert_document

    fake = _write_exe(tmp_path / "soffice", """#!/bin/sh
outdir=""
target=""
input=""
while [ $# -gt 0 ]; do
  case "$1" in
    --outdir) outdir="$2"; shift 2 ;;
    --convert-to) target="$2"; shift 2 ;;
    --*) shift ;;
    *) input="$1"; shift ;;
  esac
done
base=$(basename "$input")
name="${base%.*}"
printf 'CONVERTED:%s:%s' "$target" "$(cat "$input")" > "$outdir/$name.$target"
""")
    src = tmp_path / "sample.doc"
    src.write_bytes(b"legacy-body")
    env = {"LIBREOFFICE_PATH": str(fake)}
    out = await convert_document(src, target="docx", env=env)
    assert out == b"CONVERTED:docx:legacy-body"


async def test_convert_document_timeout_is_reported(tmp_path):
    from app.services.content.office_engine import OfficeEngineError, convert_document

    fake = _write_exe(tmp_path / "soffice", "#!/bin/sh\nsleep 5\n")
    src = tmp_path / "sample.doc"
    src.write_bytes(b"x")
    with pytest.raises(OfficeEngineError, match="超时"):
        await convert_document(
            src, target="pdf", env={"LIBREOFFICE_PATH": str(fake)}, timeout=0.2,
        )


async def test_convert_document_missing_component_mentions_install(tmp_path):
    from app.services.content.office_engine import (
        OfficeEngine, OfficeEngineError, convert_document,
    )

    src = tmp_path / "sample.doc"
    src.write_bytes(b"x")
    engine = OfficeEngine(installed=False, source="missing")
    with pytest.raises(OfficeEngineError, match="文档处理组件"):
        await convert_document(src, target="pdf", engine=engine)


# ═══════════════════════════════════════════════════════════════
# 清单与安装
# ═══════════════════════════════════════════════════════════════


def test_manifest_covers_supported_platforms_with_checksums():
    from app.services.content.office_component import component_manifest

    manifest = component_manifest()
    for key in ("windows-x86_64", "macos-x86_64", "macos-aarch64",
                "linux-x86_64", "linux-aarch64"):
        entry = manifest.get(key)
        assert entry, f"缺少平台条目：{key}"
        assert entry["version"] == "25.8.7"
        assert len(entry["sha256"]) == 64
        assert entry["url"].startswith("https://")
        assert entry["filename"]


def _make_ar_deb(data_files: dict[str, tuple[bytes, int]]) -> bytes:
    """构造最小 .deb：ar 归档里只放 data.tar.gz。"""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, (content, mode) in data_files.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(content)
            info.mode = mode
            tf.addfile(info, io.BytesIO(content))
    data = buf.getvalue()
    out = io.BytesIO()
    out.write(b"!<arch>\n")
    header = (
        f"{'data.tar.gz':<16}{'0':<12}{'0':<6}{'0':<6}"
        f"{'100644':<8}{len(data):<10}`\n"
    ).encode()
    out.write(header)
    out.write(data)
    if len(data) % 2:
        out.write(b"\n")
    return out.getvalue()


def test_linux_deb_tarball_unpacks_without_system_tools(tmp_path):
    from app.services.content.office_component import unpack_linux_deb_tarball

    deb = _make_ar_deb({
        "opt/libreoffice25.8/program/soffice": (b"#!/bin/sh\nexit 0\n", 0o755),
        "usr/lib/libreoffice/share/readme.txt": (b"hi", 0o644),
    })
    archive = tmp_path / "bundle.tar.gz"
    with tarfile.open(archive, "w:gz") as tf:
        info = tarfile.TarInfo(name="LibreOffice_25.8.7/DEBS/libreoffice-core.deb")
        info.size = len(deb)
        tf.addfile(info, io.BytesIO(deb))
    dest = tmp_path / "out"
    unpack_linux_deb_tarball(archive, dest)
    exe = dest / "opt" / "libreoffice25.8" / "program" / "soffice"
    assert exe.is_file() and exe.stat().st_mode & stat.S_IXUSR
    assert (dest / "usr" / "lib" / "libreoffice" / "share" / "readme.txt").read_text() == "hi"


async def test_install_verifies_sha_and_keeps_existing_on_mismatch(tmp_path):
    from app.services.content.office_component import OfficeComponentError, install_component

    root = tmp_path / "components" / "libreoffice"
    _touch_exe(root / "program" / "soffice")
    payload = b"not-the-expected-archive"
    entry = {
        "version": "25.8.7", "filename": "fake.tar.gz", "sha256": "0" * 64,
        "url": "https://example.invalid/fake.tar.gz", "kind": "deb_tar",
    }

    async def downloader(url, dest, progress):
        Path(dest).write_bytes(payload)
        progress("downloading", len(payload), len(payload))

    def unpacker(archive, dest):
        raise AssertionError("校验失败时不应解压")

    with pytest.raises(OfficeComponentError, match="校验"):
        await install_component(
            data_dir=str(tmp_path), entry=entry, downloader=downloader,
            unpacker=unpacker, root=root,
        )
    assert (root / "program" / "soffice").exists()


async def test_install_success_then_uninstall(tmp_path):
    from app.services.content.office_component import (
        component_status, install_component, uninstall_component,
    )
    from app.services.content.office_engine import detect_office_engine

    payload = b"archive-bytes"
    entry = {
        "version": "25.8.7", "filename": "fake.tar.gz",
        "sha256": hashlib.sha256(payload).hexdigest(),
        "url": "https://example.invalid/fake.tar.gz", "kind": "deb_tar",
    }

    async def downloader(url, dest, progress):
        Path(dest).write_bytes(payload)

    def unpacker(archive, dest):
        _touch_exe(Path(dest) / "program" / "soffice")

    await install_component(
        data_dir=str(tmp_path), entry=entry, downloader=downloader, unpacker=unpacker,
    )
    root = tmp_path / "components" / "libreoffice"
    assert (root / "program" / "soffice").exists()
    engine = detect_office_engine(
        data_dir=str(tmp_path), env={}, system_candidates=[],
    )
    assert engine.installed and engine.source == "component"

    status = component_status(data_dir=str(tmp_path))
    assert status["installed"] and status["source"] == "component"
    assert status["component"]["installed"]

    await uninstall_component(data_dir=str(tmp_path))
    assert not root.exists()
    status = component_status(data_dir=str(tmp_path))
    assert not status["component"]["installed"]


async def test_system_component_toggle(tmp_path, monkeypatch):
    from app.services.content.office_component import (
        component_status, set_system_component_enabled,
    )

    sys_exe = _touch_exe(tmp_path / "system" / "soffice")
    monkeypatch.setattr(
        "app.services.content.office_engine._system_candidates",
        lambda: [str(sys_exe)],
    )
    monkeypatch.delenv("LIBREOFFICE_PATH", raising=False)
    status = component_status(data_dir=str(tmp_path))
    assert status["installed"] and status["source"] == "system"

    set_system_component_enabled(False, data_dir=str(tmp_path))
    status = component_status(data_dir=str(tmp_path))
    assert not status["installed"] and status["source"] == "disabled"

    set_system_component_enabled(True, data_dir=str(tmp_path))
    status = component_status(data_dir=str(tmp_path))
    assert status["installed"] and status["source"] == "system"

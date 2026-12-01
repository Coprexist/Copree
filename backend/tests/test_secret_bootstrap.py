"""密钥自举的顺序与拒绝条件（见 utils/pure/secret_bootstrap.py 与 docs/dev/configuration.md）。

这层是"默认部署也能安全启动"的地基：顺序错一步，要么把用户显式设置的口令静默换掉，
要么让公开默认值蒙混过关。所以四个分支各钉一条。
"""
from pathlib import Path

import pytest

from app.utils.pure.secret_bootstrap import (
    ENV,
    FILE,
    GENERATED,
    UnsafeSecret,
    resolve_secret,
)


def _read(path: Path) -> str:
    """真实读盘：这层逻辑要测的就是"文件里的值有没有被正确取用"。"""
    return path.read_text(encoding="utf-8")


def _write(path: Path, value: str) -> None:
    """真实写盘：顺便验证"生成后确实落盘了"。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def _resolve(tmp_path, *, env_value="", name="db_password", generate=lambda: "generated-value", file_path=None):
    return resolve_secret(
        name=name,
        env_value=env_value,
        secrets_dir=tmp_path / ".secrets",
        file_path=file_path,
        read_text=_read,
        write_text=_write,
        generate=generate,
    )


def test_env_wins_and_is_not_written_to_disk(tmp_path):
    """显式给了就用它——即便文件里另有一个值，也不覆盖文件。"""
    target = tmp_path / ".secrets" / "db_password"
    _write(target, "from-file")

    resolved = _resolve(tmp_path, env_value="from-env")

    assert resolved.value == "from-env"
    assert resolved.source == ENV
    assert _read(target) == "from-file"


def test_public_default_is_rejected(tmp_path):
    """仓库里公开过的默认值不能当兜底：拒绝启动，而不是偷偷换成生成的。"""
    with pytest.raises(UnsafeSecret) as err:
        _resolve(tmp_path, env_value="change_me_please")

    # 报错要能指导下一步：说清变量名与现成的生成命令
    assert "DB_PASSWORD" in str(err.value)
    assert "openssl rand" in str(err.value)


def test_reads_persisted_file(tmp_path):
    """文件在就用文件：重启后口令/密钥保持不变（否则数据库连不上、所有人被登出）。"""
    _write(tmp_path / ".secrets" / "db_password", "persisted\n")

    resolved = _resolve(tmp_path)

    assert resolved.value == "persisted"
    assert resolved.source == FILE


def test_generates_and_persists_when_missing(tmp_path):
    """都没有就生成并落盘：下次启动读到的是同一个值。"""
    resolved = _resolve(tmp_path)

    assert resolved.value == "generated-value"
    assert resolved.source == GENERATED
    assert _read(tmp_path / ".secrets" / "db_password") == "generated-value"


def test_explicit_file_overrides_default_location(tmp_path):
    """进阶场景（K8s Secret 等）可直接指定文件，标准位置不参与。"""
    custom = tmp_path / "elsewhere" / "db_pass"
    _write(custom, "from-custom-file")

    resolved = _resolve(tmp_path, file_path=custom)

    assert resolved.value == "from-custom-file"
    assert resolved.source == FILE
    assert not (tmp_path / ".secrets").exists()


def test_unreadable_file_falls_back_to_generation(tmp_path):
    """读文件抛 OSError（权限/损坏）按"没有"处理，不让开机卡在读盘上。"""

    def unreadable(path: Path) -> str:
        raise OSError("permission denied")

    target = tmp_path / ".secrets" / "db_password"
    result = resolve_secret(
        name="db_password",
        env_value="",
        secrets_dir=tmp_path / ".secrets",
        file_path=target,
        read_text=unreadable,
        write_text=_write,
        generate=lambda: "fresh",
    )

    assert result.value == "fresh"
    assert result.source == GENERATED
    assert _read(target) == "fresh"

def test_settings_bootstrap_writes_secret_files(tmp_path, monkeypatch):
    """真实走一遍 Settings 的生成路径。

    单测只覆盖纯函数；os.replace、目录权限这类"只有真跑才会炸"的细节（2026-12-01 漏了
    import os 就是这么暴露的），靠这一条兜住。
    """
    for key in ("DB_PASSWORD", "DB_PASSWORD_FILE", "JWT_SECRET_KEY", "DATABASE_URL", "DATABASE_URL_SYNC"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)          # 别让仓库根的 .env 混进来
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u@127.0.0.1:5432/d")
    monkeypatch.setenv("DATABASE_URL_SYNC", "postgresql://u@127.0.0.1:5432/d")

    from app.config import Settings

    settings = Settings()

    secrets_dir = tmp_path / ".secrets"
    assert (secrets_dir / "db_password").read_text(encoding="utf-8").strip() == settings.db_password
    assert (secrets_dir / "jwt_secret").read_text(encoding="utf-8").strip() == settings.jwt_secret_key

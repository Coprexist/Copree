"""密钥自举：显式环境变量 > 持久化文件 > 自动生成 > 命中公开默认值则拒绝。

为什么要这一层（设计说明见 docs/dev/configuration.md）：

- 仓库里公开的默认口令（`change_me_please` 这类）不能是"能用"的兜底：代码是公开的，
  任何人都能用同一组口令伪造管理员登录，而 .env.example 里的注释容易被忽略；
- 但也不该逼用户先理解 .env 才能启动：多容器项目同样可以做到"零决策"，由程序自己生成
  并落盘（open-webui 就这么做：代码里不留硬编码默认值，启动脚本负责生成）；
- 所以来源排序是固定的：显式环境变量（进阶用户）> 持久化文件（上次生成的）> 生成（首次）
  > 命中公开默认值直接拒绝启动。

本模块只做纯逻辑，不碰文件系统：读写由调用方传进来，便于单测。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

# 来源标记：写进启动日志（"来源：generated" 就是在告诉你这是本次新生成的）
ENV = "env"
FILE = "file"
GENERATED = "generated"


@dataclass(frozen=True)
class SecretSpec:
    """一个密钥的全部元数据——新增密钥只在这里登记一行，别处不再散落名字与文案。"""

    env: str                       # 环境变量名（.env / compose 里的写法）
    file: str                      # data/.secrets/ 下的文件名
    generate_hint: str             # 拒绝启动时给用户的现成命令
    unsafe: frozenset[str]         # 仓库里公开过的默认值：出现即拒绝启动


# 目前需要自举的两项。加新的（比如将来外部存储的凭据）在这里登记即可。
SPECS: dict[str, SecretSpec] = {
    "db_password": SecretSpec(
        env="DB_PASSWORD",
        file="db_password",
        generate_hint="openssl rand -hex 16",
        unsafe=frozenset({"change_me", "change_me_please"}),
    ),
    "jwt_secret_key": SecretSpec(
        env="JWT_SECRET_KEY",
        file="jwt_secret",
        generate_hint="openssl rand -hex 32",
        unsafe=frozenset({
            "dev-secret-change-me",
            "change_me_to_a_random_secret_key_at_least_32_chars",
        }),
    ),
}


@dataclass(frozen=True)
class ResolvedSecret:
    """解析结果：值 + 它从哪来（写进启动日志，排查"为什么连不上库"时有用）。"""

    value: str
    source: str


class UnsafeSecret(RuntimeError):
    """用上了仓库里公开的默认值：拒绝启动，异常文案里带上改法。"""


def resolve_secret(
    *,
    name: str,
    env_value: str,
    secrets_dir: Path,
    read_text: Callable[[Path], str],
    write_text: Callable[[Path, str], None],
    generate: Callable[[], str],
    file_path: Path | None = None,
) -> ResolvedSecret:
    """按固定顺序解析一个密钥。

    - `env_value` 非空即最高优先级；等于公开默认值则抛 UnsafeSecret（不是"回退到生成"：
      用户明明填了东西，静默换掉会让他的 .env 与实际生效值不一致，更难排查）；
    - 否则读持久化文件（`file_path` 显式指定优先，否则用 `secrets_dir` 下该密钥的标准文件名）；
    - 都没有就生成一个并写进去（文件 0600，仅属主可读写）。
    """
    spec = SPECS[name]
    value = (env_value or "").strip()
    if value:
        if value in spec.unsafe:
            raise UnsafeSecret(_reject_message(spec, value))
        return ResolvedSecret(value=value, source=ENV)

    target = Path(file_path) if file_path else Path(secrets_dir) / spec.file
    try:
        if target.exists():
            stored = (read_text(target) or "").strip()
            if stored:
                return ResolvedSecret(value=stored, source=FILE)
    except OSError:
        # 读不出来（权限/损坏）当没有：下面的生成会覆盖它，且写失败会显式抛错
        pass

    generated = generate()
    write_text(target, generated)
    return ResolvedSecret(value=generated, source=GENERATED)


def _reject_message(spec: SecretSpec, value: str) -> str:
    """拒绝启动的文案：指出具体变量与两种可直接执行的改法。"""
    return (
        f"[SECURITY] {spec.env} 还是仓库里公开的默认值（{value!r}），拒绝启动。\n"
        f"  看过源码的人都能拿它伪造管理员登录，所以它不能当兜底。\n"
        f"  改法二选一：\n"
        f"    1) 把 .env 里 {spec.env} 这一行删掉（或留空），重新启动——会自动生成随机值并写到 data/.secrets/；\n"
        f"    2) 自己生成一个填进去：{spec.generate_hint}"
    )

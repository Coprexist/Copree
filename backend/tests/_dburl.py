"""测试库连接串的派生与准备（并行跑测试的基建）。

为什么单独一个模块：conftest 与 db_reset 都要判断「这个名字能不能删」，而判断只能有一份；
放 conftest 里会被 db_reset 反向 import（pytest 的 conftest 不是普通模块）。

并行跑法：pytest-xdist 每个 worker 一个库。为什么必须分开——migrated_db 是 session 级
drop_all + create_all，两个 worker 共用一个库就是互相清表（实测：同机两个 pytest 并行时
全量从 115 秒变 220 秒，并开始随机失败）。库名追加 _gw0 这类后缀，_test 前缀保持不变，
「只删测试库」的保护照旧成立。
"""
from __future__ import annotations

import re
from pathlib import Path

# 基准 _test，外加并行时的 _test_gw0 后缀；其它一律不算测试库
_TEST_DB_RE = re.compile(r"_test(?:_[A-Za-z0-9]+)?$")


def is_test_database(name: str) -> bool:
    """库名是不是测试库（唯一判据，删库与改 GUC 都过它）"""
    return bool(_TEST_DB_RE.search(str(name or "")))


def worker_url(url: str, worker: str) -> str:
    """给 worker 派生自己的库地址；worker 为空时原样返回（单进程跑法不变）"""
    worker = str(worker or "").strip()
    if not worker:
        return url
    from sqlalchemy.engine import make_url

    parsed = make_url(url)
    # 必须 render_as_string(hide_password=False)：str(URL) 默认把口令写成 ***，
    # 拼出来的连接串会直接认证失败（SQLAlchemy 的防泄漏默认值，不是 bug）。
    return parsed.set(database=f"{parsed.database}_{worker}").render_as_string(hide_password=False)


def with_password(url: str, secrets_dir: Path) -> str:
    """连接串没带口令时，从应用同一个自举来源补上。

    部署把口令从连接串里移走了（compose 只给 `ai_chat@postgres`，口令由
    `app/config.py` 的 `_bootstrap_secrets` 从 `data/.secrets/db_password` 读出来再拼回去）。
    测试库用的是同一个口令，所以测试基建要走同一条规则——否则 `ensure_database` 去连
    `postgres` 库时会报「no password supplied」，而那句错误离原因很远：它只在需要建库或
    改 GUC 的时候才出现，看起来像是测试代码坏了。

    读不到文件就原样返回：CI 与外部实例上 `TEST_DATABASE_URL` 自带口令，这里不介入。
    """
    from sqlalchemy.engine import make_url

    parsed = make_url(url)
    if parsed.password:
        return url
    try:
        password = (Path(secrets_dir) / "db_password").read_text().strip()
    except OSError:
        return url
    if not password:
        return url
    return parsed.set(password=password).render_as_string(hide_password=False)


def ensure_database(sync_url: str) -> None:
    """库不存在就建出来（并行 worker 的库没人手工建过）

    连同一个实例的 postgres 库执行 CREATE DATABASE：测试库的 owner 就是连接用户，不需要额外权限。
    没有库时 pytest 会报「database does not exist」，错误信息离原因很远，所以在这里提前建。
    """
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    parsed = make_url(sync_url)
    name = parsed.database
    admin_url = parsed.set(database="postgres").render_as_string(hide_password=False)
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": name},
            ).scalar()
            if not exists:
                # 库名来自配置，不是用户输入；标识符不能走参数绑定，只能成对加引号
                conn.execute(text(f'CREATE DATABASE "{name}"'))
    finally:
        engine.dispose()

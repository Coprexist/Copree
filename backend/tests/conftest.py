"""
pytest 全局配置 — 测试用独立数据库 ai_group_chat_test（不碰生产数据）

- 连接串**必须由环境变量提供**：真实口令不进仓库（历史版本曾把口令写死在此文件，
  已进 git 历史，口令没轮换过就等于公开）
- fixture `migrated_db`（session 级）：用模型 metadata `drop_all` + `create_all` 建全量表
  —— **不跑 alembic**（历史迁移链无法从空库重建，模型即 schema，见 docs/guides/test_strategy.md §8.3）
- 数据根目录在导入时指向临时目录：用例别写真实数据卷，非容器环境也写不动
- 域名解析在导入时换成常量表：用例的耗时不该由这台机器的 DNS 决定
"""
import ipaddress
import os
import socket
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).parent.parent  # backend/
TESTS_DIR = Path(__file__).parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(TESTS_DIR))       # 测试自己的基建（_dburl / db_reset），与生产包无关

from _dburl import ensure_database, is_test_database, with_password, worker_url  # noqa: E402


def _require_test_database_url() -> str:
    """测试库连接串必须显式传入（跑法见 docs/guides/test_strategy.md）。"""
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError(
            "缺少 TEST_DATABASE_URL：测试会 drop_all + TRUNCATE，必须显式指向测试库；"
            "跑法见 docs/guides/test_strategy.md"
        )
    return url


# 口令目录必须在改写 DATA_DIR 之前固化到独立变量。xdist 的 worker 进程继承的是
# 改写后的环境（DATA_DIR=临时目录），它 import 本模块时若照着 DATA_DIR 找 .secrets，
# 得到的是无口令的连接串；症状是 worker 报 fe_sendauth: no password supplied，
# 而串行跑完全正常，很容易误判成测试代码坏了。
_SECRETS_DIR = Path(
    os.environ.get("COPREE_DATA_ROOT") or os.environ.get("DATA_DIR") or "/app/data"
) / ".secrets"
os.environ["COPREE_DATA_ROOT"] = str(_SECRETS_DIR.parent)

# 并行跑（pytest-xdist）时每个 worker 用自己的库：migrated_db 是 session 级
# drop_all + create_all，共用一个库就是互相清表。单进程跑时 worker 为空、地址原样不变。
TEST_DATABASE_URL = with_password(
    worker_url(_require_test_database_url(), os.environ.get("PYTEST_XDIST_WORKER", "")),
    # 口令与运行中的应用同一个来源；路径取上面固化下来的 _SECRETS_DIR
    _SECRETS_DIR,
)
# sync 驱动由 async 连接串推导：少传一个环境变量，也少一处可写错的地方
TEST_DATABASE_URL_SYNC = (
    os.environ.get("TEST_DATABASE_URL_SYNC") or TEST_DATABASE_URL.replace("+asyncpg", "")
)

os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["DATABASE_URL_SYNC"] = TEST_DATABASE_URL_SYNC
os.environ["JWT_SECRET_KEY"] = "test-secret"


# 数据根目录指向临时目录：容器里它是挂载点 /app/data，非容器环境没有那个目录（CI runner 上
# 直接 PermissionError），而附件、脚本沙箱、插件与世界目录都从它派生。必须设在任何 app 模块
# 导入之前 —— app.paths 在 import 时就把整套布局定下来了。
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="copree-test-data-")
# 头像目录也必须隔离：它默认硬编码 /app/uploads/avatars（不在 DATA_DIR 之下），
# 任何用例只要碰到上传或清理（哪怕忘了自己 patch）就会动到真实头像——
# 2026-10-23 就被「清理无引用头像」整批搬走过一次，全站头像变成碎图。
os.environ["AVATARS_DIR"] = os.path.join(os.environ["DATA_DIR"], "avatars")


# 公网域名在测试里解析成常量，不碰真实 DNS。
# 为什么：url_guard.is_private_target() 对域名做一次真实解析（生产行为就是如此），于是任何拿
# example.com 写条件的用例都要等一次解析；本机解析不到时那次等待是 16 秒（2026-10-28 实测：
# example.com 16.01s，"Temporary failure in name resolution"），两个探针用例各 16s，加上其它
# 碰到出站守卫的用例，全量被拖慢 30 秒以上，还随网络状况漂移（同一份代码昨天 90 秒、今天 124 秒）。
# 什么不吃常量：单段名字（postgres / ai_group_postgres 这类容器服务名，测试库就挂在它上面）、
# IP 字面量、回环与 .local/.internal 这类本机名字。
TEST_DNS_PUBLIC_IP = "93.184.216.34"     # 任意公网地址；用它只为回答"算不算内网"
_real_getaddrinfo = socket.getaddrinfo


def _needs_real_dns(name: str) -> bool:
    if "." not in name or name.endswith((".local", ".internal", ".lan", ".home")):
        return True                      # 容器服务名、本机名字：真实解析
    try:
        ipaddress.ip_address(name.strip("[]"))
        return True                      # IP 字面量：没有可解析的东西
    except ValueError:
        return False                     # 公网域名：吃常量


def _fake_getaddrinfo(host, port, *args, **kwargs):
    if _needs_real_dns(str(host).lower()):
        return _real_getaddrinfo(host, port, *args, **kwargs)
    return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "",
             (TEST_DNS_PUBLIC_IP, port or 0))]


socket.getaddrinfo = _fake_getaddrinfo


def _tune_test_db() -> None:
    """测试库单条 GUC：synchronous_commit=off。

    测试全是「建几条数据 → 断言 → 清掉」的短小写入，每次提交都等 WAL 落盘纯属浪费；
    关掉后提交只写 WAL、不等 flush（崩溃可能丢最后几条，测试库无所谓）。
    只改 TEST_DATABASE_URL 指向的库，且**必须**以 _test 结尾——同一个 PostgreSQL 实例上
    就是生产库，改错会拖累线上。写在这里而不是让人手动 ALTER，是为了换机器跑测试时自动生效。
    """
    from sqlalchemy import create_engine, text

    db_name = TEST_DATABASE_URL_SYNC.rsplit("/", 1)[-1].split("?")[0]
    if not is_test_database(db_name):
        raise RuntimeError(f"测试库名必须以 _test 结尾，当前是 {db_name!r}；拒绝改 GUC")
    engine = create_engine(TEST_DATABASE_URL_SYNC, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            conn.execute(text(f'ALTER DATABASE "{db_name}" SET synchronous_commit = off'))
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="module", autouse=True)
async def _clean_tables_between_files(migrated_db):
    """每个测试文件开始前清空全部表。

    为什么在**文件边界**而不是每个用例：同一个文件里的用例本来就按顺序共享数据（既有写法，
    单进程下一直成立）；跨文件共用一张库表则是并行（`--dist=loadfile`，每个 worker 复用库）
    才暴露的耦合——两条用例各自 `INSERT` 同一个固定 id，单进程靠执行顺序错开，并行就撞 pkey。

    成本：109 张空表逐张 `DELETE` 实测 20~100ms（TRUNCATE 是每表数百毫秒，见
    `docs/guides/test_strategy.md` §1.5），全量并行下约 50 秒。

    不按"这个文件像不像要库"来跳过：试过按 `migrated_db` 声明与 async 用例判断，
    `test_outbound_send.py` 那种直接 `async_session()` 连库的写法被漏掉，它与别的文件撞了
    `messages_pkey`。漏清的代价是随机失败，多清的代价是 0.1 秒连接——选后者。

    连接必须是**自己的 engine + NullPool**：`app.database` 的全局池会缓存绑在某个事件循环上的
    asyncpg 连接，而 anyio 给每个模块级 fixture 起自己的 runner，跨循环复用会报
    `got Future attached to a different loop`（改这条 fixture 前实测过：408 个用例在 setup 阶段挂掉）。
    """
    # 只在并行时隔离：单进程按文件顺序跑，跨文件状态一直如此（历史上全量就这么过）；
    # 每文件多付一次连接与清表会让单进程变慢约 35 秒，不值。
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        return
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.database import Base
    from db_reset import clear

    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as db:
            await clear(db, *[table.name for table in Base.metadata.sorted_tables])
            await db.commit()
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
async def migrated_db():
    """用模型 metadata 建全量表（不跑 alembic：历史迁移链无法从空库重建，模型即 schema）"""
    from sqlalchemy.ext.asyncio import create_async_engine
    import app.models  # noqa: F401  确保全部模型注册到 Base.metadata
    from app.database import Base

    # GUC 与建库都在这里做，而不是模块级：import conftest 不该连库（IDE / --collect-only
    # 也走这条路）。也不能挪进 pytest_configure —— 自带 runner（tests/run_without_pytest.py）
    # 不走 pytest 钩子，而上面那几行环境变量必须在那之前就位，否则测试会打到生产库。
    # 并行 worker 的库没人手工建过，所以先确保它存在，再设 GUC。
    ensure_database(TEST_DATABASE_URL_SYNC)
    _tune_test_db()

    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        from sqlalchemy import text
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    yield

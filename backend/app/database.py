"""
数据库连接管理模块
使用 SQLAlchemy 2.0 异步引擎，存储后端由 DB_BACKEND 选择（postgres | sqlite）。
"""
import inspect
import logging

from sqlalchemy import text
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

from app.config import settings
from app.db_providers import get_provider

logger = logging.getLogger(__name__)

# 当前生效的存储后端
provider = get_provider()

# 异步引擎
# 注意：SQLite(aiosqlite) 使用 NullPool，不接受 pool_size/max_overflow/pool_pre_ping 参数
if provider.name == "postgres":
    engine = create_async_engine(
        provider.async_engine_url(),
        pool_size=10,
        max_overflow=40,
        pool_pre_ping=True,
        echo=False,
        # 等锁必须有上限：某次写要等的事务永远不提交时，等够 15 秒就报错，别把后台队列一起冻住
        # （2026-11-07 群 81：一条 INSERT 等了一个已挂 12 小时的回合事务，没人知道）。
        connect_args={"server_settings": {"lock_timeout": "15000"}},
    )
else:
    engine = create_async_engine(
        provider.async_engine_url(),
        echo=False,
    )

# 会话工厂
async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """SQLAlchemy 声明式基类"""
    pass


# 会话上「提交成功之后再执行」的回调，键只在本模块内用
_COMMIT_HOOKS = "_after_commit_hooks"


def on_commit(session: AsyncSession, hook) -> None:
    """登记一个「本事务提交成功后执行」的回调（函数或协程函数都可以）。

    为什么需要它：有些副作用不能放进事务里——发一帧响铃、投一条通知，都不是数据库能回滚
    的东西；但它们必须发生在数据落库**之后**。提前发，对端来取时可能还看不见，而且没有
    第二次机会；写在这里，提交成功才算数、回滚就一起没。

    回调里抛出的异常不回滚事务（已经提交了），只记日志：通知失败不该把已经落库的工作
    判成失败。
    """
    session.info.setdefault(_COMMIT_HOOKS, []).append(hook)


async def _run_commit_hooks(session: AsyncSession) -> None:
    hooks = session.info.pop(_COMMIT_HOOKS, None)
    for hook in hooks or ():
        try:
            result = hook()
            if inspect.isawaitable(result):
                await result
        except Exception as e:          # 提交已经成功，副作用失败只告警
            logger.warning(f"提交后回调失败（已忽略）: {e}")


@asynccontextmanager
async def work_session():
    """一段工作的会话：出块即提交，抛错回滚。HTTP（get_db）与后台轮次共用这一份。

    提交是「这段工作算数」的唯一开关：散在调用方手里时，忘一处就把已经发出去的消息一起丢掉
    （2026-10-04 决策技能代发那四条）。并进开会话这一步之后，不开这个口子就跑不了。

    **不是 savepoint**：每次调用是新会话 + 新事务。嵌套时内层独立——内层提交外层回滚也带不走，
    内层回滚也不影响外层；要"一起成一起败"就把同一个 session 往下传，别用嵌套。
    后台 fire-and-forget 的 create_task 是**重叠**而非嵌套：外层不等内层。速查 docs/CODE_WIKI.md §5.3。
    """
    async with async_session() as session:
        try:
            yield session
            await session.commit()
            await _run_commit_hooks(session)
        except Exception:
            await session.rollback()
            session.info.pop(_COMMIT_HOOKS, None)   # 回滚：登记的回调一次都不该跑
            raise


async def get_db() -> AsyncSession:
    """FastAPI 依赖注入：获取数据库会话（HTTP 形态的 work_session）"""
    async with work_session() as session:
        yield session


async def check_db_connection() -> bool:
    """检查数据库连接是否正常"""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as e:
        logger.error(f"数据库连接失败: {e}")
        return False


async def dispose_db() -> None:
    """释放数据库连接池（应用关闭时调用）"""
    await engine.dispose()
    logger.info("数据库连接池已释放")

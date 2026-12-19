# 插件存储：申请插件专用表

> 插件持久化业务数据的唯一方式。原则：**数据归插件，核心不为任何插件扩展 schema**；
> 卸载默认保留数据，重装后继续使用。

---

## 目录

1. [何时使用插件表](#1-何时使用插件表)
2. [申请：写一个迁移](#2-申请-写一个迁移)
3. [平台执行流程](#3-平台执行流程)
4. [卸载：默认保留数据](#4-卸载-默认保留数据)
5. [在插件代码里用表](#5-在插件代码里用表)
    - [5.1 查询侧：可选的 tables.py（推荐）](#5-1-查询侧-可选的-tables-py-推荐)
6. [不提供的功能](#6-不提供的功能)

## 1. 何时使用插件表

| 数据 | 存放位置 |
|------|------|
| **业务数据**（订阅、规则、统计、账本） | 插件专用表（本文档） |
| **配置**（密钥、开关、默认值） | `config_schema`（平台加密存 `plugin_configs`，卸载即删） |
| **缓存 / 导出物 / 大体量二进制** | `data/plugin_data/<插件id>/`（不进数据库备份，必须可重建） |

判断标准：**删除插件后是否保留数据、重装后是否继续使用**。答案为是时使用插件表。

不要向核心 `backend/app/models/` 添加插件专用表。核心表不承载插件 schema，否则卸载后主站会残留插件表结构。

---

## 2. 申请：写一个迁移

`migrations/` 目录存在表示插件需要表，不存在表示插件不需要表。**清单中无需添加任何开关**。

```
backend/plugins/my-plugin/
├── plugin.json
├── plugin.py
└── migrations/
    └── 0001_init.py
```

```python
# migrations/0001_init.py
import sqlalchemy as sa


def upgrade(conn, t) -> None:
    """conn = 同步 Connection（已在本平台的迁移事务里）；t = 带前缀的表名。"""
    meta = sa.MetaData()
    sa.Table(
        t("notes"), meta,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("agent_id", sa.Integer, nullable=False),
        sa.Column("body", sa.Text, nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("agent_id", "body", name=t("notes_key")),
    )
    meta.create_all(conn)
```

规则：

- **表名统一使用 `t("name")`**，不要手写完整表名：前缀由平台提供（`plugin_<插件id>__`）；前缀化后总长度须 ≤ 63 字节（PostgreSQL 标识符上限），超出时 `t()` 报错并给出预算
- **索引与约束名同样使用 `t()`**：`t("notes_key")` → `plugin_my_plugin__notes_key`，避免与核心表或其他插件重名
- **每个文件对应一个版本**，文件名 `NNNN_描述.py`（四位数字前缀，按文件名排序执行）
- **只前滚**：不写 `downgrade`。卸载默认保留数据；需要修改表结构时新增 `0002_xxx.py`
- **SQL 须可移植**：项目支持 PostgreSQL 与 SQLite（`DB_BACKEND`）。可用写法：`INTEGER/TEXT/VARCHAR/BOOLEAN/DATETIME`、`CREATE INDEX IF NOT EXISTS`、`ALTER TABLE ADD COLUMN`；不要使用 `SERIAL`、`JSONB`、`GREATEST`、部分索引等方言专有语法（使用 SQLAlchemy 的类型与表达式，由它按方言编译）
- **外键方向**：插件表**可以**引用核心表（`users.id`、`agents.id`）；核心表**不得**引用插件表
- **迁移须自包含**：已发布的迁移不 import 应用代码（如 `from app.paths import ...`）。迁移是历史记录，
  发布后平台重构不应改变其行为；需要读取环境（如数据根）时直接读取环境变量，并在注释中写明当时的事实

平台没有单独的「schema 声明」概念：**迁移文件是 DDL 的唯一来源**。查询时可在插件内另行定义 `sa.Table` 供 SQLAlchemy 使用，该定义不参与建表。

---

## 3. 平台执行流程

| 时机 | 行为 |
|------|------|
| 后端启动 | 在插件代码加载**之前**，将所有包含迁移的插件升级到最新版本（插件首次查询发生在启动阶段，表必须已存在） |
| 安装 / 覆盖安装 | 安装完成后立即升级到最新版本 |
| 已应用的版本 | 记录在核心表 `plugin_migrations(plugin_id, version, checksum, applied_at)`，不重复执行 |
| 文件被修改 | checksum 不符时**拒绝执行并报错**（修改历史迁移会导致旧库与新库结构分叉），此时应新增版本 |
| 并发 | PostgreSQL 下按插件取得 advisory lock，启动迁移与安装并发执行时不会重复执行 |
| 失败 | 该版本事务回滚，错误写入管理台；不影响其他插件与整站启动 |

管理台「已安装」页底部有 **插件数据** 面板，显示每个插件保留的表数量、行数与占用空间，以及「清空数据」按钮。

---

## 4. 卸载：默认保留数据

- `DELETE /plugins/store/installed/{id}`：默认（`purge_data=false`）删除代码、注册、工具、技能段与插件配置；**表与 `plugin_data/<id>/` 保留**，重装后迁移跳过已应用版本，数据继续使用
- `DELETE ...?purge_data=true`：一并删除表（`DROP TABLE plugin_<id>__* CASCADE`）、目录与记账行
- 已卸载但保留数据的插件显示在「插件数据」面板中（状态「已卸载 · 数据保留」），可单独清空
- 整库备份（PostgreSQL `pg_dump` / SQLite 文件复制）包含插件表，无需额外配置

---

## 5. 在插件代码里用表

```python
from app.services.plugin.storage import table_name


def _t(name: str) -> str:
    return table_name("my-plugin", name)


async def save_note(agent_id: int, body: str) -> None:
    from sqlalchemy import text
    from app.database import async_session

    async with async_session() as db:
        await db.execute(
            text(f'INSERT INTO {_t("notes")} (agent_id, body) VALUES (:a, :b)'),
            {"a": agent_id, "b": body},
        )
        await db.commit()
```

工具类插件执行时已获得 `db`，直接复用该会话；服务类插件自行创建 `async_session()`。

### 5.1 查询侧：可选的 `tables.py`（推荐）

手写 SQL 时，列清单需在迁移与每条语句中分别维护；新增列需要修改多处，列名拼写错误在运行时才会暴露。
数据量大、查询密集的插件建议在插件目录放置 `tables.py`，**列只声明一次**，查询使用 SQLAlchemy 表达式：

```python
# plugins/my-plugin/tables.py
import sqlalchemy as sa
from app.services.plugin.tables import PluginTables

T = PluginTables("my-plugin")
NOTES = T.table(
    "notes",
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("agent_id", sa.Integer, nullable=False),
    sa.Column("body", sa.Text, nullable=False, server_default=""),
    sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    sa.UniqueConstraint("agent_id", "body", name=T.name("notes_key")),
)
```

```python
# plugin.py
from .tables import NOTES, T

async with async_session() as db:
    await db.execute(sa.insert(NOTES).values(agent_id=agent_id, body=body))
    rows = (await db.execute(sa.select(NOTES.c.id, NOTES.c.body).where(NOTES.c.agent_id == agent_id))).all()
```

需要 upsert 时使用 `T.insert(...)`，不要直接 import 特定方言的 insert。
安装包使用 SQLite，硬编码 PostgreSQL 的构造器会在 SQLite 上执行时报错：

```python
stmt = T.insert(NOTES).values(agent_id=agent_id, body=body)
changed = sa.or_(*(NOTES.c[k] != stmt.excluded[k] for k in ("body",)))
await db.execute(stmt.on_conflict_do_update(
    index_elements=["agent_id"], set_={"body": body}, where=changed,
))
```

`where` 中包含「有列不同」条件，使相同值重存时零写入。轮询类写路径（状态、心跳）应采用该写法，
空 UPDATE 只会给表增加死元组；条件使用 `!=`（列 NOT NULL 且有默认值），PostgreSQL 与 SQLite 均支持。

分工：**DDL 仍只有 `migrations/` 一个来源**（`tables.py` 不建表）；表名与约束名均经 `T.name()/``T.table()` 前缀化。
两份声明是否一致由测试校验：对每个插件表断言 `tables.py` 的列集合等于数据库实际列集合。

---

## 6. 不提供的功能

- 不提供独立数据库或 schema（SQLite 单机形态没有 schema，前缀是两种数据库都适用的最小约定）
- 不支持 down 迁移：回滚通过新增迁移完成，卸载默认保留数据
- 不允许插件之间互相建表或引用对方的表：前缀归插件自身所有，其他插件不可使用
- `plugin_data/` 不是可靠存储：不进入数据库备份，仅适合缓存与导出物

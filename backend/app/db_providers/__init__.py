"""
存储后端 Provider 包（Storage Backend Providers）

DSH seam 思想的 Python 版：把"数据库后端"做成可替换能力。

    ┌─────────────────────────────┐
    │  BaseProvider (接口)         │
    │  · engine_url               │
    │  · vector_column_type       │
    │  · vector_search_sql        │
    │  · hybrid_search_sql        │
    │  · is_available()           │
    └──────────┬──────────────────┘
      ┌────────┼─────────┐
  Postgres  SQLite   PGlite
  Provider  Provider  Provider(规划)

用法：
    from app.db_providers import get_provider
    provider = get_provider()          # 按 settings.db_backend 选择
    provider.vector_search_sql(...)    # 返回带方言的 SQL 片段
"""

from app.db_providers.base import BaseProvider
from app.db_providers.registry import get_provider, list_providers

__all__ = ["BaseProvider", "get_provider", "list_providers", "vector_column", "json_column"]


def vector_column(dimensions: int):
    """返回当前后端适用的向量列类型（供模型 Column 使用）。"""
    return get_provider().vector_column(dimensions)


def json_column(*, none_as_null: bool = False):
    """返回当前后端适用的 JSON 列类型（PG→JSONB，SQLite→JSON/TEXT）。

    对齐 SQLAlchemy 惯用法：PG 上编译为 JSONB（支持 @> 等操作符），
    SQLite 上编译为 JSON（存 TEXT）。

    none_as_null=True：Python None 落 **SQL NULL**，而不是 JSON `null`。
    只给「"没有值"必须能被 SQL 判断出来」的列用——典型是 messages.attachments：
    默认语义下每条无附件的消息都会写成 JSON `null`，而 `attachments IS NOT NULL`
    把 JSON null 也算成有值，于是「最近一条带附件的消息」永远命中最新那条文字消息
    （2026-11-29 线上：群里 AI 收附件一直是坏的）。默认 False，其余列语义不变。
    """
    from sqlalchemy import JSON
    from sqlalchemy.dialects.postgresql import JSONB
    return (
        JSON(none_as_null=none_as_null)
        .with_variant(JSONB(none_as_null=none_as_null), "postgresql")
    )

"""配置池选择：把「用户分到哪条配置」收在一处。

池只保存调度语义（优先级、并发、启停）；Key、地址、模型清单全部来自配置档 → 厂商，
池里不复制任何一项。这里是解析链第 ② 档的唯一入口：调用方不再自己拼
「额度 / 池成员 / 地址 / Key」。

选择顺序：
1. 用户绑定的池（`user_api_assignments.pool_id`）仍有效 → 用这个池；
2. 否则取该 kind 下第一个可用池，并写回绑定；
3. 池内按并发负载 + 优先级选成员；调用方可排除一条（429 重试用）。
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.api_key_pool import UserApiAssignment
from app.models.api_pool import ApiPool, ApiPoolMember
from app.models.api_profile import UserApiProfile, UserApiProvider


@dataclass(frozen=True)
class PoolConfig:
    """一条池成员展开后的完整配置——调用方拿到的就是这个，不再回查池表。"""

    member_id: int
    pool_id: int
    profile_id: int
    name: str
    base_url: str
    protocol: str
    credentials_encrypted: str | None
    models: tuple[str, ...]
    default_model: str | None
    provider_name: str | None
    concurrent_limit: int | None


def _model_ids(options) -> tuple[str, ...]:
    """厂商的 options 是 `[{value, label}]`；字符串项是历史形状，一并认。"""
    if not options:
        return ()
    out: list[str] = []
    for item in options:
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict) and item.get("value"):
            out.append(str(item["value"]))
    return tuple(out)


async def select_pool_config(
    db: AsyncSession,
    user_id: int,
    *,
    kind: str = "llm",
    exclude_member_id: int | None = None,
) -> PoolConfig | None:
    """按用户与负载选一条池配置；没有可用池或成员时返回 None。"""
    from app.services.infrastructure.api_key_concurrency import concurrency_mgr

    pool = await _user_pool(db, user_id, kind)
    if pool is None:
        return None

    rows = await _pool_members(db, pool.id)
    members = [member for member, _, _ in rows]
    if exclude_member_id is not None:
        rows = [r for r in rows if r[0].id != exclude_member_id]
        members = [member for member, _, _ in rows]
    if not rows:
        return None

    best_id = await concurrency_mgr.get_least_loaded(members)
    chosen = next((r for r in rows if r[0].id == best_id), None) or rows[0]
    member, profile, provider = chosen

    # 凭据按整组回落：配置档填了凭据组就用它，否则用厂商的默认组
    credentials = profile.credentials_encrypted or provider.credentials_encrypted
    return PoolConfig(
        member_id=member.id,
        pool_id=pool.id,
        profile_id=profile.id,
        name=profile.name or provider.name,
        base_url=provider.base_url or "",
        protocol=provider.protocol or "openai-chat",
        credentials_encrypted=credentials,
        models=_model_ids(provider.options),
        default_model=profile.primary_model or provider.default_primary,
        provider_name=provider.name,
        concurrent_limit=member.concurrent_limit,
    )


async def _user_pool(db: AsyncSession, user_id: int, kind: str) -> ApiPool | None:
    """用户当前可用的池：先看绑定，失效则取该 kind 的第一个可用池并回写绑定。"""
    assignment = (await db.execute(
        select(UserApiAssignment).where(UserApiAssignment.user_id == user_id)
    )).scalar_one_or_none()

    if assignment is not None and assignment.pool_id is not None:
        bound = (await db.execute(
            select(ApiPool).where(
                ApiPool.id == assignment.pool_id,
                ApiPool.is_active == True,  # noqa: E712 —— SQLAlchemy 的布尔列比较
                ApiPool.kind == kind,
            )
        )).scalar_one_or_none()
        if bound is not None:
            return bound
        assignment.pool_id = None
        await db.flush()

    pool = (await db.execute(
        select(ApiPool).where(
            ApiPool.is_active == True,  # noqa: E712
            ApiPool.kind == kind,
        ).order_by(ApiPool.id)
    )).scalars().first()
    if pool is None:
        return None
    await bind_pool(db, user_id, pool.id)
    return pool


async def bind_pool(db: AsyncSession, user_id: int, pool_id: int) -> None:
    """把用户绑定到池（已有绑定则更新）。"""
    assignment = (await db.execute(
        select(UserApiAssignment).where(UserApiAssignment.user_id == user_id)
    )).scalar_one_or_none()
    if assignment is None:
        db.add(UserApiAssignment(user_id=user_id, pool_id=pool_id))
    else:
        assignment.pool_id = pool_id
    await db.flush()


async def _pool_members(db: AsyncSession, pool_id: int) -> list[tuple[ApiPoolMember, UserApiProfile, UserApiProvider]]:
    """池内启用成员，连同它们引用的配置与厂商一次取回。"""
    rows = await db.execute(
        select(ApiPoolMember, UserApiProfile, UserApiProvider)
        .join(UserApiProfile, UserApiProfile.id == ApiPoolMember.profile_id)
        .join(UserApiProvider, UserApiProvider.id == UserApiProfile.provider_id)
        .where(
            ApiPoolMember.pool_id == pool_id,
            ApiPoolMember.is_active == True,  # noqa: E712
        )
        .order_by(ApiPoolMember.priority.desc(), ApiPoolMember.id)
    )
    return [(m, p, v) for m, p, v in rows.all()]

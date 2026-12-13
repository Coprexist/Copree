"""这个 AI 这次通话用哪条实时语音配置。

顺序与 LLM 解析链同构，只有三档，不给第四档：

1. 这个 AI 绑的实时语音配置档（agent_voice_configs.realtime_profile_id）；
2. 用户分到的实时语音配置池（api_pools.kind = "realtime"）里的一条；
3. 显式失败。

为什么没有「兜底用 TTS 配置」：TTS 与通话是两个端点、两套凭据，拿 TTS 的地址去连
通话只会得到一个看不懂的 4xx。宁可在这里说「没配实时语音」，也别让用户对着超时猜。

Key 只在这一层解密，明文不出函数，也不进日志。
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.infrastructure.pool_config import select_pool_config
from app.utils.crypto import decrypt_api_key

REALTIME_KIND = "realtime"


class RealtimeNotConfigured(RuntimeError):
    """没有可用的实时语音配置：既没有绑配置档，也没有可分配的池。"""


@dataclass(frozen=True)
class RealtimeConfig:
    """一条可用来开通话的配置：预设、Key、模型（音色由预设默认值给）。"""

    preset_key: str
    api_key: str
    model: str
    source: str          # profile（AI 绑定）| pool（用户分到的池）


async def resolve_realtime_config(
    db: AsyncSession, voice_cfg, *, owner_user_id: int
) -> RealtimeConfig:
    """解析一条实时语音配置；解析不出就抛 RealtimeNotConfigured。"""
    profile_id = getattr(voice_cfg, "realtime_profile_id", None)
    if profile_id:
        return await _from_profile(db, int(profile_id))

    pool = await select_pool_config(db, owner_user_id, kind=REALTIME_KIND)
    if pool is not None:
        api_key = _decrypt(pool.api_key_encrypted)
        if not api_key:
            raise RealtimeNotConfigured("分到这个 AI 的实时语音配置没有 API Key，请去配置池补上")
        if not pool.preset_key:
            raise RealtimeNotConfigured(
                "分到这个 AI 的实时语音配置没有写明厂商预设，无法确定连接地址"
            )
        return RealtimeConfig(
            preset_key=pool.preset_key,
            api_key=api_key,
            model=pool.default_model or "",
            source="pool",
        )

    raise RealtimeNotConfigured(
        "这个 AI 还没有可用的实时语音配置："
        "请在语音设置里绑定一条实时语音配置，或让账号分到一个实时语音配置池"
    )


async def _from_profile(db: AsyncSession, profile_id: int) -> RealtimeConfig:
    from app.models.api_profile import UserApiProfile, UserApiProvider

    profile = await db.get(UserApiProfile, profile_id)
    if profile is None:
        raise RealtimeNotConfigured("绑定的实时语音配置已被删除，请重新选择一条")
    provider = await db.get(UserApiProvider, profile.provider_id)
    if provider is None or provider.kind != REALTIME_KIND:
        raise RealtimeNotConfigured(
            "绑定的配置不是实时语音类型（语音条与通话是两套配置），请重新选择"
        )
    api_key = _decrypt(profile.api_key_encrypted or provider.default_api_key_encrypted)
    if not api_key:
        raise RealtimeNotConfigured("绑定的实时语音配置没有 API Key，请补上后再试")
    if not provider.preset_key:
        raise RealtimeNotConfigured("绑定的实时语音配置没有写明厂商预设，无法确定连接地址")
    return RealtimeConfig(
        preset_key=provider.preset_key,
        api_key=api_key,
        model=profile.primary_model or provider.default_primary or "",
        source="profile",
    )


def _decrypt(value: str | None) -> str:
    """解不出就当没有：加密密钥换过时，这里给的是「没 Key」而不是异常栈。"""
    if not value:
        return ""
    try:
        return decrypt_api_key(value) or ""
    except Exception:  # noqa: BLE001
        return ""


__all__ = [
    "REALTIME_KIND",
    "RealtimeConfig",
    "RealtimeNotConfigured",
    "resolve_realtime_config",
]

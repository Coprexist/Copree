"""这个 AI 这次通话用哪条实时语音配置。

只有一档：这个 AI 绑定的实时语音配置档（`agent_voice_configs.realtime_profile_id`）。
解析不出就显式失败。

**配置池暂不参与实时语音**（2026-12-14 决定）：通话按秒计费，与池里按 token 记的额度
不是一种口径；宁可让通话只走「谁配的谁付」，也不要让两种计量在池里混着结算。
于是「未绑定」就真的是未绑定——不去池里找一条能用的来顶，避免出现「明明没配却能打、
却不知道是谁付钱」的状态。

为什么没有「兜底用 TTS 配置」：TTS 与通话是两个端点、两套凭据，拿 TTS 的地址去连
通话只会得到一个看不懂的 4xx。宁可在这里说「没配实时语音」，也别让用户对着超时猜。

Key 只在这一层解密，明文不出函数，也不进日志。
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.utils.crypto import decrypt_api_key

REALTIME_KIND = "realtime"

# 平台账号：配置档归属为它表示「平台出 Key」，通话费由发起者按秒承担。
PLATFORM_USER_ID = 0


class RealtimeNotConfigured(RuntimeError):
    """没有可用的实时语音配置：这个 AI 还没绑定实时语音配置档。"""


@dataclass(frozen=True)
class RealtimeConfig:
    """一条可用来开通话的配置：预设、Key、模型、音色，以及这条配置归谁。"""

    preset_key: str
    api_key: str
    model: str
    voice: str
    protocol: str        # 接入协议（qwen-live / openai-realtime …）
    ws_url: str          # 通话端点（wss）；自定义厂商由厂商行提供
    profile_id: int
    owner_user_id: int   # 配置档所属账号；0 = 平台

    @property
    def billed_to_platform(self) -> bool:
        """平台出的 Key 才按秒扣发起者的额度；AI 主人自己配的只记录时长。"""
        return self.owner_user_id == PLATFORM_USER_ID


async def resolve_realtime_config(db: AsyncSession, voice_cfg) -> RealtimeConfig:
    """解析一条实时语音配置；解析不出就抛 RealtimeNotConfigured。"""
    profile_id = getattr(voice_cfg, "realtime_profile_id", None)
    if not profile_id:
        raise RealtimeNotConfigured(
            "这个 AI 还没有绑定实时语音配置：请在语音设置里选择一条实时语音配置"
        )
    return await _from_profile(db, int(profile_id), getattr(voice_cfg, "realtime_voice", "") or "")


async def _from_profile(db: AsyncSession, profile_id: int, voice: str) -> RealtimeConfig:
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
        preset_key=provider.preset_key or "",
        api_key=api_key,
        model=profile.primary_model or provider.default_primary or "",
        voice=voice,
        protocol=provider.protocol or "",
        ws_url=provider.ws_url or "",
        profile_id=profile.id,
        owner_user_id=int(profile.user_id),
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
    "PLATFORM_USER_ID",
    "REALTIME_KIND",
    "RealtimeConfig",
    "RealtimeNotConfigured",
    "resolve_realtime_config",
]

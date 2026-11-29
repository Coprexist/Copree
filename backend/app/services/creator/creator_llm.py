"""创建场景的模型解析 —— 没有 agent，只能走「用户配置 → 池」那条链。

单独一个函数是为了让创建助手（对话/compact）与智能整理共用同一套判定；
不复制 resolve 逻辑，也不在这里猜 Key。
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession


async def resolve_creator_llm(db: AsyncSession, user_id: int) -> tuple[str | None, str, str]:
    """返回 (api_key, api_base, model)。

    与旧实现同一口径：resolve_user_llm(scenario="agent_create") 给 Key/地址，
    resolve_chat_model 按用户归属解析实际模型。任何一环失败都往上抛——创建助手
    没有「降级到别的 Key」这条路（与智能整理一致：用不了就如实告诉用户去配置）。
    """
    from app.services.agent.api_config_resolver import resolve_user_llm
    from app.services.world.world_chat_service import resolve_chat_model

    resolved = await resolve_user_llm(db, user_id, scenario="agent_create")
    model = await resolve_chat_model(db, resolved.base_url, owner_id=user_id)
    return resolved.api_key, resolved.base_url, model

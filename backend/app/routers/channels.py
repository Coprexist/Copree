"""我的 AI · 通道 — 用户给自己的 AI 接上外部聊天软件（QQ 官方 / NapCat / 以后别的）

通道清单由插件声明（manifest 的 channel 块）——路由上的 {plugin_id} 就是插件 id，
平台侧没有"通道常量表"：插件装上就多一条，卸载就少一条。

权限模型：通道属于 AI 的所有者（agent.user_id），入口就在那个 AI 的页面上。
管理员那份插件配置接口仍然保留，用来排障；日常增删改走这里。

为什么不给 plugin_configs 加"归属人"列：实例 id 是 agent-<agentId>，
归属从 agents 表读出来即可，少一列就少一处能对不上的地方。
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.channel import token_quota
from app.services.plugin import channel
from app.services.plugin.runtime_control import StartFailed, UnknownInstance
from app.utils.auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/me/agents", tags=["我的 AI · 通道"])


class SaveChannelRequest(BaseModel):
    """只收配置值：目标 AI 由路径上的 agent_id 决定，不给用户填名字的机会"""
    values: dict = {}


class PairApproveRequest(BaseModel):
    pairing_id: int | None = None
    code: str | None = None


class OriginRequest(BaseModel):
    """通道侧的那个人的标识（QQ 官方是 openid，NapCat 是 QQ 号）"""
    origin: str


class LandingGroupRequest(BaseModel):
    """另一个落点选项：不接回现有群，而是在 Copree 新建一个"""
    name: str = ""


class MergeLandingRequest(BaseModel):
    """把某个通道侧的群合并到哪个已有的 Copree 群（落点指过去，AI 也搬过去）"""
    origin: str
    group_id: int


async def _owned(db: AsyncSession, agent_id: int, user: dict):
    """归属检查：不是自己的 AI 一律 403（NotOwned 是 PermissionError，不转成 HTTP 会变成 500）"""
    try:
        return await channel.owned_agent(db, agent_id, int(user["user_id"]))
    except channel.NotOwned as e:
        raise HTTPException(403, str(e))


def _declared(plugin_id: str) -> dict:
    """未知通道 404：插件没声明 channel 块，或插件根本不存在"""
    try:
        return channel.declared(plugin_id)
    except channel.UnknownChannel as e:
        raise HTTPException(404, str(e))


@router.get("/{agent_id}/channels")
async def list_channels(
    agent_id: int,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """这个 AI 的全部通道（含配置、运行态、待批准与已配对的名单）"""
    await _owned(db, agent_id, user)
    return {"channels": await channel.views(db, agent_id, int(user["user_id"]))}


@router.post("/{agent_id}/channels/{plugin_id}/refresh-status")
async def refresh_channel_status(
    agent_id: int,
    plugin_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """采集一条通道的最新状态。

    通道卡片在打开、切换通道与扫码等待期间调用本接口。GET /channels 只读快照；
    本接口在超时上限内采集一次并写入快照，随后返回该通道的最新视图。
    """
    _declared(plugin_id)
    await _owned(db, agent_id, user)
    try:
        channel_view = await channel.refresh_status(
            db, plugin_id=plugin_id, agent_id=agent_id, user_id=int(user["user_id"]),
        )
    except channel.UnknownChannel as e:
        raise HTTPException(404, str(e))
    return {"channel": channel_view}


@router.put("/{agent_id}/channels/{plugin_id}")
async def save_channel(
    agent_id: int,
    plugin_id: str,
    req: SaveChannelRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """保存通道配置并让它生效（写配置 → 建实例 → 启动）"""
    _declared(plugin_id)
    agent = await _owned(db, agent_id, user)
    try:
        result = await channel.save(
            db, plugin_id=plugin_id, agent_id=agent_id, user_id=int(agent.owner_id),
            values=req.values or {}, actor=str(user.get("username") or user["user_id"]),
            target_agent_name=agent.name,
        )
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"message": "已保存", **result}


@router.post("/{agent_id}/channels/{plugin_id}/landing-group")
async def create_landing_group(
    agent_id: int,
    plugin_id: str,
    req: LandingGroupRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """在 Copree 新建一个群当外部消息的落点（用户是群主，这个 AI 是成员）"""
    declared = _declared(plugin_id)
    agent = await _owned(db, agent_id, user)
    try:
        # 落在 AI 主人名下：合作者代管时，新建的落点群不该换个群主
        return await channel.create_landing_group(
            db, agent_id=agent_id, user_id=int(agent.owner_id), name=req.name,
            origin_channel=str(declared["kind"]),
        )
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/{agent_id}/channels/{plugin_id}/merge")
async def merge_landing(
    agent_id: int,
    plugin_id: str,
    req: MergeLandingRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """把一个通道侧的群合并到已有的 Copree 群：落点指过去，这个 AI 也搬进去。

    目标只认**你管理的**群（群主/管理员）——合并等于把你的 AI 和它的消息出口交到那个群。
    源落点群如果是本通道建出来的、而且再没有别的通道群指着它，会被归档（数据不删）。"""
    declared = _declared(plugin_id)
    await _owned(db, agent_id, user)
    allowed = {
        int(g["id"])
        for g in await channel.group_options(db, agent_id, int(user["user_id"]), include_unjoined=True)
    }
    if int(req.group_id) not in allowed:
        raise HTTPException(400, "只能合并到你管理的 Copree 群")
    try:
        group_id = await channel.attach_landing(
            db, plugin_id=plugin_id, agent_id=agent_id, origin=req.origin, group_id=int(req.group_id)
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"message": "已合并", "channel": declared["label"], "origin": req.origin, "group_id": group_id}


@router.post("/{agent_id}/channels/{plugin_id}/start")
async def start_channel(
    agent_id: int,
    plugin_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _declared(plugin_id)
    await _owned(db, agent_id, user)
    try:
        return await channel.start(db, plugin_id=plugin_id, agent_id=agent_id)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except UnknownInstance:
        raise HTTPException(404, "通道还没配置")
    except StartFailed as e:
        raise HTTPException(500, str(e))


@router.post("/{agent_id}/channels/{plugin_id}/stop")
async def stop_channel(
    agent_id: int,
    plugin_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _declared(plugin_id)
    await _owned(db, agent_id, user)
    try:
        return await channel.stop(db, plugin_id=plugin_id, agent_id=agent_id)
    except UnknownInstance:
        raise HTTPException(404, "通道还没配置")


@router.delete("/{agent_id}/channels/{plugin_id}")
async def remove_channel(
    agent_id: int,
    plugin_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """删除通道：配置、期望运行态与插件侧自有数据（如账号绑定）一起清。

    废弃通道的正常出口——没有它，不用的通道只能留在库里空转（连不上就无限重连），
    用户除非找管理员改库否则删不掉。删除后要重新配置才能再用，前端需二次确认。
    """
    _declared(plugin_id)
    await _owned(db, agent_id, user)
    return await channel.remove(db, plugin_id=plugin_id, agent_id=agent_id)


@router.post("/{agent_id}/channels/{plugin_id}/self-test")
async def self_test_channel(
    agent_id: int,
    plugin_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """通道自测：在真实出口上发一条测试消息，把通道侧的原样回答带回来（排障用）

    和启停同一套鉴权：测的是这个 AI 的这条通道，用的也是它的凭据与路由。
    "没发出去"不是 500 —— 它是自测要回答的内容，所以原样放在 200 的响应里。
    """
    _declared(plugin_id)
    await _owned(db, agent_id, user)
    try:
        return await channel.self_test(plugin_id=plugin_id, agent_id=agent_id)
    except UnknownInstance:
        raise HTTPException(404, "通道还没配置")
    except channel.NoSelfTest as e:
        raise HTTPException(400, str(e))


@router.post("/{agent_id}/channels/{plugin_id}/login-qr")
async def refresh_login_qr(
    agent_id: int,
    plugin_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """向协议端要一张新的登录二维码

    由用户点击触发，而不是后台定时刷新：扫码票据只有两分钟，主动重出会让倒计时
    从点击那一刻算起，用户看到的就是真实剩余时间。和启停同一套鉴权。
    """
    _declared(plugin_id)
    await _owned(db, agent_id, user)
    try:
        return await channel.refresh_login_qr(plugin_id=plugin_id, agent_id=agent_id)
    except channel.NoSelfTest as e:
        raise HTTPException(400, str(e))


@router.post("/{agent_id}/channels/{plugin_id}/relogin")
async def relogin_channel(
    agent_id: int,
    plugin_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """重新登录：能靠协议端本地的登录态拉回来就不扫码，拉不回来再给一张码

    "我的"页上的那个按钮走这条：用户要的是"点一下号就回来"，
    而不是每次都被要求重新扫一遍。
    """
    _declared(plugin_id)
    await _owned(db, agent_id, user)
    try:
        return await channel.relogin(plugin_id=plugin_id, agent_id=agent_id)
    except channel.NoSelfTest as e:
        raise HTTPException(400, str(e))


@router.post("/{agent_id}/channels/{plugin_id}/pairings/approve")
async def approve_pairing(
    agent_id: int,
    plugin_id: str,
    req: PairApproveRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """批准一条待配对：点界面上的「批准」，或把通道里收到的配对码抄回来"""
    _declared(plugin_id)
    await _owned(db, agent_id, user)
    try:
        return {"message": "已批准", **await channel.approve(
            db, plugin_id=plugin_id, agent_id=agent_id, pairing_id=req.pairing_id, code=req.code
        )}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/{agent_id}/channels/{plugin_id}/pairings/block")
async def block_pairing(
    agent_id: int,
    plugin_id: str,
    req: OriginRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """拉黑一个人：不再回话，也不再发配对码"""
    _declared(plugin_id)
    await _owned(db, agent_id, user)
    ok = await channel.block_pairing(db, plugin_id=plugin_id, agent_id=agent_id, origin=req.origin)
    if not ok:
        raise HTTPException(404, "没有这条配对记录")
    return {"message": "已拉黑", "origin": req.origin}


@router.post("/{agent_id}/channels/{plugin_id}/pairings/forget")
async def forget_pairing(
    agent_id: int,
    plugin_id: str,
    req: OriginRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """解除配对：对方重新变回陌生人，下次私聊重新领码"""
    _declared(plugin_id)
    await _owned(db, agent_id, user)
    ok = await channel.forget_pairing(db, plugin_id=plugin_id, agent_id=agent_id, origin=req.origin)
    if not ok:
        raise HTTPException(404, "没有这条配对记录")
    return {"message": "已解除"}

# ── 对话额度：每个 QQ 群 / QQ 私聊最多用多少 token ──────────────────────
# 额度按对话算（群一个、私聊一个），默认值按「AI × 通道种类」设一份；
# 记账在 conversation_log_service 里统一做（所有 LLM 轮次唯一的落账口），
# 这里只负责读写这份账和给单个对话开口子。


class TokenConversationRequest(BaseModel):
    """单个对话的覆盖：clear=True 或两项都不给 = 回到跟随默认"""
    conversation: str
    limit_tokens: int | None = None
    meter_mode: str | None = None
    clear: bool = False


class TokenResetRequest(BaseModel):
    """重置已用量：给 conversation 就只清那一个，不给就清这个通道的全部对话"""
    conversation: str | None = None


@router.get("/{agent_id}/channels/{plugin_id}/token-budget")
async def get_token_budget(
    agent_id: int,
    plugin_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """默认策略 + 每个对话的用量与剩余（页面那张卡的全部数据）"""
    declared = _declared(plugin_id)
    await _owned(db, agent_id, user)
    return await token_quota.overview(db, agent_id, str(declared["kind"]))


@router.put("/{agent_id}/channels/{plugin_id}/token-budget/conversation")
async def put_token_conversation(
    agent_id: int,
    plugin_id: str,
    req: TokenConversationRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """给单个对话单独设口径/额度，或 clear 回到跟随默认"""
    declared = _declared(plugin_id)
    await _owned(db, agent_id, user)
    await token_quota.set_override(
        db, agent_id, str(declared["kind"]), req.conversation,
        limit_tokens=req.limit_tokens, meter_mode=req.meter_mode, clear=req.clear,
    )
    await db.commit()
    return {"message": "已保存"}


@router.post("/{agent_id}/channels/{plugin_id}/token-budget/reset")
async def reset_token_usage(
    agent_id: int,
    plugin_id: str,
    req: TokenResetRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """把已用量清零（额度回来；被拦下的对话立刻恢复）"""
    declared = _declared(plugin_id)
    await _owned(db, agent_id, user)
    await token_quota.reset_usage(db, agent_id, str(declared["kind"]), req.conversation)
    await db.commit()
    return {"message": "已重置"}

"""
AI 代理管理路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File
from fastapi.responses import Response
import json
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.repositories.content_repo import ContentRepository
from app.routers.deps import get_content_repo
from app.utils.pure.llm_endpoint import thinking_supported_for
from app.schemas.agent import (
    AgentCreateRequest,
    AgentGenerateRequest,
    AgentGenerateResponse,
    AgentUpdateConfigRequest,
    AgentStateRequest,
    AgentResponse,
    AgentConfigHistoryResponse,
    ApplyPresetRequest,
    KnowledgeCreateRequest,
    KnowledgeMoveRequest,
    KnowledgeUpdateRequest,
    WorkspaceFileUpdate,
    WorkspaceResponse,
)
from app.schemas.opencli import OpenCLIExecuteRequest
from app.services.content.opencli_service import execute_opencli
from app.services.content.markdown_docx import DOCX_MEDIA_TYPE, MarkdownDocxError
from app.services.content.markdown_export import (
    docx_response_headers,
    export_knowledge_markdown_to_docx,
    is_markdown_file,
)
from app.services.agent import knowledge_service as kb
from app.chat.delivery import check_unread
from app.ai.group_logic import (
    pause_notifications,
    resume_and_fetch,
)
from app.services.agent.agent_service import (
    create_agent,
    list_agents,
    get_agent,
    update_agent_config,
    rollback_config,
    switch_agent_state,
    get_config_history,
    generate_agent_personality,
    export_agent_soul,
    import_agent_soul,
    agent_to_dict,
    CONFIG_PROFILES,
    apply_config_profile,
    _get_collaborator,
    add_collaborator,
    remove_collaborator,
    update_collaborator,
    list_collaborators,
    collaborator_to_dict,
)
from app.services.agent import workspace_service
from app.services.creator import agent_creator_service as creator
from app.utils.auth import get_current_user
from app.utils.crypto import decrypt_api_key
from app.models.user import User
from sqlalchemy import select
import logging

from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agents", tags=["AI 管理"])


@router.get("/voice-presets")
async def list_voice_presets(
    current_user: dict = Depends(get_current_user),
):
    """语音（TTS）提供商预设 —— 配置语音 API 的下拉数据

    普通用户也要能取（不是管理员专用）：预设只是"填什么 base_url 的提示"，
    键本身还是要用户自己填。必须定义在 /{agent_id} 之前，否则会被当成 agent_id。
    """
    from app.utils.pure.provider_presets import get_voice_presets

    return get_voice_presets()


@router.get("/models")
async def get_available_models(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """这个账号创建 AI 时真能用的模型。

    按通道分组，不是把全平台供应商平铺：运行期模型名必须落在这一轮真正走的那条通道上
    （池 Key / 本人 Key / 全局默认，见 services/agent/model_catalog.py）。
    """
    from app.config import settings
    from app.services.agent.model_catalog import selectable_channels

    # 不知道能用哪些模型的通道（自建中转没登记过预设）不进下拉：选不出东西的分组只是噪声
    channels = [c for c in await selectable_channels(db, current_user["user_id"]) if c["models"]]
    models = [
        {**m, "provider_name": c["name"], "provider": c["provider"]}
        for c in channels for m in c["models"]
    ]
    if not models:
        # 供应商预设也没配（新装环境）：退回环境变量里的模型清单，至少让创建页能用
        models = settings.get_model_options()
        channels = [{
            "name": "默认", "provider": "deepseek", "base_url": settings.deepseek_base_url,
            "api_key_url": "", "thinking_supported": settings.is_thinking_supported_for(settings.deepseek_base_url),
            "is_default": True, "chat_model": settings.default_chat_model,
            "work_model": settings.default_work_model, "models": models,
        }]

    primary = channels[0]
    return {
        "models": models,
        "defaults": {
            "chat_model": primary.get("chat_model") or settings.default_chat_model,
            "work_model": primary.get("work_model") or settings.default_work_model,
        },
        "providers": channels,
        "provider": {
            "key": primary.get("provider", "unknown"),
            "base_url": primary["base_url"],
            "thinking_supported": primary["thinking_supported"],
            "is_deepseek": "deepseek.com" in primary["base_url"],
        },
    }


async def _require_agent_access(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """依赖注入：获取 Agent 并校验访问权限（owner / 合作者，管理员可绕过）"""
    agent_result = await get_agent(db, agent_id)
    if agent_result.is_err():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=agent_result.error)
    agent = agent_result.ok
    if agent.owner_id == current_user["user_id"] or current_user["role"] == "admin":
        return agent
    # 检查合作者
    collab = await _get_collaborator(db, agent_id, current_user["user_id"])
    if collab is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问")
    agent._collaborator = collab
    return agent


def _require_collab_permission(agent, permission: str):
    """检查合作者是否有特定权限（仅对非 owner 非 admin 的合作者生效）"""
    collab = getattr(agent, "_collaborator", None)
    if collab is not None and not getattr(collab, permission, False):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"需要 '{permission}' 权限")


def _can_manage_agent_emoji(agent, current_user: dict) -> bool:
    """谁能改这个 AI 的表情包开关：主人 / 管理员 / 获主人授权的 can_edit 合作者

    表情包与通道是两件事：包本身是创建者的资产（只能在 /emoji-packs 里改），
    这里判的是「这个 AI 能拿哪些包发图」，属于它对外表现的授权面。
    """
    if agent.owner_id == current_user["user_id"] or current_user.get("role") == "admin":
        return True
    collab = getattr(agent, "_collaborator", None)
    return bool(
        collab is not None
        and getattr(collab, "can_edit", False)
        and getattr(agent, "collaborators_manage_emoji", False)
    )


@router.get("", response_model=list[AgentResponse])
async def list_my_agents(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取我的 AI 列表"""
    agents = await list_agents(db, current_user["user_id"])
    return [agent_to_dict(a) for a in agents]


async def _open_agent_dm(db: AsyncSession, owner_id: int, agent_user_id: int) -> None:
    """给刚建好的 AI 开一条私聊并落一条开场——会话列表里才有它的入口。

    开场以 AI 的身份发出（和「好友通过时对方发来附言」同一种观感），但它是系统事件、
    不是 AI 生成的内容，所以 message_type 标 system。建失败不影响创建本身：
    AI 已经建好了，少一条开场比把整个创建回滚掉划算。
    """
    from app.chat.dm import get_or_create_dm_session, send_dm_message

    try:
        dm = await get_or_create_dm_session(db, owner_id, agent_user_id)
        await send_dm_message(db, dm["session_id"], agent_user_id, "AI 创建成功！", message_type="system")
    except Exception as e:
        logger.warning(f"为新 AI 建私聊失败（agent_user_id={agent_user_id}）: {e}")


async def _persist_knowledge_docs(db, agent_id: int, docs) -> int:
    """建号时随表单交上来的知识库文档 → 真正的文件 + 索引行。

    创建表单里的知识库是**虚拟的**（AI 还没有文件空间），落地只发生在这一刻：
    之后它就与用户在 AI 详情页里手动加的资料完全同构，没有第二种来源。
    失败不拖垮建号——AI 已经建出来了，资料可以再传；返回值是真正写进去的份数。
    """
    if not docs:
        return 0
    from app.services.agent import knowledge_service as kb

    written = 0
    for doc in docs:
        content = (doc.content or "").strip()
        if not content:
            continue
        try:
            await kb.add_entry(
                db, agent_id,
                title=(doc.title or "").strip() or "资料",
                summary=(doc.summary or "").strip(),
                content=content,
            )
            written += 1
        except Exception as e:  # noqa: BLE001 —— 一份资料写不进去不该让建号失败
            logger.warning("建号时写入知识库失败（%s）: %s", doc.title, e)
    return written


@router.post("", response_model=AgentResponse, status_code=status.HTTP_201_CREATED)
async def create_new_agent(
    req: AgentCreateRequest,
    response: Response,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """创建新 AI（消耗额度）

    **一个创建草稿只落一个 AI**：带 draft_id 时，草稿已建过就直接把那条返回（200），
    不再新建。并发（双击、手机 + 电脑同时点）由草稿行的原子占用裁决——谁抢到谁赢，
    输的那次把自己刚建的这个撤掉、返回赢家。没带 draft_id 的老调用保持原样。
    """
    # 包断额度：功能暂时关闭（2026-11-25 排查发现它从没真正生效——创建不扣、
    # 删除返回到 api_credit、charge 也不认包断）。在补齐之前先不接受新包断，
    # 免得用户付了钱却按普通 AI 扣额度。存量包断 AI 的编辑不受影响。
    if req.api_credit_cost:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "包断额度功能暂未开放，请把包断额度设为 0",
        )

    draft = None
    if req.draft_id is not None:
        draft = await creator.get_draft_for_update(db, current_user["user_id"], req.draft_id)
        if draft is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "创建草稿不存在")
        if draft.agent_id:
            existing = (await get_agent(db, draft.agent_id)).unwrap()
            response.status_code = status.HTTP_200_OK
            return agent_to_dict(existing)
    try:
        agent = await create_agent(
            db,
            owner_id=current_user["user_id"],
            name=req.name,
            system_prompt=req.system_prompt,
            temperature=req.temperature,
            top_p=req.top_p,
            presence_penalty=req.presence_penalty,
            frequency_penalty=req.frequency_penalty,
            chat_model=req.chat_model,
            work_model=req.work_model,
            thinking_enabled=req.thinking_enabled,
            is_admin=current_user["role"] == "admin",
            api_credit_cost=req.api_credit_cost,
            hide_ai_identity=req.hide_ai_identity,
            delay_reply_enabled=req.delay_reply_enabled,
            config_profile=req.config_profile,
            max_tool_rounds=req.max_tool_rounds,
            alarm_max_tool_rounds=req.alarm_max_tool_rounds,
            force_alarm_on_end=req.force_alarm_on_end,
            plan_injection_enabled=req.plan_injection_enabled,
            retire_handover_self=req.retire_handover_self,
            max_alarms=req.max_alarms,
            is_ai_editable=req.is_ai_editable,
            ai_type=req.ai_type,
            reminder_grace=req.reminder_grace,
            allow_friend_requests=req.allow_friend_requests,
            auto_respond_friend_request=req.auto_respond_friend_request,
            discoverable=req.discoverable,
            memory_load_mode=req.memory_load_mode,
            memory_recent_count=req.memory_recent_count,
            memory_shared_scope=req.memory_shared_scope,
            bio=req.bio,
            status_text=req.status_text,
            allow_others_chat=req.allow_others_chat,
            others_chat_mode=req.others_chat_mode,
            others_chat_quota=req.others_chat_quota,
            others_chat_used=req.others_chat_used,
            disallow_mode=req.disallow_mode,
        )
        # 草稿锁一直在手里：这里不会有人跟我们抢，直接记下"这张草稿建成了谁"
        if draft is not None:
            draft.agent_id = agent.id
            draft.status = "created"
        # 建号这一刻它才有文件空间：表单上的虚拟知识库到这里才落地
        await _persist_knowledge_docs(db, agent.id, req.knowledge)
        # 让新 AI 出现在聊天列表里：与它的私聊先建好、落一条开场
        if agent.user_id:
            await _open_agent_dm(db, current_user["user_id"], agent.user_id)
        return agent_to_dict(agent)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/generate", response_model=AgentGenerateResponse)
async def generate_personality(
    req: AgentGenerateRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """AI 辅助生成性格配置"""
    try:
        # 用这个人自己的配置（② 池 → ③ 默认，唯一链），不再读 users 上的裸 Key
        from app.services.agent.api_config_resolver import resolve_user_llm
        resolved = await resolve_user_llm(db, current_user["user_id"])
        result = await generate_agent_personality(
            description=req.description,
            api_base_url=resolved.base_url,
            api_key=resolved.api_key,
        )
        return result
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"生成失败: {str(e)}",
        )


@router.get("/by-user/{user_id}")
async def get_agent_by_user_id(
    user_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """按 AI 的虚拟账号 id 取它的 AI（私聊页要判断「对面这个 AI 能不能通话」）。

    私信接口给的是 `users.id`，通话端点要的是 `agents.id`：这两套标识不重叠，
    界面不该自己猜。只回最少的信息——名字与通话可用性，不暴露配置内容。

    `voice_call_ready` 是「开关打开且这次真能解析出配置」：两者缺一都不该显示通话入口，
    否则用户点下去只会拿到一个关闭码。
    """
    from app.models.agent import Agent as AgentModel
    from app.services.realtime.prepare import (
        VoiceDenied, prepare_call,
    )

    agent = (await db.execute(
        select(AgentModel).where(AgentModel.user_id == user_id).limit(1)
    )).scalars().first()
    if agent is None:
        raise HTTPException(status_code=404, detail="这个账号不是 AI")

    ready, reason = False, ""
    try:
        await prepare_call(db, agent_id=int(agent.id), enabled=settings.realtime_voice_enabled)
        ready = True
    except VoiceDenied as denied:
        reason = denied.reason
    except Exception as e:  # noqa: BLE001 —— 只影响「显示不显示入口」，不该 500
        logger.warning("判断 AI %s 通话可用性失败：%r", agent.id, e)
        reason = "暂时无法判断通话可用性"

    return {"id": int(agent.id), "name": agent.name, "voice_call_ready": ready,
            "voice_call_reason": reason}


@router.get("/{agent_id}", response_model=AgentResponse)
async def get_agent_detail(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取 AI 详情"""
    agent = await _require_agent_access(agent_id, current_user, db)
    return agent_to_dict(agent)


@router.get("/{agent_id}/overview")
async def get_agent_overview(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """详情页角色卡上那一行小指标：消息、所在群、好友。

    口径与各自的列表页同源，不另起一套：消息 = 群消息 + 私信（消息表的 sender_id 一律
    是 users.id，AI 也一样）；群 = group_members 里 type=ai 的行；好友 = 以该 AI 账号
    建立的 friendships。只读计数，不碰附件与存储（那是「存储」页签的事）。
    """
    from sqlalchemy import select

    from app.models.dm import DMMessage
    from app.models.friendship import Friendship
    from app.models.group import GroupMember
    from app.models.message import Message

    agent = await _require_agent_access(agent_id, current_user, db)
    uid = int(agent.user_id or 0)

    async def _count(stmt) -> int:
        return int((await db.execute(stmt)).scalar() or 0)

    group_n = await _count(
        select(func.count()).select_from(GroupMember).where(
            GroupMember.member_type == "ai", GroupMember.member_id == uid)
    )
    friend_n = await _count(
        select(func.count()).select_from(Friendship).where(Friendship.user_id == uid)
    )
    message_n = await _count(
        select(func.count()).select_from(Message).where(
            Message.sender_type == "ai", Message.sender_id == uid)
    )
    message_n += await _count(
        select(func.count()).select_from(DMMessage).where(DMMessage.sender_id == uid)
    )

    return {
        "message_count": int(message_n),
        "group_count": int(group_n),
        "friend_count": int(friend_n),
    }


@router.get("/{agent_id}/api-chain")
async def get_agent_api_chain(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    content_repo: ContentRepository = Depends(get_content_repo),
    agent=Depends(_require_agent_access),
):
    """这个 AI 现在实际打哪条配置，以及前面几档为什么跳过（界面 stepper 的唯一数据源）。

    与真实请求共用 resolve_llm —— 显示即实跑，不在路由层另写一套判断。
    账单人按 AI 的主人算：群里谁付费是业务规则，详情页看的是「这个 AI 自己会走哪条」。
    `logs_available` 表示当前用户能否查看该 AI 的请求日志：管理员始终为 true（走控制台），
    普通用户沿用对话日志权限（AI 主人、per-AI 开关与全局默认开关）。
    """
    from app.services.agent.api_config_resolver import resolve_llm
    from app.services.content.conversation_log_service import user_can_view_agent_logs

    resolution = await resolve_llm(db, agent)
    payload = resolution.as_dict()
    payload["profile_id"] = getattr(agent, "llm_profile_id", None)
    payload["logs_available"] = bool(
        current_user.get("role") == "admin"
        or await user_can_view_agent_logs(content_repo, agent_id, current_user["user_id"])
    )
    return payload


@router.put("/{agent_id}/config", response_model=AgentResponse)
async def update_config(
    agent_id: int,
    req: AgentUpdateConfigRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """更新 AI 配置（AI 自修改或用户手动修改）"""
    try:
        updates = req.model_dump(exclude_unset=True)
        agent = await update_agent_config(
            db,
            agent_id=agent_id,
            operator_id=current_user["user_id"],
            updates=updates,
            is_admin=current_user["role"] == "admin",
        )
        return agent_to_dict(agent)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{agent_id}/rollback/{version_id}", response_model=AgentResponse)
async def rollback(
    agent_id: int,
    version_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """回滚 AI 配置到历史版本"""
    try:
        agent = await rollback_config(
            db,
            agent_id=agent_id,
            version_id=version_id if version_id > 0 else -1,
            operator_id=current_user["user_id"],
        )
        return agent_to_dict(agent)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{agent_id}/state", response_model=AgentResponse)
async def switch_state(
    agent_id: int,
    req: AgentStateRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """切换 AI 状态"""
    try:
        agent = await switch_agent_state(
            db,
            agent_id=agent_id,
            target_state=req.target_state,
            duration_hours=req.duration_hours,
            reason=req.reason,
        )
        return agent_to_dict(agent)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/{agent_id}/history", response_model=list[AgentConfigHistoryResponse])
async def config_history(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取 AI 配置历史"""
    agent = await _require_agent_access(agent_id, current_user, db)
    history = await get_config_history(db, agent_id)
    return [
        {
            "id": h.id,
            "agent_id": h.agent_id,
            "system_prompt": h.system_prompt,
            "temperature": h.temperature,
            "top_p": h.top_p,
            "presence_penalty": h.presence_penalty,
            "frequency_penalty": h.frequency_penalty,
            "created_at": to_iso(h.created_at),
        }
        for h in history
    ]


# ---------- 消息聚合 / 暂停通知 ----------

@router.get("/{agent_id}/unread")
async def get_unread_summary(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取 AI 的各群聊未读消息摘要"""
    agent = await _require_agent_access(agent_id, current_user, db)
    summaries = await check_unread(db, agent_id)
    return {"agent_id": agent_id, "groups": summaries}


@router.post("/{agent_id}/pause")
async def pause_agent_notifications(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """暂停 AI 的通知（任务期间暂存消息）"""
    agent = await _require_agent_access(agent_id, current_user, db)
    try:
        await pause_notifications(db, agent_id)
        return {"message": "通知已暂停", "agent_id": agent_id}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{agent_id}/resume")
async def resume_agent_notifications(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """恢复 AI 的通知，返回暂停期间的暂存消息"""
    agent = await _require_agent_access(agent_id, current_user, db)
    try:
        _, pending = await resume_and_fetch(db, agent_id)
        return {
            "message": "通知已恢复",
            "agent_id": agent_id,
            "pending_count": len(pending),
            "pending_messages": pending,
        }
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# ---------- 灵魂存档（导出/导入） ----------

@router.get("/{agent_id}/export")
async def export_soul(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """导出 AI 灵魂档案（配置 + 配置历史 + 记忆 + 知识库正文）"""
    agent = await _require_agent_access(agent_id, current_user, db)
    try:
        data = await export_agent_soul(db, agent_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    json_str = json.dumps(data, ensure_ascii=False, indent=2)
    # 文件名只保留 ASCII（中文 isalnum()=True 会突破 latin-1 编码限制）
    safe_name = "".join(c if (c.isascii() and c.isalnum()) or c in "._- " else "_" for c in agent.name)[:30]
    safe_name = safe_name.strip().replace(" ", "_") or "agent"
    # RFC 5987: UTF-8 编码真实文件名，latin-1 safe 文件名作为 fallback
    from urllib.parse import quote
    full_name = f"soul_{agent.name}.json"
    encoded = quote(full_name, safe="")
    return Response(
        content=json_str.encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"{safe_name}.json\"; "
                f"filename*=UTF-8''{encoded}"
            ),
        },
    )


@router.post("/import", status_code=status.HTTP_201_CREATED)
async def import_soul(
    file: UploadFile = File(...),
    import_memories: bool = Query(True),
    import_knowledge: bool = Query(True),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """导入 AI 灵魂档案（JSON 文件）：配置 + 配置历史 + 记忆 + 知识库

    返回新建 AI 的完整字段，外加 imported 统计——导完只说"成功"，
    用户看不出知识库到底跟过来没有。
    """
    from app.schemas.agent_export import AgentSoulArchive

    if not file.filename or not file.filename.endswith(".json"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="仅支持 .json 文件",
        )

    try:
        content = await file.read()
        data = json.loads(content.decode("utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="JSON 格式无效",
        )

    # 校验结构
    errors = AgentSoulArchive.validate(data)
    if errors:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"文件格式不合法: {'; '.join(errors)}",
        )

    try:
        agent, stats = await import_agent_soul(
            db,
            data=data,
            owner_id=current_user["user_id"],
            import_memories=import_memories,
            import_knowledge=import_knowledge,
            is_admin=current_user["role"] == "admin",
        )
        return {**agent_to_dict(agent), "imported": stats}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# ---------- 删除 AI ----------

@router.delete("/{agent_id}")
async def delete_agent(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """删除 AI（返还 api_credit_cost 额度）"""
    from app.services.agent.agent_service import delete_agent as delete_agent_svc
    try:
        result = await delete_agent_svc(
            db,
            agent_id=agent_id,
            operator_id=current_user["user_id"],
            is_admin=current_user["role"] == "admin",
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# ---------- 合作者管理 ----------

@router.get("/{agent_id}/collaborators")
async def get_collaborators(
    agent_id: int,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """查看 AI 的合作者列表"""
    collabs = await list_collaborators(db, agent_id)
    is_owner = agent.owner_id == current_user["user_id"] or current_user["role"] == "admin"
    # 批量查询用户信息
    user_ids = [c.user_id for c in collabs]
    user_map = {}
    if user_ids:
        users_result = await db.execute(select(User).where(User.id.in_(user_ids)))
        for u in users_result.scalars().all():
            user_map[u.id] = u
    result = []
    for c in collabs:
        d = collaborator_to_dict(c)
        u = user_map.get(c.user_id)
        d["username"] = u.username if u else None
        d["avatar_url"] = getattr(u, "avatar_url", None) if u else None
        result.append(d)
    return {
        "collaborators": result,
        "is_owner": is_owner,
    }


@router.get("/{agent_id}/channel-access")
async def get_channel_access(
    agent_id: int,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
):
    """通道配置（机器人凭据）是否允许合作者查看与编辑——只有主人能读写这一项"""
    return {
        "allow_collaborators": bool(getattr(agent, "collaborators_manage_channels", False)),
        "is_owner": agent.owner_id == current_user["user_id"],
    }


@router.put("/{agent_id}/channel-access")
async def put_channel_access(
    agent_id: int,
    req: dict,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """打开/关闭「合作者可管理通道配置」。只有主人能改：这是把凭据交给别人的动作。"""
    if agent.owner_id != current_user["user_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="只有主人能设置这一项")
    agent.collaborators_manage_channels = bool(req.get("allow_collaborators", False))
    await db.commit()
    return {"message": "已保存", "allow_collaborators": bool(agent.collaborators_manage_channels)}


@router.get("/{agent_id}/emoji-access")
async def get_emoji_access(
    agent_id: int,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
):
    """表情包开关是否允许合作者改——主人决定，合作者只读"""
    return {
        "allow_collaborators": bool(getattr(agent, "collaborators_manage_emoji", False)),
        "is_owner": agent.owner_id == current_user["user_id"],
    }


@router.put("/{agent_id}/emoji-access")
async def put_emoji_access(
    agent_id: int,
    req: dict,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """打开/关闭「合作者可管理表情包开关」。只有主人能改。"""
    if agent.owner_id != current_user["user_id"] and current_user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="只有主人能设置这一项")
    agent.collaborators_manage_emoji = bool(req.get("allow_collaborators", False))
    await db.commit()
    return {"message": "已保存", "allow_collaborators": bool(agent.collaborators_manage_emoji)}


@router.get("/{agent_id}/emoji-packs")
async def get_emoji_packs(
    agent_id: int,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """这个 AI 的表情包与开关状态（平台装好的资源，用不用由创建者勾选）

    默认白名单：没有行 = 不用；黑名单模式反过来（没有行 = 能用）。
    插件只管提供图与描述，这里只算"这个 AI 能不能用"。
    """
    from app.config import settings
    from app.services.plugin import catalog

    mode = str(getattr(settings, "emoji_pack_mode", "whitelist") or "whitelist")
    packs = await catalog.enabled_emoji_packs(db)
    prefs = await catalog.agent_pack_prefs(db, agent_id)
    whitelist = mode == "whitelist"
    return {
        "mode": mode,
        "is_owner": agent.owner_id == current_user["user_id"],
        "can_manage": _can_manage_agent_emoji(agent, current_user),
        "packs": [
            {
                "id": pack["id"],
                "name": pack["name"],
                "usage": pack["usage"],
                "faces": len(pack["faces"]),
                "enabled": prefs.get(pack["id"], False if whitelist else True),
            }
            for pack in packs
        ],
    }


@router.put("/{agent_id}/emoji-packs/{pack_id}")
async def put_emoji_pack(
    agent_id: int,
    pack_id: str,
    req: dict,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """打开/关闭这个 AI 对某个表情包的使用权。只有主人能改：这决定 AI 能拿什么发图。"""
    from app.services.plugin import catalog

    if not _can_manage_agent_emoji(agent, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="只有主人（或获主人授权的合作者）能设置这一项",
        )
    enabled = bool(req.get("enabled", False))
    await catalog.set_agent_pack(db, agent_id, pack_id, enabled)
    return {"message": "已保存", "pack_id": pack_id, "enabled": enabled}


@router.post("/{agent_id}/collaborators")
async def add_agent_collaborator(
    agent_id: int,
    req: dict,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """添加合作者（仅 owner 或 can_manage_collaborators 者可操作）"""
    # 权限检查
    is_owner = agent.owner_id == current_user["user_id"] or current_user["role"] == "admin"
    if not is_owner:
        collab = await _get_collaborator(db, agent_id, current_user["user_id"])
        if collab is None or not collab.can_manage_collaborators:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权管理合作者")

    # 支持 username 或 user_id 两种方式定位用户
    target_user_id = req.get("user_id")
    username = req.get("username", "").strip()
    if target_user_id:
        user_result = await db.execute(select(User).where(User.id == target_user_id))
        user = user_result.scalar_one_or_none()
    elif username:
        user_result = await db.execute(select(User).where(User.username == username))
        user = user_result.scalar_one_or_none()
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请提供用户名或用户 ID")
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if user.id == agent.owner_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="创建者无需添加为合作者")

    try:
        collab = await add_collaborator(
            db,
            agent_id=agent_id,
            user_id=user.id,
            can_edit=req.get("can_edit", True),
            can_delete=req.get("can_delete", False),
            can_manage_collaborators=req.get("can_manage_collaborators", False),
        )
        return collaborator_to_dict(collab)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.put("/{agent_id}/collaborators/{user_id}")
async def update_agent_collaborator(
    agent_id: int,
    user_id: int,
    req: dict,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """更新合作者权限（仅 owner 或 can_manage_collaborators 者可操作）"""
    is_owner = agent.owner_id == current_user["user_id"] or current_user["role"] == "admin"
    if not is_owner:
        collab = await _get_collaborator(db, agent_id, current_user["user_id"])
        if collab is None or not collab.can_manage_collaborators:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权管理合作者")

    try:
        collab = await update_collaborator(
            db,
            agent_id=agent_id,
            user_id=user_id,
            can_edit=req.get("can_edit"),
            can_delete=req.get("can_delete"),
            can_manage_collaborators=req.get("can_manage_collaborators"),
        )
        return collaborator_to_dict(collab)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.delete("/{agent_id}/collaborators/{user_id}")
async def remove_agent_collaborator(
    agent_id: int,
    user_id: int,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """移除合作者（仅 owner 或 can_manage_collaborators 者可操作）"""
    is_owner = agent.owner_id == current_user["user_id"] or current_user["role"] == "admin"
    if not is_owner:
        collab = await _get_collaborator(db, agent_id, current_user["user_id"])
        if collab is None or not collab.can_manage_collaborators:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权管理合作者")

    try:
        await remove_collaborator(db, agent_id, user_id)
        return {"message": "已移除合作者"}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# ---------- API Token ----------

@router.post("/{agent_id}/token")
async def generate_agent_token(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """为 AI 生成/刷新外部 API Token"""
    import secrets
    agent = await _require_agent_access(agent_id, current_user, db)
    token = "at-" + secrets.token_hex(24)
    agent.api_token = token
    await db.flush()
    return {"agent_id": agent_id, "api_token": token}


@router.get("/{agent_id}/token")
async def get_agent_token(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取 AI 当前的 API Token（脱敏）"""
    agent = await _require_agent_access(agent_id, current_user, db)
    token = agent.api_token
    if token:
        masked = token[:8] + "..." + token[-4:] if len(token) > 12 else token[:4] + "***"
    else:
        masked = None
    return {"agent_id": agent_id, "api_token": masked, "has_token": token is not None}


# ---------- 头像 ----------

@router.post("/{agent_id}/avatar")
async def upload_agent_avatar(
    agent_id: int,
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """上传 AI 头像（统一存 uploads/avatars/，大小受全局限制）"""
    agent = await _require_agent_access(agent_id, current_user, db)

    # 类型 / 大小 / 真伪一起校验（用户 / AI / 群聊三处头像共用，见 utils/avatar_upload）；
    # 上限取「运行时生效值」，与 /user/config/upload-limits 告诉前端的那份保持一致
    from app.config import get_effective_avatar_max_size_mb
    from app.utils.avatar_upload import read_avatar

    content = await read_avatar(file, get_effective_avatar_max_size_mb())

    # 落盘 / 缩略图 / 删旧文件 / 联邦入队都在 services/agent/avatar ——
    # 协议侧的头像上传走同一份实现，两条入口不会各飘各的
    from app.services.agent.avatar import save_agent_avatar

    avatar_url = await save_agent_avatar(db, agent, content)
    return {"agent_id": agent_id, "avatar_url": avatar_url}


# ---------- 存储管理 ----------

@router.get("/{agent_id}/storage")
async def get_agent_storage(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """查看 AI 的文件空间占用（工作区 + 附件 + 数据库文件元数据）"""
    import os
    from app.config import settings
    from app.models.file import FileMetadata as FM
    from sqlalchemy import select, func as sqlfunc

    agent = await _require_agent_access(agent_id, current_user, db)

    # 查询该 AI 的文件（FileMetadata 中 owner_type="ai" 且 owner_id=agent_id）
    db_result = await db.execute(
        select(sqlfunc.sum(FM.size), sqlfunc.count(FM.id))
        .where(FM.owner_type == "ai", FM.owner_id == agent_id)
    )
    db_sum, db_count = db_result.one()
    total_size = db_sum or 0
    file_count = db_count or 0

    # 获取文件列表（从 DB，按大小降序）
    files = []
    file_list_result = await db.execute(
        select(FM)
        .where(FM.owner_type == "ai", FM.owner_id == agent_id)
        .order_by(FM.size.desc())
        .limit(50)
    )
    from app.services.content.file_service import ai_view_path
    for f in file_list_result.scalars().all():
        view = ai_view_path(agent_id, f.path)   # 界面照旧看 AI 视角的路径，不带 agents/{id}/ 前缀
        files.append({
            "id": f.id,
            "path": view,
            "size": f.size or 0,
            "name": view.rsplit("/", 1)[-1],
        })

    # 3. 上限值（默认每 AI 100MB）：只用来画进度条，不拦截；正式落点是 agents.storage_limit_mb
    quota_mb = int(os.getenv("STORAGE_QUOTA_PER_AI_MB", "100"))
    quota_bytes = quota_mb * 1024 * 1024

    return {
        "agent_id": agent_id,
        "total_size": total_size,
        "file_count": file_count,
        "quota_bytes": quota_bytes,
        "quota_mb": quota_mb,
        "usage_percent": round(total_size / quota_bytes * 100, 1) if quota_bytes > 0 else 0,
        "files": sorted(files, key=lambda f: f["size"], reverse=True)[:50],
    }


# ---------- 记忆查看 ----------

@router.get("/{agent_id}/memories")
async def get_agent_memories(
    agent_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """查看 AI 的所有记忆条目"""
    from app.models.memory import RoughMemory, DetailMemory

    agent = await _require_agent_access(agent_id, current_user, db)

    # 总数
    total_result = await db.execute(
        select(func.count(RoughMemory.id)).where(
            RoughMemory.owner_type == "ai",
            RoughMemory.owner_id == agent_id,
        )
    )
    total = total_result.scalar() or 0

    # 分页查询
    offset = (page - 1) * page_size
    result = await db.execute(
        select(RoughMemory)
        .where(RoughMemory.owner_type == "ai", RoughMemory.owner_id == agent_id)
        .order_by(RoughMemory.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    memories = result.scalars().all()

    items = []
    for rm in memories:
        detail_result = await db.execute(
            select(DetailMemory).where(DetailMemory.rough_id == rm.id).limit(1)
        )
        detail = detail_result.scalar_one_or_none()
        items.append({
            "id": rm.id,
            "title": rm.title,
            "content": detail.content if detail else None,
            "scope": rm.scope,
            "group_id": rm.group_id,
            "created_at": to_iso(rm.created_at),
        })

    return {
        "agent_id": agent_id,
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


# ---------- 结构化记忆（目录级键值存储） ----------

@router.get("/{agent_id}/structured-records")
async def get_agent_structured_records(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取 AI 的结构化记忆目录树（category → sub_key → fields）"""
    await _require_agent_access(agent_id, current_user, db)

    from app.services.memory.structured_memory_service import sr_categories, sr_list, sr_get

    data = await sr_categories(db, agent_id)
    tree = []
    for cat in data.get("categories", []):
        sub_data = await sr_list(db, agent_id, cat["name"])
        subs = []
        for item in sub_data.get("items", []):
            fields_data = await sr_get(db, agent_id, cat["name"], item["sub_key"])
            subs.append({
                "sub_key": item["sub_key"],
                "field_count": item["field_count"],
                "last_update": item.get("last_update"),
                "fields": fields_data.get("fields", {}),
            })
        tree.append({
            "category": cat["name"],
            "record_count": cat["record_count"],
            "sub_count": cat["sub_count"],
            "subs": subs,
        })
    return {"categories": tree}


# ---------- 知识库 ----------

@router.get("/{agent_id}/knowledge")
async def list_agent_knowledge(
    agent_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """AI 知识库清单（含未启用条目，界面要显示开关）"""
    await _require_agent_access(agent_id, current_user, db)

    return {"items": await kb.list_entries(db, agent_id)}


@router.post("/{agent_id}/knowledge")
async def add_agent_knowledge(
    agent_id: int,
    req: KnowledgeCreateRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """新增一份知识库文档（正文落它的文件空间，元数据落库）"""
    await _require_agent_access(agent_id, current_user, db)

    try:
        entry = await kb.add_entry(
            db, agent_id, title=req.title, summary=req.summary or "",
            filename=req.filename, content=req.content,
        )
        await db.commit()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    return entry


@router.post("/{agent_id}/knowledge/upload")
async def upload_agent_knowledge(
    agent_id: int,
    file: UploadFile = File(...),
    title: str | None = Query(None),
    summary: str = Query(""),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """上传一份文本文件（标题缺省取文件名）——与「新增」共用同一条入库路径。

    路由必须排在 /knowledge/{knowledge_id} 之前：否则后者的 int 校验会先接住 "upload"。
    """
    await _require_agent_access(agent_id, current_user, db)

    try:
        entry = await kb.add_entry_from_upload(
            db, agent_id, filename=file.filename or "", data=await file.read(),
            title=title, summary=summary,
        )
        await db.commit()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    return entry


@router.get("/{agent_id}/knowledge/{knowledge_id}")
async def get_agent_knowledge(
    agent_id: int,
    knowledge_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """读一份知识库文档（界面预览用）"""
    await _require_agent_access(agent_id, current_user, db)

    try:
        return await kb.read_entry(db, agent_id, knowledge_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.get("/{agent_id}/knowledge/{knowledge_id}/download")
async def download_agent_knowledge(
    agent_id: int,
    knowledge_id: int,
    format: str | None = Query(None, description="转换格式：docx 表示把 Markdown 条目实时转换为 Word 下载"),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """把知识库 Markdown 条目实时转换为 Word 下载"""
    await _require_agent_access(agent_id, current_user, db)
    if format not in (None, "", "docx"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不支持的下载格式")

    entry = await kb.get_entry(db, agent_id, knowledge_id)
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档不存在")

    path = str(entry.path or "")
    if not is_markdown_file(path):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="只有 Markdown 条目可以转换为 Word")
    physical = kb.knowledge_root(agent_id) / path
    if not physical.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="知识库文件不存在")
    try:
        data = physical.read_bytes()
    except OSError as e:
        logger.error("读取知识库条目 %s 失败: %s", knowledge_id, e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="读取知识库文件失败")

    try:
        result, filename = export_knowledge_markdown_to_docx(
            data=data,
            title=entry.title or "",
            path=path,
        )
    except MarkdownDocxError as e:
        code = e.status_code if 400 <= int(e.status_code) < 600 else 500
        raise HTTPException(status_code=code, detail=e.message)
    except Exception as e:
        logger.error("转换知识库条目 %s 为 Word 失败: %s", knowledge_id, e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="转换 Markdown 为 Word 失败",
        )
    return Response(
        content=result.data,
        media_type=DOCX_MEDIA_TYPE,
        headers=docx_response_headers(filename),
    )


@router.patch("/{agent_id}/knowledge/{knowledge_id}")
async def update_agent_knowledge(
    agent_id: int,
    knowledge_id: int,
    req: KnowledgeUpdateRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """改标题/摘要/开关，或重写正文"""
    await _require_agent_access(agent_id, current_user, db)

    try:
        entry = await kb.update_entry(
            db, agent_id, knowledge_id, title=req.title, summary=req.summary,
            enabled=req.enabled, content=req.content,
        )
        await db.commit()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    return entry


@router.post("/{agent_id}/knowledge/{knowledge_id}/move")
async def move_agent_knowledge(
    agent_id: int,
    knowledge_id: int,
    req: KnowledgeMoveRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """把文档移到别处或改名（正文文件跟着挪，同名不覆盖）"""
    await _require_agent_access(agent_id, current_user, db)

    try:
        entry = await kb.move_entry(db, agent_id, knowledge_id, req.path)
        await db.commit()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    return entry


@router.delete("/{agent_id}/knowledge/{knowledge_id}")
async def delete_agent_knowledge(
    agent_id: int,
    knowledge_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """删一份知识库文档（元数据 + 文件）"""
    await _require_agent_access(agent_id, current_user, db)

    try:
        await kb.delete_entry(db, agent_id, knowledge_id)
        await db.commit()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    return {"ok": True}


# ---------- OpenCLI 工具调用 ----------

@router.post("/{agent_id}/opencli")
async def execute_opencli_tool(
    agent_id: int,
    req: OpenCLIExecuteRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    AI 工具调用：执行 OpenCLI 命令。
    返回标准工具调用格式（成功返回结果，失败返回 {"error": true, ...}）。
    """
    from app.utils.error_handler import build_tool_error, log_error

    agent_result = await get_agent(db, agent_id)
    if agent_result.is_err():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=agent_result.error)
    agent = agent_result.ok

    try:
        result = await execute_opencli(
            db,
            agent_id=agent_id,
            command=req.command,
            args=req.args,
        )
        return result
    except PermissionError as e:
        await log_error(
            db, "opencli_permission_denied", "ai", agent_id,
            target_type="opencli", details={"command": req.command, "reason": str(e)},
            level="WARNING",
        )
        return build_tool_error("OPENCLI_PERMISSION_DENIED", str(e))
    except TimeoutError as e:
        await log_error(
            db, "opencli_timeout", "ai", agent_id,
            target_type="opencli", details={"command": req.command, "reason": str(e)},
            level="WARNING",
        )
        return build_tool_error("OPENCLI_TIMEOUT", str(e))
    except Exception as e:
        await log_error(
            db, "opencli_exec_failed", "ai", agent_id,
            target_type="opencli", details={"command": req.command, "error": str(e)},
            level="ERROR",
        )
        return build_tool_error("OPENCLI_EXEC_FAILED", f"命令执行失败: {str(e)}")


# ──────────────────────────── 三档 AI 配置 ────────────────────────────

@router.get("/presets")
async def list_config_presets():
    """返回所有可用的配置档位预设"""
    return {
        "presets": [
            {"key": k, "name": v["name"], "description": v["description"],
             "temperature": v["temperature"], "thinking_enabled": v["thinking_enabled"],
             "max_tool_rounds": v.get("max_tool_rounds", 6),
             "alarm_max_tool_rounds": v.get("alarm_max_tool_rounds", 10),
             "force_alarm_on_end": v.get("force_alarm_on_end", False),
             "plan_injection_enabled": v.get("plan_injection_enabled", False),
             "retire_handover_self": v.get("retire_handover_self", False),
             "max_alarms": v.get("max_alarms", 10),
             "delay_reply_enabled": v.get("delay_reply_enabled", False),
             "is_ai_editable": v.get("is_ai_editable", True),
             "hide_ai_identity": v.get("hide_ai_identity", False),
             }
            for k, v in CONFIG_PROFILES.items()
        ],
        "current_default": "chat",
    }


@router.get("/{agent_id}/preset-preview")
async def preview_preset_change(
    agent_id: int,
    profile: str,
    agent: any = Depends(_require_agent_access),
    db: AsyncSession = Depends(get_db),
):
    """预览切换预设后的变更（不实际应用）"""
    if profile not in CONFIG_PROFILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"无效的配置档: {profile}，可选: {list(CONFIG_PROFILES.keys())}",
        )
    try:
        preview = await apply_config_profile(db, agent_id, profile, dry_run=True)
        return preview
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{agent_id}/apply-preset")
async def apply_preset(
    agent_id: int,
    req: ApplyPresetRequest,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """应用配置档位到 AI（按升降级规则智能合并，保护用户手动调整）"""
    if req.profile not in CONFIG_PROFILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"无效的配置档: {req.profile}，可选: {list(CONFIG_PROFILES.keys())}",
        )
    try:
        updated = await apply_config_profile(db, agent_id, req.profile)
        return agent_to_dict(updated)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# ──────────────────────────── 对话限额重置 ────────────────────────────

@router.post("/{agent_id}/reset-others-chat-used")
async def reset_others_chat_used(
    agent_id: int,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """重置 AI 的他人对话使用计数"""
    if agent.owner_id != current_user["user_id"] and current_user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅 AI 主人或管理员可重置")
    agent.others_chat_used = 0
    await db.flush()
    return {"ok": True, "others_chat_used": 0}


# ──────────────────────────── AI 个人工作区 ────────────────────────────

@router.get("/{agent_id}/workspace", response_model=WorkspaceResponse)
async def get_workspace(
    agent_id: int,
    agent: any = Depends(_require_agent_access),
    db: AsyncSession = Depends(get_db),
):
    """获取 AI 的工作区文件（TODO / PLAN / JOURNAL）"""
    files = await workspace_service.get_all_workspace_files(db, agent_id)
    return WorkspaceResponse(**files)


@router.put("/{agent_id}/workspace", response_model=WorkspaceResponse)
async def update_workspace(
    agent_id: int,
    req: WorkspaceFileUpdate,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """更新 AI 的工作区文件（也可由 AI 工具调用触发）"""
    if req.file not in ("todo", "plan", "journal"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"无效的文件类型: {req.file}，可选: todo|plan|journal",
        )
    await workspace_service.set_workspace_file(db, agent_id, req.file, req.content)
    files = await workspace_service.get_all_workspace_files(db, agent_id)
    return WorkspaceResponse(**files)


# ──────────────────────────── AI 语音（TTS）────────────────────────────

from datetime import datetime as _dt  # noqa: E402 —— 本段是后加的子资源，就近取用
from pydantic import BaseModel as _BaseModel  # noqa: E402
from app.utils.pure.timeutil import to_iso


class VoiceConfigRequest(_BaseModel):
    provider: str = ""
    base_url: str = ""
    api_key: str | None = None      # None = 不改这一项；"" = 清空
    voice_id: str = ""
    model: str = ""
    # 通话（实时语音）的两项：配置档与音色。不传 = 不改这一项；传 null = 解绑。
    realtime_profile_id: int | None = None
    realtime_voice: str = ""


class VoiceConfigResponse(_BaseModel):
    provider: str
    base_url: str
    voice_id: str
    model: str
    voice_profile_id: int | None = None
    realtime_profile_id: int | None = None
    realtime_voice: str = ""
    has_key: bool
    probe_ok: bool
    probe_kind: str
    probe_message: str
    probed_at: _dt | None


def _voice_payload(cfg) -> VoiceConfigResponse:
    """对外形状：**不回传 key 明文**，只回"配没配" """
    if cfg is None:
        return VoiceConfigResponse(
            provider="", base_url="", voice_id="", model="", voice_profile_id=None,
            realtime_profile_id=None, realtime_voice="",
            has_key=False, probe_ok=False, probe_kind="", probe_message="", probed_at=None,
        )
    return VoiceConfigResponse(
        provider=cfg.provider or "",
        base_url=cfg.base_url or "",
        voice_id=cfg.voice_id or "",
        model=cfg.model or "",
        voice_profile_id=cfg.voice_profile_id,
        realtime_profile_id=getattr(cfg, "realtime_profile_id", None),
        realtime_voice=getattr(cfg, "realtime_voice", "") or "",
        has_key=bool(cfg.api_key_encrypted),
        probe_ok=bool(cfg.probe_ok),
        probe_kind=cfg.probe_kind or "",
        probe_message=cfg.probe_message or "",
        probed_at=cfg.probed_at,
    )


@router.get("/{agent_id}/voice", response_model=VoiceConfigResponse)
async def get_voice_settings(
    agent_id: int,
    agent: any = Depends(_require_agent_access),
    db: AsyncSession = Depends(get_db),
):
    """读这个 AI 的语音配置（key 只回"有没有配"）"""
    from app.services.agent.voice_config import get_voice_config

    return _voice_payload(await get_voice_config(db, agent_id))


@router.put("/{agent_id}/voice", response_model=VoiceConfigResponse)
async def update_voice_settings(
    agent_id: int,
    req: VoiceConfigRequest,
    agent: any = Depends(_require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """存这套语音配置，并且当场测一次。

    任何字段一改，旧的检测结论立刻作废；这里顺手把新的测出来——否则用户改完
    还得记得去点「测试」，中间那段时间 AI 是哑的（工具表里根本没有 send_voice）。
    没改动的重复保存不会重复打供应商：结论还有效就直接沿用。
    """
    from app.services.agent.voice_config import get_voice_config, probe_now, save_voice_config, voice_of

    # 只改通话两项时不能走 save_voice_config：它按「传进来的值」整行覆写 TTS 字段，
    # 空串即清空。所以显式带了 TTS 字段才写那一半，否则只保证这一行存在。
    tts_fields = {"provider", "base_url", "api_key", "voice_id", "model"}
    if tts_fields & req.model_fields_set:
        cfg = await save_voice_config(
            db, agent_id,
            provider=req.provider, base_url=req.base_url, api_key=req.api_key,
            voice_id=req.voice_id, model=req.model,
        )
    else:
        from app.models.agent_voice import AgentVoiceConfig

        cfg = await get_voice_config(db, agent_id)
        if cfg is None:
            cfg = AgentVoiceConfig(agent_id=int(agent_id))
            db.add(cfg)
            await db.flush()
    # 通话的两项与 TTS 同存一张行，但语义独立：配置档要走绑定校验（kind、归属），
    # 音色是自由文本（各家 id 体系不同，不校验格式）。
    if "realtime_profile_id" in req.model_fields_set:
        from app.services.agent.agent_service import _bind_profile

        try:
            await _bind_profile(
                db, agent, kind="realtime", profile_id=req.realtime_profile_id,
                operator_id=int(current_user["user_id"]),
                is_admin=current_user.get("role") == "admin",
            )
        except ValueError as exc:
            # 绑定校验的失败是用户可修的（选错类别、选到别人的配置），回 400 而不是 500
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if "realtime_voice" in req.model_fields_set:
        cfg.realtime_voice = (req.realtime_voice or "").strip()[:120]
    # 守卫必须看「解析后」那一套，不能看行上的字段：选了语音配置档时，
    # 行上的 base_url / voice_id 本来就是空的（值在档里），用它判断会让
    # 「整包选档」这种形态永远不测——D老师（agent 70）就是这样：绑了档、
    # probe 从未跑过，于是 send_voice 一直被工具门控挡掉。
    _, eff = await voice_of(db, agent_id)
    if eff and eff.base_url and eff.voice_id and not cfg.probe_ok:
        await probe_now(db, cfg)
    await db.commit()
    return _voice_payload(cfg)


@router.post("/{agent_id}/voice/preview")
async def preview_voice_settings(
    agent_id: int,
    agent: any = Depends(_require_agent_access),
    db: AsyncSession = Depends(get_db),
):
    """试听：合一句短话直接回 mp3（会消耗一次合成额度，只给"听听像不像"用）"""
    from app.services.agent.voice_config import voice_of
    from app.services.agent.voice_tts import VoiceSynthError, synthesize

    # 解析后的那一套：选了语音配置档时，行上的字段是空的，不能拿它判"不完整"
    _, eff = await voice_of(db, agent_id)
    if eff is None or not eff.base_url or not eff.voice_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="这套语音配置还不完整（缺 Base URL 或音色）")
    try:
        audio = await synthesize(
            provider=eff.provider, protocol=eff.protocol, base_url=eff.base_url,
            credentials=dict(eff.credentials), voice_id=eff.voice_id,
            text="你好，这是我的声音。",
            style="自然、日常，像随口说的。", model=eff.model or "",
        )
    except VoiceSynthError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"{e.kind}：{e.message}")
    return Response(content=audio, media_type="audio/mpeg")


@router.post("/{agent_id}/voice/test", response_model=VoiceConfigResponse)
async def test_voice_settings(
    agent_id: int,
    req: VoiceConfigRequest | None = None,
    agent: any = Depends(_require_agent_access),
    db: AsyncSession = Depends(get_db),
):
    """立刻测一次，把结论写回配置。

    带上表单值（req）就按它先存再测——用户点"测试"时还没点保存，不能拿旧配置测。
    不消耗合成额度：Breeze 走官方自检端点，MiniMax 只发一条 max_tokens=1 的极小请求。
    """
    from app.services.agent.voice_config import get_voice_config, probe_now, save_voice_config

    if req is not None and (req.base_url or req.provider):
        cfg = await save_voice_config(
            db, agent_id, provider=req.provider, base_url=req.base_url,
            api_key=req.api_key, voice_id=req.voice_id, model=req.model,
        )
    else:
        cfg = await get_voice_config(db, agent_id)
    if cfg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="这个 AI 还没配语音")
    await probe_now(db, cfg)
    await db.commit()
    return _voice_payload(cfg)

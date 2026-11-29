"""创建 AI 的辅助填写助手 —— 草稿列表 + 每一轮的 SSE 直播 + 退出即 compact。

只管「填」：真正的建号仍走既有的 POST /agents，表单快照原样交给前端提交。
草稿、消息与压缩状态的存法见 services/creator/agent_creator_service.py 的文件头。
"""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.chat_import import import_sessions
from app.services.creator import agent_creator_service as creator
from app.utils.auth import get_current_user

router = APIRouter(prefix="/agent-creator", tags=["创建助手"])

DRAFT_STATUSES = ("open", "created", "abandoned")


class DraftPatch(BaseModel):
    """前端自动存：表单快照随打字回写，建号成功后置 status=created。

    import_id：从聊天记录导入时挂在草稿上的预览（只存 id，正文靠 search_import 取）。
    """
    title: str | None = Field(default=None, max_length=100)
    form: dict | None = None
    preset: str | None = None
    sub: str | None = None
    status: str | None = None
    agent_id: int | None = None
    import_id: int | None = None


class TurnRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)


class CompactRequest(BaseModel):
    """手动压缩：summary 留空 = 让模型现生成；keep_last 是压缩后保留的真实消息条数。"""

    summary: str | None = Field(default=None, max_length=20000)
    keep_last: int = Field(default=creator.CREATOR_KEEP_LAST, ge=1, le=100)


async def _own_draft(db: AsyncSession, user_id: int, draft_id: int):
    draft = await creator.get_draft(db, user_id, draft_id)
    if draft is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "创建草稿不存在")
    return draft


@router.get("/drafts")
async def list_drafts(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = await creator.list_drafts(db, current_user["user_id"])
    return {"drafts": [creator.draft_to_dict(d) for d in rows]}


@router.post("/drafts", status_code=status.HTTP_201_CREATED)
async def create_draft(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    draft = await creator.create_draft(db, current_user["user_id"])
    return creator.draft_to_dict(draft)


@router.get("/drafts/{draft_id}")
async def get_draft(
    draft_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """纯读：**不写库、不触发 compact**。GET 有副作用会让前端预取/重试莫名改状态。"""
    draft = await _own_draft(db, current_user["user_id"], draft_id)
    return {**creator.draft_to_dict(draft), "messages": await creator.load_transcript(db, draft_id)}


@router.patch("/drafts/{draft_id}")
async def patch_draft(
    draft_id: int,
    req: DraftPatch,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    draft = await _own_draft(db, current_user["user_id"], draft_id)
    user_id = int(current_user["user_id"])
    if req.status is not None and req.status not in DRAFT_STATUSES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"未知状态：{req.status}")

    # 挂导入资料前先校验归属：别人的预览对本账号等于不存在
    if req.import_id is not None:
        row = await import_sessions.load(db, user_id=user_id, import_id=req.import_id)
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "导入记录不存在或不属于当前账号")

    # 变更记录要「旧值→新值」，所以先留一份改前快照
    old_form = dict(draft.form or {})
    old_preset, old_sub = draft.preset, draft.sub

    await creator.update_draft(
        db, draft, title=req.title, form=req.form, preset=req.preset,
        sub=req.sub, status=req.status, agent_id=req.agent_id, import_id=req.import_id,
    )
    # 前端是整份表单回写：只有与库里不一致的字段才算「用户手改」（助手写过的已经先落库了）
    if req.form is not None or req.preset is not None or req.sub is not None:
        await creator.record_user_edits(
            db, draft, old_form=old_form, old_preset=old_preset, old_sub=old_sub,
        )
    return creator.draft_to_dict(draft)


@router.post("/drafts/{draft_id}/compact")
async def compact_draft(
    draft_id: int,
    req: CompactRequest | None = None,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """退出创建页即压缩：会话内一直保留是为了缓存命中；离开后隔很久缓存必然失效，压缩是纯收益。

    前端 pagehide 用 sendBeacon 打这个端点（body 可以缺省）；断网/直接关页打不出来时，
    下一轮开始前的 6h 空闲兜底会补上（见服务里的 maybe_compact_stale）。
    """
    draft = await _own_draft(db, current_user["user_id"], draft_id)
    if req is None:
        req = CompactRequest()
    result = await creator.compact_draft(
        db, int(current_user["user_id"]), draft,
        summary=req.summary, keep_last=req.keep_last,
    )
    return result


@router.delete("/drafts/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_draft(
    draft_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    draft = await _own_draft(db, current_user["user_id"], draft_id)
    await creator.delete_draft(db, draft)


@router.post("/drafts/{draft_id}/turns")
async def run_draft_turn(
    draft_id: int,
    req: TurnRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """一轮对话：SSE 直播（text / reasoning / tool / tool_result / form / notice / done / error）"""
    # 先在这里校验归属（404 要在流开始前给出去）；真正那一轮由它自己开 session
    await _own_draft(db, current_user["user_id"], draft_id)
    stream = creator.run_turn(current_user["user_id"], draft_id, req.message.strip())
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )

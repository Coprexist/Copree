"""
从聊天记录导入 —— 预览、整理、落库三条接口，一个「能做什么」的清单。

    GET  /chat-import          认哪些格式、能不能抓链接（装了插件才有）
    GET  /chat-import/packages 认识哪些导出包
    POST /chat-import/resolve         来源 → 统一结构（预览；**预览即落库**，回 import_id）
    POST /chat-import/resolve-upload  分片上传的成品 → 同上
    POST /chat-import/organize        统一结构 → 人设 / 记忆 / 知识库 / 初摘要
    POST /chat-import/apply           统一结构 → 该 AI 与创建者的私信历史（via='import'）

为什么预览就落库（services/chat_import/import_sessions.py）：统一结构动辄几千条、几 MB，
后续三步（整理 / 挂到草稿 / 落库）再让前端各搬一遍，既慢又容易在中间丢；落库后只传
import_id，创建助手的 search_import 也有原文可查。超期未使用的预览由清理兜底。

旧参数（直接传 transcript）保留兼容一段时间：老前端/脚本还在用，删除要等确认没有调用方。
"""
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.agent import Agent
from app.services import upload_chunks
from app.services.chat_import import fetchers, import_sessions, packages, parsers
from app.services.chat_import.importer import import_transcript
from app.services.chat_import.schema import Transcript
from app.utils.auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat-import", tags=["从聊天记录导入"])


class SourceSpec(BaseModel):
    """一段来源。type=url 需要抓取插件；text/file 直接解析。"""

    type: Literal["url", "text", "file"]
    value: str = Field(..., max_length=4_000_000)
    filename: str | None = Field(None, max_length=200)


class ResolveRequest(BaseModel):
    source: SourceSpec


class ResolveUploadRequest(BaseModel):
    """分片上传会话的 id；内容已在 complete 时聚合成文件，这里只负责取走并解析。"""

    upload_id: str = Field(..., max_length=64)


class OrganizeRequest(BaseModel):
    """import_id = 预览时落库的那一份；transcript = 旧调用方直传。二选一。"""

    transcript: Transcript | None = None
    import_id: int | None = None


class ApplyRequest(BaseModel):
    agent_id: int
    # 与 OrganizeRequest 同一套兼容：新前端只传 import_id，旧调用方传 transcript
    transcript: Transcript | None = None
    import_id: int | None = None
    # 预览里用户改过的那句初摘要（旧调用方写在 transcript.summary 上，新调用方走这里）
    summary: str | None = Field(None, max_length=4000)
    # 智能整理里用户勾选保留的那部分（记忆 / 知识库）。
    # 提示词不在这里——它是创建表单的字段，由用户在创建前改定。
    memories: list[dict] = Field(default_factory=list)
    knowledge: list[dict] = Field(default_factory=list)


@router.get("")
async def describe(current_user: dict = Depends(get_current_user)):
    """前端据此决定「贴链接」这一格显不显示：没装插件就不装样子。"""
    return {"parsers": parsers.available(), "fetchers": fetchers.available()}


@router.get("/packages")
async def list_packages(current_user: dict = Depends(get_current_user)):
    """导出包的包型清单 —— 前端靠它认识 zip，而不是靠写死文件名。

    只有一份真相放在后端（services/chat_import/packages.py）：新增平台时这里自动
    把它带给所有前端，前端只按 profile 取文件，不必为新平台改代码。
    """
    return {"packages": [profile.to_dict() for profile in packages.list_profiles()]}


async def _resolution(db: AsyncSession, user_id: int, payload: str, *, filename: str | None,
                      source_url: str | None = None) -> dict:
    """payload → 预览响应。两条入口共用同一份结构，前端预览组件只认这套字段。

    抽出来是因为 /resolve 与 /resolve-upload 必须给出**完全相同**的形状；
    两边各拼一份，将来加字段时迟早只改一边，前端拿到的字段就有两种版本。
    解析成功后立刻落库并返回 import_id：后续组织/挂草稿/apply 都只传这个 id。
    """
    if not payload.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="内容为空")

    try:
        transcript = parsers.parse(payload, filename=filename)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    except Exception as e:
        logger.exception("导入解析失败")
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"解析失败：{e}")

    if source_url and not transcript.origin.source_url:
        transcript.origin.source_url = source_url

    stats = transcript.stats()
    # 惰性清理挂在预览入口：用户放弃的预览下次有人预览时顺手清掉（与 upload_chunks 同风格）
    await import_sessions.cleanup_stale(db)
    row = await import_sessions.save(db, user_id=user_id, transcript=transcript, stats=stats)
    # 预览即落库：后面 organize / apply 是不同请求，必须现在就提交
    await db.commit()

    return {
        "import_id": row.id,
        "transcript": transcript.model_dump(mode="json"),
        "stats": stats,
        "warnings": transcript.warnings,
        # 「初步摘要注入」的草稿：不调模型，用已知事实拼一句，前端可改。
        # 用户改完随 apply 一起回传（summary 字段，或旧参数 transcript.summary）。
        "suggested_summary": transcript.suggested_summary(),
    }


async def _pick_transcript(db: AsyncSession, user_id: int, *, import_id: int | None,
                           transcript: Transcript | None) -> tuple[Transcript, object | None]:
    """统一取「这段对话」：优先 import_id（预览落库的那份），否则旧参数 transcript。

    返回 (统一结构, ImportSession|None)。session 非空时调用方在 apply 成功后要把它转正。
    """
    if import_id is not None:
        row = await import_sessions.load(db, user_id=user_id, import_id=import_id)
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                                detail="导入记录不存在或不属于当前账号")
        try:
            return import_sessions.transcript_of(row), row
        except Exception:
            # 库里是预解析过的 JSON；走到这里说明数据损坏。别 500，明确让用户重新导入
            logger.exception("导入记录损坏 import_id=%s", import_id)
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail="导入记录已损坏，请重新导入这段对话")
    if transcript is not None:
        return transcript, None
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="缺少 transcript 或 import_id")


@router.post("/resolve")
async def resolve(
    req: ResolveRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """来源 → 统一结构预览；解析成功即落库，响应带回 import_id。"""
    src = req.source
    payload = src.value
    filename = src.filename
    source_url = None

    if src.type == "url":
        source_url = src.value.strip()
        fetcher = fetchers.find(source_url)
        if fetcher is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="没有安装能抓这个链接的插件；请改用「粘贴全文」或上传导出的文件",
            )
        try:
            payload = await fetcher.fetch(source_url)
        except Exception as e:  # 抓取失败是常态（平台改版/限流），如实回给用户
            logger.warning("导入抓取失败 %s: %s", source_url, e)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"抓取失败：{e}；可以改用「粘贴全文」或上传官方导出的文件",
            )
        filename = None

    return await _resolution(db, int(current_user["user_id"]), payload,
                             filename=filename, source_url=source_url)


@router.post("/resolve-upload")
async def resolve_upload(
    req: ResolveUploadRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """分片上传完成后的预览：响应结构与 /resolve 完全相同。

    取到聚合文件就解析，成功后立刻删掉：这份原始 JSON 的使命到此为止，留在盘上只是
    占地方。解析失败则保留到 1 小时过期——客户端网络抖动后还能重试同一次上传。
    """
    user_id = int(current_user["user_id"])
    # 取原始字节而不是文本：上限要按**字节**判，先 decode 再 encode 等于为量长度多拷一遍
    # （32MB 的包就是白拷 32MB）；UTF-8 的合法性也在这里一次判清。
    try:
        raw, filename = upload_chunks.read_completed_bytes(req.upload_id, user_id)
    except upload_chunks.UploadNotFound as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except upload_chunks.UploadForbidden as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except upload_chunks.UploadConflict as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    # 导入这条路径以前只靠通道上限兜着——那是「平台允许传多大」，不是「导入允许多大」。
    # 通道上限现在由业务上限派生，这里必须自己校验一次，否则压小导入上限形同虚设。
    from app.services.upload_policy import max_bytes_by_purpose
    limit = max_bytes_by_purpose()["chat_import"]
    if len(raw) > limit:
        upload_chunks.discard(req.upload_id)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"导入文件不能超过 {limit // (1024 * 1024)}MB",
        )
    try:
        payload = raw.decode("utf-8")
    except UnicodeDecodeError:
        # 不是 UTF-8 就说不清内容，不要用替换字符硬解析出一份坏对话
        upload_chunks.discard(req.upload_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="上传文件不是 UTF-8 文本")

    result = await _resolution(db, user_id, payload, filename=filename)
    upload_chunks.discard(req.upload_id)
    return result


@router.post("/organize")
async def organize_transcript(
    req: OrganizeRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """智能整理：对话 → 人设（prompt）+ 记忆 + 知识库 + 初摘要。

    用不了模型时**不报错**，回 200 + needs_config —— 「还没配」不是故障，
    是下一步要用户去做的事；前端据此弹一个对话框，带「去设置默认配置」的入口。
    这样所有「缺配置」的落点走同一套界面，不用每个调用点各自记得弹窗。
    """
    from app.services.chat_import.organize import OrganizeUnavailable, organize

    transcript, _ = await _pick_transcript(
        db, int(current_user["user_id"]),
        import_id=req.import_id, transcript=req.transcript,
    )
    try:
        result = await organize(db, user_id=int(current_user["user_id"]), transcript=transcript)
    except OrganizeUnavailable as e:
        return {
            "ok": False,
            "needs_config": {"reason": e.reason, "chain": e.chain},
        }
    except Exception as e:
        logger.warning("智能整理失败: %s", e)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                            detail=f"智能整理失败：{e}")

    return {"ok": True, **result}


@router.post("/apply")
async def apply(
    req: ApplyRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """把这份对话写进该 AI 与创建者的私信历史。"""
    agent = (await db.execute(
        select(Agent).where(Agent.id == req.agent_id)
    )).scalars().first()
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI 不存在")
    if int(agent.owner_id) != int(current_user["user_id"]):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="只有这个 AI 的创建者能导入它的历史")

    transcript, session = await _pick_transcript(
        db, int(current_user["user_id"]),
        import_id=req.import_id, transcript=req.transcript,
    )
    if req.summary is not None:
        transcript.summary = req.summary.strip() or None

    try:
        result = await import_transcript(
            db,
            agent=agent,
            creator_user_id=int(current_user["user_id"]),
            transcript=transcript,
        )
        # 智能整理勾选的那部分（记忆 / 知识库）与历史同一个事务：
        # 要么一起落地，要么一条都不落，不留「历史进来了、设定丢了」的半截状态
        if req.memories or req.knowledge:
            from app.services.chat_import.apply_organize import apply as apply_organized
            result["organized"] = await apply_organized(
                db, agent=agent,
                organized={"memories": req.memories, "knowledge": req.knowledge},
            )
        # 落进 AI 历史之后这条预览就「转正」了：不再参与 24h TTL 清理
        if session is not None:
            await import_sessions.mark_promoted(db, session, summary=transcript.summary)
        await db.commit()
    except ValueError as e:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception:
        await db.rollback()
        logger.exception("导入写库失败")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="导入失败，没有写入任何消息")

    logger.info("聊天记录已导入：agent=%s msgs=%s", agent.id, result.get("imported"))
    return result

"""
基础系统路由：健康检查、维护消息、登录页公开设置、服务根路径。
"""
import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import check_db_connection, get_db
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.schemas.maintenance import MaintenanceState
from app.services.infrastructure.maintenance import maintenance
from app.utils.auth import require_admin

logger = logging.getLogger(__name__)
router = APIRouter()


async def _channel_override(db: AsyncSession) -> str:
    """管理面板选过的更新渠道；没选过返回空串（跟部署配置走）。"""
    row = (await db.execute(select(SystemSettings).limit(1))).scalars().first()
    return (row.update_check_channel or "") if row else ""


class UpdateChannelRequest(BaseModel):
    """更新渠道：auto 跟随当前版本、stable 只看正式版、beta 连预览版一起看。"""

    channel: str = Field(..., pattern="^(auto|stable|beta)$")


class SeenVersionRequest(BaseModel):
    """把某个版本标记为已看。只接受真实存在的说明文件版本（见接口说明）。"""

    version: str = Field(..., max_length=32)


@router.get("/")
async def root():
    """服务根路径"""
    from app.services.infrastructure.build_info import build_id

    return {
        "service": "AI群聊社交网络",
        "version": settings.app_version,
        "build": build_id(),
        "status": "running",
    }


@router.get("/maintenance-msg", response_model=MaintenanceState)
async def public_maintenance_msg():
    """维护状态公开接口（匿名）。

    形状由 MaintenanceState 固定：hard / soft 两个布尔 + 展示文案。
    前端刷新后靠它恢复弹窗与提示，不再依赖一次性的 WebSocket 广播。
    """
    return maintenance.get_public_message()


@router.get("/system/settings")
async def public_system_settings(db: AsyncSession = Depends(get_db)):
    """登录页/注册页用的公开设置（无需认证）。

    只暴露前端渲染必需、且本身不敏感的字段；SMTP、厂商配置等一律不在这里返回。
    """
    from app.services.infrastructure.system_settings_service import get_settings

    sys = await get_settings(db)
    return {
        "default_language": sys.get("default_language", "en"),
        "login_providers": sys.get("login_providers", ["direct"]),
        "require_email_verification": bool(sys.get("require_email_verification", False)),
        "registration_enabled": bool(sys.get("registration_enabled", True)),
        "audit_use_real_ip": bool(sys.get("audit_use_real_ip", False)),
    }


@router.get("/system/update-status")
async def update_status(force: bool = False, db: AsyncSession = Depends(get_db)):
    """版本与更新检查（公开，无需登录）。

    为什么公开：桌面启动器在用户登录**之前**就要能显示「有新版本」，而它只能问本机后端；
    暴露的信息与 `/health` 同级（当前版本 + 上游公开的最新版本），没有账号相关内容。
    防滥用靠服务端三层缓存（TTL / 单飞 / 手动节流），细节见 services/infrastructure/update_check.py。
    """
    from app.services.infrastructure.update_check import get_update_status

    return await get_update_status(force=force, configured_channel=await _channel_override(db))


@router.put("/system/update-channel")
async def set_update_channel(
    payload: UpdateChannelRequest,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """切换更新渠道（仅管理员），返回切换后的状态。

    落库而不是只读环境变量：切完要立即生效，改环境变量得重启整站。部署配置仍是默认值，
    这里非空时优先。
    """
    from app.services.infrastructure.update_check import get_update_status

    row = (await db.execute(select(SystemSettings).limit(1))).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="系统设置不存在")
    row.update_check_channel = payload.channel
    await db.commit()
    return await get_update_status(configured_channel=payload.channel)


@router.get("/system/release-notes")
async def get_release_notes(
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员视角的更新说明：当前版本、自己看过哪版、该不该弹、全部历史。

    弹窗条件全部在这里算完（判据见 services/infrastructure/release_notes.py）：
    前端只认 pending 是否为 null。让前端也做一次版本比较的话，两处判据迟早对不上，
    而这里还有 pending_from、seen 两个服务端状态，本来就只有后端看得全。
    """
    from app.services.infrastructure import release_notes

    entries = release_notes.load_entries()
    state = await release_notes.load_state(db)
    seen = (await db.execute(
        select(User.release_notes_seen_version).where(
            User.id == int(current_user["user_id"]))
    )).scalar_one_or_none()
    current = settings.app_version

    pending = release_notes.compute_pending(
        current=current,
        seen=seen,
        pending_from=state["pending_from"],
        # 没有说明文件就没有可展示的内容：待看起点可能还留着（例如该版忘写说明），
        # 但既然没东西可弹，就按「不弹」处理，历史列表也不会有这一版。
        has_notes=any(entry["version"] == current for entry in entries),
    )
    # entries 保持平铺（弹窗判据、已读水位都按它算）；tree 只给展示层做「小级折叠在父级底下」。
    # 层级取自版本号前缀，不在前端重算：两处各写一遍必然对不上。
    return {"current": current, "seen": seen, "pending": pending, "entries": entries,
            "tree": release_notes.build_version_tree(entries)}


@router.post("/system/release-notes/seen")
async def mark_release_notes_seen(
    req: SeenVersionRequest,
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """记下「这个管理员看过哪一版」。

    只接受说明文件里真实存在的版本：前端回传一个不存在的版本会让 seen == current
    永远不成立，弹窗再也消不掉，所以这里直接 400，而不是先写进去再说。
    """
    from app.services.infrastructure import release_notes

    if req.version not in release_notes.known_versions():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="未知的版本号")

    user = (await db.execute(
        select(User).where(User.id == int(current_user["user_id"]))
    )).scalars().first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    user.release_notes_seen_version = req.version
    if req.version == settings.app_version:
        # 看完当前版本这一轮就结束了，顺手清掉待看起点：不清的话下次升级会拿更早的
        # 起点当 from，弹窗里写「从 0.4.16 升到 1.0.1」而中间那几版其实已经看过。
        row = (await db.execute(
            select(SystemSettings).where(SystemSettings.id == 1)
        )).scalars().first()
        if row is not None:
            row.release_notes_pending_from = None
    await db.commit()
    return {"seen": req.version}


@router.post("/system/debug-wave")
async def debug_wave(payload: dict):
    """临时调试端点：把每帧波形高度追加写入 /tmp/waveframes.jsonl（分析波形用，用完删除）。"""
    try:
        with open("/tmp/waveframes.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except OSError:
        logger.exception("debug-wave 写入失败")
    return {"ok": True}


@router.get("/health")
async def health():
    """健康检查：数据库可用性，5s 超时保护"""
    try:
        db_ok = await asyncio.wait_for(check_db_connection(), timeout=5.0)
    except asyncio.TimeoutError:
        db_ok = False
        logger.warning("健康检查超时: 数据库查询超过 5s")
    except Exception as e:
        db_ok = False
        logger.warning("健康检查异常: %s", e)

    from app.services.infrastructure.build_info import build_id, migration_revision

    status_code = 200 if db_ok else 503
    # 降级时给出重试节奏：轮询方（边缘代理、监控、前端探测）按它退避，不必自己猜
    headers = None if db_ok else {"Retry-After": "10"}
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "status": "ok" if db_ok else "degraded",
            # 与边缘代理的 SERVICE_UNAVAILABLE 区分：这里后端可达，只是依赖未就绪。
            # 前端据 code 选文案，不要把它当成「连接中断」。
            "code": None if db_ok else "DEGRADED",
            "version": settings.app_version,
            # 两个指纹：build 说明代码在哪一刻，migration 说明库在哪一步。合起来才能把
            # 一次反馈对到具体快照（只有版本号分不出两天的 preview，见 build_info 模块说明）。
            "build": build_id(),
            "migration": await migration_revision() if db_ok else "",
            # 发行方式（source/docker/desktop）：前端据此决定要不要显示「下载安装包」
            # 这类升级入口。放在 /health 里是为了让界面首屏就能拿到，不必为一个字段
            # 再发一次会触发出站请求的接口。
            "distribution": settings.app_distribution,
        },
    )

"""
统一插件 API — 目录即插件，两级开关

- GET    /plugins                 插件目录列表（含管理员全局开关 + 当前用户偏好 + 生效状态 + 外观载荷）
                                  只读数据库与磁盘元数据，不调用插件代码，不访问外部网络。
                                  支持 category 过滤（逗号分隔），外观选择器与表情包只取所需类别。
- GET    /plugins/service-status  管理员：服务插件实例的配置与运行态快照（只读快照，不调用 get_status）
- POST   /plugins/service-status/refresh  管理员：请求后台刷新服务插件状态快照
- POST   /plugins/{id}/toggle     管理员全局开放/关闭
- POST   /plugins/{id}/pref       用户个人启用/停用
- POST   /plugins/appearance/validate  校验外观载荷与主题 CSS（创作台与导入预检使用，不落库）
- GET    /plugins/{id}/assets/{f} emojipack 插件里的图片（无需鉴权，白名单 = emoji.json 声明过的文件）
- GET    /plugins/{id}/art/{f}   主题插件的美术图片（无需鉴权，白名单 = style.json 的 art 声明）
- GET    /plugins/{id}/theme.css  主题插件的作用域 CSS（无需鉴权，按文件哈希做长缓存）
- POST   /plugins/rescan          管理员手动重扫磁盘（新增/卸载/改代码立即生效）
- GET    /plugins/{id}/config     管理员：每个实例的配置与运行态（永不回显机密）
- PUT    /plugins/{id}/config     管理员：全量保存实例列表（列表即真相；未传的键不动，空串=清除）
- GET    /plugins/store           插件商城清单（安装包 + 安装状态；读所有人可看）
- POST   /plugins/store/packages  管理员：上传安装包（只审阅入库，不安装）
- POST   /plugins/store/packages/{file}/install  管理员：安装 / 更新（先亮 manifest 再确认）
- DELETE /plugins/store/packages/{file}          管理员：删除安装包
- DELETE /plugins/store/installed/{id}           管理员：卸载已安装插件（内置插件不可卸）
- GET    /plugins/store/installed/{id}/export    管理员：导出已安装插件为 zip
- GET    /plugins/store/community                 社区索引中的插件（来源与安装状态）
- POST   /plugins/store/community/{id}/install    管理员：从社区索引下载并安装（核对 sha256）

生效规则：effective = plugins.enabled AND user_plugin_prefs.enabled；外观类（skin/palette/effect）的个人偏好默认关闭，其余类别默认开启。
互斥规则：同一时刻只启用一个 skin 类插件与一个 palette 类插件（启用 A 自动停用同类别其余插件）。
服务规则：service 类插件的启停走 /admin/plugins/{id}/start|stop（运行态属于服务，不属于用户偏好）
"""
import logging
import shutil

from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import select

from app.database import get_db
from sqlalchemy.ext.asyncio import AsyncSession

from app.paths import PLUGIN_DATA_DIR

from app.utils.auth import get_current_user, require_admin
from app.utils.pure import appearance, theme_css
from app.services.plugin import catalog
from app.services.plugin import config as plugin_config
from app.services.plugin import service_view, status
from app.services.plugin.skill_bridge import apply_skill_plugins

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/plugins", tags=["统一插件"])


async def _broadcast_plugins_changed() -> None:
    """广播插件变更 → 在线用户前端即时刷新皮肤/插件状态（回退保障）"""
    catalog.invalidate_caches()           # 插件目录可能已变，入口归一不能沿用旧缓存
    status.request_refresh()              # 插件装载变化会影响快照集合，立即安排采集
    try:
        from app.routers.ws import manager as ws_manager
        await ws_manager.broadcast_to_all({"type": "plugins_changed"})
    except Exception as e:
        logger.warning(f"广播 plugins_changed 失败（不影响主流程）: {e}")


class PrefRequest(BaseModel):
    enabled: bool = True


class ConfigRequest(BaseModel):
    """列表即真相：提交哪些实例就留哪些实例，没提交的实例会被删除。"""
    instances: list[dict] = []


class AppearanceValidateRequest(BaseModel):
    """外观载荷校验请求：category 为 skin / palette / effect，payload 为 JSON 对象，css 为可选的 theme.css 文本。"""
    category: str
    payload: dict = {}
    css: str = ""


# 外观类插件的个人偏好默认关闭：样式、配色与特效由用户在选择时主动启用。
OPT_IN_CATEGORIES = frozenset({"skin", "palette", "effect"})
# 同一时刻只允许一个生效的类别。
EXCLUSIVE_CATEGORIES = frozenset({"skin", "palette"})


def _default_user_pref(category: str) -> bool:
    """无个人偏好记录时的默认启用状态：外观类为关闭，其余类别为开启。"""
    return category not in OPT_IN_CATEGORIES


def _to_view(row, manifest: dict, user_pref: bool, is_admin: bool, users_count: int | None = None) -> dict:
    """DB 行 + 磁盘 manifest → API 视图"""
    # 仅在管理员开放时下发载荷：前端选择器与渲染层按 effective 使用。
    # 外观载荷始终按类别解析为对象或 null，前端以非 null 且 errors 为空作为可应用的判据。
    category = row.category
    has_payload = bool(row.enabled and manifest.get("category") == category)
    style = catalog.get_style_payload(manifest) if has_payload and category == "skin" else None
    palette = catalog.get_palette_payload(manifest) if has_payload and category == "palette" else None
    effect = catalog.get_effect_payload(manifest) if has_payload and category == "effect" else None
    theme_css_hash = catalog.get_theme_css(manifest)["hash"] if has_payload and category == "skin" else ""
    tool_key = appearance.parse_tool_key(manifest.get("tool_key")) if category == "tool" else ""
    emoji_pack = (
        catalog.get_emoji_pack(manifest)
        if manifest.get("category") == "emojipack" and row.enabled else {}
    )
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "category": row.category,
        "version": row.version,
        "author": row.author,
        "icon": row.icon,
        "builtin": row.builtin,
        "global_enabled": row.enabled,
        "user_enabled": user_pref,
        "effective": bool(row.enabled and user_pref),
        "is_admin": is_admin,
        "users_count": users_count,  # 管理员视角：显式启用了该插件的用户数（样式 = 正在用这套的人数）
        "style": style,
        "palette": palette,
        "effect": effect,
        "theme_css_hash": theme_css_hash,
        "tool_key": tool_key,
        "emoji_pack": emoji_pack,
    }


@router.get("")
async def list_plugins(
    category: Annotated[str | None, Query(description="按类别过滤，多个类别用逗号分隔，如 skin,palette,effect")] = None,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """插件目录列表（登录即可；管理员看到全局开关，普通用户看到自己的开关）。

    列表只读数据库与磁盘元数据，不写库、不调用插件代码、不访问外部网络。
    目录同步在启动、安装、卸载、重扫与开关变更时执行。
    """
    from app.models.plugin import Plugin, UserPluginPref
    from app.models.user import User as UserModel

    categories = {item.strip() for item in (category or "").split(",") if item.strip()}
    user_id = current_user["user_id"]
    # 角色从 DB 重读（JWT role 可能是提权前的旧值），与 require_admin 同源
    urow = await db.get(UserModel, user_id)
    is_admin = bool(urow and urow.role == "admin")

    result = await db.execute(select(Plugin))
    rows = {p.id: p for p in result.scalars().all()}

    # 所有用户（含 admin）都查个人偏好：admin 也是普通用户，皮肤开关同样走 pref
    pref_result = await db.execute(
        select(UserPluginPref).where(UserPluginPref.user_id == user_id)
    )
    prefs = {p.plugin_id: p.enabled for p in pref_result.scalars().all()}

    # 管理员视角：统计每个插件被多少用户显式启用（皮肤 = 正在用这套皮肤的人数）
    users_count: dict[str, int] = {}
    if is_admin:
        from sqlalchemy import func
        count_result = await db.execute(
            select(UserPluginPref.plugin_id, func.count(UserPluginPref.id))
            .where(UserPluginPref.enabled.is_(True))
            .group_by(UserPluginPref.plugin_id)
        )
        users_count = {pid: int(c) for pid, c in count_result.all()}

    disk = catalog.scan_disk()
    plugins = []
    for pid in sorted(rows.keys()):
        row = rows[pid]
        if categories and row.category not in categories:
            continue
        manifest = disk.get(pid, {})
        user_pref = prefs.get(pid, _default_user_pref(row.category))
        plugins.append(_to_view(row, manifest, user_pref, is_admin, users_count.get(pid)))
    return {"plugins": plugins}


@router.get("/service-status")
async def list_plugin_service_status(
    _admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """服务插件实例的配置与运行态快照（管理员）。

    运行态来自 plugin_status_snapshots，不调用插件 get_status()，也不访问外部网络。
    控制台打开页面或收到操作结果后读取本接口；需要立即刷新时调用 /service-status/refresh。
    """
    from app.models.plugin import Plugin

    result = await db.execute(select(Plugin).where(Plugin.category == "service"))
    ids = [row.id for row in result.scalars().all()]
    return {"services": await service_view.service_views(ids, db)}


@router.post("/service-status/refresh")
async def refresh_plugin_service_status(
    _admin: dict = Depends(require_admin),
):
    """请求后台采集服务插件状态；立即返回，结果由采集任务写入快照。"""
    status.request_refresh()
    return {"message": "已请求刷新插件状态"}


@router.post("/appearance/validate")
async def validate_appearance_payload(
    req: AppearanceValidateRequest,
    _user: dict = Depends(get_current_user),
):
    """校验外观载荷：返回清洗后的结构与问题列表，不读写数据库与磁盘。"""
    parsers = {
        "skin": appearance.parse_style_payload,
        "palette": appearance.parse_palette_payload,
        "effect": appearance.parse_effect_payload,
    }
    parser = parsers.get(req.category)
    if parser is None:
        raise HTTPException(400, "未知外观类别：可选 skin、palette、effect")
    parsed = parser(req.payload)
    css_errors: list[str] = []
    scoped_css = ""
    if req.css.strip():
        if req.category != "skin":
            css_errors = ["只有 skin 类插件支持 theme.css"]
        else:
            scoped_css, css_errors = theme_css.validate_theme_css(req.css)
    return {
        "ok": not parsed.get("errors") and not css_errors,
        **parsed,
        "css": scoped_css,
        "css_errors": css_errors,
    }


@router.get("/{plugin_id}/assets/{file_path:path}")
async def serve_plugin_asset(plugin_id: str, file_path: str):
    """表情包资源。无需鉴权：<img> 无法携带 Authorization 头，与 /fs/download-avatar 一致。

    白名单为 emoji.json 声明的文件，其余一律 404（判定见 catalog.emoji_asset_path）。
    """
    from fastapi.responses import FileResponse

    manifest = catalog.scan_disk().get(plugin_id) or {}
    path = catalog.emoji_asset_path(manifest, file_path)
    if path is None:
        raise HTTPException(404, "资源不存在")
    return FileResponse(path, headers={"Cache-Control": "public, max-age=604800"})


@router.get("/{plugin_id}/art/{file_path:path}")
async def serve_theme_art(plugin_id: str, file_path: str, request: Request):
    """主题美术资源。无需鉴权：CSS 背景图与 <img> 无法携带 Authorization 头。

    白名单为 style.json 的 art 声明，文件必须位于插件包的 assets/ 目录；其余一律 404。
    请求带 v 参数时按内容哈希做长缓存，与 theme.css 的缓存规则一致。
    """
    from fastapi.responses import FileResponse

    manifest = catalog.scan_disk().get(plugin_id) or {}
    path = catalog.theme_art_asset_path(manifest, file_path)
    if path is None:
        raise HTTPException(404, "资源不存在")
    immutable = bool(request.query_params.get("v"))
    cache_control = "public, max-age=31536000, immutable" if immutable else "no-cache"
    media_type = {
        ".webp": "image/webp",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
    }.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": cache_control})


@router.get("/{plugin_id}/theme.css")
async def serve_theme_css(plugin_id: str, request: Request):
    """主题插件的作用域 CSS。无需鉴权：<link> 无法携带 Authorization 头，与 emoji 资源一致。"""
    from fastapi.responses import Response

    manifest = catalog.scan_disk().get(plugin_id) or {}
    state = catalog.get_theme_css(manifest)
    if not state["css"]:
        raise HTTPException(404, "主题样式缺失")
    immutable = bool(request.query_params.get("v"))
    cache_control = "public, max-age=31536000, immutable" if immutable else "no-cache"
    return Response(
        content=state["css"],
        media_type="text/css; charset=utf-8",
        headers={"Cache-Control": cache_control},
    )


@router.post("/rescan")
async def rescan_plugins(
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员手动重扫磁盘插件目录（新增/卸载/改代码立即生效）"""
    changed = await catalog.sync_plugins_to_db(db)
    await apply_skill_plugins(db, force=True)
    await _broadcast_plugins_changed()
    return {"message": f"重扫完成，{changed} 项变更"}


@router.post("/{plugin_id}/toggle")
async def toggle_plugin(
    plugin_id: str,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员全局开放/关闭插件"""
    from app.models.plugin import Plugin

    row = await db.get(Plugin, plugin_id)
    if row is None:
        raise HTTPException(404, f"未知插件: {plugin_id}")
    row.enabled = not row.enabled
    await db.commit()
    await apply_skill_plugins(db)
    state = "开放" if row.enabled else "关闭"
    logger.info(f"管理员{state}插件 {plugin_id}")
    await _broadcast_plugins_changed()
    return {"message": f"「{row.name}」已{state}", "global_enabled": row.enabled}


@router.post("/{plugin_id}/pref")
async def set_plugin_pref(
    plugin_id: str,
    req: PrefRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """用户个人启用/停用插件；skin 与 palette 类互斥（启用一个自动停用同类别其余插件）"""
    from app.models.plugin import Plugin, UserPluginPref

    row = await db.get(Plugin, plugin_id)
    if row is None:
        raise HTTPException(404, f"未知插件: {plugin_id}")
    if not row.enabled:
        raise HTTPException(403, f"「{row.name}」已被管理员关闭，无法启用")

    user_id = current_user["user_id"]

    if req.enabled and row.category in EXCLUSIVE_CATEGORIES:
        # 互斥：显式把同类别其它插件的用户偏好置为停用（无记录也要落 False 记录，
        # 否则列表按默认值判断会让多个插件同时 effective）
        other_rows = await db.execute(
            select(Plugin).where(Plugin.category == row.category, Plugin.id != plugin_id)
        )
        for other_row in other_rows.scalars().all():
            other_pref = (
                await db.execute(
                    select(UserPluginPref).where(
                        UserPluginPref.user_id == user_id,
                        UserPluginPref.plugin_id == other_row.id,
                    )
                )
            ).scalar_one_or_none()
            if other_pref is None:
                db.add(UserPluginPref(user_id=user_id, plugin_id=other_row.id, enabled=False))
            else:
                other_pref.enabled = False

    pref = (
        await db.execute(
            select(UserPluginPref).where(
                UserPluginPref.user_id == user_id,
                UserPluginPref.plugin_id == plugin_id,
            )
        )
    ).scalar_one_or_none()

    if pref is None:
        pref = UserPluginPref(user_id=user_id, plugin_id=plugin_id, enabled=req.enabled)
        db.add(pref)
    else:
        pref.enabled = req.enabled
    await db.commit()

    return {
        "message": f"「{row.name}」已{'启用' if req.enabled else '停用'}",
        "user_enabled": req.enabled,
        "effective": bool(row.enabled and req.enabled),
    }


@router.get("/{plugin_id}/config")
async def get_plugin_config(
    plugin_id: str,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """插件配置视图：每个实例的 schema + 非机密值 + 机密键"有没有填" + 运行态。永不回显机密。"""
    from app.models.plugin import Plugin

    if await db.get(Plugin, plugin_id) is None:
        raise HTTPException(404, f"未知插件: {plugin_id}")
    return await service_view.service_view(plugin_id, db)


@router.put("/{plugin_id}/config")
async def put_plugin_config(
    plugin_id: str,
    req: ConfigRequest,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """全量保存实例列表：没提交的实例会被删除（停掉并回收），单个实例里未传的键不动。"""
    from app.models.plugin import Plugin

    row = await db.get(Plugin, plugin_id)
    if row is None:
        raise HTTPException(404, f"未知插件: {plugin_id}")
    try:
        summary = await plugin_config.replace_instances(
            plugin_id, req.instances, actor=str(admin.get("user_id") or ""), db=db
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    # 运行时与配置对齐：新增的实例建起来、删掉的实例停掉——启停逻辑只住在 skill_bridge 一处
    await apply_skill_plugins(db)
    await _broadcast_plugins_changed()
    return {"message": f"「{row.name}」配置已保存", "changed": summary}


# ═══════════════════════════════════════════════════════════════
# 插件商城（一期：本地安装包）— 上传 → 审阅 → 安装/更新/卸载
# ═══════════════════════════════════════════════════════════════

async def _after_store_change(db: AsyncSession, plugin_id: str | None = None) -> int:
    """安装/卸载之后把三层状态对齐：磁盘 → DB → 运行时。

    顺序不能反：先让 catalog 把 DB 行同步成磁盘的样子（新增/删除），
    再让 skill_bridge 按 DB 开关加载/回收代码。卸载还要清掉服务期望状态，
    否则同名插件下次装上会带着上一辈子的启停记录。
    """
    from app.models.plugin import PluginServiceState
    from sqlalchemy import delete

    changed = await catalog.sync_plugins_to_db(db)
    catalog.invalidate_caches()           # 装卸后目录已变，立即失效缓存
    if plugin_id:
        await db.execute(delete(PluginServiceState).where(PluginServiceState.plugin_id == plugin_id))
        await db.commit()
    await apply_skill_plugins(db, force=True)
    await _broadcast_plugins_changed()
    return changed


async def _community_view() -> dict:
    """社区索引视图：返回来源与条目，并附带安装状态。未配置索引时 configured 为 false。"""
    from app.services.plugin import store

    location = store.community_index_location()
    if not location:
        return {"configured": False, "source": "", "packages": []}
    try:
        source, entries = await store.fetch_community_index(location)
    except store.PackageError as e:
        raise HTTPException(502, str(e))
    packages = []
    for entry in entries:
        plugin_id = entry["id"]
        builtin = store.is_builtin(plugin_id)
        installed = (catalog.USER_PLUGIN_DIR / plugin_id / store.MANIFEST_NAME).is_file()
        installed_version = store._installed_version(plugin_id) if installed else None
        yanked = bool(entry.get("yanked"))
        packages.append({
            **entry,
            "builtin": builtin,
            "installed": installed,
            "installed_version": installed_version,
            "updatable": bool(installed and installed_version != entry["version"]),
            "can_install": bool(not builtin and not yanked),
        })
    return {"configured": True, "source": source, "packages": packages}


@router.get("/store/community")
async def list_community_plugins(
    _user: dict = Depends(get_current_user),
):
    """社区索引中的插件：索引来源、条目与安装状态。所有登录用户可浏览。"""
    return await _community_view()


@router.post("/store/community/{plugin_id}/install")
async def install_community_plugin(
    plugin_id: str,
    allow_downgrade: bool = Query(False),
    _admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """从社区索引安装 / 更新插件：下载 release 资产、核对 sha256、入库并安装。

    yanked 条目与内置插件 id 一律拒绝；下载或校验失败时不写入安装包仓库。
    """
    from app.services.plugin import storage, store

    location = store.community_index_location()
    if not location:
        raise HTTPException(400, "未配置社区索引：设置 PLUGIN_COMMUNITY_INDEX_URL 或提供 community-market 目录")
    try:
        _source, entries = await store.fetch_community_index(location)
    except store.PackageError as e:
        raise HTTPException(502, str(e))
    package = next((item for item in entries if item["id"] == plugin_id), None)
    if package is None:
        raise HTTPException(404, f"社区索引中没有插件：{plugin_id}")
    if package.get("yanked"):
        raise HTTPException(400, "该插件已下架，不能安装")
    if store.is_builtin(plugin_id):
        raise HTTPException(400, "内置插件不能通过社区索引覆盖")
    installed = (catalog.USER_PLUGIN_DIR / plugin_id / store.MANIFEST_NAME).is_file()
    try:
        data = await store.download_community_package(package)
        file_name = str(package.get("asset") or (plugin_id + "-" + str(package.get("version")) + ".zip"))
        store.save_package(file_name, data)
        result = store.install_package(data, upgrade=installed, allow_downgrade=allow_downgrade)
    except store.PackageError as e:
        raise HTTPException(400, str(e))
    changed = await _after_store_change(db, result["manifest"]["id"])
    schema = await storage.ensure_installed(result["manifest"]["id"])
    logger.info("管理员从社区安装插件 %s v%s（DB 变更 %s，迁移 %s）",
                result["manifest"]["id"], result["manifest"]["version"], changed,
                (schema or {}).get("applied"))
    return {
        "message": f"「{result['manifest']['name']}」已{'更新' if installed else '安装'}",
        **result,
        "schema": schema,
    }


@router.get("/store")
async def list_plugin_store(
    _user: dict = Depends(get_current_user),
):
    """商城清单：仓库里有哪些安装包、装没装、能不能更新。

    读操作对所有登录用户开放（普通用户也能看到"有什么插件可用"），
    上传/安装/卸载一律要管理员——这是安装包的信任边界。
    """
    from app.services.plugin import store

    return {"packages": store.list_packages()}


@router.post("/store/packages")
async def upload_store_package(
    file: UploadFile = File(...),
    _admin: dict = Depends(require_admin),
):
    """上传安装包：只做校验与入库，**不安装**——安装是管理员看过 manifest 之后的单独动作"""
    from app.services.plugin import store

    data = await file.read()
    try:
        return store.save_package(file.filename or "", data)
    except store.PackageError as e:
        raise HTTPException(400, str(e))


@router.post("/store/packages/{file_name}/install")
async def install_store_package(
    file_name: str,
    upgrade: bool = Query(False),
    allow_downgrade: bool = Query(False),
    _admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """安装 / 更新：包 → DATA_DIR/plugins/<id> → DB → 运行时

    allow_downgrade 只在管理员明确要退回旧版时才传：默认拒绝降级，免得一次误点
    把线上插件退回有问题的版本。
    """
    from app.services.plugin import store

    path = (store.PACKAGE_DIR / file_name).resolve()
    if store.PACKAGE_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, f"安装包不存在: {file_name}")
    try:
        result = store.install_package(
            path.read_bytes(), upgrade=upgrade, allow_downgrade=allow_downgrade,
        )
    except store.PackageError as e:
        raise HTTPException(400, str(e))
    changed = await _after_store_change(db, result["manifest"]["id"])
    from app.services.plugin import storage

    # 装完立刻把插件自己的表带上：它的首次查询不会等到下次重启
    schema = await storage.ensure_installed(result["manifest"]["id"])
    logger.info("管理员安装插件 %s v%s（DB 变更 %s，迁移 %s）",
                result["manifest"]["id"], result["manifest"]["version"], changed,
                (schema or {}).get("applied"))
    return {
        "message": f"「{result['manifest']['name']}」已{'更新' if upgrade else '安装'}",
        **result,
        "schema": schema,
    }


@router.delete("/store/packages/{file_name}")
async def delete_store_package(
    file_name: str,
    _admin: dict = Depends(require_admin),
):
    """删除安装包文件（已安装的插件不受影响）"""
    from app.services.plugin import store

    try:
        store.delete_package(file_name)
    except store.PackageError as e:
        raise HTTPException(404, str(e))
    return {"message": "安装包已删除"}


@router.delete("/store/installed/{plugin_id}")
async def uninstall_store_plugin(
    plugin_id: str,
    purge_data: bool = Query(False, description="true = 连插件数据一起删（默认保留，重装可续用）"),
    _admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """卸载已安装插件：删用户插件目录（内置插件一律拒绝）→ 停服务 → 清 DB

    数据默认保留：插件自建的表与 plugin_data/<id>/ 是用户的资产，重装后直接接着用。
    purge_data=true 才会在同一个流程里把表 DROP 掉、目录删掉。
    """
    from app.services.plugin import storage, store

    try:
        store.uninstall_plugin(plugin_id, purge_data=purge_data)
    except store.PackageError as e:
        raise HTTPException(400, str(e))
    kept = await storage.had_data(plugin_id) if not purge_data else False
    if purge_data:
        await storage.purge(db, plugin_id)
    await _after_store_change(db, plugin_id)
    logger.info("管理员卸载插件 %s（purge_data=%s）", plugin_id, purge_data)
    return {
        "message": f"「{plugin_id}」已卸载" + ("，数据一并删除" if purge_data else "，数据已保留"),
        "data_kept": kept,
    }


@router.get("/store/installed/{plugin_id}/export")
async def export_installed_plugin(
    plugin_id: str,
    _admin: dict = Depends(require_admin),
):
    """导出已安装插件（含内置插件）为 zip：用于备份、分享与提交社区索引。"""
    from urllib.parse import quote

    from fastapi.responses import Response

    from app.services.plugin import store

    try:
        file_name, data = store.export_plugin(plugin_id)
    except store.PackageError as e:
        raise HTTPException(404, str(e))
    headers = {
        "Content-Disposition": "attachment; filename=\"plugin.zip\"; filename*=UTF-8''" + quote(file_name),
    }
    return Response(content=data, media_type="application/zip", headers=headers)


@router.get("/storage")
async def list_plugin_storage(
    _admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """插件数据盘点：装着的插件各自留了哪些表；已卸载但保留数据的也列出来"""
    from app.services.plugin import storage

    installed = set(storage.installed_ids())
    known: set[str] = set(installed) | {pid for pid in await storage.plugins_with_data(db)}
    items = []
    for plugin_id in sorted(known):
        info = await storage.assets(db, plugin_id)
        # 一张表都没有、也没有迁移错误的插件不列：这里回答的是"谁占了数据"，
        # 不是"装了哪些插件"（那是上面的列表）
        if not info["tables"] and not info["error"]:
            continue
        info["installed"] = plugin_id in installed
        items.append(info)
    return {"items": items}


@router.post("/storage/{plugin_id}/purge")
async def purge_plugin_storage(
    plugin_id: str,
    _admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """把某个插件（已卸载的也行）留下的数据彻底清掉：表 + 记账行 + 插件数据目录"""
    from app.services.plugin import storage

    result = await storage.purge(db, plugin_id)
    data_dir = PLUGIN_DATA_DIR / plugin_id
    if data_dir.is_dir():
        shutil.rmtree(data_dir, ignore_errors=True)
    logger.info("管理员清空插件数据 %s: %s", plugin_id, result.get("dropped"))
    return {"message": f"「{plugin_id}」的数据已清空", **result}


"""
版本更新检查 —— 「本站跑的是不是最新版」的唯一来源。

三个使用面共用这一份结论，各自只负责展示：
- 管理面板「通用」→ 版本与更新卡片（docker / 源码部署看这里，卡片给对应的升级方式）；
- 桌面版顶部提示条（点一下直接下安装包）与启动器页脚（还没打开浏览器就能看见）；
- `/api/system/update-status` 接口本身。

四条要求决定了它长成现在这样：

1. **出站请求只发生在服务端**，前端永远只读本地接口。让浏览器直连 GitHub 的话，
   境内网络下会出现「同一个人有时看得到更新、有时看不到」，而且每个客户端各打一次 API。
2. **上游一分钟内最多打一次**：GitHub 未认证 API 是 60 次/小时/IP。三层挡在同一条路上——
   TTL 缓存（正常情况根本不出网）、单飞（并发未命中只打一次）、手动检查节流（狂点刷新也安全）。
3. **失败不抛错、不告警、也不丢上一次的结论**：离线/内网实例每次都会失败，界面必须能安静地
   说「无法检查」；同时不能用一次失败把已经知道的「有新版本」冲掉——缓存分「数据」与「最近一次
   尝试结果」两半，失败只动后者。
4. **上游形状可换**：默认 GitHub Releases API；企业内网或镜像站把 `UPDATE_CHECK_URL` 指到任意
   JSON 也能用（两种形状由 `parse_release` 归一化），自建发布渠道不必改代码。

刻意留的口子：`reset()` 只给测试用；模块级缓存是进程内的，多 worker 部署每个进程各算一次，
换来的是「不因为一个展示性功能给数据库加一张表」。
"""
from __future__ import annotations

import asyncio
import logging
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from app.config import settings
from app.utils.pure.version import compare_versions, is_newer, normalize_version, parse_version

logger = logging.getLogger(__name__)

DEFAULT_URL = "https://api.github.com/repos/Coprexist/Copree-Releases/releases?per_page=20"
# 渠道：stable 只认正式版，beta 连预发布一起认
CHANNELS = ("auto", "stable", "beta")
_EFFECTIVE_CHANNELS = ("stable", "beta")


def resolve_channel(configured: str, current_version: str) -> str:
    """配置值 → 实际生效的频道（auto 按当前版本推）。

    auto 是默认值，也是唯一「不需要人记得配」的选择：装的是预发布版就看预发布通道，
    正式版只看正式版。预览期的实例本来就该看到下一个 preview，不该因为部署时忘了设
    环境变量而永远停在「已是最新」。
    """
    channel = (configured or "auto").strip().lower()
    if channel in _EFFECTIVE_CHANNELS:
        return channel
    parsed = parse_version(current_version)
    return "beta" if (parsed is not None and parsed.pre) else "stable"
# 「立即检查」的节流窗口：正常路径由 TTL 兜住，这个只管手动刷新，
# 免得 20 个人同时点、或者有人拿脚本刷，把未认证额度打光。
MIN_FORCE_INTERVAL = 120.0
# 回给前端的更新说明上限：卡片里只放摘要，全文在 GitHub 页面上看
NOTES_LIMIT = 1500
# 各平台对应的安装包后缀：桌面版据此挑「这台机器的那个包」
ASSET_SUFFIX = {"win32": ".exe", "darwin": ".dmg", "linux": ".tar.gz"}


@dataclass(frozen=True)
class Release:
    """一次成功解析的上游发布信息（与上游形状无关的中间形状）。"""

    version: str            # 归一化后的版本号（无 v 前缀）
    tag: str                # 上游原始 tag，用于展示/链接兜底
    url: str                # 发布页（给人看的）
    published_at: str       # ISO 时间，取不到就空
    notes: str              # 更新说明纯文本（已截断）
    assets: tuple[dict, ...]  # [{"name","url","size"}]
    prerelease: bool = False  # 预发布：来自上游标记**或**版本号自身的后缀，见 parse_release


@dataclass
class _Cache:
    """一半是数据、一半是最近一次尝试的结果——失败只覆盖后一半。

    数据存**全部候选**而不是「当前频道选中的那一条」：界面上切 auto/stable/beta 不该
    重新打上游，另一条线上有没有更新的版本也要从同一批里算出来。
    """

    candidates: tuple[Release, ...] = ()
    fetched_at: float = 0.0     # monotonic，成功时刻
    fetched_wall: float = 0.0   # epoch，回给前端的 checked_at
    attempted_at: float = 0.0   # monotonic，最近一次尝试（成功或失败）
    error: str = ""             # 空 = 最近一次尝试成功


_cache = _Cache()
_inflight: asyncio.Future | None = None


def reset() -> None:
    """清空进程内缓存（测试用；生产代码没有任何调用点）。"""
    global _inflight
    _cache.candidates = ()
    _cache.fetched_at = 0.0
    _cache.fetched_wall = 0.0
    _cache.attempted_at = 0.0
    _cache.error = ""
    _inflight = None


# ── 纯解析部分（无网络、可单测） ──

def _text(value: object, limit: int = NOTES_LIMIT) -> str:
    """上游字符串 → 展示用纯文本：去 \r、压缩连续空行、截断。"""
    if not isinstance(value, str):
        return ""
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    if len(text) > limit:
        text = text[:limit].rstrip() + "…"
    return text


def _assets(payload_assets: object) -> tuple[dict, ...]:
    """把两种形状的 assets 归一化成 [{"name","url","size"}]，认不出的条目直接丢。"""
    if not isinstance(payload_assets, list):
        return ()
    out: list[dict] = []
    for item in payload_assets:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("filename") or ""
        url = item.get("browser_download_url") or item.get("url") or item.get("download_url") or ""
        if not name or not url:
            continue
        size = item.get("size")
        out.append({"name": str(name), "url": str(url), "size": size if isinstance(size, int) else 0})
    return tuple(out)


def parse_release(payload: object) -> Release | None:
    """上游 JSON → Release。认不出返回 None（调用方按「响应不可用」处理，不猜）。

    认两种形状：
    - GitHub Releases API：{tag_name, html_url, published_at, body, assets[]}
    - 自建镜像的简单形状：{version|latest, url|html_url, notes|body, published_at|date, assets[]}
    """
    if not isinstance(payload, dict):
        return None
    tag = payload.get("tag_name") or payload.get("version") or payload.get("latest") or ""
    version = normalize_version(tag)
    if not version or not any(ch.isdigit() for ch in version):
        return None
    url = payload.get("html_url") or payload.get("url") or payload.get("release_url") or ""
    published = payload.get("published_at") or payload.get("created_at") or payload.get("date") or ""
    notes = _text(payload.get("body") if payload.get("body") is not None else payload.get("notes"))
    # 预发布的两个来源缺一不可：CI 建 Release 时并没有打 prerelease 标记（见发布仓
    # .github/workflows/build.yml），只看标记的话 v0.5.0-beta.1 会被当成正式版推给所有人；
    # 反过来只看版本号也不行——镜像可能用 1.2.3 这种号发预发布，只能靠标记表达。
    parsed_tag = parse_version(tag)
    prerelease = (
        payload.get("prerelease") is True
        or payload.get("is_prerelease") is True
        or bool(parsed_tag is not None and parsed_tag.pre)
    )
    return Release(
        version=version,
        tag=str(tag),
        url=str(url),
        published_at=str(published),
        notes=notes,
        assets=_assets(payload.get("assets")),
        prerelease=prerelease,
    )


def _release_candidates(payload: object) -> list[dict]:
    """上游响应 → 发布条目列表。单个对象（/releases/latest 或镜像）也当作只有一条。"""
    if isinstance(payload, dict):
        return [payload]
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    return []


def candidates_from_payload(payload: object) -> tuple[Release, ...]:
    """上游响应 → 全部候选（跳过草稿与认不出的条目）。"""
    out: list[Release] = []
    for item in _release_candidates(payload):
        if item.get("draft") is True:
            continue
        parsed = parse_release(item)
        if parsed is not None:
            out.append(parsed)
    return tuple(out)


def select_from(candidates: tuple[Release, ...], channel: str) -> Release | None:
    """从候选里挑出该频道最新的一条：stable 跳过预发布，其余取**版本最高**的。

    为什么按版本取而不是按发布日期取：热修分支可能后建却版本更低（0.4.15 的补丁在
    0.5.0 预览之后才发布），"最新创建的"不等于"最新的"，只有版本号能回答用户真正想问的。
    """
    want_pre = channel == "beta"
    best: Release | None = None
    for rel in candidates:
        if not want_pre and rel.prerelease:
            continue
        if best is None or compare_versions(rel.version, best.version) > 0:
            best = rel
    return best


def select_release(payload: object, channel: str = "stable") -> Release | None:
    """payload 形状的入口（自建镜像与测试用）；主流程走 select_from，避免重复解析。"""
    return select_from(candidates_from_payload(payload), channel)


def pick_download(assets: tuple[dict, ...], platform: str = "") -> str:
    """挑出本机平台对应的安装包直链；没有就返回空串（前端退化成「去发布页」）。"""
    suffix = ASSET_SUFFIX.get(platform or sys.platform)
    if not suffix:
        return ""
    for asset in assets:
        if asset["name"].lower().endswith(suffix):
            return asset["url"]
    return ""


# ── 网络部分 ──

async def _fetch(url: str, timeout: float) -> tuple[tuple[Release, ...], str]:
    """取一次上游，返回 (全部候选, 错误码)。错误码给界面分类用，不是给人读的长句。

    候选一次拿全：频道选择放在本地做，界面上切换频道不必重新打上游，另一条线上有没有
    更新的版本也能从同一批里算出来。
    """
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"copree/{settings.app_version}",
    }
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers)
    except httpx.TimeoutException:
        return (), "timeout"
    except Exception as exc:                      # 网络栈的异常类型太多，一律归为「不通」
        logger.debug("更新检查请求失败: %s", exc)
        return (), "unreachable"

    if resp.status_code == 404:
        return (), "not_found"
    if resp.status_code in (403, 429):
        return (), "rate_limited"
    if resp.status_code >= 400:
        return (), f"http_{resp.status_code}"
    try:
        payload = resp.json()
    except Exception:
        return (), "bad_response"
    candidates = candidates_from_payload(payload)
    if not candidates:
        return (), "bad_response"
    return candidates, ""


async def _refresh() -> None:
    """打一次上游并更新缓存。成功才覆盖「数据」，失败只覆盖「最近一次尝试」。"""
    fetched, error = await _fetch(settings.update_check_url or DEFAULT_URL,
                                  float(settings.update_check_timeout_seconds))
    # 契约是「候选集合」，但允许实现只给一条（自建镜像 / 单版本上游）：这里归一化，
    # 免得每个调用方各记两种形状。
    candidates = fetched if isinstance(fetched, tuple) else ((fetched,) if fetched else ())
    now = time.monotonic()
    # 失败也把 attempted_at 推到当下：否则离线实例每个请求都会再打一次上游
    _cache.attempted_at = now
    _cache.error = error
    if candidates:
        _cache.candidates = candidates
        _cache.fetched_at = now
        _cache.fetched_wall = time.time()
        logger.info("更新检查：上游 %d 条候选（当前 %s）", len(candidates), settings.app_version)
    else:
        logger.warning("更新检查失败：%s", error)


def _iso(epoch: float) -> str:
    if not epoch:
        return ""
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _alternate(candidates: tuple[Release, ...], effective: str, current: str) -> dict | None:
    """另一条线上的更新：正式版看到新预览、预览版看到新正式版。

    只在「确实比当前新」时返回，避免界面上出现两条一模一样的版本号。这是给用户的第二种
    选择——不是所有人都想跳到预览线，也不是所有预览线用户都不想升正式版。
    """
    other_channel = "stable" if effective == "beta" else "beta"
    other = select_from(candidates, other_channel)
    if other is None or compare_versions(other.version, current) <= 0:
        return None
    return {
        "channel": other_channel,
        "version": other.version,
        "url": other.url,
        "published_at": other.published_at,
        "prerelease": other.prerelease,
    }


def _payload(*, cached: bool, configured_channel: str = "auto", throttled: bool = False) -> dict:
    """当前缓存 → 接口响应。纯读，不改缓存。"""
    current = normalize_version(settings.app_version)
    configured = configured_channel or "auto"
    effective = resolve_channel(configured, current)
    release = select_from(_cache.candidates, effective)
    stale = bool(_cache.candidates) and (_cache.error != "" or
                                         time.monotonic() - _cache.fetched_at > settings.update_check_ttl_seconds)
    error = _cache.error
    if not error and _cache.candidates and release is None:
        # 上游通了、但这个频道没有任何可用发布（比如 stable 渠道只看到预发布）
        error = "no_release"
    payload = {
        "current": current,
        "distribution": settings.app_distribution,
        "channel": configured,
        "effective_channel": effective,
        "enabled": settings.update_check_enabled,
        "ok": release is not None,
        "latest": release.version if release else "",
        "has_update": bool(release and is_newer(release.version, current)),
        "release_url": release.url if release else "",
        "download_url": pick_download(release.assets) if release and settings.app_distribution == "desktop" else "",
        "published_at": release.published_at if release else "",
        "notes": release.notes if release else "",
        "assets": [dict(a) for a in release.assets] if release else [],
        "alternate": _alternate(_cache.candidates, effective, current),
        "checked_at": _iso(_cache.fetched_wall),
        "cached": cached,
        "stale": stale,
        "throttled": throttled,
        "error": error,
    }
    return payload


async def get_update_status(*, force: bool = False, configured_channel: str | None = None) -> dict:
    """接口的唯一入口：能答就答缓存，答不了就去问一次上游，问不到也照样答。

    force=True 是用户点「立即检查」：受 MIN_FORCE_INTERVAL 节流，窗口内直接回缓存并标 throttled。
    configured_channel 由路由从系统设置读进来（界面上可改）；None 时用部署配置。
    """
    current = normalize_version(settings.app_version)
    configured = configured_channel if configured_channel is not None else settings.update_check_channel
    if not settings.update_check_enabled:
        return {
            "current": current,
            "distribution": settings.app_distribution,
            "channel": configured or "auto",
            "effective_channel": resolve_channel(configured, current),
            "enabled": False,
            "ok": False,
            "latest": "", "has_update": False, "release_url": "", "download_url": "",
            "published_at": "", "notes": "", "assets": [], "alternate": None,
            "checked_at": "", "cached": False, "stale": False, "throttled": False,
            "error": "disabled",
        }

    now = time.monotonic()
    ttl = max(60.0, float(settings.update_check_ttl_seconds))
    fresh = bool(_cache.candidates) and (now - _cache.fetched_at) < ttl
    # 失败也挡一个 ttl：离线实例上每个请求都去试一次上游，等于把「检查更新」变成
    # 一个每次超时 6 秒的轮询器。要立刻重试就只有手动检查（force）这一条路。
    backing_off = bool(_cache.error) and bool(_cache.attempted_at) and (now - _cache.attempted_at) < ttl
    throttled = bool(force and _cache.attempted_at and (now - _cache.attempted_at) < MIN_FORCE_INTERVAL)
    need = not throttled and (force or (not fresh and not backing_off))

    global _inflight
    if need:
        task = _inflight
        if task is None or task.done():
            # 从「判断需要刷新」到「登记在飞任务」之间没有 await：同一事件循环里天然互斥，
            # 并发未命中只会产生一个上游请求（也就不用锁）
            task = asyncio.ensure_future(_refresh())
            _inflight = task
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            raise
        except Exception:                     # _refresh 自己吞异常；这里只是不让展示功能拖垮请求
            logger.exception("更新检查异常")
    return _payload(cached=not need, configured_channel=configured, throttled=throttled)

"""
更新说明（release notes）—— 面向管理员的「这一版能做什么」。

为什么与 CHANGELOG 分开：CHANGELOG 是给维护者的变更流水，一条一个事实；更新说明每版
一篇，讲能力改变与升级动作。受众不同，合并会让两边都写不深。

为什么文件不放 docs/：frontend/nginx.conf 把 ./docs 整个目录按 markdown 公开，而这里
只该给管理员看。资源文件只经 require_admin 的接口返回（见 routers/system.py）。

弹窗判据只在后端：版本比较一律走 utils/pure/version.py::compare_versions，前端只认
pending 是否为 null，不再自己比较版本——两处判据迟早会写出两种结论。
"""
from __future__ import annotations

import logging
import re
from functools import cmp_to_key
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.system_settings import SystemSettings
from app.utils.pure.version import compare_versions

logger = logging.getLogger(__name__)

# 说明文件的家：backend/app/resources/release_notes/<version>.md（版本号与 app_version 逐字一致）
NOTES_DIR = Path(__file__).resolve().parents[2] / "resources" / "release_notes"

# 进程内缓存：path -> (mtime, entry)。entry 为 None 是「解析过但不合法」的墓碑，
# 免得每个请求都为一个坏文件重复读盘、重复告警。
_CACHE: dict[Path, tuple[float, dict | None]] = {}

# front matter：文件开头 --- 到下一行 ---，正文原样保留给前端 markdown 渲染
_FRONT_MATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)


def clear_cache() -> None:
    """清空解析缓存（测试与热重载用；生产路径不需要调）。"""
    _CACHE.clear()


def _parse_front_matter(text: str) -> tuple[dict[str, str] | None, str]:
    """拆出 front matter 与正文。front matter 只支持扁平的 key: value。

    四个键都是单行字符串，为它引 PyYAML 不值得；这里明确只认这一种形状，
    形态不对就返回 None，调用方按「缺 front matter」跳过并告警。
    """
    match = _FRONT_MATTER.match(text)
    if match is None:
        return None, text
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition(":")
        if not sep:
            return None, text
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        meta[key.strip()] = value
    # 去掉 front matter 与正文之间那几行空行：它们属于分隔，不属于正文
    return meta, text[match.end():].lstrip("\r\n")


def _entry_from_text(text: str, source: Path) -> dict | None:
    meta, body = _parse_front_matter(text)
    if meta is None:
        logger.warning("更新说明缺少 front matter，已跳过: %s", source.name)
        return None
    version = (meta.get("version") or "").strip()
    if not version:
        logger.warning("更新说明缺少 version，已跳过: %s", source.name)
        return None
    return {
        "version": version,
        "date": (meta.get("date") or "").strip(),
        "channel": (meta.get("channel") or "").strip(),
        "title": (meta.get("title") or "").strip(),
        # body 保持 markdown 原文给前端渲染：渲染器只有一套（MarkdownContent），
        # 后端转 HTML 会变成第二套，样式与安全策略都会分叉。
        "body": body,
    }


def _parse_file(path: Path) -> dict | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError) as e:
        logger.warning("更新说明读取失败，已跳过: %s（%s）", path.name, e)
        return None
    return _entry_from_text(text, path)


def _sort_entries(entries: list[dict]) -> list[dict]:
    # 按版本号排序而不是文件名：重命名文件不该改变展示顺序。
    # compare_versions 认不出的版本返回 0，排序退化为稳定顺序，不会把整份列表打乱。
    return sorted(
        entries,
        key=cmp_to_key(lambda a, b: -compare_versions(a["version"], b["version"])),
    )


def load_entries(directory: Path | None = None) -> list[dict]:
    """读取并解析全部说明文件，按版本从新到旧返回。

    directory 参数只给测试与将来换目录用；生产路径不传，固定用 NOTES_DIR。
    缓存按单文件 mtime 失效：目录列举很便宜，解析正文才是每次请求都不该重复的部分。
    """
    base = Path(directory) if directory is not None else NOTES_DIR
    try:
        files = sorted(p for p in base.glob("*.md") if p.is_file())
    except OSError:
        # 目录不存在/不可读都按「没有说明」处理：接口返回空列表，不能 500
        return []

    entries: list[dict] = []
    for path in files:
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        cached = _CACHE.get(path)
        if cached is not None and cached[0] == mtime:
            entry = cached[1]
        else:
            entry = _parse_file(path)
            _CACHE[path] = (mtime, entry)
        if entry is not None:
            entries.append(entry)

    # 删掉已不存在文件的缓存：说明文件很少，但长期运行的进程不该只增不减
    for path in [p for p in _CACHE if not p.exists()]:
        _CACHE.pop(path, None)
    return _sort_entries(entries)


def known_versions(directory: Path | None = None) -> set[str]:
    """当前有说明文件的版本集合；POST seen 用它挡掉前端传错的版本号。"""
    return {entry["version"] for entry in load_entries(directory)}


def _version_levels(version: str) -> list[str]:
    """版本号拆成由粗到细的层级键：1.0.0-preview.8 → 1 / 1.0 / 1.0.0 / 1.0.0-preview / 1.0.0-preview.8。

    合并要回答的只有「谁收在谁底下」，那由前缀唯一决定——所以这里是纯字符串切分，
    不做语义比较（新旧由 compare_versions 回答，两件事分开）。
    """
    base, _, pre = version.partition("-")
    nums = [part for part in base.split(".") if part]
    levels = [".".join(nums[:i]) for i in range(1, len(nums) + 1)]
    if pre:
        parts = [part for part in pre.split(".") if part]
        if parts:
            levels.append(f"{base}-{parts[0]}")
            for i in range(2, len(parts) + 1):
                levels.append(f"{base}-{'.'.join(parts[:i])}")
    return levels


def _parent_key(key: str) -> str | None:
    """父级键：去掉最细的那一段（1.0.0-preview.8 → 1.0.0-preview → 1.0.0 → 1.0 → 1）；顶层返回 None。"""
    base, dash, pre = key.partition("-")
    if dash and "." in pre:
        return f"{base}-{pre.rsplit('.', 1)[0]}"
    if dash:
        return base
    if "." in base:
        return base.rsplit(".", 1)[0] or None
    return None


def build_version_tree(entries: list[dict]) -> list[dict]:
    """把平铺的说明按版本层级收成一棵树：父级可展开，小级折叠在底下。

    **每一级都参与合并**：主版本、次版本、修订、预发布通道、预发布序号，凡前缀即成父子。
    中间层没有自己的说明文件时是分组节点（entry 为 None），只负责收起子节点；
    整条链上只有一个孩子且没有正文的层会被压平——否则 1.0.0-preview.8 会显示成五层空壳。

    子节点按版本从新到旧排；排序仍走 compare_versions（认不出的版本保持稳定顺序）。
    """
    nodes: dict[str, dict] = {}

    def node(key: str) -> dict:
        return nodes.setdefault(key, {"version": key, "entry": None, "children": []})

    for entry in entries:
        levels = _version_levels(entry["version"])
        if not levels:
            continue
        for key in levels:
            node(key)
        node(levels[-1])["entry"] = entry

    for key in list(nodes):
        parent = _parent_key(key)
        if parent in nodes:
            nodes[parent]["children"].append(nodes[key])

    def collapse(current: dict) -> dict:
        for child in current["children"]:
            collapse(child)
        while current["entry"] is None and len(current["children"]) == 1:
            only = current["children"][0]
            current["version"] = only["version"]
            current["entry"] = only["entry"]
            current["children"] = only["children"]
        return current

    def sort_desc(items: list[dict]) -> None:
        items.sort(key=cmp_to_key(lambda a, b: -compare_versions(a["version"], b["version"])))
        for item in items:
            sort_desc(item["children"])

    roots = [nodes[key] for key in nodes if _parent_key(key) not in nodes]
    roots = [collapse(root) for root in roots]
    sort_desc(roots)
    return roots


def compute_pending(*, current: str, seen: str | None, pending_from: str | None,
                    has_notes: bool) -> dict | None:
    """要不要弹「这一版的更新说明」——判据只在这里。

    pending_from 是升级那次启动记下的旧版本，存在 system_settings 里而不是只在内存：
    管理员可能连续重启几次才打开管理台，只靠内存会在第二次重启时把起点改成当前版本，
    弹窗就永远不出来了。

    - 首次安装：没有待看起点，不弹；
    - 普通重启：管理员看过之后 POST seen 已把起点清空，不弹；
    - 降级：当前版本比起点还旧，弹出来只会让人困惑，不弹；
    - 当前版本没有说明文件：没有内容可展示，不弹（历史仍可在管理台查看）；
    - 从旧版升级且没看过：弹，from 是最早的未看起点，to 是当前版本。
    """
    if not pending_from or not has_notes:
        return None
    if compare_versions(current, pending_from) <= 0:
        return None
    if seen == current:
        return None
    return {"from": pending_from, "to": current}


async def load_state(db: AsyncSession) -> dict:
    """读这台实例的「上次启动版本」与「待看起点」。行不存在按两个 None 处理。"""
    row = (await db.execute(
        select(SystemSettings).where(SystemSettings.id == 1)
    )).scalars().first()
    if row is None:
        return {"last_boot_version": None, "pending_from": None}
    return {
        "last_boot_version": row.last_boot_version,
        "pending_from": row.release_notes_pending_from,
    }


async def record_boot_version(db: AsyncSession, current: str | None = None) -> dict:
    """启动时记下本版；若是升级，再把升级前的版本写成「待看起点」。

    必须在这个函数里先读旧值、再写新值：last_boot_version 一旦被覆盖，就再也看不出
    是从哪一版升上来的。待看起点写入后**不随后续重启覆盖**，保留最早的起点。

    只 flush 不 commit：启动流程统一提交并处理失败（失败只 WARN，不阻塞服务启动）。
    """
    current = (current or settings.app_version or "").strip()
    row = (await db.execute(
        select(SystemSettings).where(SystemSettings.id == 1)
    )).scalars().first()
    if row is None:
        row = SystemSettings(id=1)
        db.add(row)
        await db.flush()

    previous = row.last_boot_version
    if (previous and compare_versions(current, previous) > 0
            and not row.release_notes_pending_from):
        row.release_notes_pending_from = previous
    row.last_boot_version = current
    await db.flush()
    return {
        "current": current,
        "previous": previous,
        "pending_from": row.release_notes_pending_from,
    }

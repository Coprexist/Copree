"""
插件商城 · 一期（本地安装包）— 上传包 → 审阅 manifest → 安装 / 更新 / 卸载

为什么要独立一层：安装本质是「把一个 zip 变成磁盘上的插件目录」的纯文件操作。
把它和 DB 同步（catalog.sync_plugins_to_db）、运行时登记（apply_skill_plugins）分开，
安全审查就只有这一处（越界路径、符号链接、体积、条目数、id 合法性），也能脱离数据库单测。

包格式（尽量宽容，宽容的部分都在这里收敛）：
- zip；plugin.json 在包根目录，或整个插件被套在一个顶层目录里（自动下钻一层）
- 安装目标 = catalog 扫描的用户插件目录 <数据根>/plugins/<id>/，安装包仓库 = <数据根>/plugin_packages/

安全边界（与用户约定的一致）：
- 只写数据根，绝不碰 backend/plugins（内置插件）；id 撞内置 → 拒绝，不允许用户目录覆盖内置
- 拒绝绝对路径、..、符号链接、隐藏目录（.git/__pycache__）、可执行后缀
- 限单包体积 / 解压后总体积 / 条目数 / 单文件体积
- 覆盖安装先落到临时目录再原子替换：失败不会留下半个插件
- plugin.py 会被导入执行，所以「先亮 manifest（作者/版本/配置项/来源/大小/sha256）再安装」是产品约束
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import shutil
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from app.paths import PLUGIN_DATA_DIR, PLUGIN_PACKAGES_DIR
from app.services.plugin import catalog
from app.utils.pure import appearance, theme_css

logger = logging.getLogger(__name__)

MANIFEST_NAME = catalog.MANIFEST_NAME
# 安装包仓库：数据根的子目录（与插件目录同源）
PACKAGE_DIR = PLUGIN_PACKAGES_DIR

MAX_PACKAGE_BYTES = 20 * 1024 * 1024          # 单个安装包上限
MAX_TOTAL_UNCOMPRESSED = 48 * 1024 * 1024      # 解压后总体积上限（防 zip 炸弹）
MAX_ENTRIES = 500                              # 条目数上限
MAX_FILE_BYTES = 2 * 1024 * 1024               # 单文件上限（与主题美术单张上限一致）
MAX_COMPRESSION_RATIO = 200                    # 解压/压缩 比值上限（防压缩炸弹）

CATEGORIES = ("skin", "palette", "effect", "tool", "skill", "emojipack", "world", "service", "other")
# 带外观载荷文件的类别：安装在包校验阶段读取并校验 entry 文件
APPEARANCE_PARSERS = {
    "skin": appearance.parse_style_payload,
    "palette": appearance.parse_palette_payload,
    "effect": appearance.parse_effect_payload,
}

# 这些后缀出现在插件包里没有正当理由：插件行为走 plugin.py，不靠外部可执行文件
BANNED_SUFFIXES = (
    ".exe", ".dll", ".so", ".dylib", ".bin", ".msi", ".bat", ".cmd",
    ".sh", ".ps1", ".jar", ".class", ".pyc", ".pyd",
)
BANNED_PARTS = (".git", "__pycache__", ".venv", "node_modules", ".idea")


class PackageError(ValueError):
    """安装包不合法（内容问题，直接回给管理员看）"""


def slug_ok(plugin_id: str) -> bool:
    """插件 id 同时是目录名，必须能安全拼路径：字母数字开头，其余限 [a-z0-9_.-]"""
    if not plugin_id or len(plugin_id) > 40:
        return False
    if not (plugin_id[0].isalnum() and plugin_id[0].isascii()):
        return False
    return all(c.isascii() and (c.isalnum() or c in "_.-") for c in plugin_id)


def _member_ok(name: str) -> bool:
    """条目路径安全：拒绝绝对路径、..、隐藏目录、可执行后缀"""
    parts = PurePosixPath(name).parts
    if not parts:
        return False
    if name.startswith("/") or any(p == ".." for p in parts):
        return False
    if any(p in BANNED_PARTS for p in parts):
        return False
    if any(p.startswith(".") for p in parts):
        return False
    return not name.lower().endswith(BANNED_SUFFIXES)


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    """zip 里的符号链接靠 external_attr 高 16 位标记；我们不落盘链接，一律跳过"""
    return (info.external_attr >> 16) & 0o170000 == 0o120000


def _normalize_manifest(raw: Any, fallback_id: str) -> dict:
    if not isinstance(raw, dict):
        raise PackageError("plugin.json 必须是 JSON 对象")
    plugin_id = str(raw.get("id") or fallback_id).strip()
    if not slug_ok(plugin_id):
        raise PackageError("插件 id 不合法：" + (plugin_id or "(空)") + "（只允许字母数字开头，含 . _ -，≤40 字符）")
    category = str(raw.get("category") or "other").strip()
    if category not in CATEGORIES:
        raise PackageError("未知插件类别：" + category + "（可选 " + "/".join(CATEGORIES) + "）")
    tool_key = ""
    if category == "tool":
        tool_key = str(raw.get("tool_key") or "").strip()
        if tool_key not in appearance.TOOL_KEYS:
            raise PackageError("tool 类插件必须在 plugin.json 声明合法的 tool_key（可选 " + "/".join(appearance.TOOL_KEYS) + "）")
    css = str(raw.get("css") or "").strip()[:80]
    if css and category != "skin":
        raise PackageError("只有 skin 类插件支持 css 主题样式")
    return {
        "id": plugin_id,
        "name": str(raw.get("name") or plugin_id)[:120],
        "description": str(raw.get("description") or "")[:2000],
        "category": category,
        "version": str(raw.get("version") or "1.0.0")[:20],
        "author": str(raw.get("author") or "")[:80],
        "entry": str(raw.get("entry") or catalog.ENTRY_FILE.get(category, ""))[:80],
        "default_enabled": bool(raw.get("default_enabled", True)),
        **({"tool_key": tool_key} if tool_key else {}),
        **({"css": css} if css else {}),
    }


def _read_zip(zip_bytes: bytes) -> tuple[dict, str, list[tuple[str, zipfile.ZipInfo]]]:
    """校验并拆包：返回 (manifest, 包内前缀, 待落盘条目)。

    只读不写——上传时先审阅，确认后再安装，两步共用这一份校验。
    """
    if len(zip_bytes) > MAX_PACKAGE_BYTES:
        raise PackageError("安装包过大：" + str(len(zip_bytes) // 1024) + "KB（上限 " + str(MAX_PACKAGE_BYTES // 1024 // 1024) + "MB）")
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        raise PackageError("无效的 zip 文件")

    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_ENTRIES:
            raise PackageError("包内文件过多：" + str(len(infos)) + "（上限 " + str(MAX_ENTRIES) + "）")
        total = sum(i.file_size for i in infos)
        if total > MAX_TOTAL_UNCOMPRESSED:
            raise PackageError("解压后体积过大：" + str(total // 1024 // 1024) + "MB")

        # 压缩比：只限解压后总量挡不住"小包展开成大目录"的极端压缩比（四两拨千斤的炸弹），
        # 再加一道比值上限。小包不设限，避免正常的小体积高压缩（JSON/皮肤）被误杀。
        compressed = sum(max(i.compress_size, 1) for i in infos)
        if total > 4 * 1024 * 1024 and total / compressed > MAX_COMPRESSION_RATIO:
            raise PackageError(
                "安装包压缩比异常：" + str(total // 1024) + "KB / " + str(compressed // 1024)
                + "KB（上限 " + str(MAX_COMPRESSION_RATIO) + ":1）"
            )

        usable: list[tuple[str, zipfile.ZipInfo]] = []
        for info in infos:
            name = info.filename.replace("\\", "/")
            # 不安全条目一律整包拒绝，不是"跳过"：跳过会把插件装成缺文件的半成品，
            # 作者看到"装好了"、用户看到莫名其妙的功能缺失，比明确失败更难查。
            if _is_symlink(info):
                raise PackageError("安装包含符号链接：" + name + "（插件不许链接到包外路径）")
            if not _member_ok(name):
                raise PackageError("安装包含不允许的条目：" + name)
            if info.file_size > MAX_FILE_BYTES:
                raise PackageError("包内单文件过大：" + name)
            usable.append((name, info))

        manifests = [n for n, _ in usable if PurePosixPath(n).name == MANIFEST_NAME]
        if not manifests:
            raise PackageError("包内找不到 " + MANIFEST_NAME + "（插件根目录需要一份 manifest）")
        # plugin.json 允许在根或某个顶层目录里；多处出现说明包结构有歧义
        depths = {len(PurePosixPath(n).parts) for n in manifests}
        if len(depths) > 1:
            raise PackageError("包内有多个 " + MANIFEST_NAME + "，无法确定插件根目录")
        depth = depths.pop()
        if depth > 2:
            raise PackageError(MANIFEST_NAME + " 层级过深（应在包根或一层目录内）")
        manifest_name = manifests[0]
        prefix = str(PurePosixPath(manifest_name).parent)
        prefix = "" if prefix == "." else prefix

        try:
            raw = json.loads(zf.read(manifest_name).decode("utf-8"))
        except Exception as e:
            raise PackageError(MANIFEST_NAME + " 解析失败：" + str(e))
        fallback_id = PurePosixPath(manifest_name).parts[0] if depth == 2 else ""
        manifest = _normalize_manifest(raw, fallback_id)

        inner: list[tuple[str, zipfile.ZipInfo]] = []
        for name, info in usable:
            rel = name[len(prefix) + 1:] if prefix else name
            if rel:
                inner.append((rel, info))
        parsed_payload = _check_appearance_payload(manifest, inner, zf, prefix)
        _check_theme_art(manifest, parsed_payload, inner)
        _check_theme_css(manifest, inner, zf, prefix)
        return manifest, prefix, inner


def _check_appearance_payload(
    manifest: dict, inner: list[tuple[str, zipfile.ZipInfo]], zf: zipfile.ZipFile, prefix: str,
) -> dict[str, Any] | None:
    """外观类插件在安装前校验 entry 载荷；问题列表不为空即拒绝安装。返回解析结果供后续校验使用。"""
    parser = APPEARANCE_PARSERS.get(manifest["category"])
    if parser is None:
        return None
    entry = manifest.get("entry") or ""
    if not entry:
        raise PackageError("缺少 entry 字段：外观类插件必须声明载荷文件")
    target = (prefix + "/" + entry).lstrip("/") if prefix else entry
    member = next((info for rel, info in inner if (prefix + "/" + rel if prefix else rel) == target), None)
    if member is None:
        raise PackageError("插件缺少 " + entry + "（" + manifest["category"] + " 类插件需要该载荷文件）")
    try:
        payload = json.loads(zf.read(member).decode("utf-8"))
    except Exception as e:
        raise PackageError(entry + " 解析失败：" + str(e))
    parsed = parser(payload)
    errors = parsed.get("errors") or []
    if errors:
        raise PackageError(entry + " 校验失败：" + "；".join(str(e) for e in errors[:3]))
    return parsed


def _check_theme_art(
    manifest: dict[str, Any], parsed: dict[str, Any] | None,
    inner: list[tuple[str, zipfile.ZipInfo]],
) -> None:
    """主题插件声明 art 图片时，安装前校验文件存在、单张大小与总大小。"""
    if manifest.get("category") != "skin" or not isinstance(parsed, dict):
        return
    declared = parsed.get("art")
    if not isinstance(declared, dict):
        return
    members = {rel: info for rel, info in inner}
    seen: set[str] = set()
    total = 0
    for mode in ("light", "dark"):
        section = declared.get(mode)
        if not isinstance(section, dict):
            continue
        for key, rel in section.items():
            if not isinstance(rel, str):
                continue
            member = members.get(rel)
            if member is None:
                raise PackageError(f"{rel} 缺失：art.{mode}.{key} 指向的图片不在包内")
            if member.file_size > appearance.ART_MAX_FILE_BYTES:
                limit = appearance.ART_MAX_FILE_BYTES // (1024 * 1024)
                raise PackageError(f"{rel} 大小超过单张上限 {limit}MB")
            if rel not in seen:
                seen.add(rel)
                total += member.file_size
    if total > appearance.ART_MAX_TOTAL_BYTES:
        limit = appearance.ART_MAX_TOTAL_BYTES // (1024 * 1024)
        raise PackageError(f"主题美术资源总大小超过上限 {limit}MB")


def _check_theme_css(
    manifest: dict[str, Any], inner: list[tuple[str, zipfile.ZipInfo]], zf: zipfile.ZipFile, prefix: str,
) -> None:
    """主题插件声明 css 时，安装前校验文件路径、大小与作用域规则。"""
    css = manifest.get("css") or ""
    if not css:
        return
    rel = PurePosixPath(css)
    if (
        rel.is_absolute()
        or ".." in rel.parts
        or any(part.startswith(".") for part in rel.parts)
        or not css.lower().endswith(".css")
    ):
        raise PackageError("css 路径不合法：" + css)
    target = (prefix + "/" + css).lstrip("/") if prefix else css
    member = next((info for name, info in inner if (prefix + "/" + name if prefix else name) == target), None)
    if member is None:
        raise PackageError("插件缺少 " + css + "（plugin.json 的 css 指向的文件）")
    if member.file_size > theme_css.MAX_THEME_CSS_BYTES:
        raise PackageError(f"{css} 大小超过上限 {theme_css.MAX_THEME_CSS_BYTES // 1024}KB")
    try:
        text = zf.read(member).decode("utf-8")
    except Exception as exc:
        raise PackageError(css + " 读取失败：" + str(exc))
    _, errors = theme_css.validate_theme_css(text)
    if errors:
        raise PackageError(css + " 校验失败：" + "；".join(errors[:3]))


def inspect_package(zip_bytes: bytes) -> dict[str, Any]:
    """审阅安装包：只读校验 + 返回给界面看的 manifest 预览"""
    manifest, _prefix, inner = _read_zip(zip_bytes)
    return {
        "manifest": manifest,
        "file_count": len(inner),
        "uncompressed_bytes": sum(i.file_size for _, i in inner),
        "sha256": hashlib.sha256(zip_bytes).hexdigest(),
        "files": sorted(rel for rel, _ in inner)[:50],
    }


def _installed_version(plugin_id: str) -> str | None:
    """已安装版本：直接读磁盘 manifest（不经过 DB，安装/卸载后立刻就是准的）"""
    manifest_file = catalog.USER_PLUGIN_DIR / plugin_id / MANIFEST_NAME
    if not manifest_file.is_file():
        return None
    try:
        return str(json.loads(manifest_file.read_text(encoding="utf-8")).get("version") or "1.0.0")
    except Exception:
        return None


def is_builtin(plugin_id: str) -> bool:
    return (catalog.BUILTIN_PLUGIN_DIR / plugin_id / MANIFEST_NAME).is_file()


def _decorate(info: dict, file_name: str) -> dict:
    """补上界面要用的三个判断：装没装、能不能更新、会不会撞内置"""
    plugin_id = info["manifest"]["id"]
    installed = _installed_version(plugin_id)
    return {
        **info,
        "file_name": file_name,
        "installed": installed is not None,
        "installed_version": installed,
        "builtin_conflict": is_builtin(plugin_id),
        "updatable": installed is not None and installed != info["manifest"]["version"],
    }


def list_packages() -> list[dict[str, Any]]:
    """扫描安装包仓库；坏包不隐藏、也不让整个列表挂掉——标记 error 交给界面显示"""
    if not PACKAGE_DIR.is_dir():
        return []
    out = []
    for path in sorted(PACKAGE_DIR.glob("*.zip")):
        try:
            out.append(_decorate(inspect_package(path.read_bytes()), path.name))
        except PackageError as e:
            out.append({"file_name": path.name, "error": str(e), "size": path.stat().st_size})
        except Exception as e:  # 磁盘读失败等，同样只影响这一项
            out.append({"file_name": path.name, "error": "读取失败：" + str(e), "size": 0})
    return out


def save_package(file_name: str, data: bytes) -> dict[str, Any]:
    """存包（不安装）：先校验，再落盘。文件名只取 basename，防止借 .. 写到仓库外面。"""
    info = inspect_package(data)          # 校验失败直接抛 PackageError
    safe_name = PurePosixPath(file_name.replace("\\", "/")).name
    if not safe_name.lower().endswith(".zip"):
        safe_name = info["manifest"]["id"] + "-" + info["manifest"]["version"] + ".zip"
    PACKAGE_DIR.mkdir(parents=True, exist_ok=True)
    target = PACKAGE_DIR / safe_name
    tmp = target.with_suffix(target.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(target)
    logger.info("插件安装包已入库：%s（%s KB，%s）", safe_name, len(data) // 1024, info["manifest"]["id"])
    return _decorate(info, safe_name)


_VERSION_RE = re.compile(r"^[0-9]+[.][0-9]+[.][0-9]+")


def _version_key(version: str) -> tuple[int, int, int]:
    """版本比较用：只比前三段数字，非数字段按 0（"1.2.3-beta" 视同 1.2.3）

    不引第三方版本库：插件版本号自身就有 x.y.z 约束，多一种解析规则只会多一处不一致。
    """
    parts: list[int] = []
    for chunk in str(version or "").split(".")[:3]:
        digits = "".join(c for c in chunk if c.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return (parts[0], parts[1], parts[2])


def install_package(
    zip_bytes: bytes, *, upgrade: bool = False, allow_downgrade: bool = False,
) -> dict[str, Any]:
    """安装 / 更新：解到临时目录 → 原子替换 → 清掉旧版本。

    覆盖安装走「临时目录 + 替换」，任何一步失败都保留原目录，不会留下半个插件。
    """
    info = inspect_package(zip_bytes)
    manifest, _prefix, inner = _read_zip(zip_bytes)
    plugin_id = manifest["id"]

    if is_builtin(plugin_id):
        raise PackageError("「" + plugin_id + "」是内置插件，不能被用户包覆盖（换个 id，或直接改内置目录）")

    if not _VERSION_RE.match(str(manifest.get("version") or "")):
        raise PackageError("plugin.json 的 version 必须是 x.y.z 形式（当前：" + str(manifest.get("version")) + "）")

    target = catalog.USER_PLUGIN_DIR / plugin_id
    current = _installed_version(plugin_id)
    if target.exists() and not upgrade:
        raise PackageError("「" + manifest["name"] + "」已安装（" + str(current) + "），请用更新")
    # 版本规则（下载/安装共用一套，别在界面层各写一遍）：
    #   更高 → 升级；相同 → 修复安装（重装同一版本是正常需求，不是错误）；更低 → 降级，必须显式确认
    if target.exists() and upgrade and current:
        new_key, old_key = _version_key(manifest["version"]), _version_key(current)
        if new_key < old_key and not allow_downgrade:
            raise PackageError(
                "「" + manifest["name"] + "」已安装更新版本 " + str(current)
                + "，拒绝降级到 " + str(manifest["version"]) + "；确实要降级请显式确认"
            )

    catalog.USER_PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
    staging = catalog.USER_PLUGIN_DIR / (".staging-" + plugin_id + "-" + uuid.uuid4().hex[:8])
    staging.mkdir(parents=True)
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            for rel, member in inner:
                dest = staging / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(member))
        if not (staging / MANIFEST_NAME).is_file():
            raise PackageError("安装后缺少 " + MANIFEST_NAME + "，包结构无法下钻")
        backup: Path | None = None
        if target.exists():
            backup = target.with_name(".trash-" + plugin_id + "-" + uuid.uuid4().hex[:8])
            target.replace(backup)
        staging.replace(target)
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    logger.info("插件%s：%s v%s（%s 个文件）", "更新" if upgrade else "安装", plugin_id, manifest["version"], len(inner))
    return {**info, "file_name": "", "installed": True, "installed_version": manifest["version"], "updatable": False, "builtin_conflict": False}


def uninstall_plugin(plugin_id: str, *, purge_data: bool = False) -> None:
    """卸载用户插件：只删数据根 plugins/ 下的目录，内置插件一律不动。

    数据默认**保留**（库里那张表由调用方按 purge_data 决定；文件目录在这里一起办）：
    插件的表和 plugin_data/<id>/ 是用户的资产，重装后能直接接着用；
    只有管理员明确说"一并删掉"才清。
    """
    if not slug_ok(plugin_id):
        raise PackageError("插件 id 不合法：" + plugin_id)
    if is_builtin(plugin_id):
        raise PackageError("「" + plugin_id + "」是内置插件，不能卸载")
    target = (catalog.USER_PLUGIN_DIR / plugin_id).resolve()
    root = catalog.USER_PLUGIN_DIR.resolve()
    if root not in target.parents:
        raise PackageError("拒绝删除插件目录之外的路径")
    if not target.is_dir():
        raise PackageError("插件未安装：" + plugin_id)
    shutil.rmtree(target)
    logger.info("插件已卸载：%s（数据%s）", plugin_id, "一并删除" if purge_data else "保留")
    if purge_data:
        data_dir = Path(PLUGIN_DATA_DIR) / plugin_id
        if data_dir.is_dir():
            shutil.rmtree(data_dir, ignore_errors=True)
            logger.info("插件数据目录已删除：%s", data_dir)


def delete_package(file_name: str) -> None:
    safe_name = PurePosixPath(file_name.replace("\\", "/")).name
    target = (PACKAGE_DIR / safe_name).resolve()
    root = PACKAGE_DIR.resolve()
    if root not in target.parents or not target.is_file():
        raise PackageError("安装包不存在：" + safe_name)
    target.unlink()
    logger.info("插件安装包已删除：%s", safe_name)


def export_plugin(plugin_id: str) -> tuple[str, bytes]:
    """把已安装插件（含内置插件）打包为 zip，返回 (文件名, 字节)。

    导出内容与安装包同构：插件目录内的普通文件，排除隐藏文件、缓存目录与可执行后缀。
    管理员可据此备份、分享或提交社区索引。
    """
    if not slug_ok(plugin_id):
        raise PackageError("插件 id 不合法：" + plugin_id)
    roots = [catalog.USER_PLUGIN_DIR, catalog.BUILTIN_PLUGIN_DIR]
    base = next(
        (root / plugin_id for root in roots if (root / plugin_id / MANIFEST_NAME).is_file()),
        None,
    )
    if base is None:
        raise PackageError("插件未安装：" + plugin_id)
    resolved = base.resolve()
    if not any(root.resolve() in resolved.parents for root in roots):
        raise PackageError("拒绝导出插件目录之外的路径")
    manifest_file = resolved / MANIFEST_NAME
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except Exception as e:
        raise PackageError(MANIFEST_NAME + " 解析失败：" + str(e))
    version = str(manifest.get("version") or "1.0.0")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(resolved.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(resolved)
            if any(part in BANNED_PARTS or part.startswith(".") for part in rel.parts):
                continue
            if path.suffix.lower() in BANNED_SUFFIXES or path.suffix.lower() == ".pyc":
                continue
            zf.write(path, rel.as_posix())
    logger.info("插件已导出：%s v%s", plugin_id, version)
    return plugin_id + "-" + version + ".zip", buffer.getvalue()


# ── 社区索引（community-market）────────────────────────────────────────

COMMUNITY_INDEX_MAX_BYTES = 1024 * 1024
COMMUNITY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")
COMMUNITY_SOURCE_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+$")
COMMUNITY_ASSET_RE = re.compile(r"^[A-Za-z0-9_.-]+\.zip$")
COMMUNITY_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
COMMUNITY_TIERS = ("verified", "community")
COMMUNITY_FIELDS = (
    "id", "name", "description", "category", "author", "version",
    "source", "source_path", "asset", "sha256", "tier", "channel_kind",
    "reviewed_by", "reviewed_at", "min_client", "yanked", "yank_reason",
)


def community_index_location() -> str:
    """社区索引位置：优先配置项（URL 或文件路径），其次自动探测仓库与容器挂载目录。"""
    from app.config import settings

    configured = str(getattr(settings, "plugin_community_index_url", "") or "").strip()
    if configured:
        return configured
    candidates = (
        catalog.BACKEND_ROOT / "community-market" / "index.json",
        catalog.BACKEND_ROOT.parent / "community-market" / "index.json",
    )
    for path in candidates:
        if path.is_file():
            return str(path)
    return ""


def parse_community_index(payload: Any) -> list[dict[str, Any]]:
    """校验社区索引：返回规范化条目列表，不合规范的条目跳过。"""
    if not isinstance(payload, dict):
        raise PackageError("社区索引必须是 JSON 对象")
    if payload.get("version") != 1:
        raise PackageError("社区索引版本不受支持：" + str(payload.get("version")))
    packages = payload.get("packages")
    if not isinstance(packages, list):
        raise PackageError("社区索引缺少 packages 列表")
    entries: list[dict[str, Any]] = []
    for raw in packages:
        if not isinstance(raw, dict):
            continue
        plugin_id = raw.get("id")
        name = raw.get("name")
        category = raw.get("category")
        version = raw.get("version")
        source = raw.get("source")
        asset = raw.get("asset")
        sha256 = raw.get("sha256")
        tier = raw.get("tier")
        if not isinstance(plugin_id, str) or not COMMUNITY_ID_RE.match(plugin_id):
            continue
        if not isinstance(name, str) or not name.strip():
            continue
        if category not in CATEGORIES:
            continue
        if not isinstance(version, str) or not _VERSION_RE.match(version):
            continue
        if not isinstance(source, str) or not COMMUNITY_SOURCE_RE.match(source):
            continue
        if not isinstance(asset, str) or not COMMUNITY_ASSET_RE.match(asset):
            continue
        if not isinstance(sha256, str) or not COMMUNITY_SHA_RE.match(sha256):
            continue
        if tier not in COMMUNITY_TIERS:
            continue
        entry: dict[str, Any] = {}
        for field in COMMUNITY_FIELDS:
            value = raw.get(field)
            if field in ("yanked",):
                entry[field] = bool(value)
            elif field == "description" or field == "author" or field == "source_path" or field == "channel_kind" or field == "reviewed_by" or field == "reviewed_at" or field == "min_client" or field == "yank_reason":
                entry[field] = str(value or "")[:2000]
            elif value is not None:
                entry[field] = str(value)[:2000]
        entry["id"] = plugin_id
        entry["name"] = name.strip()[:120]
        entry["category"] = category
        entry["version"] = version[:20]
        entry["source"] = source
        entry["asset"] = asset
        entry["sha256"] = sha256
        entry["tier"] = tier
        entries.append(entry)
    return entries


def community_asset_url(package: dict[str, Any]) -> str:
    """由索引条目的 source（owner/repo@tag）与 asset 构造 GitHub Release 下载地址。"""
    source = str(package.get("source") or "")
    asset = str(package.get("asset") or "")
    if not COMMUNITY_SOURCE_RE.match(source) or not COMMUNITY_ASSET_RE.match(asset):
        raise PackageError("社区索引条目的 source 或 asset 不合法")
    owner_repo, tag = source.split("@", 1)
    owner, repo = owner_repo.split("/", 1)
    return "https://github.com/" + owner + "/" + repo + "/releases/download/" + tag + "/" + asset


async def _http_get_bytes(url: str) -> bytes:
    """下载远程内容，超过单包体积上限立即中断。"""
    import httpx

    chunks: list[bytes] = []
    size = 0
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        async with client.stream("GET", url) as response:
            if response.status_code != 200:
                raise PackageError("下载失败：HTTP " + str(response.status_code))
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > MAX_PACKAGE_BYTES:
                    raise PackageError("下载内容超过上限 " + str(MAX_PACKAGE_BYTES // 1024 // 1024) + "MB")
                chunks.append(chunk)
    return b"".join(chunks)


async def fetch_community_index(location: str | None = None) -> tuple[str, list[dict[str, Any]]]:
    """读取并校验社区索引，返回 (来源标识, 条目列表)。来源可以是 URL 或本地文件路径。"""
    target = (location if location is not None else community_index_location()).strip()
    if not target:
        raise PackageError("未配置社区索引")
    if target.startswith(("http://", "https://")):
        raw = await _http_get_bytes(target)
        source = target
    else:
        path = Path(target)
        if not path.is_file():
            raise PackageError("社区索引文件不存在：" + target)
        raw = path.read_bytes()
        source = str(path)
    if len(raw) > COMMUNITY_INDEX_MAX_BYTES:
        raise PackageError("社区索引超过 1MB 上限")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise PackageError("社区索引解析失败：" + str(e))
    return source, parse_community_index(payload)


async def download_community_package(package: dict[str, Any]) -> bytes:
    """下载社区插件安装包并核对索引中的 sha256。"""
    url = community_asset_url(package)
    data = await _http_get_bytes(url)
    if len(data) > MAX_PACKAGE_BYTES:
        raise PackageError("安装包过大：" + str(len(data) // 1024) + "KB（上限 " + str(MAX_PACKAGE_BYTES // 1024 // 1024) + "MB）")
    digest = hashlib.sha256(data).hexdigest()
    expected = str(package.get("sha256") or "")
    if digest != expected:
        raise PackageError("安装包 sha256 与社区索引不一致")
    return data

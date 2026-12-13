"""更新说明：解析、缓存、弹窗判据、启动记账与两个管理员接口。

弹窗规则是「这次升级后要不要打扰管理员」的唯一判据：六个场景里任何一条写反，
结果就是「永远不弹」或「每次重启都弹」。其中最容易错的是「升级后还没看就又重启」
——待看起点必须落库，只放内存会在第二次启动时被当前版本覆盖，弹窗再也出不来。
"""
import os

import pytest
from sqlalchemy import select, text

pytestmark = pytest.mark.anyio

ADMIN_ID, USER_ID = 980001, 980002


def _token(user_id: int, role: str) -> dict:
    from app.utils.auth import create_access_token
    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": user_id, "username": f"rn-{user_id}", "role": role})}


def _client(ip: str = "198.18.0.51"):
    import httpx
    from app.main import app
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 123)), base_url="http://test")


def _note(version: str, title: str = "标题", body: str = "正文。") -> str:
    return (
        "---\n"
        f"version: {version}\n"
        "date: 2026-12-02\n"
        "channel: preview\n"
        f"title: {title}\n"
        "---\n\n"
        f"{body}\n"
    )


async def _prepare(*, last_boot: str | None = None, pending_from: str | None = None,
                   seen: str | None = None) -> None:
    """清表并把实例/管理员状态摆到指定起点（空 = 首次安装 / 没看过）。"""
    from app.database import async_session
    from app.models.system_settings import SystemSettings
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "users", "system_settings")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type, role, is_active) "
            "VALUES (:a, 'rn-admin', 'x', 'human', 'admin', true), "
            "(:u, 'rn-user', 'x', 'human', 'user', true)"),
            {"a": ADMIN_ID, "u": USER_ID})
        db.add(SystemSettings(id=1, last_boot_version=last_boot,
                              release_notes_pending_from=pending_from))
        await db.flush()
        if seen is not None:
            await db.execute(text(
                "UPDATE users SET release_notes_seen_version = :v WHERE id = :i"),
                {"v": seen, "i": ADMIN_ID})
        await db.commit()


# ── 解析与缓存 ──────────────────────────────────────────────────────

def test_parse_entries_skips_invalid_and_keeps_markdown(tmp_path, monkeypatch):
    from app.services.infrastructure import release_notes

    release_notes.clear_cache()
    warnings: list[str] = []
    monkeypatch.setattr(release_notes.logger, "warning",
                        lambda msg, *args: warnings.append(msg % args if args else msg))

    (tmp_path / "valid.md").write_text(
        _note("1.0.0-preview", "预览", "## 这版能做什么\n\n- 一条"), encoding="utf-8")
    (tmp_path / "no-front.md").write_text("没有 front matter 的正文", encoding="utf-8")
    (tmp_path / "no-version.md").write_text(
        "---\ndate: 2026-12-02\n---\n正文", encoding="utf-8")

    entries = release_notes.load_entries(tmp_path)

    assert [e["version"] for e in entries] == ["1.0.0-preview"]
    entry = entries[0]
    assert (entry["date"], entry["channel"], entry["title"]) == (
        "2026-12-02", "preview", "预览")
    assert entry["body"].startswith("## 这版能做什么"), "front matter 之后的正文要原样返回"
    assert "<h2>" not in entry["body"], "后端不转 HTML，渲染器只有前端一套"
    assert any("no-front.md" in w for w in warnings)
    assert any("no-version.md" in w for w in warnings)


def test_missing_directory_returns_empty(tmp_path):
    from app.services.infrastructure import release_notes

    release_notes.clear_cache()
    assert release_notes.load_entries(tmp_path / "not-there") == []


def test_entries_sorted_by_version_not_filename(tmp_path):
    from app.services.infrastructure import release_notes

    release_notes.clear_cache()
    # 文件名故意与版本顺序相反：排序必须看版本号
    (tmp_path / "z-old.md").write_text(_note("0.4.16"), encoding="utf-8")
    (tmp_path / "a-newest.md").write_text(_note("1.0.0"), encoding="utf-8")
    (tmp_path / "m-preview.md").write_text(_note("1.0.0-preview.1"), encoding="utf-8")

    versions = [e["version"] for e in release_notes.load_entries(tmp_path)]
    assert versions == ["1.0.0", "1.0.0-preview.1", "0.4.16"]


def test_cache_invalidated_by_mtime(tmp_path):
    from app.services.infrastructure import release_notes

    release_notes.clear_cache()
    path = tmp_path / "note.md"
    path.write_text(_note("1.0.0", title="旧标题"), encoding="utf-8")

    first = release_notes.load_entries(tmp_path)
    second = release_notes.load_entries(tmp_path)
    assert first == second
    assert first[0] is second[0], "mtime 没变就复用解析结果，不重新读盘"

    path.write_text(_note("1.0.0", title="新标题"), encoding="utf-8")
    stat = path.stat()
    # 文件系统 mtime 精度可能不够，显式推后一秒，确保失效判据真的被触发
    os.utime(path, (stat.st_atime, stat.st_mtime + 1))
    third = release_notes.load_entries(tmp_path)
    assert third[0]["title"] == "新标题"


# ── 层级合并（小级折叠在父级底下）─────────────────────────────────

def test_version_levels_split_every_prefix():
    from app.services.infrastructure import release_notes as rn

    assert rn._version_levels("1.0.0-preview.8") == [
        "1", "1.0", "1.0.0", "1.0.0-preview", "1.0.0-preview.8"]
    assert rn._version_levels("1.0.0") == ["1", "1.0", "1.0.0"]
    assert rn._version_levels("0.4.16") == ["0", "0.4", "0.4.16"]
    assert rn._parent_key("1.0.0-preview.8") == "1.0.0-preview"
    assert rn._parent_key("1.0.0-preview") == "1.0.0"
    assert rn._parent_key("1") is None


def test_tree_collapses_single_child_chain_into_one_group():
    from app.services.infrastructure import release_notes as rn

    entries = [
        {"version": "1.0.0-preview.8", "title": "8"},
        {"version": "1.0.0-preview.6", "title": "6"},
        {"version": "1.0.0-preview.1", "title": "1"},
    ]
    tree = rn.build_version_tree(entries)

    assert len(tree) == 1, "整条链只有一个孩子 → 压平成一个分组，不显示五层空壳"
    group = tree[0]
    assert group["version"] == "1.0.0-preview", "分组用最细的无正文祖先作标签"
    assert group["entry"] is None, "分组节点没有正文，只负责收起子节点"
    assert [child["version"] for child in group["children"]] == [
        "1.0.0-preview.8", "1.0.0-preview.6", "1.0.0-preview.1"], "子级按版本从新到旧"
    assert all(child["entry"] for child in group["children"])


def test_tree_keeps_real_parents_that_have_their_own_notes():
    from app.services.infrastructure import release_notes as rn

    entries = [
        {"version": "1.0.0", "title": "正式"},
        {"version": "1.0.1", "title": "补丁"},
        {"version": "1.0.0-preview.8", "title": "预览"},
    ]
    tree = rn.build_version_tree(entries)

    # 1.0.0 与 1.0.1 并列在 1.0 下，预发布挂在 1.0.0 底下：每一级都参与合并。
    # 根是 1.0 而不是 1——只有 1 → 1.0 一条链时，单孩子层压平。
    top = {node["version"]: node for node in tree}
    assert set(top) == {"1.0"} and top["1.0"]["entry"] is None
    patches = {node["version"]: node for node in top["1.0"]["children"]}
    assert set(patches) == {"1.0.0", "1.0.1"}
    assert patches["1.0.0"]["entry"]["title"] == "正式"
    assert [child["version"] for child in patches["1.0.0"]["children"]] == ["1.0.0-preview.8"]


def test_tree_is_derived_from_the_same_entries():
    from app.services.infrastructure import release_notes as rn

    entries = rn.load_entries()
    tree = rn.build_version_tree(entries)
    flat = []

    def walk(nodes):
        for node in nodes:
            if node["entry"] is not None:
                flat.append(node["entry"]["version"])
            walk(node["children"])

    walk(tree)
    assert flat == [entry["version"] for entry in entries], "树与平铺列表是同一批说明，不重不漏"

# ── 弹窗判据（六种场景）─────────────────────────────────────────────

def test_pending_rule_covers_six_scenarios():
    from app.services.infrastructure import release_notes as rn

    current = "1.0.0-preview"
    # 1 首次安装：没有待看起点
    assert rn.compute_pending(current=current, seen=None, pending_from=None,
                              has_notes=True) is None
    # 2 从旧版升级、没看过：弹
    assert rn.compute_pending(current=current, seen="0.4.16", pending_from="0.4.16",
                              has_notes=True) == {"from": "0.4.16", "to": current}
    # 3 已经看过当前版本
    assert rn.compute_pending(current=current, seen=current, pending_from="0.4.16",
                              has_notes=True) is None
    # 4 普通重启：看过之后起点已清空
    assert rn.compute_pending(current=current, seen="0.4.16", pending_from=None,
                              has_notes=True) is None
    # 5 降级：当前版本比待看起点还旧
    assert rn.compute_pending(current="0.4.15", seen=None, pending_from="0.4.16",
                              has_notes=True) is None
    # 6 当前版本没有说明文件
    assert rn.compute_pending(current=current, seen=None, pending_from="0.4.16",
                              has_notes=False) is None


# ── 启动记账与接口 ──────────────────────────────────────────────────

async def test_upgrade_pending_survives_restart_and_clears_after_seen(migrated_db):
    from app.config import settings
    from app.database import async_session
    from app.services.infrastructure import release_notes

    current = settings.app_version
    await _prepare(last_boot="0.4.16")

    async with async_session() as db:
        state = await release_notes.record_boot_version(db)
        await db.commit()
    assert state["previous"] == "0.4.16"
    assert state["pending_from"] == "0.4.16"

    # 管理员还没看就重启一次：起点不能被当前版本覆盖（否则弹窗永远丢失）
    async with async_session() as db:
        state = await release_notes.record_boot_version(db)
        await db.commit()
    assert state["previous"] == current
    assert state["pending_from"] == "0.4.16", "第二次重启后待看说明必须还在"

    admin = _token(ADMIN_ID, "admin")
    async with _client() as client:
        body = (await client.get("/system/release-notes", headers=admin)).json()
        assert body["current"] == current
        assert body["seen"] is None
        assert body["pending"] == {"from": "0.4.16", "to": current}

        resp = await client.post("/system/release-notes/seen", headers=admin,
                                 json={"version": current})
        assert resp.status_code == 200, resp.text
        body = (await client.get("/system/release-notes", headers=admin)).json()
        assert body["seen"] == current
        assert body["pending"] is None

    # 看过之后再重启：不会把这一版重新弹出来
    async with async_session() as db:
        state = await release_notes.record_boot_version(db)
        await db.commit()
    assert state["pending_from"] is None


async def test_first_install_does_not_pop(migrated_db):
    from app.database import async_session
    from app.services.infrastructure import release_notes

    await _prepare(last_boot=None)
    async with async_session() as db:
        state = await release_notes.record_boot_version(db)
        await db.commit()
    assert state["pending_from"] is None

    async with _client() as client:
        body = (await client.get("/system/release-notes",
                                 headers=_token(ADMIN_ID, "admin"))).json()
    assert body["pending"] is None


async def test_bootstrap_step_records_boot_version(migrated_db):
    """启动流程真的把版本写回库：弹窗逻辑依赖这一笔，不能只测服务函数。"""
    from app.bootstrap import _record_boot_version
    from app.config import settings
    from app.database import async_session
    from app.models.system_settings import SystemSettings

    await _prepare(last_boot="0.4.16")
    await _record_boot_version()

    async with async_session() as db:
        row = (await db.execute(
            select(SystemSettings).where(SystemSettings.id == 1)
        )).scalars().one()
        assert row.last_boot_version == settings.app_version
        assert row.release_notes_pending_from == "0.4.16"


async def test_entries_returned_and_version_without_notes_does_not_pop(
        migrated_db, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.infrastructure import release_notes

    await _prepare(last_boot="0.4.16")
    async with async_session() as db:
        await release_notes.record_boot_version(db)
        await db.commit()

    admin = _token(ADMIN_ID, "admin")
    async with _client() as client:
        body = (await client.get("/system/release-notes", headers=admin)).json()
        versions = [e["version"] for e in body["entries"]]
        assert versions and versions[0] == settings.app_version, "按版本从新到旧"
        assert set(body["entries"][0]) == {"version", "date", "channel", "title", "body"}
        assert "---" not in body["entries"][0]["body"]

        # 当前版本没有说明文件时，有起点也不弹（没有内容可展示）
        monkeypatch.setattr(settings, "app_version", "9.9.9")
        body = (await client.get("/system/release-notes", headers=admin)).json()
        assert body["current"] == "9.9.9"
        assert body["pending"] is None


async def test_seen_endpoint_rejects_unknown_version_and_non_admin(migrated_db):
    from app.database import async_session
    from app.models.user import User

    await _prepare()
    async with _client() as client:
        bad = await client.post("/system/release-notes/seen",
                                headers=_token(ADMIN_ID, "admin"),
                                json={"version": "9.9.9"})
        assert bad.status_code == 400, bad.text

        normal = _token(USER_ID, "user")
        assert (await client.get("/system/release-notes", headers=normal)).status_code == 403
        assert (await client.post("/system/release-notes/seen", headers=normal,
                                  json={"version": "1.0.0-preview"})).status_code == 403

    async with async_session() as db:
        seen = (await db.execute(
            select(User.release_notes_seen_version).where(User.id == ADMIN_ID)
        )).scalar_one()
    assert seen is None, "被拒的请求不能写库"

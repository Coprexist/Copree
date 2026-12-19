"""社区插件索引：条目的解析、下载与 sha256 校验，以及安装路由的状态处理。

索引读取、下载与安装使用临时插件目录与替身下载函数，不访问网络、不触碰真实插件目录。
"""
import hashlib
import io
import json
import shutil
import tempfile
import zipfile
from pathlib import Path


def _good_entry(**overrides):
    entry = {
        "id": "community-demo",
        "name": "社区演示",
        "description": "社区索引用例",
        "category": "other",
        "version": "1.0.0",
        "source": "Coprexist/community-market@v1.0.0",
        "asset": "community-demo-1.0.0.zip",
        "sha256": "a" * 64,
        "tier": "verified",
    }
    entry.update(overrides)
    return entry


def _zip(files: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
    return buffer.getvalue()


class _Sandbox:
    """把扫描根与安装包仓库换到临时目录，测试结束恢复。"""

    def __enter__(self):
        from app.services.plugin import catalog, store

        self.root = Path(tempfile.mkdtemp(prefix="community-"))
        self.catalog, self.store = catalog, store
        self.old = (catalog.BUILTIN_PLUGIN_DIR, catalog.USER_PLUGIN_DIR, store.PACKAGE_DIR)
        self.old_location = store.community_index_location
        self.old_fetch = store._http_get_bytes
        catalog.BUILTIN_PLUGIN_DIR = self.root / "builtin"
        catalog.USER_PLUGIN_DIR = self.root / "plugins"
        store.PACKAGE_DIR = self.root / "packages"
        for path in (catalog.BUILTIN_PLUGIN_DIR, catalog.USER_PLUGIN_DIR, store.PACKAGE_DIR):
            path.mkdir(parents=True, exist_ok=True)
        catalog.invalidate_caches()
        return self

    def write_index(self, entries: list[dict]) -> Path:
        path = self.root / "community" / "index.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": 1, "updated_at": "2026-12-17", "packages": entries}, ensure_ascii=False), encoding="utf-8")
        return path

    def __exit__(self, *exc):
        self.catalog.BUILTIN_PLUGIN_DIR, self.catalog.USER_PLUGIN_DIR, self.store.PACKAGE_DIR = self.old
        self.store.community_index_location = self.old_location
        self.store._http_get_bytes = self.old_fetch
        self.catalog.invalidate_caches()
        shutil.rmtree(self.root, ignore_errors=True)
        return False


def test_parse_community_index_filters_invalid_entries():
    from app.services.plugin import store

    payload = {
        "version": 1,
        "packages": [
            _good_entry(),
            _good_entry(id="bad-category", category="mystery"),
            _good_entry(id="bad-sha", sha256="xyz"),
            _good_entry(id="bad-asset", asset="../outside.zip"),
            _good_entry(id="bad-source", source="owner/repo"),
            _good_entry(id="bad-version", version="next"),
            _good_entry(id="ok-yanked", yanked=True, yank_reason="存在安全问题"),
        ],
    }
    entries = store.parse_community_index(payload)
    assert [entry["id"] for entry in entries] == ["community-demo", "ok-yanked"]
    assert entries[1]["yanked"] is True and entries[1]["yank_reason"] == "存在安全问题"
    assert entries[0]["tier"] == "verified" and entries[0]["sha256"] == "a" * 64

    for bad in ({"version": 2, "packages": []}, {"version": 1}, "nope"):
        try:
            store.parse_community_index(bad)
            raise AssertionError("非法索引必须报错")
        except store.PackageError:
            pass


def test_community_asset_url():
    from app.services.plugin import store

    url = store.community_asset_url({
        "source": "Coprexist/community-market@v1.2.0", "asset": "demo-1.0.0.zip",
    })
    assert url == "https://github.com/Coprexist/community-market/releases/download/v1.2.0/demo-1.0.0.zip"
    try:
        store.community_asset_url({"source": "bad", "asset": "demo.zip"})
        raise AssertionError("非法 source 必须报错")
    except store.PackageError:
        pass


async def test_fetch_community_index_reads_local_file_and_url():
    from app.services.plugin import store

    with _Sandbox() as box:
        path = box.write_index([_good_entry()])
        source, entries = await store.fetch_community_index(str(path))
        assert source == str(path) and [entry["id"] for entry in entries] == ["community-demo"]

        try:
            await store.fetch_community_index(str(box.root / "missing.json"))
            raise AssertionError("缺失的索引文件必须报错")
        except store.PackageError as exc:
            assert "不存在" in str(exc)

        raw = path.read_bytes()

        async def fake_fetch(url: str) -> bytes:
            assert url == "https://example.test/index.json"
            return raw

        box.store._http_get_bytes = fake_fetch
        source, entries = await store.fetch_community_index("https://example.test/index.json")
        assert source == "https://example.test/index.json" and len(entries) == 1

        async def too_big(url: str) -> bytes:
            return b"x" * (box.store.COMMUNITY_INDEX_MAX_BYTES + 1)

        box.store._http_get_bytes = too_big
        try:
            await store.fetch_community_index("https://example.test/index.json")
            raise AssertionError("超大索引必须报错")
        except store.PackageError as exc:
            assert "1MB" in str(exc)


async def test_download_community_package_checks_sha_and_size():
    from app.services.plugin import store

    with _Sandbox() as box:
        data = _zip({"plugin.json": {"id": "community-demo", "name": "社区演示", "category": "other", "version": "1.0.0"}})
        package = _good_entry(sha256=hashlib.sha256(data).hexdigest())

        async def fake_fetch(url: str) -> bytes:
            assert url.endswith("/community-demo-1.0.0.zip")
            return data

        box.store._http_get_bytes = fake_fetch
        assert await store.download_community_package(package) == data

        bad_sha = {**package, "sha256": "0" * 64}
        try:
            await store.download_community_package(bad_sha)
            raise AssertionError("sha256 不一致必须拒绝")
        except store.PackageError as exc:
            assert "sha256" in str(exc)

        async def huge(url: str) -> bytes:
            return b"x" * (box.store.MAX_PACKAGE_BYTES + 1)

        box.store._http_get_bytes = huge
        try:
            await store.download_community_package(package)
            raise AssertionError("超过单包上限必须拒绝")
        except store.PackageError as exc:
            assert "过大" in str(exc)


async def test_community_routes_view_and_install(migrated_db):
    from fastapi import HTTPException
    from app.database import async_session
    from app.models.plugin import Plugin
    from app.routers import plugins as router
    from app.services.plugin import catalog
    from db_reset import clear

    with _Sandbox() as box:
        zip_bytes = _zip({
            "plugin.json": {
                "id": "community-demo", "name": "社区演示", "description": "社区索引用例",
                "category": "other", "version": "1.0.0", "author": "test",
            },
            "assets/note.txt": "ok",
        })
        entry = _good_entry(sha256=hashlib.sha256(zip_bytes).hexdigest())
        index_path = box.write_index([entry, _good_entry(id="gone-demo", yanked=True, yank_reason="下架")])
        box.store.community_index_location = lambda: str(index_path)

        async def fake_fetch(url: str) -> bytes:
            return zip_bytes

        box.store._http_get_bytes = fake_fetch
        # 内置占位：用于验证内置 id 拒绝
        builtin_dir = box.catalog.BUILTIN_PLUGIN_DIR / "builtin-demo"
        builtin_dir.mkdir(parents=True, exist_ok=True)
        (builtin_dir / "plugin.json").write_text(json.dumps({"id": "builtin-demo", "name": "内置", "category": "other", "version": "1.0.0"}), encoding="utf-8")
        box.catalog.invalidate_caches()

        async with async_session() as db:
            await clear(db, "plugins", "user_plugin_prefs")
            await db.commit()

            view = await router.list_community_plugins(_user={"user_id": 1})
            assert view["configured"] is True and view["source"] == str(index_path)
            listed = {item["id"]: item for item in view["packages"]}
            assert listed["community-demo"]["can_install"] is True and listed["community-demo"]["installed"] is False
            assert listed["gone-demo"]["can_install"] is False

            result = await router.install_community_plugin(
                "community-demo", allow_downgrade=False, _admin={"user_id": 1}, db=db,
            )
            assert result["manifest"]["id"] == "community-demo"
            assert (catalog.USER_PLUGIN_DIR / "community-demo" / "plugin.json").is_file()
            assert (box.store.PACKAGE_DIR / "community-demo-1.0.0.zip").is_file()
            row = await db.get(Plugin, "community-demo")
            assert row is not None and row.category == "other"

            view_after = await router.list_community_plugins(_user={"user_id": 1})
            installed_item = next(item for item in view_after["packages"] if item["id"] == "community-demo")
            assert installed_item["installed"] is True and installed_item["updatable"] is False

            try:
                await router.install_community_plugin("gone-demo", allow_downgrade=False, _admin={"user_id": 1}, db=db)
                raise AssertionError("下架条目必须拒绝安装")
            except HTTPException as exc:
                assert exc.status_code == 400

            try:
                await router.install_community_plugin("missing-demo", allow_downgrade=False, _admin={"user_id": 1}, db=db)
                raise AssertionError("不存在的条目必须返回 404")
            except HTTPException as exc:
                assert exc.status_code == 404

            # 内置 id 在下载前拒绝
            box.write_index([entry, _good_entry(id="builtin-demo")])
            called = {"count": 0}

            async def guard_fetch(url: str) -> bytes:
                called["count"] += 1
                return zip_bytes

            box.store._http_get_bytes = guard_fetch
            try:
                await router.install_community_plugin("builtin-demo", allow_downgrade=False, _admin={"user_id": 1}, db=db)
                raise AssertionError("内置 id 必须拒绝")
            except HTTPException as exc:
                assert exc.status_code == 400 and "内置" in str(exc.detail)
            assert called["count"] == 0  # 内置 id 在下载前拒绝，不触发下载

            box.store.community_index_location = lambda: ""
            unconfigured = await router.list_community_plugins(_user={"user_id": 1})
            assert unconfigured == {"configured": False, "source": "", "packages": []}

            await clear(db, "plugins", "user_plugin_prefs")
            await db.commit()
            catalog.invalidate_caches()

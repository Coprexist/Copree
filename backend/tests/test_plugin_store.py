"""插件商城一期：安装包校验 → 安装/更新 → 卸载（文件层 + DB 对齐）

四层：包结构（根目录 / 套一层）→ 安全过滤（越界、符号链接、隐藏目录、可执行后缀、条目与体积上限）
→ 安装语义（撞内置拒绝、重复安装必须显式 upgrade、覆盖不留残留）→ 与 DB 对齐（卸载即回收）。

用例把 catalog.USER_PLUGIN_DIR 与 store.PACKAGE_DIR 换到临时目录，不碰真实插件目录，
也不依赖 pytest 的 monkeypatch/tmp_path（后端容器只跑自带的极简运行器）。
"""
import io
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from sqlalchemy import text


def _manifest(**kw) -> str:
    data = {
        "id": "demo-plugin",
        "name": "演示插件",
        "description": "用例用",
        "category": "other",
        "version": "1.0.0",
        "author": "test",
    }
    data.update(kw)
    return json.dumps(data, ensure_ascii=False)


def _zip(files: dict, symlink: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = 0o120777 << 16      # 符号链接标记位
            zf.writestr(info, "/etc/passwd")
    return buf.getvalue()


class _Sandbox:
    """把扫描根与包仓库换到临时目录（store/catalog 都是运行时读模块属性，所以改属性即可）"""

    def __enter__(self):
        from app.services.plugin import catalog, store

        self.root = Path(tempfile.mkdtemp(prefix="plugin-store-"))
        self.catalog, self.store = catalog, store
        self.old = (catalog.BUILTIN_PLUGIN_DIR, catalog.USER_PLUGIN_DIR, store.PACKAGE_DIR)
        catalog.BUILTIN_PLUGIN_DIR = self.root / "builtin"
        catalog.USER_PLUGIN_DIR = self.root / "plugins"
        store.PACKAGE_DIR = self.root / "packages"
        (self.root / "builtin").mkdir()
        return self

    def builtin(self, plugin_id: str) -> Path:
        d = self.catalog.BUILTIN_PLUGIN_DIR / plugin_id
        d.mkdir(parents=True)
        (d / "plugin.json").write_text(_manifest(id=plugin_id), encoding="utf-8")
        return d

    def __exit__(self, *exc):
        self.catalog.BUILTIN_PLUGIN_DIR, self.catalog.USER_PLUGIN_DIR, self.store.PACKAGE_DIR = self.old
        shutil.rmtree(self.root, ignore_errors=True)
        return False


async def test_inspect_and_install_plain_package():
    from app.services.plugin import catalog, store

    with _Sandbox() as box:
        style = {
            "tokens": {
                "light": {"canvas": "#F6F6F7", "surface": "#FFFFFF", "elevated": "#F1F1F2", "border": "#D4D4D8", "text_primary": "#111827", "text_secondary": "#4B5563", "text_muted": "#5F6672"},
                "dark": {"canvas": "#0E0E10", "surface": "#18181B", "elevated": "#232327", "border": "#34343A", "text_primary": "#F4F4F5", "text_secondary": "#A1A1AA", "text_muted": "#8B8B94"},
            },
            "roles": {"light": {"action_bg": "$primary-600"}},
        }
        data = _zip({
            "plugin.json": _manifest(id="demo-skin", category="skin", version="1.2.0"),
            "style.json": json.dumps(style, ensure_ascii=False),
            "assets/icon.png": b"\x89PNG\r\n",
        })
        info = store.inspect_package(data)
        assert info["manifest"]["id"] == "demo-skin"
        assert info["manifest"]["category"] == "skin"
        assert info["file_count"] == 3
        assert len(info["sha256"]) == 64 and info["sha256"] == info["sha256"].lower()

        result = store.install_package(data)
        target = catalog.USER_PLUGIN_DIR / "demo-skin"
        assert result["installed_version"] == "1.2.0"
        assert (target / "plugin.json").is_file()
        assert (target / "assets" / "icon.png").read_bytes() == b"\x89PNG\r\n"
        assert store._installed_version("demo-skin") == "1.2.0"
        # 安装过程不留 .staging / .trash 残渣——它们的存在意味着原子替换没走完
        assert [p.name for p in catalog.USER_PLUGIN_DIR.iterdir() if not p.name.startswith(".")] == ["demo-skin"]


async def test_install_unwraps_single_top_dir():
    from app.services.plugin import catalog, store

    with _Sandbox() as box:
        data = _zip({
            "copree-plugin-demo/plugin.json": _manifest(id="", category="skill", name="套一层"),
            "copree-plugin-demo/skill.json": "{}",
        })
        # manifest 里没有 id → 用顶层目录名兜底
        info = store.inspect_package(data)
        assert info["manifest"]["id"] == "copree-plugin-demo"
        store.install_package(data)
        target = catalog.USER_PLUGIN_DIR / "copree-plugin-demo"
        assert (target / "plugin.json").is_file(), "下钻一层后 plugin.json 必须落在插件根"
        assert (target / "skill.json").is_file()


async def test_unsafe_entries_reject_the_whole_package():
    """不安全条目一律整包拒绝，而不是"跳过继续装"。

    跳过会把插件装成缺文件的半成品：作者以为装好了、用户看到功能莫名缺失，
    比"明确失败"更难查。所以这几种条目各自都要把包打回。
    """
    from app.services.plugin import store

    with _Sandbox():
        bad_entries = {
            "../escape.py": "evil\n",
            "/absolute.py": "evil\n",
            ".hidden/secret.py": "evil\n",
            "__pycache__/cached.pyc": "evil\n",
            "run.sh": "rm -rf /\n",
            "node_modules/x.js": "x\n",
        }
        for name, content in bad_entries.items():
            data = _zip({"plugin.json": _manifest(id="demo-safe"), "ok.py": "print('ok')\n", name: content})
            try:
                store.inspect_package(data)
            except store.PackageError:
                continue
            raise AssertionError("不安全条目没有被打回: " + name)

        # 符号链接同样拒绝（跳过会让插件指向包外路径）
        data = _zip({"plugin.json": _manifest(id="demo-safe"), "ok.py": "print('ok')\n"}, symlink="link.py")
        try:
            store.inspect_package(data)
        except store.PackageError:
            pass
        else:
            raise AssertionError("含符号链接的包没有被打回")


async def test_upgrade_refuses_downgrade_unless_allowed():
    """版本规则：更高=升级、相同=修复安装、更低=降级需显式 allow_downgrade。"""
    from app.services.plugin import store

    def pkg(version: str) -> bytes:
        return _zip({"plugin.json": _manifest(id="demo-ver", version=version), "ok.py": "print('ok')\n"})

    with _Sandbox():
        store.install_package(pkg("1.2.0"))
        # 同版本：修复安装
        store.install_package(pkg("1.2.0"), upgrade=True)
        # 升级
        store.install_package(pkg("1.3.0"), upgrade=True)
        # 降级默认拒绝
        try:
            store.install_package(pkg("1.0.0"), upgrade=True)
        except store.PackageError as e:
            assert "降级" in str(e)
        else:
            raise AssertionError("降级没有被拒绝")
        # 显式确认后允许
        store.install_package(pkg("1.0.0"), upgrade=True, allow_downgrade=True)


async def test_package_rejections():
    from app.services.plugin import store

    with _Sandbox():
        cases = {
            "缺 manifest": {"readme.md": "hi"},
            "id 非法": {"plugin.json": _manifest(id="../evil")},
            "id 带空格": {"plugin.json": _manifest(id="bad id")},
            "类别非法": {"plugin.json": _manifest(category="hack")},
            "manifest 不是对象": {"plugin.json": "[1,2,3]"},
            "不是 zip": None,
        }
        for label, files in cases.items():
            data = _zip(files) if files else b"not a zip at all"
            try:
                store.inspect_package(data)
                raise AssertionError(f"{label} 必须被拒绝")
            except store.PackageError:
                pass


async def test_limits_and_manifest_depth():
    from app.services.plugin import store

    with _Sandbox():
        old_entries = store.MAX_ENTRIES
        store.MAX_ENTRIES = 2
        try:
            data = _zip({"plugin.json": _manifest(), "a.py": "1", "b.py": "2"})
            try:
                store.inspect_package(data)
                raise AssertionError("条目数超限必须被拒绝")
            except store.PackageError:
                pass
        finally:
            store.MAX_ENTRIES = old_entries

        deep = _zip({"a/b/plugin.json": _manifest(id="deep")})
        try:
            store.inspect_package(deep)
            raise AssertionError("manifest 层级过深必须被拒绝")
        except store.PackageError:
            pass

        twice = _zip({"plugin.json": _manifest(id="x"), "sub/plugin.json": _manifest(id="y")})
        try:
            store.inspect_package(twice)
            raise AssertionError("多个 manifest 必须被拒绝")
        except store.PackageError:
            pass


async def test_builtin_id_conflict_refused():
    from app.services.plugin import store

    with _Sandbox() as box:
        box.builtin("qq-channel")
        data = _zip({"plugin.json": _manifest(id="qq-channel", name="伪装的内置")})
        try:
            store.install_package(data)
            raise AssertionError("用户包不得覆盖内置插件")
        except store.PackageError:
            pass
        assert store.is_builtin("qq-channel")


async def test_upgrade_replaces_and_cleans_old_files():
    from app.services.plugin import catalog, store

    with _Sandbox() as box:
        v1 = _zip({"plugin.json": _manifest(id="demo-up", version="1.0.0"), "old.py": "old\n"})
        store.install_package(v1)

        try:
            store.install_package(v1)
            raise AssertionError("已安装时重复安装必须要求显式 upgrade")
        except store.PackageError:
            pass

        v2 = _zip({"plugin.json": _manifest(id="demo-up", version="2.0.0"), "new.py": "new\n"})
        store.install_package(v2, upgrade=True)
        target = catalog.USER_PLUGIN_DIR / "demo-up"
        assert store._installed_version("demo-up") == "2.0.0"
        assert (target / "new.py").is_file()
        assert not (target / "old.py").exists(), "覆盖安装必须整体替换，不能新旧混在一起"
        assert [p.name for p in catalog.USER_PLUGIN_DIR.iterdir() if p.name.startswith(".")] == []


async def test_uninstall_rules():
    from app.services.plugin import store

    with _Sandbox() as box:
        box.builtin("builtin-x")
        store.install_package(_zip({"plugin.json": _manifest(id="demo-del")}))
        store.uninstall_plugin("demo-del")
        assert not (box.catalog.USER_PLUGIN_DIR / "demo-del").exists()

        for label, plugin_id in (("内置不可卸", "builtin-x"), ("重复卸载", "demo-del"), ("id 非法", "../x")):
            try:
                store.uninstall_plugin(plugin_id)
                raise AssertionError(f"{label} 必须失败")
            except store.PackageError:
                pass
        assert box.catalog.BUILTIN_PLUGIN_DIR.joinpath("builtin-x").is_dir()


async def test_package_repository_list_save_delete():
    from app.services.plugin import store

    with _Sandbox():
        good = _zip({"plugin.json": _manifest(id="demo-pkg", version="0.9.0")})
        saved = store.save_package("demo-pkg-0.9.0.zip", good)
        assert saved["file_name"] == "demo-pkg-0.9.0.zip"
        assert saved["installed"] is False and saved["updatable"] is False

        # 没有扩展名的上传走 id-version 命名；坏包不落盘
        store.save_package("noext", _zip({"plugin.json": _manifest(id="demo-pkg2")}))
        assert (store.PACKAGE_DIR / "demo-pkg2-1.0.0.zip").is_file()
        try:
            store.save_package("broken.zip", b"nope")
            raise AssertionError("坏包不能落盘")
        except store.PackageError:
            pass
        assert not (store.PACKAGE_DIR / "broken.zip").exists()

        # 仓库里混进坏包：列表标记 error，但不影响其它条目
        (store.PACKAGE_DIR / "junk.zip").write_bytes(b"nope")
        packages = {p["file_name"]: p for p in store.list_packages()}
        assert "error" in packages["junk.zip"]
        assert packages["demo-pkg-0.9.0.zip"]["manifest"]["id"] == "demo-pkg"

        store.delete_package("demo-pkg-0.9.0.zip")
        assert not (store.PACKAGE_DIR / "demo-pkg-0.9.0.zip").exists()
        try:
            store.delete_package("../outside.zip")
            raise AssertionError("借 .. 删仓库外的文件必须失败")
        except store.PackageError:
            pass


async def test_store_install_uninstall_aligns_db(migrated_db):
    """端到端：装包 → 磁盘 → DB 出现非内置行；卸载 → 行随之消失（路由层就是这两步）"""
    from app.database import async_session
    from app.models.plugin import Plugin
    from app.services.plugin import catalog, store
    from sqlalchemy import select

    with _Sandbox() as box:
        async with async_session() as db:
            from db_reset import clear
            await clear(db, "plugins")
            await db.commit()

            store.install_package(_zip({"plugin.json": _manifest(id="demo-db", name="入库演示")}))
            changed = await catalog.sync_plugins_to_db(db)
            assert changed == 1
            row = await db.get(Plugin, "demo-db")
            assert row is not None and row.builtin is False and row.name == "入库演示"

            store.uninstall_plugin("demo-db")
            await catalog.sync_plugins_to_db(db)
            assert (await db.execute(select(Plugin).where(Plugin.id == "demo-db"))).scalar_one_or_none() is None


async def test_broadcast_and_router_helpers_importable():
    """路由模块导入即注册：store 接口依赖的 _after_store_change 必须在（防止改名后静默失效）"""
    from app.routers import plugins as plugins_router

    assert callable(plugins_router._after_store_change)
    paths = {getattr(r, "path", "") for r in plugins_router.router.routes}
    for expected in ("/plugins/store", "/plugins/store/packages",
                     "/plugins/store/packages/{file_name}/install",
                     "/plugins/store/packages/{file_name}",
                     "/plugins/store/installed/{plugin_id}"):
        assert expected in paths, f"缺少路由 {expected}"


async def test_store_checks_theme_art_assets():
    """主题包声明 art 时：安装校验图片存在与大小，导出包含图片，目录层可解析资源哈希。"""
    from app.services.plugin import catalog, store
    from app.utils.pure import appearance

    tokens = {
        "light": {"canvas": "#F6F6F7", "surface": "#FFFFFF", "elevated": "#F1F1F2", "border": "#D4D4D8", "text_primary": "#111827", "text_secondary": "#4B5563", "text_muted": "#5F6672"},
        "dark": {"canvas": "#0E0E10", "surface": "#18181B", "elevated": "#232327", "border": "#34343A", "text_primary": "#F4F4F5", "text_secondary": "#A1A1AA", "text_muted": "#8B8B94"},
    }
    style = {
        "tokens": tokens,
        "art": {
            "light": {"far": "assets/far.webp", "mist": "assets/mist.webp"},
            "dark": {"far": "assets/far.webp", "mist": "assets/mist.webp"},
        },
    }
    manifest = _manifest(id="demo-art", category="skin")
    files = {
        "plugin.json": manifest,
        "style.json": json.dumps(style, ensure_ascii=False),
        "assets/far.webp": b"RIFF-far",
        "assets/mist.webp": b"RIFF-mist",
    }
    with _Sandbox() as box:
        good = _zip(files)
        info = store.inspect_package(good)
        assert info["manifest"]["id"] == "demo-art"
        store.install_package(good)
        target = catalog.USER_PLUGIN_DIR / "demo-art"
        assert (target / "assets" / "far.webp").read_bytes() == b"RIFF-far"
        installed = catalog.scan_disk()["demo-art"]
        payload = catalog.get_style_payload(installed)
        assert payload["errors"] == []
        assert payload["art"]["light"]["far"]["path"] == "assets/far.webp"
        assert payload["art"]["light"]["far"]["bytes"] == 8
        assert payload["art"]["light"]["far"]["hash"] == payload["art"]["dark"]["far"]["hash"]
        assert catalog.theme_art_asset_path(installed, "assets/far.webp") is not None
        file_name, data = store.export_plugin("demo-art")
        assert file_name == "demo-art-1.0.0.zip"
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            assert {"plugin.json", "style.json", "assets/far.webp", "assets/mist.webp"} <= names
            assert archive.read("assets/mist.webp") == b"RIFF-mist"

        missing = _zip({key: value for key, value in files.items() if not key.startswith("assets/mist")})
        try:
            store.inspect_package(missing)
            raise AssertionError("art 声明的图片缺失时必须拒绝安装")
        except store.PackageError as exc:
            assert "assets/mist.webp" in str(exc) and "缺失" in str(exc)

        original_file = appearance.ART_MAX_FILE_BYTES
        original_total = appearance.ART_MAX_TOTAL_BYTES
        try:
            appearance.ART_MAX_FILE_BYTES = 4
            try:
                store.inspect_package(good)
                raise AssertionError("超过单张上限的图片必须拒绝安装")
            except store.PackageError as exc:
                assert "单张上限" in str(exc)
            appearance.ART_MAX_FILE_BYTES = original_file
            appearance.ART_MAX_TOTAL_BYTES = 12
            try:
                store.inspect_package(good)
                raise AssertionError("超过总大小上限的图片必须拒绝安装")
            except store.PackageError as exc:
                assert "总大小超过上限" in str(exc)
        finally:
            appearance.ART_MAX_FILE_BYTES = original_file
            appearance.ART_MAX_TOTAL_BYTES = original_total

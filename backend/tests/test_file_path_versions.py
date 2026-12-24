"""文件路径版本：当前版本指针、按路径读入口与写入一致性。

这些用例钉住 2026-12-24 的修复：
- 同一路径存在历史版本行时，按路径查询返回当前行，不抛 MultipleResultsFound；
- AI 文件的归属同时匹配 agents.id 与虚拟账号 users.id（存量行）；
- 同一路径被多个占用者共享时，只有相同内容共享字节与物理键，不同内容换名；
- 覆盖写降级旧当前行并保留历史行，失败时补偿磁盘字节与数据库状态；
- 部分唯一索引保证每组至多一个当前版本，SQLite 旧库补列后归一当前行。
"""
import asyncio
import os
import re
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

# 在 monkeypatch settings.data_dir 之前固定 app.paths 的数据根：paths 在导入时解析一次，
# 若首次导入发生在临时目录生效期间，后续依赖 DATA_DIR 的用例会与本文件互相干扰。
import app.paths  # noqa: F401

pytestmark = pytest.mark.anyio

AGENT, AGENT_USER, HUMAN, HUMAN2 = 49, 120, 1, 2


async def _seed(db):
    from db_reset import clear

    await clear(db, "file_references", "file_metadata", "file_collaborators", "agents", "users")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(:human, '主人', 'x', 'human'), (:human2, '第二位', 'x', 'human'), "
        "(:ai, '鲸鱼娘账号', 'x', 'ai')"
    ), {"human": HUMAN, "human2": HUMAN2, "ai": AGENT_USER})
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, discoverable) VALUES "
        "(:a, :owner, '鲸鱼娘', :ai_user, true)"
    ), {"a": AGENT, "owner": HUMAN, "ai_user": AGENT_USER})
    await db.commit()


async def _insert_file(db, *, path, owner_type="ai", owner_id=AGENT, size=1,
                       key=None, is_current=True, content_hash=None, mime_type="text/plain"):
    return (await db.execute(text(
        "INSERT INTO file_metadata (path, owner_type, owner_id, size, mime_type,"
        " collaboration_mode, content_hash, physical_key, is_current)"
        " VALUES (:path, :ot, :oid, :size, :mime, 'solo', :hash, :key, :current) RETURNING id"
    ), {"path": path, "ot": owner_type, "oid": owner_id, "size": size, "mime": mime_type,
        "hash": content_hash, "key": key, "current": is_current})).scalar_one()


async def test_same_path_history_and_ai_tools_use_current_row(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.content import file_service

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        current = await file_service.ai_write_file(db, AGENT, "notes/a.txt", "当前版本")
        await db.flush()
        current_id = int(current.id)
        await db.commit()

        # 同路径历史行（旧版模型留下的墓碑）：字节已不在，is_current=false
        old_id = await _insert_file(
            db, path=f"agents/{AGENT}/notes/a.txt", size=10, is_current=False,
            content_hash="0" * 64,
        )
        await db.commit()

        found = await file_service.ai_file(db, AGENT, "notes/a.txt")
        assert found is not None and int(found.id) == current_id
        assert await file_service.ai_read_file(db, AGENT, "notes/a.txt") == "当前版本"

        shared = await file_service.ai_share_file(db, AGENT, "notes/a.txt", "human", HUMAN)
        assert int(shared["file_id"]) == current_id

        # 覆盖写入当前行：file_id 保持不变，历史行保持不变
        rewritten = await file_service.ai_write_file(db, AGENT, "notes/a.txt", "第二版")
        await db.commit()
        assert int(rewritten.id) == current_id
        await db.refresh(rewritten)
        assert rewritten.is_current is True and rewritten.physical_key
        old_row = await db.get(file_service.FileMetadata, old_id)
        assert old_row.is_current is False and old_row.physical_key is None

        # 移动到已存在的目标当前行：目标行降级为历史行，源行保持当前并接管新路径
        await file_service.ai_write_file(db, AGENT, "notes/b.txt", "目标内容")
        await db.commit()
        target_before = await file_service.ai_file(db, AGENT, "notes/b.txt")
        await file_service.ai_move_file(db, AGENT, "notes/a.txt", "notes/b.txt")
        await db.commit()
        moved = await file_service.ai_file(db, AGENT, "notes/b.txt")
        assert moved is not None and int(moved.id) == current_id
        old_target = await db.get(file_service.FileMetadata, int(target_before.id))
        assert old_target.is_current is False and old_target.physical_key is None
        assert await file_service.ai_file(db, AGENT, "notes/a.txt") is None

        deleted = await file_service.ai_delete_file(db, AGENT, "notes/b.txt")
        await db.commit()
        assert deleted["action"] == "deleted"


async def test_legacy_virtual_account_owner_and_owner_filter(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.content import file_service

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        rel = f"agents/{AGENT}/README.md"
        physical = tmp_path / rel
        physical.parent.mkdir(parents=True, exist_ok=True)
        physical.write_text("旧归属行", encoding="utf-8")
        legacy_id = await _insert_file(
            db, path=rel, owner_id=AGENT_USER, size=len("旧归属行".encode()),
            key=file_service.physical_key_of(rel),
            content_hash=__import__("hashlib").sha256("旧归属行".encode()).hexdigest(),
        )
        # AI 空间路径上存在其他占用者的当前行：ai_file 不得取到它
        other_id = await _insert_file(
            db, path=f"agents/{AGENT}/owned_by_human.txt", owner_type="human",
            owner_id=HUMAN, size=1, key=None, content_hash="f" * 64,
        )
        await db.commit()

        meta = await file_service.ai_file(db, AGENT, "README.md")
        assert meta is not None and int(meta.id) == legacy_id
        assert await file_service.ai_file(db, AGENT, "owned_by_human.txt") is None, (
            "ai_file 必须按 AI 归属过滤，不能返回其他占用者的行"
        )
        assert await file_service.is_file_owner(db, meta, "ai", AGENT), "agent.id 与虚拟账号互为归属"
        assert await file_service.is_file_owner(db, meta, "ai", AGENT_USER)
        assert await file_service.ai_read_file(db, AGENT, "README.md") == "旧归属行"

        # 制作者可见（check_file_access 经 owner 关系）
        permitted = await file_service.check_file_access(db, legacy_id, "human", HUMAN, "read")
        assert permitted is not None and int(permitted.id) == legacy_id

        # 覆盖写纠正历史归属为 agents.id，当前行不新建
        updated = await file_service.ai_write_file(db, AGENT, "README.md", "新内容")
        await db.commit()
        assert int(updated.id) == legacy_id
        assert int(updated.owner_id) == AGENT and updated.is_current is True

        # 路径越界仍被拒绝
        with pytest.raises(ValueError):
            await file_service.ai_file(db, AGENT, "../50/secret.txt")


async def test_cross_owner_same_path_shares_only_identical_content(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.content import file_service

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        first = await file_service.upload_file(
            db, "attachments/qq/", "shared.jpg", b"same-bytes", "image/jpeg", "human", HUMAN,
        )
        await db.commit()
        second = await file_service.upload_file(
            db, "attachments/qq/", "shared.jpg", b"same-bytes", "image/jpeg", "human", HUMAN2,
        )
        await db.commit()
        assert int(first.id) != int(second.id)
        assert first.path == second.path == "attachments/qq/shared.jpg"
        await db.refresh(first)
        await db.refresh(second)
        assert first.is_current and second.is_current
        assert first.physical_key and first.physical_key == second.physical_key
        assert os.path.isfile(tmp_path / "attachments/qq/shared.jpg")

        # 不同内容不覆盖共享路径：第二个占用者得到后缀名
        third = await file_service.upload_file(
            db, "attachments/qq/", "shared.jpg", b"other-bytes", "image/jpeg", "human", HUMAN2,
            overwrite=True,
        )
        await db.commit()
        assert third.path != "attachments/qq/shared.jpg"
        assert third.path.endswith(".jpg") and "shared" in third.path
        assert os.path.isfile(tmp_path / "attachments/qq/shared.jpg")

        # 删除一个共享行时保留字节；删除最后一个持键行才删除文件
        await file_service.delete_file(db, int(second.id), "human", HUMAN2)
        await db.commit()
        assert os.path.exists(tmp_path / "attachments/qq/shared.jpg")
        await file_service.delete_file(db, int(first.id), "human", HUMAN)
        await db.commit()
        assert not os.path.exists(tmp_path / "attachments/qq/shared.jpg")


async def test_overwrite_retires_previous_and_suffix_keeps_original(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.content import file_service

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        first = await file_service.upload_file(
            db, "users/1/files/", "report.txt", b"version-one", "text/plain", "human", HUMAN,
        )
        await db.commit()
        first_id = int(first.id)

        again = await file_service.upload_file(
            db, "users/1/files/", "report.txt", b"version-one", "text/plain", "human", HUMAN,
        )
        assert int(again.id) == first_id, "同内容复用当前行"

        second = await file_service.upload_file(
            db, "users/1/files/", "report.txt", b"version-two", "text/plain", "human", HUMAN,
            overwrite=True,
        )
        await db.commit()
        assert int(second.id) != first_id
        old = await db.get(file_service.FileMetadata, first_id)
        assert old.is_current is False and old.physical_key is None
        assert second.is_current is True and second.physical_key
        assert os.path.basename(os.path.join(tmp_path, second.path))
        assert (tmp_path / "users/1/files/report.txt").read_bytes() == b"version-two"

        # 默认同名不同内容：换名，原当前行保持不动
        third = await file_service.upload_file(
            db, "users/1/files/", "report.txt", b"version-three", "text/plain", "human", HUMAN,
        )
        await db.commit()
        assert third.path != "users/1/files/report.txt"
        await db.refresh(second)
        assert second.is_current is True

        # 同一路径的部分唯一索引拒绝第二个当前行
        await db.execute(text("SAVEPOINT dup_current"))
        with pytest.raises(IntegrityError):
            await _insert_file(
                db, path="users/1/files/report.txt", owner_type="human", owner_id=HUMAN,
                is_current=True, size=1,
            )
        await db.execute(text("ROLLBACK TO SAVEPOINT dup_current"))
        await db.rollback()


async def test_failed_version_write_restores_bytes_and_database(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.content import file_service

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        original = await file_service.upload_file(
            db, "users/1/files/", "atomic.bin", b"old-bytes", "application/octet-stream",
            "human", HUMAN,
        )
        await db.commit()
        original_id = int(original.id)

        async def boom(db, metadata):
            raise RuntimeError("模拟认领物理键失败")

        async def no_charge(*args, **kwargs):
            return None

        monkeypatch.setattr(file_service, "claim_file_bytes", boom)
        monkeypatch.setattr(file_service, "charge_file_write", no_charge)
        with pytest.raises(RuntimeError):
            await file_service.upload_file(
                db, "users/1/files/", "atomic.bin", b"new-bytes", "application/octet-stream",
                "human", HUMAN, overwrite=True,
            )
        await db.rollback()

    assert (tmp_path / "users/1/files/atomic.bin").read_bytes() == b"old-bytes"
    async with async_session() as check_db:
        rows = (await check_db.execute(text(
            "SELECT id, is_current, physical_key FROM file_metadata WHERE path = :p ORDER BY id"
        ), {"p": "users/1/files/atomic.bin"})).all()
    assert len(rows) == 1, "失败的新版本行必须回滚"
    assert int(rows[0][0]) == original_id and rows[0][1] is True and rows[0][2]


async def test_concurrent_overwrite_keeps_single_current(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.content import file_service

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)

    async def _write(body: bytes):
        async with async_session() as db:
            meta = await file_service.upload_file(
                db, "users/1/chat/race/", "same.bin", body, "application/octet-stream",
                "human", HUMAN, overwrite=True,
            )
            await db.commit()
            return int(meta.id)

    ids = await asyncio.gather(_write(b"A" * 64), _write(b"B" * 128))
    assert len(set(ids)) == 2
    async with async_session() as db:
        rows = (await db.execute(text(
            "SELECT id, is_current, physical_key FROM file_metadata WHERE path = :p ORDER BY id"
        ), {"p": "users/1/chat/race/same.bin"})).all()
    assert sum(1 for row in rows if row[1]) == 1, "并发覆盖后只能有一个当前版本"
    current = next(row for row in rows if row[1])
    assert current[2], "当前版本必须持有物理键"
    for row in rows:
        if not row[1]:
            assert row[2] is None


async def test_send_file_distinguishes_unregistered_path(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.content import file_service
    from app.tools.chat_social.send_file import _collect_attachments

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        registered = await file_service.ai_write_file(db, AGENT, "ready.txt", "已登记")
        await db.commit()
        raw_dir = tmp_path / f"agents/{AGENT}"
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / "raw.bin").write_bytes(b"not-registered")

        attachments, problems = await _collect_attachments(
            db, AGENT, paths=["ready.txt"], file_ids=[],
        )
        assert not problems and int(attachments[0]["file_id"]) == int(registered.id)

        attachments, problems = await _collect_attachments(
            db, AGENT, paths=["raw.bin"], file_ids=[],
        )
        assert not attachments
        assert len(problems) == 1 and "没有登记" in problems[0]
        assert await file_service.ai_file(db, AGENT, "raw.bin") is None, "未登记文件不自动登记"

        attachments, problems = await _collect_attachments(
            db, AGENT, paths=["missing.txt"], file_ids=[],
        )
        assert not attachments and "不在你的文件空间里" in problems[0]


async def test_same_path_history_survives_adopt_and_unkeep(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.content import file_service

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        src = await file_service.upload_file(
            db, "users/1/chat/", "photo.png", b"fresh-bytes", "image/png", "human", HUMAN,
        )
        await db.commit()

        # 目标路径先有一个当前行与一个历史行（历史行无键），收文件必须让后缀而不是抛多行异常
        target_current = await file_service.upload_file(
            db, "users/1/files/", "photo.png", b"occupied", "image/png", "human", HUMAN,
        )
        await db.commit()
        await _insert_file(
            db, path="users/1/files/photo.png", owner_type="human", owner_id=HUMAN,
            is_current=False, size=1, key=None,
        )
        await db.commit()

        kept = await file_service.keep_to_my_files(db, HUMAN, int(src.id), name="photo.png")
        await db.commit()
        assert kept["path"] != "users/1/files/photo.png"
        assert kept["already"] is False
        assert os.path.isfile(tmp_path / kept["path"])

        # 带 name 的取消收藏：按当前行精确删除，不因历史行抛多行异常
        removed = await file_service.unkeep_from_my_files(
            db, HUMAN, int(target_current.id), name="photo.png",
        )
        assert removed["count"] == 0, "内容不匹配时不删除目标当前行"


async def test_reconcile_sqlite_legacy_rows(tmp_path):
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.db_migrate import reconcile_file_current_rows

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}")
    async with engine.begin() as conn:
        await conn.exec_driver_sql(
            """
            CREATE TABLE file_metadata (
                id INTEGER PRIMARY KEY,
                owner_type TEXT NOT NULL,
                owner_id INTEGER NOT NULL,
                path TEXT NOT NULL,
                physical_key TEXT,
                is_current BOOLEAN NOT NULL DEFAULT 1,
                document_text TEXT,
                document_meta TEXT
            )
            """
        )
        await conn.exec_driver_sql(
            "INSERT INTO file_metadata (id, owner_type, owner_id, path, physical_key, is_current, document_text) VALUES "
            "(1, 'human', 1, 'users/1/chat/a.png', NULL, 1, '旧缓存'),"
            "(2, 'human', 1, 'users/1/chat/a.png', 'i:1:2', 1, '当前缓存'),"
            "(3, 'human', 2, 'attachments/qq/a.png', 'i:1:2', 1, NULL),"
            "(4, 'human', 1, 'users/1/files/b.png', NULL, 1, NULL)"
        )
    async with engine.begin() as conn:
        await conn.run_sync(reconcile_file_current_rows)

    async with engine.connect() as conn:
        rows = (await conn.exec_driver_sql(
            "SELECT id, is_current, physical_key, document_text FROM file_metadata ORDER BY id"
        )).all()
        assert {(row[0], bool(row[1]), row[2]) for row in rows} == {
            (1, False, None), (2, True, "i:1:2"), (3, True, "i:1:2"), (4, True, None),
        }
        assert rows[0][3] is None, "降级行清空文档缓存"
        with pytest.raises(IntegrityError):
            await conn.exec_driver_sql(
                "INSERT INTO file_metadata (id, owner_type, owner_id, path, is_current) "
                "VALUES (5, 'human', 1, 'users/1/chat/a.png', 1)"
            )
    await engine.dispose()


def test_no_bare_path_scalar_query_in_app():
    """扫描源码：按 path 查 FileMetadata 后直接 scalar_one_or_none 的写法应清零。"""
    app_root = Path(__file__).resolve().parents[1] / "app"
    pattern = re.compile(
        r"select\(FileMetadata\)[\s\S]{0,500}?FileMetadata\.path\s*==[\s\S]{0,500}?"
        r"\.scalar_one_or_none\(",
    )
    offenders = []
    for path in sorted(app_root.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if pattern.search(source):
            offenders.append(str(path.relative_to(app_root)))
    assert not offenders, f"仍存在按 path 直接取单行的查询：{offenders}"


async def test_cleanup_orphaned_files_skips_platform_rows(migrated_db, tmp_path, monkeypatch):
    """孤儿清理只处理带 orphaned_at 标记的行；system:0 的平台表情行不删除。"""
    from app.config import settings
    from app.database import async_session
    from app.services.content import file_service

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        emoji_id = await _insert_file(
            db, path="emoji/demo/a.png", owner_type="system", owner_id=0,
            size=1, key=None, is_current=True,
        )
        orphan_id = await _insert_file(
            db, path="users/1/chat/orphan.png", owner_type="system", owner_id=0,
            size=1, key=None, is_current=True,
        )
        await db.execute(text(
            "UPDATE file_metadata SET created_at = now() - interval '30 days',"
            " updated_at = now() - interval '30 days' WHERE id = :i"
        ), {"i": emoji_id})
        await db.execute(text(
            "UPDATE file_metadata SET permissions = CAST(:p AS JSONB) WHERE id = :i"
        ), {"p": '{"orphaned_at": "2020-01-01T00:00:00"}', "i": orphan_id})
        await db.commit()

        deleted = await file_service.cleanup_orphaned_files(db, retention_days=7)
        await db.commit()

    assert deleted == 1
    async with async_session() as check_db:
        paths = {row[0] for row in (await check_db.execute(text(
            "SELECT path FROM file_metadata"
        ))).all()}
    assert "emoji/demo/a.png" in paths, "平台表情行没有 orphaned_at，不进入清理"
    assert "users/1/chat/orphan.png" not in paths


async def test_pdf_download_inline_header(migrated_db, tmp_path, monkeypatch):
    """PDF 预览使用 inline 返回；其他类型即使带 inline 参数也保持 attachment。"""
    import httpx

    from app.config import settings
    from app.database import async_session
    from app.main import app
    from app.services.content import file_service
    from app.utils.auth import create_access_token

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        pdf = await file_service.upload_file(
            db, "users/1/chat/", "preview.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf",
            "human", HUMAN,
        )
        legacy_pdf = await file_service.upload_file(
            db, "users/1/chat/", "legacy.pdf", b"%PDF-1.4\n%%EOF\n",
            "application/octet-stream", "human", HUMAN,
        )
        html = await file_service.upload_file(
            db, "users/1/chat/", "note.html", b"<script>alert(1)</script>",
            "text/html", "human", HUMAN,
        )
        await db.commit()

    token = create_access_token({"user_id": HUMAN, "username": "主人", "role": "user"})
    headers = {"Authorization": f"Bearer {token}"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        attachment = await client.get(f"/fs/download/{pdf.id}", headers=headers)
        inline = await client.get(f"/fs/download/{pdf.id}", params={"inline": "1"}, headers=headers)
        legacy = await client.get(f"/fs/download/{legacy_pdf.id}", params={"inline": "1"}, headers=headers)
        html_inline = await client.get(f"/fs/download/{html.id}", params={"inline": "1"}, headers=headers)

    assert attachment.status_code == 200
    assert attachment.headers["content-disposition"].startswith("attachment")
    assert inline.status_code == 200
    assert inline.headers["content-disposition"].startswith("inline")
    assert inline.headers["content-type"].startswith("application/pdf")
    assert legacy.status_code == 200
    assert legacy.headers["content-disposition"].startswith("inline")
    assert legacy.headers["content-type"].startswith("application/pdf"), "按扩展名纠正存量 PDF 类型"
    assert html_inline.status_code == 200
    assert html_inline.headers["content-disposition"].startswith("attachment"), "inline 只对 PDF 开放"

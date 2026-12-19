"""Markdown 下载为 Word 的接口测试：权限、类型、响应头、错误码、图片权限与知识库下载。"""
import base64
import io
import os
import shutil

import httpx
import pytest
from docx import Document
from docx.oxml.ns import qn
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.content.file_service import disk_path

pytestmark = pytest.mark.anyio

OWNER = 900001
OTHER = 900002
AGENT_ID = 900100
AGENT_USER = 900200

MD_FILE = 900110
IMAGE_FILE = 900111
SECRET_FILE = 900112
OUTSIDE_FILE = 900113
TXT_FILE = 900114
MISSING_FILE = 900115
BIG_FILE = 900116

TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _client() -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 1)),
        base_url="http://test",
    )


def _headers(user_id: int = OWNER, name: str = "主人") -> dict:
    from app.utils.auth import create_access_token

    return {"Authorization": "Bearer " + create_access_token(
        {"user_id": user_id, "username": name, "role": "user"})}


def _write(rel: str, data: bytes) -> str:
    path = disk_path(rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def _cleanup_files() -> None:
    for rel in ("users/900001", "agents/900100"):
        shutil.rmtree(disk_path(rel), ignore_errors=True)


def _tree(root: str) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    if not os.path.isdir(root):
        return found
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            found.append((os.path.relpath(full, root), os.path.getsize(full)))
    return sorted(found)


async def _seed(db: AsyncSession) -> None:
    from db_reset import clear

    _cleanup_files()
    await clear(
        db,
        "file_metadata",
        "file_references",
        "file_collaborators",
        "agent_knowledge",
        "agents",
        "agent_collaborators",
        "users",
    )
    await db.execute(
        text(
            "INSERT INTO users (id, username, password_hash, type) VALUES "
            "(:owner, '主人', 'x', 'human'), (:other, '其他用户', 'x', 'human'), "
            "(:au, '测试AI', 'x', 'ai')"
        ),
        {"owner": OWNER, "other": OTHER, "au": AGENT_USER},
    )
    await db.execute(
        text(
            "INSERT INTO agents (id, owner_id, name, user_id, state) VALUES "
            "(:a, :o, '知识AI', :u, 'active')"
        ),
        {"a": AGENT_ID, "o": OWNER, "u": AGENT_USER},
    )
    await db.commit()


async def _add_file(
    db: AsyncSession,
    file_id: int,
    path: str,
    *,
    owner_id: int = OWNER,
    owner_type: str = "human",
    mime_type: str = "text/markdown",
    size: int | None = None,
    collaboration_mode: str = "solo",
) -> None:
    await db.execute(
        text(
            "INSERT INTO file_metadata "
            "(id, path, owner_type, owner_id, size, mime_type, collaboration_mode) "
            "VALUES (:id, :path, :ot, :oid, :size, :mime, :mode)"
        ),
        {
            "id": file_id,
            "path": path,
            "ot": owner_type,
            "oid": owner_id,
            "size": size if size is not None else 0,
            "mime": mime_type,
            "mode": collaboration_mode,
        },
    )
    await db.commit()


async def _snapshot(db: AsyncSession, file_id: int) -> dict:
    row = (
        await db.execute(
            text(
                "SELECT path, size, mime_type, document_text, document_meta "
                "FROM file_metadata WHERE id = :id"
            ),
            {"id": file_id},
        )
    ).mappings().one()
    return dict(row)


@pytest.fixture(scope="module", autouse=True)
async def _cleanup(migrated_db):
    yield
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool
    from conftest import TEST_DATABASE_URL
    from db_reset import clear

    # 模块级 fixture 有自己的事件循环：用独立 NullPool 引擎，避免复用全局连接池。
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as db:
            await clear(
                db,
                "file_metadata",
                "file_references",
                "file_collaborators",
                "agent_knowledge",
                "agents",
                "agent_collaborators",
                "users",
            )
            await db.commit()
    finally:
        await engine.dispose()
    _cleanup_files()


# ── 文件下载接口 ─────────────────────────────────────────────────────────────


async def test_markdown_file_downloads_as_docx_with_original_and_errors(migrated_db):
    from app.database import async_session

    md_bytes = (
        "# 周报\n\n"
        "本周完成 **三项** 工作，详见 [说明](https://example.com/doc)。\n\n"
        "- 第一项\n- 第二项\n\n"
        "| 名称 | 数量 |\n| --- | ---: |\n| 苹果 | 3 |\n"
    ).encode("utf-8")
    async with async_session() as db:
        await _seed(db)
        _write("users/900001/files/报告.md", md_bytes)
        _write("users/900001/files/说明.txt", b"plain text")
        await _add_file(db, MD_FILE, "users/900001/files/报告.md", size=len(md_bytes))
        await _add_file(
            db, TXT_FILE, "users/900001/files/说明.txt",
            mime_type="text/plain", size=len(b"plain text"),
        )
        await _add_file(db, MISSING_FILE, "users/900001/files/missing.md", size=10)
        before = await _snapshot(db, MD_FILE)
        before_count = (await db.execute(text("SELECT count(*) FROM file_metadata"))).scalar_one()
        before_files = _tree(disk_path("users/900001"))

    async with _client() as client:
        resp = await client.get(
            f"/fs/download/{MD_FILE}", params={"format": "docx"}, headers=_headers(),
        )
        original = await client.get(f"/fs/download/{MD_FILE}", headers=_headers())
        bad_format = await client.get(
            f"/fs/download/{MD_FILE}", params={"format": "pdf"}, headers=_headers(),
        )
        non_markdown = await client.get(
            f"/fs/download/{TXT_FILE}", params={"format": "docx"}, headers=_headers(),
        )
        non_markdown_original = await client.get(f"/fs/download/{TXT_FILE}", headers=_headers())
        missing_physical = await client.get(
            f"/fs/download/{MISSING_FILE}", params={"format": "docx"}, headers=_headers(),
        )
        missing_meta = await client.get(
            "/fs/download/999999", params={"format": "docx"}, headers=_headers(),
        )
        forbidden = await client.get(
            f"/fs/download/{MD_FILE}", params={"format": "docx"},
            headers=_headers(OTHER, "其他用户"),
        )
        forbidden_original = await client.get(
            f"/fs/download/{MD_FILE}", headers=_headers(OTHER, "其他用户"),
        )

    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith(DOCX_MIME)
    disposition = resp.headers["content-disposition"]
    assert "attachment" in disposition
    assert 'filename="document.docx"' in disposition
    assert "filename*=UTF-8''%E6%8A%A5%E5%91%8A.docx" in disposition
    doc = Document(io.BytesIO(resp.content))
    assert doc.core_properties.title == "报告"
    assert doc.core_properties.author == "Copree"
    body_text = "\n".join(p.text for p in doc.paragraphs)
    assert "周报" in body_text
    assert "第一项" in body_text and "第二项" in body_text
    assert doc.tables[0].cell(1, 0).text == "苹果"
    assert any("https://example.com/doc" == r.target_ref for r in doc.part.rels.values())
    assert doc.styles["Normal"].element.rPr.rFonts.get(qn("w:eastAsia")) == "宋体"

    # 原文件下载行为不变
    assert original.status_code == 200
    assert original.content == md_bytes
    assert "text/markdown" in original.headers["content-type"]

    assert bad_format.status_code == 400
    assert non_markdown.status_code == 400
    assert non_markdown_original.status_code == 200
    assert missing_physical.status_code == 404
    assert missing_meta.status_code == 404
    assert forbidden.status_code == 403
    assert forbidden_original.status_code == 403

    async with async_session() as db:
        after = await _snapshot(db, MD_FILE)
        after_count = (await db.execute(text("SELECT count(*) FROM file_metadata"))).scalar_one()
        after_files = _tree(disk_path("users/900001"))
        refs = (
            await db.execute(
                text(
                    "SELECT referrer_type, referrer_id, ref_type FROM file_references "
                    "WHERE file_id = :id"
                ),
                {"id": MD_FILE},
            )
        ).mappings().all()
    assert after == before
    assert after_count == before_count
    assert after_files == before_files, "转换不落临时文件，也不改动原文件"
    assert any(
        r["referrer_type"] == "human" and r["referrer_id"] == OWNER and r["ref_type"] == "read"
        for r in refs
    )


async def test_oversized_markdown_returns_413(migrated_db):
    from app.database import async_session
    from app.services.content.markdown_docx import MAX_MARKDOWN_BYTES

    async with async_session() as db:
        await _seed(db)
        _write("users/900001/files/big.md", b"a" * (MAX_MARKDOWN_BYTES + 1))
        await _add_file(db, BIG_FILE, "users/900001/files/big.md", size=MAX_MARKDOWN_BYTES + 1)

    async with _client() as client:
        resp = await client.get(
            f"/fs/download/{BIG_FILE}", params={"format": "docx"}, headers=_headers(),
        )
    assert resp.status_code == 413
    assert "2 MB" in resp.json()["detail"]


async def test_local_images_follow_permission_and_directory_boundaries(migrated_db):
    from app.database import async_session

    md = (
        "![同目录可读](images/ok.png)\n\n"
        "![别人的图](images/secret.png)\n\n"
        "![越界](../outside.png)\n\n"
        "![外链](https://example.com/x.png)\n\n"
        "![缺失](missing.png)\n"
    ).encode("utf-8")
    async with async_session() as db:
        await _seed(db)
        _write("users/900001/files/note.md", md)
        _write("users/900001/files/images/ok.png", TINY_PNG)
        _write("users/900001/files/images/secret.png", TINY_PNG)
        _write("users/900001/outside.png", TINY_PNG)
        await _add_file(db, MD_FILE, "users/900001/files/note.md", size=len(md))
        await _add_file(
            db, IMAGE_FILE, "users/900001/files/images/ok.png",
            mime_type="image/png", size=len(TINY_PNG),
        )
        await _add_file(
            db, SECRET_FILE, "users/900001/files/images/secret.png",
            owner_id=OTHER, mime_type="image/png", size=len(TINY_PNG),
        )
        await _add_file(
            db, OUTSIDE_FILE, "users/900001/outside.png",
            mime_type="image/png", size=len(TINY_PNG),
        )
        for fid in (MD_FILE, IMAGE_FILE, SECRET_FILE, OUTSIDE_FILE):
            await db.execute(
                text("SELECT setval(pg_get_serial_sequence('file_metadata', 'id'), "
                     "(SELECT MAX(id) FROM file_metadata))")
            )
        await db.commit()

    async with _client() as client:
        resp = await client.get(
            f"/fs/download/{MD_FILE}", params={"format": "docx"}, headers=_headers(),
        )
    assert resp.status_code == 200, resp.text
    doc = Document(io.BytesIO(resp.content))
    assert len(doc.inline_shapes) == 1, "只有同目录且可读的图片嵌入"
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "[别人的图](images/secret.png)" in full_text
    assert "[越界](../outside.png)" in full_text
    assert "[缺失](missing.png)" in full_text
    assert "[外链](https://example.com/x.png)" in full_text
    targets = [r.target_ref for r in doc.part.rels.values() if "hyperlink" in r.reltype]
    assert "https://example.com/x.png" in targets


# ── 知识库下载接口 ───────────────────────────────────────────────────────────


async def test_knowledge_markdown_downloads_as_docx_and_checks_access(migrated_db):
    from app.database import async_session
    from app.services.agent import knowledge_service as kb

    async with async_session() as db:
        await _seed(db)
        manual = await kb.add_entry(
            db, AGENT_ID, title="用户手册", summary="怎么用平台", filename="manual.md",
            content="# 用户手册\n\n- 登录\n- 发消息\n\n![示意图](pic.png)\n",
        )
        plain = await kb.add_entry(
            db, AGENT_ID, title="纯文本", filename="notes.txt", content="只有文字",
        )
        await db.commit()
        manual_id, plain_id = manual["id"], plain["id"]
        before_row = (
            await db.execute(
                text(
                    "SELECT path, title, summary, size, enabled FROM agent_knowledge WHERE id = :id"
                ),
                {"id": manual_id},
            )
        ).mappings().one()
        before_files = _tree(disk_path(f"agents/{AGENT_ID}"))
        before_file_count = (await db.execute(text("SELECT count(*) FROM file_metadata"))).scalar_one()

    async with _client() as client:
        resp = await client.get(
            f"/agents/{AGENT_ID}/knowledge/{manual_id}/download",
            params={"format": "docx"},
            headers=_headers(),
        )
        plain_resp = await client.get(
            f"/agents/{AGENT_ID}/knowledge/{plain_id}/download",
            params={"format": "docx"},
            headers=_headers(),
        )
        bad_format = await client.get(
            f"/agents/{AGENT_ID}/knowledge/{manual_id}/download",
            params={"format": "pdf"},
            headers=_headers(),
        )
        missing_entry = await client.get(
            f"/agents/{AGENT_ID}/knowledge/99999/download",
            params={"format": "docx"},
            headers=_headers(),
        )
        missing_agent = await client.get(
            "/agents/900999/knowledge/1/download",
            params={"format": "docx"},
            headers=_headers(),
        )
        forbidden = await client.get(
            f"/agents/{AGENT_ID}/knowledge/{manual_id}/download",
            params={"format": "docx"},
            headers=_headers(OTHER, "其他用户"),
        )

    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith(DOCX_MIME)
    disposition = resp.headers["content-disposition"]
    assert "filename*=UTF-8''%E7%94%A8%E6%88%B7%E6%89%8B%E5%86%8C.docx" in disposition
    doc = Document(io.BytesIO(resp.content))
    assert doc.core_properties.title == "用户手册"
    body = "\n".join(p.text for p in doc.paragraphs)
    assert "用户手册" in body
    assert "登录" in body and "发消息" in body
    assert "[示意图](pic.png)" in body
    assert len(doc.inline_shapes) == 0

    assert plain_resp.status_code == 400
    assert bad_format.status_code == 400
    assert missing_entry.status_code == 404
    assert missing_agent.status_code == 404
    assert forbidden.status_code == 403

    async with async_session() as db:
        after_row = (
            await db.execute(
                text(
                    "SELECT path, title, summary, size, enabled FROM agent_knowledge WHERE id = :id"
                ),
                {"id": manual_id},
            )
        ).mappings().one()
        content = await kb.read_entry(db, AGENT_ID, manual_id)
        after_files = _tree(disk_path(f"agents/{AGENT_ID}"))
        after_file_count = (await db.execute(text("SELECT count(*) FROM file_metadata"))).scalar_one()
    assert after_row == before_row
    assert content["content"] == "# 用户手册\n\n- 登录\n- 发消息\n\n![示意图](pic.png)\n"
    assert after_files == before_files
    assert after_file_count == before_file_count


# ── 知识库非法 UTF-8 与图片预算 ───────────────────────────────────────────────


async def test_knowledge_invalid_utf8_bytes_are_replaced(migrated_db):
    from app.database import async_session
    from app.services.agent import knowledge_service as kb

    async with async_session() as db:
        await _seed(db)
        entry = await kb.add_entry(db, AGENT_ID, title="乱码文档", filename="bad.md", content="# 占位")
        await db.commit()
        knowledge_id = entry["id"]
        physical = kb.knowledge_root(AGENT_ID) / entry["path"]
        physical.write_bytes(b"# \xff\xfe ok\n\n\xff" + "正文".encode("utf-8"))

    async with _client() as client:
        resp = await client.get(
            f"/agents/{AGENT_ID}/knowledge/{knowledge_id}/download",
            params={"format": "docx"},
            headers=_headers(),
        )
    assert resp.status_code == 200, resp.text
    doc = Document(io.BytesIO(resp.content))
    body = "\n".join(p.text for p in doc.paragraphs)
    assert "ok" in body and "正文" in body
    assert "\ufffd" in body


async def test_image_prefetch_respects_count_and_total_byte_budget(migrated_db, monkeypatch):
    from app.database import async_session
    from app.services.content import markdown_export
    from app.services.content.markdown_export import resolve_markdown_images

    md_lines = [f"![图{i}](images/p{i}.png)" for i in range(21)]
    md = "\n\n".join(md_lines).encode("utf-8")
    async with async_session() as db:
        await _seed(db)
        _write("users/900001/files/gallery.md", md)
        for i in range(21):
            _write(f"users/900001/files/images/p{i}.png", TINY_PNG)
        await _add_file(db, MD_FILE, "users/900001/files/gallery.md", size=len(md))
        for i in range(21):
            await _add_file(
                db, 900201 + i, f"users/900001/files/images/p{i}.png",
                mime_type="image/png", size=len(TINY_PNG),
            )

    async with _client() as client:
        resp = await client.get(
            f"/fs/download/{MD_FILE}", params={"format": "docx"}, headers=_headers(),
        )
    assert resp.status_code == 200, resp.text
    doc = Document(io.BytesIO(resp.content))
    assert len(doc.inline_shapes) == 20
    body = "\n".join(p.text for p in doc.paragraphs)
    assert "[图20](images/p20.png)" in body
    assert "[图19](images/p19.png)" not in body

    async with async_session() as db:
        prefetched = await resolve_markdown_images(
            db,
            source_path="users/900001/files/gallery.md",
            markdown=md.decode("utf-8"),
            user_id=OWNER,
        )
    assert len(prefetched) == 20
    assert "images/p20.png" not in prefetched

    # 总字节预算：两张图片只允许读取第一张，第二张在读取前跳过
    monkeypatch.setattr(markdown_export, "MAX_IMAGE_TOTAL_BYTES", len(TINY_PNG))
    two = "\n\n".join(md_lines[:2])
    async with async_session() as db:
        prefetched = await resolve_markdown_images(
            db,
            source_path="users/900001/files/gallery.md",
            markdown=two,
            user_id=OWNER,
        )
    assert list(prefetched) == ["images/p0.png"]

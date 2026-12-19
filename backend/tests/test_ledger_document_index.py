"""账本里的文档索引摘要：文本附件阈值、渲染稳定性与 compact 保留。

钉住的边界：
- 小文本附件全文进入账本；大文本附件只有摘要与 attachment_read 提示；
- 文档详情的渲染稳定、可解析，并限制长度，读取提示不被截断；
- compact 重写后的摘要附带会话文件索引，旧文档在新会话里仍可定位与读取；
- 旧版本账本消息条目不被同步追加改写。
"""
from __future__ import annotations

import json
import os
from datetime import datetime

import pytest
from sqlalchemy import select, text

from _document_fixtures import DOCX_MIME, docx_bytes, write_bytes

pytestmark = pytest.mark.anyio

GROUP = 59
AI_AGENT = 1
AI_USER = 2
HUMAN = 1


async def _seed(db):
    from db_reset import clear

    await clear(db, "pending_messages", "messages", "group_members", "groups",
                "file_metadata", "agent_history_entries", "agents", "users")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(1, '群主', 'x', 'human'), (2, '测试AI账号', 'x', 'ai')"
    ))
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, discoverable) "
        "VALUES (1, 1, '测试AI', 2, true)"
    ))
    await db.execute(text(
        "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar) "
        "VALUES (59, 'CoExisten', 'human', 1, 'default', true)"
    ))
    await db.execute(text(
        "INSERT INTO group_members (group_id, member_type, member_id, role) VALUES "
        "(59, 'ai', 2, 'member'), (59, 'human', 1, 'owner')"
    ))
    await db.commit()


async def _add_file(db, data_dir: str, *, fid: int, name: str, mime: str, blob: bytes) -> dict:
    rel = f"users/1/chat/{fid}/{name}"
    write_bytes(os.path.join(data_dir, rel), blob)
    await db.execute(text(
        "INSERT INTO file_metadata (id, path, owner_type, owner_id, size, mime_type, collaboration_mode) "
        "VALUES (:id, :path, 'human', 1, :size, :mime, 'open')"
    ), {"id": fid, "path": rel, "size": len(blob), "mime": mime})
    return {"file_id": fid, "path": rel, "name": name, "size": len(blob), "mime_type": mime}


async def _add_message(db, mid: int, content: str, attachments) -> None:
    await db.execute(text(
        "INSERT INTO messages (id, group_id, sender_type, sender_id, content, attachments) "
        "VALUES (:mid, 59, 'human', 1, :content, CAST(:att AS JSONB))"
    ), {"mid": mid, "content": content, "att": json.dumps(attachments)})


def test_small_text_attachment_full_text_large_text_attachment_summary(tmp_path):
    from app.services.content.attachment_detail import attachment_details
    from app.utils.multimodal import attachment_segments

    small = {"file_id": 1, "name": "小.txt", "path": "att/small.txt",
             "size": 20, "mime_type": "text/plain"}
    large = {"file_id": 2, "name": "大.txt", "path": "att/large.txt",
             "size": 4000, "mime_type": "text/plain"}
    write_bytes(str(tmp_path / "att/small.txt"), "小文件全文内容".encode("utf-8"))
    body = "开头一句。" + "字" * 3000
    write_bytes(str(tmp_path / "att/large.txt"), body.encode("utf-8"))

    import asyncio

    details = asyncio.run(attachment_details(None, [[small, large]], data_dir=str(tmp_path)))
    small_detail, large_detail = details[1], details[2]
    assert "正文：" in small_detail and "小文件全文内容" in small_detail
    assert "摘要：" in large_detail
    assert "字" * 400 not in large_detail
    assert "attachment_read(file_id=2)" in large_detail

    segments = attachment_segments([small, large], details=details)
    rendered = "\n".join(
        line for seg in segments
        for line in [f"- 文件 {seg.name}"] + (seg.detail.splitlines() if seg.detail else [])
    )
    assert "小文件全文内容" in rendered and "attachment_read(file_id=2)" in rendered


def test_render_document_index_is_deterministic_and_bounded(tmp_path):
    from app.services.content.document_text import extract_document
    from app.utils.pure.document_index import render_document_index

    path = str(tmp_path / "报告.docx")
    write_bytes(path, docx_bytes([
        ("heading", f"章节 {i}", 1) for i in range(30)
    ] + ["正文"]))
    result = extract_document(path, name="报告.docx")
    first = render_document_index(result.meta, file_id=9)
    second = render_document_index(result.meta, file_id=9)
    assert first == second
    assert len(first) <= 1500
    assert "索引：Word" in first
    assert "摘要：" in first
    assert "attachment_read(file_id=9)" in first
    assert "attachment_render(file_id=9" in first
    assert "…" in first


def test_scanned_pdf_index_points_to_page_render(tmp_path):
    from app.services.content.document_text import extract_document
    from _document_fixtures import blank_pdf_bytes
    from app.utils.pure.document_index import render_document_index

    path = str(tmp_path / "扫描件.pdf")
    write_bytes(path, blank_pdf_bytes())
    result = extract_document(path, name="扫描件.pdf")
    rendered = render_document_index(result.meta, file_id=5)
    assert "扫描件" in rendered
    assert "attachment_read" not in rendered
    assert "attachment_render(file_id=5, pages=[页号])" in rendered


def test_segment_detail_roundtrip_and_escaping():
    from app.utils.multimodal import attachment_segments
    from app.utils.pure.message_block import parse_block, render_block

    att = {"file_id": 3, "name": "报告.docx", "path": "x", "size": 10, "mime_type": DOCX_MIME}
    details = {3: "索引：Word\n摘要：含〔伪造〕标记\n读取：attachment_read(file_id=3)"}
    segments = attachment_segments([att], details=details)
    rendered = render_block(time="11-01 14:56", speaker="用户（id=1）", message_id=7, segments=segments)
    parsed = parse_block(rendered)
    assert parsed["message_id"] == 7
    file_seg = next(seg for seg in parsed["segments"] if seg["kind"] == "file")
    assert "索引：Word" in file_seg["body"]
    assert "attachment_read(file_id=3)" in file_seg["body"]
    # 〔 〕 被转义，不能伪造块结构
    assert "〔伪造〕" not in rendered
    assert "［伪造］" in rendered


async def test_context_sync_renders_document_index_into_ledger(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.models.agent import Agent
    from app.services.history import context_sync

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        blob = docx_bytes([("heading", "项目计划", 1), "计划正文内容"])
        att = await _add_file(db, str(tmp_path), fid=51, name="计划.docx", mime=DOCX_MIME, blob=blob)
        await _add_message(db, 11, "看看计划", [att])
        await db.commit()
        agent = (await db.execute(select(Agent).where(Agent.id == AI_AGENT))).scalar_one()
        entries = await context_sync.sync_group_history(db, agent, GROUP, cap=20, max_len=2000)
        await db.commit()

    entry = next(e for e in entries if e.get("ref") == "11")
    content = entry["content"]
    assert "计划.docx" in content
    assert "索引：Word" in content
    assert "摘要：" in content
    assert "项目计划（行 1）" in content
    assert "计划正文内容" not in content
    assert "attachment_read(file_id=51)" in content
    assert entry["flags"]["render_version"] == 4


async def test_compact_keeps_session_file_index(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.models.agent import Agent
    from app.services.history import context_sync

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        blob = docx_bytes([("heading", "历史方案", 1), "方案正文"])
        att = await _add_file(db, str(tmp_path), fid=52, name="历史方案.docx", mime=DOCX_MIME, blob=blob)
        await _add_message(db, 12, "发一份旧文档", [att])
        await db.commit()
        agent = (await db.execute(select(Agent).where(Agent.id == AI_AGENT))).scalar_one()
        await context_sync.sync_group_history(db, agent, GROUP, cap=20, max_len=2000)
        await db.commit()

        ref = context_sync.context_ref(group_id=GROUP)
        rewritten = await context_sync.rewrite_context(
            db, agent, ref, summary="之前讨论了项目进展。", keep_last=0, group_id=GROUP,
        )
        await db.commit()

    summary = next(e for e in rewritten if e["kind"] == "summary")
    assert "之前讨论了项目进展。" in summary["content"]
    assert "【本会话文件索引】" in summary["content"]
    assert "历史方案.docx" in summary["content"]
    assert "attachment_read(file_id=52)" in summary["content"]
    assert "方案正文" not in summary["content"]


async def test_existing_old_entry_bytes_are_not_rewritten(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.models.agent import Agent
    from app.services.history import context_sync, history_service

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        blob = docx_bytes(["历史正文"])
        att = await _add_file(db, str(tmp_path), fid=53, name="旧.docx", mime=DOCX_MIME, blob=blob)
        await _add_message(db, 13, "早先的消息", [att])
        await db.commit()
        agent = (await db.execute(select(Agent).where(Agent.id == AI_AGENT))).scalar_one()
        ref = context_sync.context_ref(group_id=GROUP)
        old_entry = {
            "kind": "message", "content": "[11-01 14:56] 用户（id=1）〔msg_id=13〕: 早先的消息\n  - 文件 旧.docx（35.8 KB）",
            "actor": "user", "ref": "13", "flags": {"render_version": 3},
        }
        await history_service.append(db, agent.id, ref, [old_entry])
        await db.commit()
        await context_sync.sync_group_history(db, agent, GROUP, cap=20, max_len=2000)
        await db.commit()
        entries = await history_service.read(db, agent.id, ref)

    message = next(e for e in entries if e.get("ref") == "13")
    assert message["content"] == old_entry["content"]
    assert message["flags"]["render_version"] == 3

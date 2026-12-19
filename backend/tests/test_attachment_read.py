"""按需读附件正文：attachment_read、file_read 文档支持与 expand_message 文档正文。

钉住的边界：
- file_id 必须属于当前会话（群聊 group_id 或私信 session_id）的可见消息；
- 文本与文档都按行分页，长内容返回续读提示；
- 文档解析失败给出具体原因；file_read 读自己文件空间里的文档走同一抽取服务与缓存；
- expand_message 展开文档附件给正文（1500 字截断）。
"""
import json
import os

import pytest
from sqlalchemy import text

from _document_fixtures import DOCX_MIME, docx_bytes, write_bytes

pytestmark = pytest.mark.anyio

AI_AGENT, AI_USER, HUMAN = 49, 120, 1
GROUP, OTHER_GROUP = 5, 6
DM_SESSION = f"{HUMAN}_{AI_USER}"


async def _seed(db):
    from db_reset import clear

    await clear(db, "file_references", "file_metadata", "messages", "dm_messages",
                "dm_sessions", "group_members", "groups", "users", "agents")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(:human, '主人', 'x', 'human'), (:ai, '鲸鱼娘账号', 'x', 'ai'), (7, '路人', 'x', 'human')"
    ), {"human": HUMAN, "ai": AI_USER})
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, discoverable) VALUES "
        "(:a, :owner, '鲸鱼娘', :ai_user, true)"
    ), {"a": AI_AGENT, "owner": HUMAN, "ai_user": AI_USER})
    await db.execute(text(
        "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar) VALUES "
        "(:g1, '测试群', 'human', :owner, 'default', true), "
        "(:g2, '别的群', 'human', :owner, 'default', true)"
    ), {"g1": GROUP, "g2": OTHER_GROUP, "owner": HUMAN})
    await db.execute(text(
        "INSERT INTO group_members (group_id, member_type, member_id, role) VALUES "
        "(:g, 'human', :owner, 'owner'), (:g, 'ai', :ai_user, 'member')"
    ), {"g": GROUP, "owner": HUMAN, "ai_user": AI_USER})
    await db.execute(text(
        "INSERT INTO dm_sessions (session_id, user1_id, user2_id) VALUES (:sid, :a, :b)"
    ), {"sid": DM_SESSION, "a": HUMAN, "b": AI_USER})
    await db.commit()
    await db.execute(text("SELECT setval(pg_get_serial_sequence('file_metadata', 'id'), 100)"))
    await db.commit()


async def _add_file(db, data_dir: str, *, fid: int, name: str, mime: str, blob: bytes) -> dict:
    rel = f"users/{HUMAN}/chat/{fid}/{name}"
    write_bytes(os.path.join(data_dir, rel), blob)
    await db.execute(text(
        "INSERT INTO file_metadata (id, path, owner_type, owner_id, size, mime_type, collaboration_mode) "
        "VALUES (:id, :path, 'human', :owner, :size, :mime, 'open')"
    ), {"id": fid, "path": rel, "owner": HUMAN, "size": len(blob), "mime": mime})
    return {"file_id": fid, "path": rel, "name": name, "size": len(blob), "mime_type": mime}


async def _add_group_message(db, mid: int, group_id: int, attachments) -> None:
    await db.execute(text(
        "INSERT INTO messages (id, group_id, sender_type, sender_id, content, attachments) "
        "VALUES (:mid, :g, 'human', :owner, '看附件', CAST(:att AS JSONB))"
    ), {"mid": mid, "g": group_id, "owner": HUMAN, "att": json.dumps(attachments)})


async def _add_dm_message(db, mid: int, attachments) -> None:
    await db.execute(text(
        "INSERT INTO dm_messages (id, session_id, sender_id, content, attachments, message_type) "
        "VALUES (:mid, :sid, :sender, '看附件', :att, 'normal')"
    ), {"mid": mid, "sid": DM_SESSION, "sender": HUMAN, "att": json.dumps(attachments)})


async def test_reads_document_by_file_id_and_paginates_text(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.tools.file_operations.attachment_read import AttachmentRead

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        doc = await _add_file(
            db, str(tmp_path), fid=11, name="报告.docx", mime=DOCX_MIME,
            blob=docx_bytes(["第一段正文", "第二段正文"]),
        )
        txt = await _add_file(
            db, str(tmp_path), fid=12, name="笔记.txt", mime="text/plain",
            blob=("\n".join(f"第{i}行" for i in range(1, 11))).encode("utf-8"),
        )
        await _add_group_message(db, 201, GROUP, [doc, txt])
        await db.commit()

        tool = AttachmentRead()
        got = await tool.execute(db, AI_AGENT, GROUP, {"file_id": 11}, {})
        assert got.get("success"), got
        assert "第一段正文" in got["content"]
        assert "第二段正文" in got["content"]

        page = await tool.execute(
            db, AI_AGENT, GROUP, {"file_id": 12, "start_line": 3, "end_line": 5}, {},
        )
        assert page.get("success"), page
        assert page["content"] == "第3行\n第4行\n第5行"
        assert page["total_lines"] == 10
        assert page["start_line"] == 3 and page["end_line"] == 5
        assert page["truncated"] is False
        assert "start_line=6" in page["note"]


async def test_rejects_attachment_outside_current_conversation(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.tools.file_operations.attachment_read import AttachmentRead

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        other = await _add_file(db, str(tmp_path), fid=13, name="别的群.txt",
                                mime="text/plain", blob=b"secret-other-group")
        await _add_group_message(db, 301, OTHER_GROUP, [other])
        dm_file = await _add_file(db, str(tmp_path), fid=14, name="私信.txt",
                                  mime="text/plain", blob=b"dm-only")
        await _add_dm_message(db, 801, [dm_file])
        group_file = await _add_file(db, str(tmp_path), fid=15, name="群共享.txt",
                                     mime="text/plain", blob=b"group-only")
        await _add_group_message(db, 202, GROUP, [group_file])
        await db.commit()

        tool = AttachmentRead()
        r1 = await tool.execute(db, AI_AGENT, GROUP, {"file_id": 13}, {})
        assert r1.get("error") and "不在当前会话" in r1["message"]
        r2 = await tool.execute(db, AI_AGENT, GROUP, {"file_id": 14}, {})
        assert r2.get("error")
        r3 = await tool.execute(
            db, AI_AGENT, None, {"file_id": 14}, {"session_id": DM_SESSION})
        assert r3.get("success") and "dm-only" in r3["content"]
        r4 = await tool.execute(
            db, AI_AGENT, None, {"file_id": 15}, {"session_id": DM_SESSION})
        assert r4.get("error")


async def test_reads_by_message_id_and_indexes(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.tools.file_operations.attachment_read import AttachmentRead

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        doc = await _add_file(db, str(tmp_path), fid=16, name="文档.docx", mime=DOCX_MIME,
                              blob=docx_bytes(["文档内容"]))
        txt = await _add_file(db, str(tmp_path), fid=17, name="笔记.txt", mime="text/plain",
                              blob="文本内容".encode("utf-8"))
        await _add_group_message(db, 203, GROUP, [doc, txt])
        await db.commit()

        tool = AttachmentRead()
        r_txt = await tool.execute(
            db, AI_AGENT, GROUP, {"message_id": 203, "indexes": [2]}, {})
        assert r_txt.get("success"), r_txt
        assert r_txt["name"] == "笔记.txt" and "文本内容" in r_txt["content"]

        r_doc = await tool.execute(
            db, AI_AGENT, GROUP, {"message_id": 203, "indexes": [1]}, {})
        assert "文档内容" in r_doc["content"]

        r_missing = await tool.execute(
            db, AI_AGENT, GROUP, {"message_id": 203, "indexes": [9]}, {})
        assert r_missing.get("error") and "第 9 个" in r_missing["message"]

        r_multi = await tool.execute(db, AI_AGENT, GROUP, {"message_id": 203}, {})
        assert r_multi.get("error") and "indexes" in r_multi["message"]

        r_two = await tool.execute(
            db, AI_AGENT, GROUP, {"message_id": 203, "indexes": [1, 2]}, {})
        assert r_two.get("error") and "一次只能读取一个附件" in r_two["message"]

        r_none = await tool.execute(db, AI_AGENT, GROUP, {"message_id": 9999}, {})
        assert r_none.get("error")
        assert "不存在、不属于当前会话或没有附件" in r_none["message"]


async def test_failed_document_reports_reason(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.tools.file_operations.attachment_read import AttachmentRead

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        bad = await _add_file(db, str(tmp_path), fid=18, name="坏文档.docx",
                              mime=DOCX_MIME, blob=b"not a docx")
        await _add_group_message(db, 204, GROUP, [bad])
        await db.commit()

        got = await AttachmentRead().execute(db, AI_AGENT, GROUP, {"file_id": 18}, {})
        assert got.get("error")
        assert "无法读取正文" in got["message"]
        assert "坏文档.docx" in got["message"]


async def test_long_text_returns_truncated_hint_and_continues(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.tools.file_operations.attachment_read import AttachmentRead

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        body = "\n".join(f"行{i}-" + "字" * 98 for i in range(1, 301))
        txt = await _add_file(db, str(tmp_path), fid=19, name="长文.txt",
                              mime="text/plain", blob=body.encode("utf-8"))
        await _add_group_message(db, 205, GROUP, [txt])
        await db.commit()

        tool = AttachmentRead()
        first = await tool.execute(db, AI_AGENT, GROUP, {"file_id": 19}, {})
        assert first.get("success"), first
        assert first["truncated"] is True
        assert first["end_line"] < 300
        assert "start_line=" in first["note"]

        nxt = first["end_line"] + 1
        second = await tool.execute(
            db, AI_AGENT, GROUP, {"file_id": 19, "start_line": nxt}, {})
        assert second["start_line"] == nxt
        assert f"行{nxt}-" in second["content"]
        assert "行1-" not in second["content"]


async def test_file_read_supports_documents_and_pagination(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.content.file_service import (
        ai_read_file, ai_stored_path, ai_write_file, disk_path,
    )
    from app.tools.file_operations.file_read import FileRead

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        await ai_write_file(db, AI_AGENT, "报告.docx", "占位")
        await db.commit()
        physical = disk_path(ai_stored_path(AI_AGENT, "报告.docx"))
        write_bytes(physical, docx_bytes(["第一段正文", "第二段正文"]))

        content = await ai_read_file(db, AI_AGENT, "报告.docx")
        assert "第一段正文" in content and "第二段正文" in content

        page = await FileRead().execute(
            db, AI_AGENT, None, {"path": "报告.docx", "start_line": 1, "end_line": 1}, {})
        assert page.get("success"), page
        assert page["content"] == "第一段正文"
        assert page["total_lines"] == 3

        # 覆盖写入后缓存失效：重读拿到新文档内容
        await ai_write_file(db, AI_AGENT, "报告.docx", "临时")
        await db.commit()
        write_bytes(physical, docx_bytes(["第二版正文"]))
        fresh = await ai_read_file(db, AI_AGENT, "报告.docx")
        assert "第二版正文" in fresh
        assert "第一段正文" not in fresh


async def test_expand_message_includes_document_text_and_reason(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.tools.chat_social.expand_message import ExpandMessage

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        doc = await _add_file(db, str(tmp_path), fid=21, name="报告.docx", mime=DOCX_MIME,
                              blob=docx_bytes(["展开可见的文档正文"]))
        broken = await _add_file(db, str(tmp_path), fid=22, name="坏了.docx", mime=DOCX_MIME,
                                 blob=b"bad")
        await _add_group_message(db, 401, GROUP, [doc])
        await _add_group_message(db, 402, GROUP, [broken])
        await db.commit()

        result = await ExpandMessage().execute(
            db, AI_AGENT, GROUP, {"group_id": GROUP, "msg_ids": [401, 402]}, {})

    expanded = result["expanded"]
    assert "展开可见的文档正文" not in expanded["401"], "展开不内联全文"
    assert "索引：Word" in expanded["401"]
    assert "attachment_read(file_id=21)" in expanded["401"]
    assert "无法读取正文" in expanded["402"]


async def test_old_history_attachment_is_still_readable(migrated_db, tmp_path, monkeypatch):
    """历史消息附件不受扫描条数限制：很早的消息附件也能按 file_id 读到。"""
    from app.config import settings
    from app.database import async_session
    from app.tools.file_operations.attachment_read import AttachmentRead

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        old = await _add_file(db, str(tmp_path), fid=31, name="旧文档.txt",
                              mime="text/plain", blob="很早以前的附件正文".encode("utf-8"))
        await _add_group_message(db, 1, GROUP, [old])
        filler = [{"file_id": 999, "path": "x", "name": "x.txt",
                   "size": 1, "mime_type": "text/plain"}]
        await db.execute(text(
            "INSERT INTO messages (id, group_id, sender_type, sender_id, content, attachments) "
            "SELECT g, :g, 'human', :owner, '', CAST(:att AS JSONB) "
            "FROM generate_series(10000, 11100) AS g"
        ), {"g": GROUP, "owner": HUMAN, "att": json.dumps(filler)})
        await db.commit()

        got = await AttachmentRead().execute(db, AI_AGENT, GROUP, {"file_id": 31}, {})
        assert got.get("success"), got
        assert "很早以前的附件正文" in got["content"]


async def test_revoked_message_attachment_is_not_readable(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.tools.file_operations.attachment_read import AttachmentRead

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        revoked = await _add_file(db, str(tmp_path), fid=32, name="撤回.txt",
                                  mime="text/plain", blob="撤回消息附件".encode("utf-8"))
        await db.execute(text(
            "INSERT INTO messages (id, group_id, sender_type, sender_id, content, attachments, revoked_at) "
            "VALUES (9001, :g, 'human', :owner, '', CAST(:att AS JSONB), now())"
        ), {"g": GROUP, "owner": HUMAN, "att": json.dumps([revoked])})
        await db.commit()

        got = await AttachmentRead().execute(db, AI_AGENT, GROUP, {"file_id": 32}, {})
        assert got.get("error")
        assert "不在当前会话" in got["message"]


async def test_file_read_supports_pptx_xlsx_and_pdf(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.content.file_service import (
        ai_read_file, ai_stored_path, ai_write_file, disk_path,
    )
    from _document_fixtures import PDF_MIME, PPTX_MIME, XLSX_MIME, pdf_bytes, pptx_bytes, xlsx_bytes

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    cases = [
        ("汇报.pptx", PPTX_MIME, pptx_bytes(), "第一页正文"),
        ("台账.xlsx", XLSX_MIME, xlsx_bytes(), "备注说明"),
        ("说明.pdf", PDF_MIME, pdf_bytes(), "Hello Page One"),
    ]
    async with async_session() as db:
        await _seed(db)
        for name, mime, blob, expected in cases:
            await ai_write_file(db, AI_AGENT, name, "占位")
            await db.commit()
            write_bytes(disk_path(ai_stored_path(AI_AGENT, name)), blob)
            content = await ai_read_file(db, AI_AGENT, name)
            assert expected in content, name


async def test_file_read_does_not_truncate_large_text(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.content.file_service import ai_write_file
    from app.tools.file_operations.file_read import FileRead

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    body = "\n".join(f"行{i}-" + "字" * 99 for i in range(1, 301))
    async with async_session() as db:
        await _seed(db)
        await ai_write_file(db, AI_AGENT, "大文本.txt", body)
        await db.commit()
        got = await FileRead().execute(db, AI_AGENT, None, {"path": "大文本.txt"}, {})

    assert got.get("success"), got
    assert got["content"] == body
    assert got["truncated"] is False
    assert got["total_lines"] == 300

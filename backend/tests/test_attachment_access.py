"""附件访问服务：外驻按 AI 可见性读取与渲染附件。

覆盖的行为：
- 外驻可以按 file_id 读取 AI 所在群聊与私信里的附件；
- AI 不是成员的群聊附件不可读取；
- 外驻不接受缺少会话上下文的 message_id 与 indexes；
- attachment_render 返回图片附件的原图 data URL；
- execute_tool 在工具上下文中标记 external，file_fetch 对外驻要求 file_ids。
"""
import base64
import json
import os

import pytest
from sqlalchemy import text

from _document_fixtures import DOCX_MIME, docx_bytes, write_bytes

pytestmark = pytest.mark.anyio

AI_AGENT, AI_USER, HUMAN = 49, 120, 1
GROUP, OTHER_GROUP = 5, 6
DM_SESSION = f"{HUMAN}_{AI_USER}"
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII="
)


async def _seed(db):
    from db_reset import clear

    await clear(db, "file_references", "file_metadata", "messages", "dm_messages",
                "dm_sessions", "agent_endpoints", "group_members", "groups", "users", "agents")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(:human, '主人', 'x', 'human'), (:ai, '鲸鱼娘账号', 'x', 'ai'), (7, '路人', 'x', 'human')"
    ), {"human": HUMAN, "ai": AI_USER})
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, discoverable, state) VALUES "
        "(:a, :owner, '鲸鱼娘', :ai_user, true, 'active')"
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
        "VALUES (:id, :path, 'human', :owner, :size, :mime, 'solo')"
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


async def test_external_reader_uses_ai_visibility_for_groups_and_dms(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.tools.file_operations.attachment_read import AttachmentRead

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        doc = await _add_file(db, str(tmp_path), fid=11, name="报告.docx", mime=DOCX_MIME,
                              blob=docx_bytes(["外驻读取的文档正文"]))
        await _add_group_message(db, 201, GROUP, [doc])
        dm_txt = await _add_file(db, str(tmp_path), fid=12, name="私信.txt", mime="text/plain",
                                 blob="私信正文".encode("utf-8"))
        await _add_dm_message(db, 801, [dm_txt])
        other = await _add_file(db, str(tmp_path), fid=13, name="别的群.txt", mime="text/plain",
                                blob=b"other-group-secret")
        await _add_group_message(db, 301, OTHER_GROUP, [other])
        await db.commit()

        tool = AttachmentRead()
        group_result = await tool.execute(db, AI_AGENT, None, {"file_id": 11}, {"external": True})
        assert group_result.get("success"), group_result
        assert "外驻读取的文档正文" in group_result["content"]

        dm_result = await tool.execute(db, AI_AGENT, None, {"file_id": 12}, {"external": True})
        assert dm_result.get("success"), dm_result
        assert dm_result["content"] == "私信正文"

        denied = await tool.execute(db, AI_AGENT, None, {"file_id": 13}, {"external": True})
        assert denied.get("error")
        assert "可访问" in denied["message"]

        by_message = await tool.execute(
            db, AI_AGENT, None, {"message_id": 201, "indexes": [1]}, {"external": True})
        assert by_message.get("error")
        assert "file_id" in by_message["message"]


async def test_external_render_returns_original_image(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.tools.file_operations.attachment_render import AttachmentRender

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        image = await _add_file(db, str(tmp_path), fid=16, name="deyi.png", mime="image/png",
                                blob=PNG_1X1)
        await _add_group_message(db, 202, GROUP, [image])
        await db.commit()

        tool = AttachmentRender()
        got = await tool.execute(db, AI_AGENT, None, {"file_id": 16}, {"external": True})
        assert got.get("success"), got
        assert got["kind"] == "attachment"
        assert got["image_ids"] == ["original"]
        assert got["images"][0]["url"].startswith("data:image/png;base64,")

        rejected = await tool.execute(
            db, AI_AGENT, None, {"file_id": 16, "pages": "1"}, {"external": True})
        assert rejected.get("error")
        assert "原图" in rejected["message"]


async def test_execute_tool_marks_external_context(migrated_db, monkeypatch):
    from app.database import async_session
    from app.services.agent_endpoint import service

    async with async_session() as db:
        await _seed(db)
        endpoint, _ = await service.create_endpoint(db, agent_id=AI_AGENT, name="测试外驻")
        captured = {}

        async def fake_dispatch(db, agent_id, group_id, tool_name, arguments, context, *, call_id=None):
            captured.update(context)
            return {"success": True}

        monkeypatch.setattr(service, "dispatch_tool_call", fake_dispatch)
        result = await service.execute_tool(db, endpoint, "attachment_read", {"file_id": 11})
        assert result == {"success": True}
        assert captured.get("external") is True
        assert captured.get("endpoint_id") == endpoint.id


async def test_file_fetch_external_requires_file_ids(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.tools.file_operations.file_fetch import FileFetch

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed(db)
        txt = await _add_file(db, str(tmp_path), fid=17, name="群文件.txt", mime="text/plain",
                              blob="群文件正文".encode("utf-8"))
        await _add_group_message(db, 203, GROUP, [txt])
        await db.commit()

        tool = FileFetch()
        rejected = await tool.execute(
            db, AI_AGENT, None, {"message_id": 203}, {"external": True})
        assert rejected.get("error")
        assert "file_ids" in rejected["message"]

        fetched = await tool.execute(
            db, AI_AGENT, None, {"file_ids": [17]}, {"external": True})
        assert fetched.get("success"), fetched
        assert fetched["count"] == 1

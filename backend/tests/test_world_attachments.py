"""群视界世界对话的文档附件：上下文内联、历史文件段与世界工具 attachment_read。

钉住：
- 世界对话最新一条带可读附件的消息内联文档正文与 attachment_read 提示；
- 历史消息只保留文件段（文件名与大小），不含文档正文；
- 同批多条带附件消息只内联最新一条正文；
- 世界工具 attachment_read 只能读当前世界当前会话的附件，分页与降级行为同主站。
"""
from __future__ import annotations

import json
import os

import pytest
from sqlalchemy import select, text

from _document_fixtures import DOCX_MIME, docx_bytes, write_bytes

pytestmark = pytest.mark.anyio

USER_ID = 9001


async def _seed_world(db) -> int:
    from app.models.user import User
    from app.models.world import World
    from db_reset import clear

    await clear(db, "world_chat_messages", "file_metadata", "worlds", "users")
    await db.commit()
    db.add(User(id=USER_ID, username="world-doc", password_hash="x", type="human"))
    world = World(name="test-world-doc", owner_id=USER_ID)
    db.add(world)
    await db.commit()
    await db.refresh(world)
    return world.id


async def _add_file(db, tmp_path, *, fid: int, name: str, mime: str, blob: bytes) -> dict:
    rel = f"world-doc/{fid}/{name}"
    write_bytes(os.path.join(str(tmp_path), rel), blob)
    await db.execute(text(
        "INSERT INTO file_metadata (id, path, owner_type, owner_id, size, mime_type, collaboration_mode) "
        "VALUES (:id, :path, 'human', :owner, :size, :mime, 'open')"
    ), {"id": fid, "path": rel, "owner": USER_ID, "size": len(blob), "mime": mime})
    return {"file_id": fid, "path": rel, "name": name, "size": len(blob), "mime_type": mime}


async def _add_world_message(db, world_id: int, *, role: str = "user", content: str = "",
                             attachments=None, session_id: str | None = None) -> int:
    res = await db.execute(text(
        "INSERT INTO world_chat_messages (world_id, session_id, user_id, role, content, attachments) "
        "VALUES (:wid, :sid, :uid, :role, :content, CAST(:att AS JSONB)) RETURNING id"
    ), {
        "wid": world_id, "sid": session_id, "uid": USER_ID if role == "user" else None,
        "role": role, "content": content,
        "att": json.dumps(attachments) if attachments is not None else None,
    })
    return int(res.scalar_one())


async def _prepare(db, world_id: int, items: list):
    from app.repositories.world_repo import SQLAlchemyWorldRepository
    from app.services.world.world_chat_service import _prepare_world_chat

    return await _prepare_world_chat(SQLAlchemyWorldRepository(db), world_id, USER_ID, items)


def _user_messages(messages: list[dict]) -> list[dict]:
    return [m for m in messages if m.get("role") == "user"]


async def test_latest_world_message_inlines_document_text(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.world.world_chat_items import ChatItem

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        world_id = await _seed_world(db)
        att = await _add_file(db, tmp_path, fid=41, name="报告.docx", mime=DOCX_MIME,
                              blob=docx_bytes(["世界对话文档正文"]))
        await db.commit()
        ctx = await _prepare(
            db, world_id, [ChatItem(text="看看这份文档", attachments=(att,))])

    body = _user_messages(ctx["messages"])[-1]
    assert isinstance(body["content"], str)
    assert "- 文件 报告.docx" in body["content"]
    assert "〔file_id=41〕" in body["content"]
    assert "索引：Word" in body["content"]
    assert "摘要：" in body["content"]
    assert "世界对话文档正文" not in body["content"], "文档全文不再内联"
    assert "attachment_read(file_id=41)" in body["content"]
    assert "attachment_render(file_id=41" in body["content"]


async def test_current_world_message_marks_non_document_attachment(migrated_db, tmp_path, monkeypatch):
    """当前消息的不可读附件（如压缩包）也要有文件名段与 file_id，不能只剩文字。"""
    from app.config import settings
    from app.database import async_session
    from app.services.world.world_chat_items import ChatItem

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        world_id = await _seed_world(db)
        att = await _add_file(db, tmp_path, fid=49, name="资料.zip",
                              mime="application/zip", blob=b"PK\x03\x04fake")
        await db.commit()
        ctx = await _prepare(db, world_id, [ChatItem(text="看看压缩包", attachments=(att,))])

    body = _user_messages(ctx["messages"])[-1]
    content = str(body["content"])
    assert "- 文件 资料.zip" in content
    assert "〔file_id=49〕" in content


async def test_history_keeps_file_mark_without_document_text(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.world.world_chat_items import ChatItem

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        world_id = await _seed_world(db)
        att = await _add_file(db, tmp_path, fid=42, name="历史文档.docx", mime=DOCX_MIME,
                              blob=docx_bytes(["历史消息里的文档正文"]))
        mid = await _add_world_message(db, world_id, content="旧消息里的文档", attachments=[att])
        await db.commit()
        ctx = await _prepare(db, world_id, [ChatItem(text="继续聊")])

    history = [m for m in _user_messages(ctx["messages"])
               if "旧消息里的文档" in str(m.get("content"))]
    assert history, "历史消息应进入上下文"
    content = str(history[0]["content"])
    assert f"〔msg_id={mid}〕" in content
    assert "- 文件 历史文档.docx" in content
    assert "〔file_id=42〕" in content
    assert "索引：Word" in content and "摘要：" in content
    assert "attachment_read(file_id=42)" in content
    assert "历史消息里的文档正文" not in content


async def test_batch_only_latest_readable_attachment_gets_inline_text(
    migrated_db, tmp_path, monkeypatch,
):
    from app.config import settings
    from app.database import async_session
    from app.services.world.world_chat_items import ChatItem

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        world_id = await _seed_world(db)
        first = await _add_file(db, tmp_path, fid=43, name="第一份.docx", mime=DOCX_MIME,
                                blob=docx_bytes(["第一份文档正文"]))
        second = await _add_file(db, tmp_path, fid=44, name="第二份.docx", mime=DOCX_MIME,
                                 blob=docx_bytes(["第二份文档正文"]))
        await db.commit()
        ctx = await _prepare(db, world_id, [
            ChatItem(text="先看第一份", attachments=(first,)),
            ChatItem(text="再看第二份", attachments=(second,)),
        ])

    users = _user_messages(ctx["messages"])
    first_content = str(users[-2]["content"])
    second_content = str(users[-1]["content"])
    assert "第一份文档正文" not in first_content and "第二份文档正文" not in second_content
    assert "第一份.docx" in first_content and "attachment_read(file_id=43)" in first_content
    assert "第二份.docx" in second_content and "attachment_read(file_id=44)" in second_content


async def test_world_attachment_read_scopes_to_current_session_and_paginates(
    migrated_db, tmp_path, monkeypatch,
):
    from app.config import settings
    from app.database import async_session
    from app.models.world import World
    from app.repositories.world_repo import SQLAlchemyWorldRepository
    from app.tools.world.attachment_read import AttachmentRead
    from app.tools.world.base import WorldToolContext

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        world_id = await _seed_world(db)
        doc = await _add_file(db, tmp_path, fid=45, name="报告.docx", mime=DOCX_MIME,
                              blob=docx_bytes(["世界工具读到的正文"]))
        txt = await _add_file(
            db, tmp_path, fid=46, name="笔记.txt", mime="text/plain",
            blob=("\n".join(f"第{i}行" for i in range(1, 8))).encode("utf-8"),
        )
        other = await _add_file(db, tmp_path, fid=47, name="别的会话.txt", mime="text/plain",
                                blob="别的会话的正文".encode("utf-8"))
        await _add_world_message(db, world_id, content="默认会话文档", attachments=[doc])
        await _add_world_message(db, world_id, content="别的会话", attachments=[other],
                                 session_id="other-session")
        msg_id = await _add_world_message(db, world_id, content="多附件", attachments=[doc, txt])
        await db.commit()
        world = (await db.execute(select(World).where(World.id == world_id))).scalar_one()

        def ctx(args, session_id=None):
            return WorldToolContext(
                world_repo=SQLAlchemyWorldRepository(db), world=world,
                arguments=json.dumps(args), args=args,
                turn_state={"session_id": session_id},
            )

        tool = AttachmentRead()
        got = await tool.execute(ctx({"file_id": 45}))
        assert got.get("success"), got
        assert "世界工具读到的正文" in got["content"]

        denied = await tool.execute(ctx({"file_id": 47}))
        assert not denied.get("success")
        assert "不在当前世界会话" in denied["error"]

        other_ok = await tool.execute(ctx({"file_id": 47}, session_id="other-session"))
        assert other_ok.get("success"), other_ok
        assert "别的会话的正文" in other_ok["content"]

        page = await tool.execute(ctx({"file_id": 46, "start_line": 2, "end_line": 3}))
        assert page.get("success"), page
        assert page["content"] == "第2行\n第3行"
        assert page["total_lines"] == 7
        assert "start_line=4" in page["note"]

        by_msg = await tool.execute(ctx({"message_id": msg_id, "indexes": [2]}))
        assert by_msg.get("success"), by_msg
        assert by_msg["content"].startswith("第1行")

        bad = await tool.execute(ctx({"file_id": 999}))
        assert not bad.get("success")

        no_turn = WorldToolContext(
            world_repo=SQLAlchemyWorldRepository(db), world=world,
            arguments=json.dumps({"file_id": 45}), args={"file_id": 45}, turn_state=None,
        )
        denied_no_turn = await tool.execute(no_turn)
        assert not denied_no_turn.get("success")
        assert "仅在世界对话轮次中可用" in denied_no_turn["error"]


async def test_world_attachment_read_failed_document_gives_reason(
    migrated_db, tmp_path, monkeypatch,
):
    from app.config import settings
    from app.database import async_session
    from app.models.world import World
    from app.repositories.world_repo import SQLAlchemyWorldRepository
    from app.tools.world.attachment_read import AttachmentRead
    from app.tools.world.base import WorldToolContext

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        world_id = await _seed_world(db)
        bad = await _add_file(db, tmp_path, fid=48, name="坏文档.docx", mime=DOCX_MIME,
                              blob=b"not a docx")
        await _add_world_message(db, world_id, content="坏文档", attachments=[bad])
        await db.commit()
        world = (await db.execute(select(World).where(World.id == world_id))).scalar_one()
        args = {"file_id": 48}
        ctx = WorldToolContext(
            world_repo=SQLAlchemyWorldRepository(db), world=world,
            arguments=json.dumps(args), args=args, turn_state={"session_id": None},
        )
        got = await AttachmentRead().execute(ctx)

    assert not got.get("success")
    assert "无法读取正文" in got["error"]


def test_world_attachment_read_is_a_safe_tool():
    from app.services.world.world_ai_mode import action_of

    assert action_of("attachment_read") is None


async def test_world_get_group_messages_include_ids_and_attachments(migrated_db):
    from app.database import async_session
    from app.models.world import World
    from app.repositories.world_repo import SQLAlchemyWorldRepository
    from app.tools.world.base import WorldToolContext
    from app.tools.world.get_group_messages import GetGroupMessagesTool
    from db_reset import clear

    async with async_session() as db:
        await clear(db, "messages", "groups", "group_members", "users", "worlds")
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type) VALUES (9010, '群主', 'x', 'human')"
        ))
        await db.execute(text(
            "INSERT INTO groups (id, name, owner_type, owner_id, avatar_mode, include_ai_in_avatar) "
            "VALUES (77, '世界群', 'human', 9010, 'default', true)"
        ))
        attachments = [{
            "file_id": 61, "path": "x/报告.docx", "name": "报告.docx",
            "size": 123, "mime_type": DOCX_MIME,
        }]
        await db.execute(text(
            "INSERT INTO messages (id, group_id, sender_type, sender_id, content, attachments) "
            "VALUES (701, 77, 'human', 9010, '看附件', CAST(:att AS JSONB))"
        ), {"att": json.dumps(attachments)})
        await db.commit()
        world = World(name="w", owner_id=9010)
        ctx = WorldToolContext(
            world_repo=SQLAlchemyWorldRepository(db), world=world,
            arguments="", args={"group_id": 77, "limit": 10}, turn_state={},
        )
        result = await GetGroupMessagesTool().execute(ctx)

    assert result["success"], result
    message = result["messages"][0]
    assert message["id"] == 701 and message["msg_id"] == 701
    item = message["attachments"][0]
    assert item["index"] == 1
    assert item["file_id"] == 61
    assert item["name"] == "报告.docx"
    assert item["size"] == 123
    assert item["mime_type"] == DOCX_MIME

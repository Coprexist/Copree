"""群聊上下文里的文档附件（走 build_messages 真路径）。

钉住三件事：
- 群聊关闭图片注入开关后，文档正文仍然内联（视觉开关只管图片）；
- 同一轮多条带附件消息，只有最新一条带可读附件的消息内联正文；
- 较早的附件消息只有文件段，不含正文。
"""
import base64
import hashlib
import json
import os

import pytest
from docx import Document
from sqlalchemy import select, text

pytestmark = pytest.mark.anyio

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


async def _seed(db):
    from db_reset import clear

    await clear(db, "pending_messages", "messages", "group_members", "groups",
                "file_metadata", "agents", "users")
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


def _docx_blob(paragraph: str) -> bytes:
    doc = Document()
    doc.add_paragraph(paragraph)
    path = os.path.join(os.environ["DATA_DIR"], "test-docx-fixture.docx")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc.save(path)
    with open(path, "rb") as f:
        return f.read()


async def _add_file(db, *, rel: str, name: str, mime: str, blob: bytes) -> int:
    from app.config import settings

    physical = os.path.join(settings.data_dir, rel)
    os.makedirs(os.path.dirname(physical), exist_ok=True)
    with open(physical, "wb") as f:
        f.write(blob)
    res = await db.execute(text(
        "INSERT INTO file_metadata "
        "(path, owner_type, owner_id, size, mime_type, content_hash, collaboration_mode) "
        "VALUES (:path, 'human', 1, :size, :mime, :hash, 'open') RETURNING id"
    ), {
        "path": rel, "size": len(blob), "mime": mime,
        "hash": hashlib.sha256(blob).hexdigest(),
    })
    return int(res.scalar_one())


async def _add_message(db, mid: int, *, content: str, attachments) -> None:
    await db.execute(text(
        "INSERT INTO messages (id, group_id, sender_type, sender_id, content, attachments) "
        "VALUES (:mid, 59, 'human', 1, :content, CAST(:att AS JSONB))"
    ), {"mid": mid, "content": content, "att": json.dumps(attachments)})


async def _build(db, *, disable_images: bool):
    from app.ai.llm import build_messages
    from app.models.agent import Agent
    from app.models.context_config import ContextConfig

    agent = (await db.execute(select(Agent).where(Agent.id == 1))).scalar_one()
    cfg = ContextConfig()
    cfg.image_injection.enabled = not disable_images
    return await build_messages(db, agent, 59, context_config=cfg)


async def test_document_inlined_when_image_injection_disabled(migrated_db):
    from app.database import async_session

    async with async_session() as db:
        await _seed(db)
        rel = "users/1/chat/群文档.docx"
        blob = _docx_blob("关闭视觉也能读到的正文")
        fid = await _add_file(db, rel=rel, name="群文档.docx", mime=DOCX_MIME, blob=blob)
        png_rel = "users/1/chat/群图.png"
        png_id = await _add_file(db, rel=png_rel, name="群图.png", mime="image/png", blob=PNG_1PX)
        atts = [
            {"file_id": png_id, "path": png_rel, "name": "群图.png",
             "size": len(PNG_1PX), "mime_type": "image/png"},
            {"file_id": fid, "path": rel, "name": "群文档.docx",
             "size": len(blob), "mime_type": DOCX_MIME},
        ]
        await _add_message(db, 3, content="看看图和文档", attachments=atts)
        await db.commit()
        messages = await _build(db, disable_images=True)

    joined = "\n".join(str(m.get("content")) for m in messages)
    assert "关闭视觉也能读到的正文" in joined
    assert f"attachment_read(file_id={fid}" in joined
    assert all(isinstance(m.get("content"), str) for m in messages), "关闭视觉后不注入图片 parts"


async def test_only_latest_attachment_message_inlines_text(migrated_db):
    from app.database import async_session

    async with async_session() as db:
        await _seed(db)
        rel1 = "users/1/chat/第一份.docx"
        blob1 = _docx_blob("第一份文档的正文")
        fid1 = await _add_file(db, rel=rel1, name="第一份.docx", mime=DOCX_MIME, blob=blob1)
        rel2 = "users/1/chat/第二份.docx"
        blob2 = _docx_blob("第二份文档的正文")
        fid2 = await _add_file(db, rel=rel2, name="第二份.docx", mime=DOCX_MIME, blob=blob2)
        await _add_message(db, 3, content="先看第一份", attachments=[{
            "file_id": fid1, "path": rel1, "name": "第一份.docx",
            "size": len(blob1), "mime_type": DOCX_MIME,
        }])
        await _add_message(db, 4, content="再看第二份", attachments=[{
            "file_id": fid2, "path": rel2, "name": "第二份.docx",
            "size": len(blob2), "mime_type": DOCX_MIME,
        }])
        await db.commit()
        messages = await _build(db, disable_images=False)

    joined = "\n".join(str(m.get("content")) for m in messages)
    assert "第二份文档的正文" in joined, "最新一条带文档的消息要内联正文"
    assert "第一份文档的正文" not in joined, "本轮较早的附件消息只留段，不重复内联正文"
    assert "第一份.docx" in joined, "较早那条仍要有文件名段"

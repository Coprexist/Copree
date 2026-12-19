"""页面截图与内嵌图片：页码选择、渲染、缓存、工具边界与世界会话范围。

钉住的边界：
- 页码与图片 id 解析拒绝越界、非法与超过 4 张的请求；
- PDF 页图与内嵌图片可直接渲染/提取；Office 页图经 LibreOffice 组件导出 PDF；
- 组件缺失或转换失败返回可读原因；
- Office 导出的 PDF 按源文件标识缓存，源文件变化后重新转换；
- 主站与世界 attachment_render 只在当前会话可见消息里查找附件。
"""
from __future__ import annotations

import json
import os

import pytest
from sqlalchemy import select, text

from _document_fixtures import (
    DOCX_MIME,
    PDF_MIME,
    PPTX_MIME,
    XLSX_MIME,
    docx_with_image_bytes,
    pdf_bytes,
    pdf_with_image_bytes,
    pptx_with_image_bytes,
    write_bytes,
    xlsx_with_image_chart_bytes,
)

pytestmark = pytest.mark.anyio


def _att(tmp_path, fid: int, name: str, mime: str, blob: bytes) -> dict:
    rel = f"att/{fid}/{name}"
    write_bytes(os.path.join(str(tmp_path), rel), blob)
    return {"file_id": fid, "path": rel, "name": name, "size": len(blob), "mime_type": mime}


def test_page_selection_parsing():
    from app.services.content.document_render import (
        DocumentRenderError, parse_page_selection,
    )

    assert parse_page_selection("1-3,5", 10) == [1, 2, 3, 5]
    assert parse_page_selection([2, "1-2", 2], 10) == [1, 2]
    with pytest.raises(DocumentRenderError, match="从 1 起"):
        parse_page_selection(0)
    with pytest.raises(DocumentRenderError, match="超出范围"):
        parse_page_selection("1,9", 2)
    with pytest.raises(DocumentRenderError, match="区间无效"):
        parse_page_selection("5-2")
    with pytest.raises(DocumentRenderError, match="不能为空"):
        parse_page_selection("")
    with pytest.raises(DocumentRenderError, match="页码无效"):
        parse_page_selection("abc")


def test_image_selection_parsing():
    from app.services.content.document_render import (
        DocumentRenderError, parse_image_selection,
    )

    assert parse_image_selection("img_1, img_2", ["img_1", "img_2"]) == ["img_1", "img_2"]
    assert parse_image_selection(["img_1", "img_1"], ["img_1"]) == ["img_1"]
    with pytest.raises(DocumentRenderError, match="不存在"):
        parse_image_selection(["img_9"], ["img_1"])
    with pytest.raises(DocumentRenderError, match="不能为空"):
        parse_image_selection([], ["img_1"])


async def test_pdf_render_pages_and_info(tmp_path):
    from app.services.content.document_render import attachment_render_payload

    att = _att(tmp_path, 1, "说明.pdf", PDF_MIME, pdf_with_image_bytes())
    info = await attachment_render_payload(None, att, data_dir=str(tmp_path))
    assert info["kind"] == "info"
    assert info["page_count"] == 2
    assert info["image_ids"] == ["img_1"]
    assert "images" not in info
    assert info["image_list"][0]["id"] == "img_1"

    rendered = await attachment_render_payload(
        None, att, pages="1,2", data_dir=str(tmp_path),
    )
    assert rendered["kind"] == "pages"
    assert rendered["image_ids"] == ["page_1", "page_2"]
    assert len(rendered["images"]) == 2
    for item in rendered["images"]:
        assert item["url"].startswith("data:image/png;base64,")
        assert item["id"] in ("page_1", "page_2")
        assert item["id"] in item["label"]


async def test_embedded_images_extract_for_all_formats(tmp_path):
    from app.services.content.document_render import attachment_render_payload

    cases = [
        (2, "报告.docx", DOCX_MIME, docx_with_image_bytes()),
        (3, "汇报.pptx", PPTX_MIME, pptx_with_image_bytes()),
        (4, "台账.xlsx", XLSX_MIME, xlsx_with_image_chart_bytes()),
        (5, "说明.pdf", PDF_MIME, pdf_with_image_bytes()),
    ]
    for fid, name, mime, blob in cases:
        att = _att(tmp_path, fid, name, mime, blob)
        result = await attachment_render_payload(
            None, att, images=["img_1"], data_dir=str(tmp_path),
        )
        assert result["kind"] == "images"
        assert result["image_ids"] == ["img_1"]
        assert result["images"][0]["url"].startswith("data:image/")
        assert "img_1" in result["images"][0]["label"], name


async def test_render_rejects_unknown_image_and_more_than_four(tmp_path):
    from app.services.content.document_render import (
        DocumentRenderError, attachment_render_payload,
    )

    att = _att(tmp_path, 6, "说明.pdf", PDF_MIME, pdf_with_image_bytes())
    with pytest.raises(DocumentRenderError, match="不存在"):
        await attachment_render_payload(
            None, att, images=["img_9"], data_dir=str(tmp_path),
        )
    with pytest.raises(DocumentRenderError, match="最多"):
        await attachment_render_payload(
            None, att, pages="1-5", data_dir=str(tmp_path),
        )
    with pytest.raises(DocumentRenderError, match="只能指定一种"):
        await attachment_render_payload(
            None, att, pages="1", images=["img_1"], data_dir=str(tmp_path),
        )


async def test_office_pages_use_component_and_cache(tmp_path, monkeypatch):
    from app.services.content import office_engine
    from app.services.content.document_render import (
        attachment_render_payload, clear_render_cache,
    )

    calls: list[str] = []

    async def fake_convert(src, *, target, **kwargs):
        calls.append(target)
        return pdf_bytes(pages=("Converted Page One", "Converted Page Two"))

    monkeypatch.setattr(office_engine, "convert_document", fake_convert)
    att = _att(tmp_path, 7, "报告.docx", DOCX_MIME, docx_with_image_bytes())

    first = await attachment_render_payload(
        None, att, pages="1", data_dir=str(tmp_path),
    )
    assert first["page_count"] == 2
    assert first["image_ids"] == ["page_1"]
    second = await attachment_render_payload(
        None, att, pages="2", data_dir=str(tmp_path),
    )
    assert second["image_ids"] == ["page_2"]
    assert calls == ["pdf"], "第二次命中导出的 PDF 缓存"

    # 源文件变化后缓存失效（内容换一份合法 docx，大小与 mtime 都会变化）
    from _document_fixtures import docx_bytes

    path = os.path.join(str(tmp_path), att["path"])
    calls.clear()
    write_bytes(path, docx_bytes(["变更后的文档"]))
    await attachment_render_payload(None, att, pages="1", data_dir=str(tmp_path))
    assert calls == ["pdf"]

    # 主动清理缓存后重新转换
    from app.services.content.document_render import RENDER_CACHE_VERSION  # noqa: F401
    clear_render_cache(7, data_dir=str(tmp_path))
    calls.clear()
    await attachment_render_payload(None, att, pages="1", data_dir=str(tmp_path))
    assert calls == ["pdf"]


async def test_missing_component_reports_readable_error(tmp_path, monkeypatch):
    from app.services.content import office_engine
    from app.services.content.document_render import (
        DocumentRenderError, attachment_render_payload,
    )

    async def failing_convert(src, *, target, **kwargs):
        raise office_engine.OfficeEngineError(
            "未安装文档处理组件（LibreOffice）；管理员可在「设置 → 文档处理」安装。"
        )

    monkeypatch.setattr(office_engine, "convert_document", failing_convert)
    att = _att(tmp_path, 8, "报告.docx", DOCX_MIME, docx_with_image_bytes())
    with pytest.raises(DocumentRenderError, match="文档处理组件"):
        await attachment_render_payload(
            None, att, pages="1", data_dir=str(tmp_path),
        )


# ═══════════════════════════════════════════════════════════════
# 工具与会话边界
# ═══════════════════════════════════════════════════════════════

AI_AGENT, AI_USER, HUMAN = 49, 120, 1
GROUP, OTHER_GROUP = 5, 6


async def _seed_group(db):
    from db_reset import clear

    await clear(db, "file_references", "file_metadata", "messages",
                "group_members", "groups", "users", "agents")
    await db.execute(text(
        "INSERT INTO users (id, username, password_hash, type) VALUES "
        "(:human, '主人', 'x', 'human'), (:ai, '鲸鱼娘账号', 'x', 'ai')"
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
    await db.commit()


async def test_main_attachment_render_tool_scopes_to_conversation(
    migrated_db, tmp_path, monkeypatch,
):
    from app.config import settings
    from app.database import async_session
    from app.tools.file_operations.attachment_render import AttachmentRender

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await _seed_group(db)
        att = _att(tmp_path, 21, "说明.pdf", PDF_MIME, pdf_with_image_bytes())
        rel = att["path"]
        await db.execute(text(
            "INSERT INTO file_metadata (id, path, owner_type, owner_id, size, mime_type, collaboration_mode) "
            "VALUES (21, :path, 'human', :owner, :size, 'application/pdf', 'open')"
        ), {"path": rel, "owner": HUMAN, "size": att["size"]})
        await db.execute(text(
            "INSERT INTO messages (id, group_id, sender_type, sender_id, content, attachments) "
            "VALUES (501, :g, 'human', :owner, '看附件', CAST(:att AS JSONB))"
        ), {"g": GROUP, "owner": HUMAN, "att": json.dumps([att])})
        await db.commit()

        result = await AttachmentRender().execute(
            db, AI_AGENT, GROUP, {"file_id": 21, "pages": "1"}, {},
        )
        assert result["success"]
        assert result["image_ids"] == ["page_1"]
        assert result["images"][0]["url"].startswith("data:image/png;base64,")

        # 从另一个群调用：附件不在那个会话里
        denied = await AttachmentRender().execute(
            db, AI_AGENT, OTHER_GROUP, {"file_id": 21, "pages": "1"}, {},
        )
        assert denied.get("error") is True
        assert "找不到这个附件" in denied["message"]

        info = await AttachmentRender().execute(
            db, AI_AGENT, GROUP, {"file_id": 21}, {},
        )
        assert info["success"] and info["kind"] == "info"
        assert info["page_count"] == 2


async def test_world_attachment_render_tool_and_registration(migrated_db, tmp_path, monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.models.user import User
    from app.models.world import World
    from app.repositories.world_repo import SQLAlchemyWorldRepository
    from app.tools.world.attachment_render import AttachmentRender
    from app.tools.world.base import WorldToolContext
    from db_reset import clear

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    async with async_session() as db:
        await clear(db, "world_chat_messages", "file_metadata", "worlds", "users")
        await db.commit()
        db.add(User(id=9001, username="world-render", password_hash="x", type="human"))
        world = World(name="test-world-render", owner_id=9001)
        db.add(world)
        await db.commit()
        await db.refresh(world)
        att = _att(tmp_path, 31, "说明.pdf", PDF_MIME, pdf_with_image_bytes())
        await db.execute(text(
            "INSERT INTO file_metadata (id, path, owner_type, owner_id, size, mime_type, collaboration_mode) "
            "VALUES (31, :path, 'human', 9001, :size, 'application/pdf', 'open')"
        ), {"path": att["path"], "size": att["size"]})
        await db.execute(text(
            "INSERT INTO world_chat_messages (world_id, user_id, role, content, attachments) "
            "VALUES (:wid, 9001, 'user', '看附件', CAST(:att AS JSONB))"
        ), {"wid": world.id, "att": json.dumps([att])})
        await db.commit()
        ctx = WorldToolContext(
            world_repo=SQLAlchemyWorldRepository(db), world=world,
            arguments="", args={"file_id": 31, "images": ["img_1"]},
            turn_state={"session_id": None},
        )
        result = await AttachmentRender().execute(ctx)
        assert result["success"], result
        assert result["image_ids"] == ["img_1"]
        assert result["images"][0]["url"].startswith("data:image/")

    from app.services.world.world_ai_mode import SAFE_TOOLS
    from app.tools.world import WORLD_TOOLS
    names = {t["function"]["name"] for t in WORLD_TOOLS}
    assert "attachment_render" in names
    assert "attachment_render" in SAFE_TOOLS


async def test_world_tool_images_are_deferred_and_stripped_from_tool_json(monkeypatch):
    """世界工具图片在整批工具消息之后注入；工具消息 JSON 不带图片字节。"""
    from app.services.world import world_chat_service as svc
    from app.services.world import world_ai_mode

    async def fake_gate(*args, **kwargs):
        return True, True, None

    async def fake_execute(repo, world, name, arguments, turn_state, on_progress=None, approved=False):
        return {
            "success": True,
            "name": "说明.pdf",
            "image_ids": ["page_1"],
            "images": [{"id": "page_1", "url": "data:image/png;base64,AAAA", "label": "第 1 页"}],
            "note": "已返回 1 张页面截图",
        }

    class _Result:
        def scalar_one_or_none(self):
            return None

    class _Repo:
        session = None

        async def execute(self, *args, **kwargs):
            return _Result()

        def add(self, obj):
            pass

        async def commit(self):
            pass

    monkeypatch.setattr(svc, "gate_tool_call", fake_gate)
    monkeypatch.setattr(
        "app.tools.world.execute_world_tool", fake_execute,
    )
    messages: list = []
    pending: list = []
    turn_state = {"tools_done": []}
    acc = {"id": "call_1", "name": "attachment_render", "arguments": "{}"}
    lines = []
    async for line in svc._run_one_tool_call(
        _Repo(), object(), 1, None, acc, turn_state, messages,
        tool_images=pending,
    ):
        lines.append(line)
    assert len(pending) == 1
    tool_msg = next(m for m in messages if m.get("role") == "tool")
    assert "images" not in json.loads(tool_msg["content"])
    assert "base64" not in tool_msg["content"]
    assert not any(m.get("role") == "user" for m in messages), "图片尚未注入"

    added = svc._inject_world_tool_images(messages, pending)
    assert added == 1
    user_msg = messages[-2]
    assert user_msg["role"] == "user"
    assert isinstance(user_msg["content"], list)
    assert user_msg["content"][1]["type"] == "image_url"
    assert "第 1 页" in user_msg["content"][0]["text"]
    assert messages[-1]["role"] == "system"


async def test_world_vision_fallback_strips_images_and_retries(monkeypatch):
    from app.services.world import world_chat_service as svc

    calls = {"n": 0}

    async def fake_stream(world_id, turn_id, round_no, model, thinking, api_base,
                          api_key, messages, tools, cfg, out=None):
        calls["n"] += 1
        if calls["n"] == 1:
            yield "data: [ERROR]400: image_url is not supported by this model\n\n"
            out.clear()
            out.update({"content": "", "tool_calls": None})
            return
        assert not any(isinstance(m.get("content"), list) for m in messages)
        out.clear()
        out.update({"content": "文字说明", "tool_calls": None})
        yield "data: 文字说明\n\n"

    monkeypatch.setattr(svc, "_stream_llm_once", fake_stream)
    messages = [{
        "role": "user",
        "content": [
            {"type": "text", "text": "看"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA"}},
        ],
    }]
    out: dict = {}
    events = [
        event async for event in svc._stream_llm_with_vision_fallback(
            1, "t", 1, "m", False, "http://x", None, messages, [], {}, out,
        )
    ]
    assert calls["n"] == 2
    assert out["content"] == "文字说明"
    assert any("不支持查看图片" in str(m.get("content")) for m in messages)
    assert any("文字说明" in e for e in events)

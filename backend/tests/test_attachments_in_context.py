"""附件在上下文里的呈现：一条消息发了个文件，AI 得知道；文本附件还得读得到内容。

起因：主站账号在群里直接带 txt 发消息，附件落在 messages.attachments 里，
而群聊的渲染（gm_message_entry）只读 content —— AI 那一轮收到的条目里连文件名都没有。
私信侧一直有这一步，群聊漏了。
"""
import json
import os
import tempfile
from datetime import datetime

from app.utils.multimodal import attachment_segments, text_attachment_blocks
from app.utils.pure.message_block import render_segments
from _document_fixtures import (
    DOCX_MIME,
    PDF_MIME,
    PNG_1PX,
    PPTX_MIME,
    XLSX_MIME,
    pdf_bytes,
    pptx_bytes,
    write_docx,
    xlsx_bytes,
)

TXT = {"name": "幻想小说创作自测试卷.txt", "path": "attachments/幻想小说创作自测试卷.txt",
       "size": 13943, "mime_type": "text/plain", "file_id": 167}
PNG = {"name": "shot.png", "path": "attachments/shot.png", "size": 2048, "mime_type": "image/png"}
CARD = {"type": "group_invitation", "invitation_id": 7, "group_name": "书友会"}


class _Msg:
    def __init__(self, content: str, attachments, *, revoked_at=None, mid=4181):
        self.id = mid
        self.content = content
        self.attachments = attachments
        self.revoked_at = revoked_at
        self.sender_type = "user"
        self.sender_id = 1
        self.sender_name = "ShuAICFR"
        self.created_at = datetime(2026, 11, 1, 14, 56)


def _write(data_dir: str, rel: str, body: str) -> None:
    path = os.path.join(data_dir, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)


def test_segments_name_the_file_and_its_size():
    assert render_segments(attachment_segments([TXT])) == [
        "- 文件 幻想小说创作自测试卷.txt（13.6 KB）〔file_id=167〕"]
    # 多附件时每段带号：号就是 file_fetch(indexes=[N]) 要的那个，必须按附件在消息里的
    # 位置数——一边跳了卡片、另一边没跳，号就会错位一格。
    # PNG 这份快照没有 file_id（老数据）：那段就不写尾巴，不能凭空造一个
    assert render_segments(attachment_segments([TXT, PNG])) == [
        "- 文件 1 幻想小说创作自测试卷.txt（13.6 KB）〔file_id=167〕", "- 图片 2"]
    assert attachment_segments([CARD]) == [], "邀请卡片不是文件"
    assert attachment_segments(None) == []


def test_shape_lives_in_the_structure_not_in_the_text():
    """形态由段说，正文写什么都不影响它。

    以前正文里带了 [图片]（通道入站的占位）就把标记省掉——那是内容层反过来压制结构层，
    也正是"AI 自己打一句 [图片] 就伪造出形态"的另一面。现在两层各说各的：
    正文说"他说了什么"，段说"这条带了什么、第几个"。
    """
    assert render_segments(attachment_segments([PNG])) == ["- 图片"]
    assert render_segments(attachment_segments([TXT, PNG])) == [
        "- 文件 1 幻想小说创作自测试卷.txt（13.6 KB）〔file_id=167〕",
        "- 图片 2"], "号按消息里的位置数"


def test_group_entry_carries_attachments():
    from app.chat.gm import gm_message_entry

    text = gm_message_entry(_Msg("我帮你发过来。", [TXT]), agent_name="鲸鱼娘", agent_user_id=120)["content"]

    assert "- 文件 幻想小说创作自测试卷.txt（13.6 KB）" in text
    assert "我帮你发过来。" in text


def test_dm_entry_carries_attachments_in_the_same_way():
    from app.chat.dm import dm_message_entry

    msg = _Msg("", [TXT])
    msg.attachments = json.dumps([TXT])      # 私信的 attachments 是 Text 列（JSON 字符串）

    text = dm_message_entry(msg, agent_name="鲸鱼娘", agent_user_id=120)["content"]

    assert "- 文件 幻想小说创作自测试卷.txt（13.6 KB）" in text


def test_revoked_message_drops_the_marks_too():
    from app.chat.gm import gm_message_entry

    text = gm_message_entry(_Msg("我帮你发过来。", [TXT], revoked_at=datetime(2026, 11, 1, 15, 0)),
                            agent_name="鲸鱼娘", agent_user_id=120)["content"]

    assert "幻想小说创作自测试卷" not in text, "撤回的连附件名都不提"


def test_text_attachment_content_is_inlined_and_clipped():
    body = "第一行\n" + "字" * 4000
    with tempfile.TemporaryDirectory() as data_dir:
        _write(data_dir, TXT["path"], body)

        block = text_attachment_blocks([TXT], data_dir)

    assert block.startswith("[文件内容] 幻想小说创作自测试卷.txt")
    assert f"全文 {len(body)} 字" in block, block[:80]
    assert "第一行" in block
    assert "后面还有" in block
    assert len(block) < 4000, "超长内容被裁剪，不会整份塞进上下文"


def test_binary_and_missing_attachments_are_skipped():
    with tempfile.TemporaryDirectory() as data_dir:
        block = text_attachment_blocks([PNG, dict(TXT, path="attachments/不存在.txt")], data_dir)

    assert block == ""


def test_oversized_text_attachment_is_not_inlined():
    with tempfile.TemporaryDirectory() as data_dir:
        _write(data_dir, TXT["path"], "x" * (70 * 1024))

        block = text_attachment_blocks([TXT], data_dir)

    assert "太大没有内联" in block
    assert "x" * 100 not in block


async def test_attach_attachments_leaves_text_to_ledger():
    from app.ai.llm import _attach_attachments_to_message

    with tempfile.TemporaryDirectory() as data_dir:
        _write(data_dir, TXT["path"], "题目一：写一个开头。")
        messages = [{"role": "system", "content": "在群聊「测试」中："},
                    {"role": "user", "content": "我帮你发过来。"}]

        injected = await _attach_attachments_to_message(
            None, messages, 1, _Msg("我帮你发过来。", [TXT]), data_dir)

    assert injected == 0, "没有图片"
    assert messages[1]["content"] == "我帮你发过来。", "附件正文由账本条目带入，不再临时追加"


async def test_picture_followed_by_a_text_message_still_reaches_the_ai():
    """先发图、再补一句"收到了吗"：图仍要进本轮上下文。"""
    from app.ai.llm import _turn_image_messages

    class _Row:
        def __init__(self, attachments):
            self.attachments = attachments

    class _Db:
        def __init__(self, rows):
            self.rows = rows
            self.asked: list = []

        async def get(self, model, pk):
            self.asked.append(pk)
            return self.rows.get(pk)

    rows = {100: _Row([PNG]), 101: _Row(None)}
    slots = [(3, {"actor": "user", "ref": "100"}), (4, {"actor": "user", "ref": "101"})]

    db = _Db(rows)
    found = await _turn_image_messages(db, slots, object, 4, rows[101])
    assert found == [(3, rows[100])], found

    db2 = _Db(rows)
    found2 = await _turn_image_messages(db2, slots, object, 4, rows[100])
    assert found2 == [(3, rows[100]), (4, rows[100])], found2
    assert db2.asked == [100, 101], db2.asked


# ── 文档附件：索引摘要、读取提示与降级原因 ─────────────────────────────────

DOCX = {
    "file_id": 77, "name": "报告.docx", "path": "attachments/报告.docx",
    "size": 1234, "mime_type": DOCX_MIME,
}


def _write_bytes(data_dir: str, rel: str, blob: bytes) -> None:
    path = os.path.join(data_dir, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(blob)


async def test_document_detail_has_index_summary_and_read_hint():
    from app.services.content.attachment_detail import attachment_details

    with tempfile.TemporaryDirectory() as data_dir:
        write_docx(os.path.join(data_dir, DOCX["path"]), ["文档正文第一行。", "字" * 4000])
        details = await attachment_details(None, [[DOCX]], data_dir=data_dir)

    detail = details[77]
    assert "索引：Word" in detail
    assert "摘要：" in detail
    assert "附件正文第一行" not in detail, "不再内联全文正文"
    assert "attachment_read(file_id=77)" in detail
    assert "attachment_render(file_id=77" in detail
    assert len(detail) <= 1500


async def test_short_document_detail_names_readers():
    from app.services.content.attachment_detail import attachment_details

    with tempfile.TemporaryDirectory() as data_dir:
        write_docx(os.path.join(data_dir, DOCX["path"]), ["短文档正文"])
        details = await attachment_details(None, [[DOCX]], data_dir=data_dir)

    detail = details[77]
    assert "索引：Word" in detail
    assert "attachment_read(file_id=77)" in detail


async def test_legacy_document_detail_reports_component_requirement(monkeypatch):
    from app.services.content import office_engine
    from app.services.content.attachment_detail import attachment_details
    from app.services.content.office_engine import OfficeEngine

    monkeypatch.setattr(
        office_engine, "detect_office_engine",
        lambda **kwargs: OfficeEngine(installed=False, source="missing"),
    )
    legacy = {**DOCX, "file_id": 78, "name": "旧报告.doc", "path": "attachments/旧报告.doc"}
    with tempfile.TemporaryDirectory() as data_dir:
        _write_bytes(data_dir, legacy["path"], b"\xd0\xcf\x11\xe0legacy")
        details = await attachment_details(None, [[legacy]], data_dir=data_dir)

    detail = details[78]
    assert "无法读取正文" in detail
    assert "文档处理组件" in detail


async def test_corrupt_document_detail_has_reason():
    from app.services.content.attachment_detail import attachment_details

    with tempfile.TemporaryDirectory() as data_dir:
        _write_bytes(data_dir, DOCX["path"], b"not a docx")
        details = await attachment_details(None, [[DOCX]], data_dir=data_dir)

    detail = details[77]
    assert "无法读取正文" in detail
    assert "损坏" in detail or "不是有效" in detail


async def test_allow_images_false_does_not_inject_images_or_text():
    from app.ai.llm import _attach_attachments_to_message

    png = {"file_id": 301, "name": "图.png", "path": "attachments/图.png",
           "size": len(PNG_1PX), "mime_type": "image/png"}
    txt = {**TXT, "file_id": 302}
    with tempfile.TemporaryDirectory() as data_dir:
        _write_bytes(data_dir, png["path"], PNG_1PX)
        _write(data_dir, txt["path"], "文本附件正文")
        write_docx(os.path.join(data_dir, DOCX["path"]), ["关闭视觉也要读到的正文"])
        messages = [{"role": "user", "content": "图、文本与文档"}]
        injected = await _attach_attachments_to_message(
            None, messages, 0, _Msg("图、文本与文档", [png, txt, DOCX]), data_dir,
            allow_images=False)

    content = messages[0]["content"]
    assert injected == 0
    assert isinstance(content, str), "关闭图片注入：不转多模态 parts"
    assert "文本附件正文" not in content
    assert "关闭视觉也要读到的正文" not in content
    assert "图.png" not in content


async def test_ledger_entry_carries_document_index_not_full_text():
    """账本条目（落库字节）带文档索引与摘要，不带全文。"""
    from app.chat.gm import gm_message_entry
    from app.services.content.attachment_detail import attachment_details

    class _WithCache:
        id = 9001
        content = "看看这个"
        attachments = [DOCX]
        revoked_at = None
        sender_type = "user"
        sender_id = 1
        sender_name = "ShuAICFR"
        created_at = datetime(2026, 12, 19, 10, 0)

    with tempfile.TemporaryDirectory() as data_dir:
        write_docx(os.path.join(data_dir, DOCX["path"]), [("heading", "报告标题", 1), "不应进账本的全文正文" * 10])
        details = await attachment_details(None, [[DOCX]], data_dir=data_dir)

    entry = gm_message_entry(_WithCache(), agent_name="鲸鱼娘", agent_user_id=120, details=details)
    content = entry["content"]
    assert "报告.docx" in content
    assert "索引：Word" in content
    assert "摘要：" in content
    assert "报告标题" in content
    assert "attachment_read(file_id=77)" in content
    assert "attachment_render(file_id=77" in content
    assert "不应进账本的全文正文" not in content
    assert entry["flags"]["render_version"] == 4


async def test_pptx_xlsx_pdf_details_have_index_and_read_hints():
    from app.services.content.attachment_detail import attachment_details

    cases = [
        ("汇报.pptx", PPTX_MIME, pptx_bytes(), "PowerPoint"),
        ("台账.xlsx", XLSX_MIME, xlsx_bytes(), "Excel"),
        ("说明.pdf", PDF_MIME, pdf_bytes(), "PDF"),
    ]
    for idx, (name, mime, blob, label) in enumerate(cases):
        att = {
            "file_id": 400 + idx, "name": name, "path": f"attachments/{name}",
            "size": len(blob), "mime_type": mime,
        }
        with tempfile.TemporaryDirectory() as data_dir:
            _write_bytes(data_dir, att["path"], blob)
            details = await attachment_details(None, [[att]], data_dir=data_dir)
        detail = details[att["file_id"]]
        assert f"索引：{label}" in detail, name
        assert "摘要：" in detail, name
        assert f"attachment_read(file_id={att['file_id']})" in detail, name
        assert f"attachment_render(file_id={att['file_id']}" in detail, name

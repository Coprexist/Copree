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


async def test_latest_message_gets_the_file_content():
    from app.ai.llm import _attach_attachments_to_message

    with tempfile.TemporaryDirectory() as data_dir:
        _write(data_dir, TXT["path"], "题目一：写一个开头。")
        messages = [{"role": "system", "content": "在群聊「测试」中："},
                    {"role": "user", "content": "[文件] 幻想小说创作自测试卷.txt（13.6 KB） 我帮你发过来。"}]

        injected = await _attach_attachments_to_message(
            None, messages, 1, _Msg("我帮你发过来。", [TXT]), data_dir)

    assert injected == 0, "没有图片"
    assert "[文件内容]" in messages[1]["content"]
    assert "题目一：写一个开头。" in messages[1]["content"]


async def test_picture_followed_by_a_text_message_still_reaches_the_ai():
    """先发图、再补一句"收到了吗"：图仍要进本轮上下文

    2026-11-14 真机：群里先发一张图、紧接着发文字，AI 被那条文字唤醒——它收到的"最新一条
    用户消息"没有附件，图就成了历史里的 [图片] 标记，于是回"我这边没收到内容"。所以要在
    本轮范围内往回找最近的一张图（仍只注入一张，不跨轮）。
    """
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

    # 本轮所有带图消息都收进来（不只最近一条），同一行不重复
    db2 = _Db(rows)
    found2 = await _turn_image_messages(db2, slots, object, 4, rows[100])
    assert found2 == [(3, rows[100]), (4, rows[100])], found2
    # 扫过整轮 slots：100 有图留下，101 没图被跳过
    assert db2.asked == [100, 101], db2.asked


# ── 文档附件：内联正文、截断提示、降级原因与触发范围 ─────────────────────────

DOCX = {
    "file_id": 77, "name": "报告.docx", "path": "attachments/报告.docx",
    "size": 1234, "mime_type": DOCX_MIME,
}
def _write_bytes(data_dir: str, rel: str, blob: bytes) -> None:
    path = os.path.join(data_dir, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(blob)


async def test_document_attachment_is_inlined_with_read_hint():
    from app.ai.llm import _attach_attachments_to_message

    with tempfile.TemporaryDirectory() as data_dir:
        write_docx(os.path.join(data_dir, DOCX["path"]), ["文档正文第一行。", "字" * 4000])
        messages = [{"role": "user", "content": "- 文件 报告.docx（1.2 KB）〔file_id=77〕 帮我看"}]
        injected = await _attach_attachments_to_message(
            None, messages, 0, _Msg("帮我看", [DOCX]), data_dir)

    content = messages[0]["content"]
    assert injected == 0, "文档不占图片注入数"
    assert "[文件内容] 报告.docx" in content
    assert "Word" in content
    assert "文档正文第一行。" in content
    assert "attachment_read(file_id=77" in content
    assert len(content) < 5000, "只内联前 3000 字，不整份塞进上下文"


async def test_short_document_also_names_the_full_text_reader():
    from app.ai.llm import _attach_attachments_to_message

    with tempfile.TemporaryDirectory() as data_dir:
        write_docx(os.path.join(data_dir, DOCX["path"]), ["短文档正文"])
        messages = [{"role": "user", "content": "- 文件 报告.docx（1.2 KB）〔file_id=77〕"}]
        await _attach_attachments_to_message(
            None, messages, 0, _Msg("", [DOCX]), data_dir)

    content = messages[0]["content"]
    assert "短文档正文" in content
    assert "完整正文可用 attachment_read(file_id=77" in content


async def test_legacy_document_gets_actionable_reason():
    from app.ai.llm import _attach_attachments_to_message

    legacy = {**DOCX, "file_id": 78, "name": "旧报告.doc", "path": "attachments/旧报告.doc"}
    with tempfile.TemporaryDirectory() as data_dir:
        _write_bytes(data_dir, legacy["path"], b"\xd0\xcf\x11\xe0legacy")
        messages = [{"role": "user", "content": "- 文件 旧报告.doc（1.2 KB）〔file_id=78〕"}]
        await _attach_attachments_to_message(
            None, messages, 0, _Msg("", [legacy]), data_dir)

    content = messages[0]["content"]
    assert "[文件] 旧报告.doc：无法读取正文" in content
    assert "文档处理组件" in content


async def test_corrupt_document_reason_is_inlined():
    from app.ai.llm import _attach_attachments_to_message

    with tempfile.TemporaryDirectory() as data_dir:
        _write_bytes(data_dir, DOCX["path"], b"not a docx")
        messages = [{"role": "user", "content": "- 文件 报告.docx（1.2 KB）〔file_id=77〕"}]
        await _attach_attachments_to_message(
            None, messages, 0, _Msg("", [DOCX]), data_dir)

    content = messages[0]["content"]
    assert "[文件] 报告.docx：无法读取正文" in content
    assert "损坏" in content or "不是有效" in content


async def test_allow_images_false_still_inlines_text_and_document():
    from app.ai.llm import _attach_attachments_to_message

    png = {"file_id": 301, "name": "图.png", "path": "attachments/图.png",
           "size": len(PNG_1PX), "mime_type": "image/png"}
    txt = {**TXT, "file_id": 302}
    with tempfile.TemporaryDirectory() as data_dir:
        _write_bytes(data_dir, png["path"], PNG_1PX)
        _write(data_dir, txt["path"], "文本附件也要内联")
        write_docx(os.path.join(data_dir, DOCX["path"]), ["关闭视觉也要内联的正文"])
        messages = [{"role": "user", "content": "图、文本与文档"}]
        injected = await _attach_attachments_to_message(
            None, messages, 0, _Msg("图、文本与文档", [png, txt, DOCX]), data_dir,
            allow_images=False)

    content = messages[0]["content"]
    assert injected == 0
    assert isinstance(content, str), "关闭图片注入：不转多模态 parts"
    assert "文本附件也要内联" in content
    assert "关闭视觉也要内联的正文" in content


async def test_only_latest_attachment_message_gets_inline_text():
    from app.ai.llm import (
        _attach_attachments_to_message, _latest_readable_index,
    )

    first = _Msg("先发文档", [DOCX], mid=501)
    second = _Msg("再补一句", [], mid=502)
    msgs = [(1, first), (2, second)]

    assert _latest_readable_index(msgs) == 1, "先文档后文字：仍取带文档的那条"

    with tempfile.TemporaryDirectory() as data_dir:
        write_docx(os.path.join(data_dir, DOCX["path"]), ["只出现一次"])
        messages = [{"role": "user", "content": "先发文档"}, {"role": "user", "content": "再补一句"}]
        await _attach_attachments_to_message(
            None, messages, 0, first, data_dir, allow_text=False)
    assert "[文件内容]" not in messages[0]["content"], "非最新附件消息不内联正文"


async def test_history_ledger_keeps_only_the_file_mark():
    """历史账本条目（落库字节）只记文件名与大小，不含正文——文档正文只进本轮尾部。"""
    from app.chat.gm import gm_message_entry

    class _WithCache:
        id = 9001
        content = "看看这个"
        attachments = [DOCX]
        revoked_at = None
        sender_type = "user"
        sender_id = 1
        sender_name = "ShuAICFR"
        created_at = datetime(2026, 12, 19, 10, 0)
        document_text = "这段正文不应出现在账本里"

    entry = gm_message_entry(_WithCache(), agent_name="鲸鱼娘", agent_user_id=120)
    assert "报告.docx" in entry["content"]
    assert "这段正文不应出现在账本里" not in entry["content"]


async def test_turn_attachment_messages_includes_non_image_attachments():
    from app.ai.llm import _turn_attachment_messages

    class _Row:
        def __init__(self, attachments):
            self.attachments = attachments

    card = {"type": "group_invitation", "invitation_id": 7, "group_name": "书友会"}
    rows = {
        200: _Row([DOCX]),
        201: _Row(None),
        202: _Row([card]),
        203: _Row([TXT]),
    }
    slots = [
        (1, {"actor": "user", "ref": "200"}),
        (2, {"actor": "user", "ref": "201"}),
        (3, {"actor": "user", "ref": "202"}),
        (4, {"actor": "user", "ref": "203"}),
    ]

    class _Db:
        async def get(self, model, pk):
            return rows.get(pk)

    found = await _turn_attachment_messages(_Db(), slots, object, 4, rows[203])

    assert found == [(1, rows[200]), (4, rows[203])], found


async def test_pptx_xlsx_pdf_are_inlined_in_latest_message():
    from app.ai.llm import _attach_attachments_to_message

    cases = [
        ("汇报.pptx", PPTX_MIME, pptx_bytes(), "第一页正文"),
        ("台账.xlsx", XLSX_MIME, xlsx_bytes(), "备注说明"),
        ("说明.pdf", PDF_MIME, pdf_bytes(), "Hello Page One"),
    ]
    for idx, (name, mime, blob, expected) in enumerate(cases):
        att = {
            "file_id": 400 + idx, "name": name, "path": f"attachments/{name}",
            "size": len(blob), "mime_type": mime,
        }
        with tempfile.TemporaryDirectory() as data_dir:
            _write_bytes(data_dir, att["path"], blob)
            messages = [{"role": "user", "content": f"- 文件 {name}"}]
            await _attach_attachments_to_message(
                None, messages, 0, _Msg("", [att]), data_dir)
        content = messages[0]["content"]
        assert f"[文件内容] {name}" in content, name
        assert expected in content, name
        assert f"attachment_read(file_id={att['file_id']}" in content, name

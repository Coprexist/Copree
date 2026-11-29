"""DeepSeek 官方导出包（chat_sessions/<uuid>.json）→ 统一结构。

夹具裁自真实导出包（412b28a3 那篇会话，原包共 52 条消息），保留了三条旁支。
raw 用整数 id + parent_id，顶层 current_message_id 才说明用户当时在看哪条链：
分享页那套「每个 parent 取最后一条子节点」在这里会走错（16 的子节点最后一条是 49，
而主链走的是 45），按 message_id 建索引更会只剩第一条——用例分别钉住这两点。
"""
import json
from datetime import datetime
from pathlib import Path

FIXTURE = (Path(__file__).parent / "fixtures" / "deepseek_raw"
           / "session_412b28a3_trimmed.json")


def _payload() -> str:
    return FIXTURE.read_text(encoding="utf-8")


def test_detect_prefers_raw_parser():
    """raw 也带 fragments/parent_id：分享解析器若不排除它，会以同分先抢走。"""
    from app.services.chat_import import parsers

    chosen = parsers.detect(_payload())
    assert chosen is not None and chosen.name == "deepseek.export_raw"


def test_chain_follows_current_message_id_not_last_child():
    """主链 1→2→3→4→15→16→45；旁支 5、17、49 一条都不该进来。"""
    from app.services.chat_import import parsers

    t = parsers.parse(_payload())
    assert t.origin.parser == "deepseek.export_raw"
    assert t.origin.platform == "deepseek"
    assert t.title == "DeepSeek Harness风评"
    assert [m.role for m in t.messages] == [
        "user", "assistant", "user", "assistant", "user", "assistant", "user"]
    assert t.messages[0].content == "deepseek harness风评如何？"
    assert t.messages[2].content.startswith("AIsChat呢")
    # 45 的正文只有 8 个字；若取 16 的最后一条子节点会拿到旁支 49 的长句
    assert t.messages[-1].content == "这个是屎山吗？："
    assert all("AlienChat是国内的吗" not in m.content for m in t.messages)
    assert t.messages[-1].attachments, "45 的 FILE 片段要转成附件"


def test_fragments_attachments_and_discard_stats():
    """正文只取 REQUEST/RESPONSE；思考与联网搜索丢弃并计数；FILE 只留元数据。"""
    from app.services.chat_import import parsers

    t = parsers.parse(_payload())
    # 链上 THINK 7 条、TOOL_SEARCH 2 次；TOOL_OPEN/CONTENT_RISK 不是对话正文，静默跳过
    assert t.warnings == ["另有 7 条思考、2 次联网搜索未导入"]
    assert "搜索结果显示" not in "".join(m.content for m in t.messages)

    att = t.messages[-1].attachments[0]
    assert (att.name, att.size) == ("粘贴的文本.txt", 3939)
    assert att.available is False and att.reason == "no_source"
    assert att.type == "file"
    # 旁支 17 有两个附件；它不在主链上，所以统计里只有 1 个
    assert t.stats()["attachments"] == 1
    assert t.stats()["missing_attachments"] == 1


def test_inserted_at_is_iso_not_unix_seconds():
    """raw 的 inserted_at 是 ISO 字符串；拿秒级时间戳那套解析会得到 1970 或 None。"""
    from app.services.chat_import import parsers

    t = parsers.parse(_payload())
    assert t.messages[0].at == datetime(2026, 8, 16, 9, 26, 19, 720000)
    assert all(m.at is not None for m in t.messages)


def test_share_payload_still_goes_to_share_parser():
    """判据互斥不能误伤分享页：那套消息用 message_id。"""
    from app.services.chat_import import parsers

    share = {"data": {"biz_data": {"title": "老分享", "messages": [
        {"message_id": 1, "parent_id": None, "role": "USER", "inserted_at": 1764156000,
         "fragments": [{"type": "REQUEST", "content": "在吗"}]},
        {"message_id": 2, "parent_id": 1, "role": "ASSISTANT", "inserted_at": 1764156060,
         "fragments": [{"type": "RESPONSE", "content": "在"}]},
    ]}}}
    t = parsers.parse(json.dumps(share))
    assert t.origin.parser == "deepseek.share"
    assert [m.role for m in t.messages] == ["user", "assistant"]

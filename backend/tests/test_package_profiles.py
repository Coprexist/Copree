"""包型描述与解析器的对应关系。

前端靠 profile 决定「按哪个路径取文件」，后端靠 parser 决定「怎么解析」。
两者描述的是同一种包，所以必须对得上：profile 指向的 parser 得真的注册了，
而且拿同一份真实文件喂 parsers.parse() 时，被选中的必须就是它指定那一支。
这条断言防的是「加了解析器忘了登记 profile」或反过来的漂移。
"""
import json
from pathlib import Path

from app.services.chat_import import packages, parsers

FIXTURE = Path(__file__).parent / "fixtures" / "deepseek_raw" / "session_412b28a3_trimmed.json"


def test_every_profile_points_to_a_registered_parser():
    available = {p["name"] for p in parsers.available()}
    for profile in packages.list_profiles():
        assert profile.parser in available, (
            f"{profile.id} 指向未注册的解析器 {profile.parser}"
        )


def test_deepseek_export_shape_is_recognized():
    names = ["chat_session_index.json", "chat_sessions/abc.json", "user.json"]
    profile = packages.match_profile(names)
    assert profile is not None
    assert profile.id == "deepseek.export"


def test_unknown_package_is_rejected():
    """认不出就返回 None，界面据此说「这个包不认识」——不按猜测的字段拼列表。"""
    assert packages.match_profile(["conversations.json"]) is None
    assert packages.match_profile([]) is None


def test_profile_parser_matches_actual_detection():
    profile = packages.match_profile(["chat_session_index.json", "chat_sessions/abc.json"])
    assert profile is not None
    payload = FIXTURE.read_text(encoding="utf-8")
    transcript = parsers.parse(payload)
    assert transcript.origin.parser == profile.parser


def test_profiles_have_distinct_detect_rules():
    """两个包型的判据不能相同，否则同一条目清单可能命中后者、前端按错路径取文件。"""
    seen = set()
    for profile in packages.list_profiles():
        key = (profile.detect_files, profile.detect_prefixes)
        assert key not in seen, f"{profile.id} 与其他包型的判据重复"
        seen.add(key)


def test_per_session_profiles_are_complete():
    """per_session 的包型必须给全索引路径、字段映射与正文模板，否则前端无从取文件。"""
    for profile in packages.list_profiles():
        if profile.layout != "per_session":
            continue
        assert profile.index_path
        assert profile.index_fields.get("id")
        assert profile.session_path
        assert "{id}" in profile.session_path

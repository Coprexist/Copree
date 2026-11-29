"""
导出包的「包型描述」—— 前端据此决定用哪个界面、按哪个路径取文件。

为什么放在后端：不同平台的导出包结构并不一样，而且差异不止字段名——
DeepSeek 是「索引 + 每篇一个文件」，能只读索引、只解选中的那一篇；ChatGPT / Claude 是
「一个 conversations.json 装全部会话」，前端得先把那个大文件切开。两类的前端交互本来就不同。
这些差异必须只有一份真相，否则接第三个平台时前端、后端各改一遍，正是我们一直在避免的分叉。

于是：本模块是**唯一来源**，前端启动时拉这份清单，用 detect 判据在本地认出包型，
再按 index_path / session_path 去取文件。前端不硬编码任何平台知识。
新增平台 = 这里加一条 profile + parsers/ 里加一个解析器，前端一行不改
（除非出现了新的 layout，那时才需要一个新的浏览器端读取器）。

profile 与解析器必须对得上：同一种包，前端认出的 profile 与后端 detect() 选中的
parser 应当是同一家。tests/test_package_profiles.py 钉住了这条对应关系。
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PackageProfile:
    """一种导出包的结构描述。只放「认得出 + 取得到」所需的最小信息，不含解析逻辑。"""

    id: str
    """稳定标识，如 deepseek.export"""

    platform: str
    """展示用平台名；导入结果的 origin.platform 以解析器为准"""

    label: str
    """界面上给用户看的包名"""

    parser: str
    """对应的后端解析器 name（见 parsers/）；用于校验 profile 与解析器没有漂移"""

    layout: str
    """per_session = 索引 + 每篇一个文件；single_file = 一个大文件装全部会话"""

    detect_files: tuple[str, ...] = ()
    """命中所需的确切条目名"""

    detect_prefixes: tuple[str, ...] = ()
    """命中所需的目录前缀（zip 里目录通常没有独立条目，只能按前缀判断）"""

    index_path: str | None = None
    """会话索引在包里的路径；per_session 才有"""

    index_fields: dict[str, str] = field(default_factory=dict)
    """索引条目的字段名 → 统一叫法（id/title/pinned/count/updatedAt/insertedAt）"""

    session_path: str | None = None
    """单篇正文的路径模板，用 {id} 占位；per_session 才有"""

    columns: tuple[str, ...] = ()
    """列表要显示的列（没有的字段前端自动不显示）"""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "platform": self.platform,
            "label": self.label,
            "parser": self.parser,
            "layout": self.layout,
            "detect": {
                "files": list(self.detect_files),
                "prefixes": list(self.detect_prefixes),
            },
            "index": (
                {"path": self.index_path, "fields": dict(self.index_fields)}
                if self.index_path else None
            ),
            "sessionPath": self.session_path,
            "columns": list(self.columns),
        }


DEEPSEEK_EXPORT = PackageProfile(
    id="deepseek.export",
    platform="DeepSeek",
    label="DeepSeek 官方导出包",
    parser="deepseek.export_raw",
    layout="per_session",
    detect_files=("chat_session_index.json",),
    # 目录本身通常没有独立条目，只能按前缀确认「包里确实有会话正文」
    detect_prefixes=("chat_sessions/",),
    index_path="chat_session_index.json",
    index_fields={
        "id": "id",
        "title": "title",
        "pinned": "pinned",
        "count": "message_count",
        "updatedAt": "updated_at",
        "insertedAt": "inserted_at",
    },
    session_path="chat_sessions/{id}.json",
    columns=("title", "count", "time", "pinned"),
)

# 已知包型。判据互斥，顺序无关。
# 只登记 per_session 这一档：single_file（ChatGPT / Claude 那种）需要「流式切开大 JSON」
# 的另一套读取器，手上还没有真实样本，先不照着想象写一份无法验证的代码。
PROFILES: tuple[PackageProfile, ...] = (DEEPSEEK_EXPORT,)


def list_profiles() -> list[PackageProfile]:
    return list(PROFILES)


def match_profile(entry_names: list[str]) -> PackageProfile | None:
    """条目名清单 → 命中的包型。

    与前端同一套判据：文件全在、目录前缀至少出现一次。前端先本地认一次是为了立刻给界面，
    后端认一次是为了决定用哪个解析器——两边都调这个函数，判据天然一致。
    """
    if not entry_names:
        return None
    for profile in PROFILES:
        if not all(name in entry_names for name in profile.detect_files):
            continue
        if profile.detect_prefixes and not all(
            any(name.startswith(prefix) for name in entry_names)
            for prefix in profile.detect_prefixes
        ):
            continue
        return profile
    return None

"""消息块的渲染契约 —— 纯函数，无 IO（文档：docs/dev/conversation_history.md §4.3）

一条消息渲染成**一个块**：骨架由平台给（header + 收尾），消息的形态只出现在段里，
绝不出现在正文里。

    [Shanghai 11-30 23:19] 书爱（id=243）〔msg_id=5909〕: openAI是国内？
      〔/5909〕

为什么要离开正文：正文是内容层。形态以前写在正文里（`[语音]` / `[图片]`），于是 AI 自己打一句
「[语音] 我这不是语音」，在历史里与真语音同形；用户发一条以 `[语音]` 开头的正文也一样。
补说明、加时长都只是内容层的补丁，永远补不完。形态由附件的 mime_type / duration_ms 推出、
位置固定在段头，内容层再怎么写也伪造不出来。

两种排版，一种结构：

- 只有一个文字段 → 正文接在 header 的冒号后（省 token）
- 其余（有回复段 / 附件段，或没有正文）→ header 行不带冒号，段行在下

不变量（守卫测试盯的就是这几条）：

- header 带冒号 ⟺ 恰好一个文字段、且没有别的段；
- 收尾 `〔/N〕` 的 N 等于 header 的 N，且只认块的**最后一行**；
  所以看到一个孤立的 `〔/5909〕` 就知道有东西漏出去了；
- 内容层文本进块前一律净化（压单行 + 转义），见 Segment 的构造。

**渲染有损**：内容里真出现的 `〔` `〕` 会被换成同形的全角方括号。这是为了结构不可伪造而付的
代价，不做可逆转义（双写会让模型看到 `［［`，认知负担更大）。

渲染版本：条目 flags 里的 `render_version` 就是本模块的 RENDER_VERSION。旧条目字节**永不重写**
（重写就会打断前缀缓存），只有 compact 那一处合法重写点才会按新版重新渲染。
版本号只在两处被读：`stale_message_count / migration_notice`（要不要给活跃会话投一条通知）
与 `context_sync.rewrite_context`（compact 时重渲染保留的消息条目）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# 当前渲染版本。改版时 +1：通知与 compact 重渲染都按它自动跟着走。
# v3（2026-12-13）：消息行时间改为 `MM-DD HH:MM`，时区由环境段统一声明；
#   附件段带 `〔file_id=N〕`（AI 取图的唯一可靠指认）。
# v4（2026-12-19）：文件段可带多行详情：文档索引摘要或文本附件全文/摘要，后续轮次持续可见。
RENDER_VERSION = 4

# 段类型（渲染契约里的词表，新增段必须先改文档）
REPLY = "reply"    # 回复：这条在回哪条（messages.reply_to）
TEXT = "text"      # 文字正文
VOICE = "voice"    # 语音条：时长 + 文稿
IMAGE = "image"    # 图片
FILE = "file"      # 其余附件（文档、压缩包…）
EMOJI = "emoji"    # 表情包（表情附件，不是普通图片）

SEGMENT_KINDS = (REPLY, TEXT, VOICE, IMAGE, FILE, EMOJI)

# 续行与收尾的缩进：正文写不出顶格的段头，换行逃逸被结构挡住
BLOCK_INDENT = "  "

# 回复预览的引用上限：够 AI 认出"是哪条"即可，不是复述
PREVIEW_LIMIT = 20

# 内容层转义：块标记的起止括号 → 同形的全角方括号
_CONTENT_ESCAPES = (("〔", "［"), ("〕", "］"))
# 回复预览额外转义：引号右侧提前闭合会让结构越界
_PREVIEW_ESCAPES = (("」", "』"),)


# ═══════════════════════════════════════════════════════════════
# 内容层文本：净化与说话人
# ═══════════════════════════════════════════════════════════════

def inline_text(value) -> str:
    """单行内容层文本的唯一入口：压成一行 + 转义。

    用于说话人、文件名、表情名、语音文稿、回复预览——它们都嵌在**一行**里，
    任何一个里面出现换行都能伪造出一个顶格的块。
    """
    return _escape(" ".join(str(value or "").split()))


def block_text(value) -> str:
    """可多行的内容层文本（正文）：只转义，保留换行（续行由缩进承接）。"""
    return _escape(str(value or ""))


def _escape(text: str) -> str:
    for raw, safe in _CONTENT_ESCAPES:
        text = text.replace(raw, safe)
    return text


def speaker_label(*, name: str = "", speaker_id: int | None = None,
                  is_self: bool = False, agent_name: str = "") -> str:
    """说话人的唯一写法——header 与回复段共用这一处，别各拼一套。

    - 自己：`你（D老师）`。模型读自己的名字比读「自己」更容易接住"这是我说过的话"，
      也与跨会话存档里的写法一致；
    - 别人：`书爱（id=243）`。id 是 AI 认人、@ 人的唯一锚点，名字改了下游不用跟着动；
    - 名字为空不能原样渲染成 "None"：模型看到「None（id=90）」会真的 @None
      （用户 2026-09-25 实测），这里兜成「未知」。
    """
    if is_self:
        return f"你（{agent_name}）" if agent_name else "你"
    who = inline_text(name) or "未知"
    return f"{who}（id={speaker_id}）" if speaker_id is not None else who


# ═══════════════════════════════════════════════════════════════
# 段
# ═══════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class Segment:
    """一个段（渲染契约的扁平单元）。用下面的构造函数造，别手拼字段。

    构造即净化：字段出厂就是"能安全嵌进块"的字节。所以 render_* 里一处转义都没有，
    将来新增段类型也不可能漏——**不变量在数据上，不在调用纪律上**。
    """

    kind: str
    text: str = ""                  # 文字正文 / 语音文稿
    message_id: int | None = None   # 回复：原消息的 id
    speaker: str = ""               # 回复：原消息的说话人（已带 id 注脚）
    preview: str = ""               # 回复：原消息开头
    duration_ms: int | None = None  # 语音：时长
    index: int | None = None        # 多附件消息里的编号（1 起）
    name: str = ""                  # 文件名 / 表情名
    size: int | None = None         # 文件大小（字节）
    # 附件在 file_metadata 里的 id（全局唯一）。写进段行，AI 就能直接拿它去取，
    # 不必靠"最近一条带附件的消息"去猜——2026-12-12 那次发错图，猜是唯一的病根。
    file_id: int | None = None
    # 文件段的多行详情：文档索引摘要或文本附件内容摘要；续行由块渲染统一缩进。
    detail: str = ""

    def __post_init__(self):
        if self.kind == TEXT:
            object.__setattr__(self, "text", block_text(self.text))
        elif self.kind == VOICE:
            object.__setattr__(self, "text", inline_text(self.text))
        object.__setattr__(self, "speaker", inline_text(self.speaker))
        object.__setattr__(self, "name", inline_text(self.name))
        if self.detail:
            object.__setattr__(self, "detail", block_text(self.detail))
        preview = inline_text(self.preview)
        for raw, safe in _PREVIEW_ESCAPES:
            preview = preview.replace(raw, safe)
        object.__setattr__(self, "preview", preview)


def reply_segment(message_id: int, speaker: str, preview: str) -> Segment:
    return Segment(kind=REPLY, message_id=int(message_id), speaker=speaker, preview=preview)


def text_segment(text: str) -> Segment:
    return Segment(kind=TEXT, text=text)


def voice_segment(duration_ms: int | None = None, text: str = "", index: int | None = None,
                  file_id: int | None = None) -> Segment:
    return Segment(kind=VOICE, text=text, duration_ms=duration_ms, index=index, file_id=file_id)


def image_segment(index: int | None = None, file_id: int | None = None) -> Segment:
    return Segment(kind=IMAGE, index=index, file_id=file_id)


def file_segment(name: str, size: int | None = None, index: int | None = None,
                 file_id: int | None = None, detail: str = "") -> Segment:
    return Segment(kind=FILE, name=name, size=size, index=index, file_id=file_id,
                   detail=detail)


def emoji_segment(name: str = "", index: int | None = None,
                  file_id: int | None = None) -> Segment:
    return Segment(kind=EMOJI, name=name, index=index, file_id=file_id)


REVOKED_PREVIEW = "（已撤回）"
MISSING_PREVIEW = "（已不存在）"


@dataclass(frozen=True)
class ReplyTarget:
    """回复段指的那条原消息（业务层查好、把形态写清楚，这里只管写法）。

    查不到原消息是正常状态（被删了 / 越了历史的边），走 preview=MISSING_PREVIEW；
    已撤回走 REVOKED_PREVIEW。两者都由业务层判定，渲染层不查任何东西。
    """

    message_id: int
    speaker: str = ""
    preview: str = ""

    def segment(self) -> Segment:
        return reply_segment(int(self.message_id), self.speaker, self.preview)


# ═══════════════════════════════════════════════════════════════
# 小工具
# ═══════════════════════════════════════════════════════════════

def duration_label(duration_ms: int | None) -> str:
    """时长写法：4" / 1'42"（缺时长给空串，调用方退回不带时长的写法）。

    与前端会话列表同一口径（message_serializer.voice_label 只是给它包上方括号）。
    """
    if not duration_ms or duration_ms <= 0:
        return ""
    total = max(1, int(round(duration_ms / 1000)))
    if total < 60:
        return str(total) + '"'
    return str(total // 60) + "'" + str(total % 60).rjust(2, "0") + '"'


def clip_preview(text: str, limit: int = PREVIEW_LIMIT) -> str:
    """回复预览：截到 limit 字（截断加省略号）。

    换行在 Segment 构造时已经压平——预览里的换行会被当成块内续行，等于让原消息改结构。
    """
    flat = str(text or "")
    return flat if len(flat) <= limit else flat[:limit] + "…"


def file_size_label(size: int | None) -> str:
    """文件大小：1024 B / 12.3 KB / 4.5 MB（未知或非正值给空串）。"""
    try:
        n = int(size or 0)
    except (TypeError, ValueError):
        return ""
    if n <= 0:
        return ""
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1024 / 1024:.1f} MB"


def _number(index: int | None) -> str:
    return f" {index}" if index else ""


def _indent_lines(lines: list[str]) -> list[str]:
    """续行缩进两格：空行也缩进（保持"一切续行都缩进"的判据）。"""
    return [BLOCK_INDENT + line if line else BLOCK_INDENT for line in lines]


def _split_rendered(rendered: str) -> list[str]:
    """一段的渲染结果 → 块内行（首行顶格，其余缩进）。"""
    first, *rest = rendered.split("\n")
    return [first] + _indent_lines(rest)


# ═══════════════════════════════════════════════════════════════
# 段 → 一行（多行段由调用方缩进）
# ═══════════════════════════════════════════════════════════════

def _file_id_suffix(seg: Segment) -> str:
    """附件段的 `〔file_id=N〕` 尾巴；没有 id 就不写（老快照、卡片类附件）。

    为什么写进正文而不是另开一个结构化字段：AI 读的是这段文本，取图要用的是这个 id。
    放在同一个段行里，它抄一次就行；分成两处，它要么没看见、要么对不上号——上一版就是
    账本里只有 `〔msg_id〕` 和"图片"，它只能猜，于是把另一张旧图当成对的发了三次。
    """
    return f"〔file_id={seg.file_id}〕" if seg.file_id else ""


def render_segment(seg: Segment) -> str:
    """一个段渲染成一行（语音的文稿可能多行，由调用方缩进续行）。

    这里**不做任何转义**：Segment 构造时已经净化过。
    """
    if seg.kind == REPLY:
        who = f"{seg.speaker}：" if seg.speaker else ""
        return f"- 回复 {seg.message_id}｜{who}「{clip_preview(seg.preview)}」"
    if seg.kind == TEXT:
        return f"- 文字：{seg.text}"
    if seg.kind == VOICE:
        duration = duration_label(seg.duration_ms)
        head = "- 语音" + (f" {duration}" if duration else "") + _number(seg.index)
        body = f"{head}：{seg.text}" if seg.text else head
        return body + _file_id_suffix(seg)
    if seg.kind == IMAGE:
        return "- 图片" + _number(seg.index) + _file_id_suffix(seg)
    if seg.kind == FILE:
        size = file_size_label(seg.size)
        tail = f"（{size}）" if size else ""
        head = f"- 文件{_number(seg.index)} {seg.name}{tail}" + _file_id_suffix(seg)
        return head + ("\n" + seg.detail if seg.detail else "")
    if seg.kind == EMOJI:
        head = "- 表情" + _number(seg.index)
        body = f"{head}：{seg.name}" if seg.name else head
        return body + _file_id_suffix(seg)
    raise ValueError(f"未知的段类型：{seg.kind!r}")


def render_segments(segments) -> list[str]:
    """段列表 → 块内的行（不含 header 与收尾）。

    **回复段恒第一**（它说的是"这条在回什么"），其余段保持传入顺序。
    """
    segs = list(segments or ())
    ordered = [s for s in segs if s.kind == REPLY] + [s for s in segs if s.kind != REPLY]
    lines: list[str] = []
    for seg in ordered:
        lines.extend(_split_rendered(render_segment(seg)))
    return lines


# ═══════════════════════════════════════════════════════════════
# 块
# ═══════════════════════════════════════════════════════════════

def render_block(*, time: str, speaker: str, message_id: int | None = None,
                 segments=()) -> str:
    """一条消息 → 一个块（渲染即落库的最终字节）。

    message_id 为空 = 轮内临时块：不写 header 标记、不写收尾（没有 id 就没法配对，
    写个假的等于教模型记错号）。time 为空同理不写方括号。
    """
    segs = list(segments or ())
    marker = f"〔msg_id={message_id}〕" if message_id else ""
    stamp = f"[{time}] " if time else ""
    head = f"{stamp}{inline_text(speaker)}{marker}"

    if len(segs) == 1 and segs[0].kind == TEXT:
        # 单个文字段：正文接在冒号后（省掉一行段头）
        first, *rest = segs[0].text.split("\n")
        out = [f"{head}: {first}"]
        out.extend(_indent_lines(rest))
        return _close(out, message_id)

    out = [head]
    out.extend(render_segments(segs))
    return _close(out, message_id)


def _close(lines: list[str], message_id: int | None) -> str:
    if message_id:
        lines = lines + [f"{BLOCK_INDENT}〔/{message_id}〕"]
    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════
# 解析（契约的可执行部分：守卫测试拿它验往返）
# ═══════════════════════════════════════════════════════════════

_HEADER_RE = re.compile(
    r"^\[(?P<time>.+?)\] (?P<speaker>.*?)〔msg_id=(?P<mid>\d+)〕(?:: (?P<body>.*))?$"
)
_HEADER_NO_ID_RE = re.compile(r"^\[(?P<time>.+?)\] (?P<speaker>.+?)(?:: (?P<body>.*))?$")
_CLOSE_RE = re.compile(r"^  〔/(?P<mid>\d+)〕$")
# 段头 → 该段自己的正文：`：` 与一个空格都是分隔符，剥掉后剩下的就是正文
_SEGMENT_RE = re.compile(r"^- (回复|文字|语音|图片|文件|表情)[： ]?(.*)$")
_CHAPTER = {"回复": REPLY, "文字": TEXT, "语音": VOICE, "图片": IMAGE, "文件": FILE, "表情": EMOJI}


def parse_block(text: str) -> dict:
    """块 → 结构（守卫用）。结构不对当场抛 ValueError，而不是返回半截。

    解析口径：收尾只认**最后一行**；块中间同形的行是内容。
    """
    lines = str(text or "").split("\n")
    if not lines or not lines[0]:
        raise ValueError("空块")
    match = _HEADER_RE.match(lines[0])
    if match:
        message_id = int(match.group("mid"))
        body = match.group("body")
    else:
        match = _HEADER_NO_ID_RE.match(lines[0])
        if not match:
            raise ValueError(f"header 不合规：{lines[0]!r}")
        message_id = None
        body = match.group("body")
    time, speaker = match.group("time"), match.group("speaker")

    rest = lines[1:]
    closed_id = None
    if rest and _CLOSE_RE.match(rest[-1]):
        closed_id = int(_CLOSE_RE.match(rest[-1]).group("mid"))
        rest = rest[:-1]
        if message_id is None:
            raise ValueError("没有 header id 却出现收尾")
        if closed_id != message_id:
            raise ValueError(f"收尾 {closed_id} 与 header {message_id} 不配对")

    segments: list[dict] = []
    if body is not None:
        if rest:
            body = body + "\n" + _dedent(rest)
        segments.append({"kind": TEXT, "body": body})
    else:
        current: dict | None = None
        for line in rest:
            seg_match = _SEGMENT_RE.match(line)
            if seg_match:
                if current:
                    segments.append(current)
                current = {"kind": _CHAPTER[seg_match.group(1)], "body": seg_match.group(2)}
            elif line.startswith(BLOCK_INDENT):
                if current is None:
                    raise ValueError(f"悬空的续行：{line!r}")
                current["body"] = current["body"] + "\n" + line[len(BLOCK_INDENT):]
            else:
                raise ValueError(f"既不是段头也不是续行：{line!r}")
        if current:
            segments.append(current)

    return {"time": time, "speaker": speaker, "message_id": message_id,
            "segments": segments, "closed": bool(message_id)}


def _dedent(lines: list[str]) -> str:
    out: list[str] = []
    for line in lines:
        if not line.startswith(BLOCK_INDENT):
            raise ValueError(f"正文续行没有缩进：{line!r}")
        out.append(line[len(BLOCK_INDENT):])
    return "\n".join(out)


# ═══════════════════════════════════════════════════════════════
# 版本迁移：只读判定 + 一条通知
# ═══════════════════════════════════════════════════════════════

# 通知的账本键：`migration_notice` 用它判断"这段账本提示过没有"（幂等靠读，不靠写入去重）
NOTICE_REF = f"render:v{RENDER_VERSION}"


def entry_render_version(entry: dict) -> int:
    """这条条目是按哪一版渲染落库的（没记过 = 0，即 v2 之前的旧排版）。"""
    try:
        return int((entry.get("flags") or {}).get("render_version") or 0)
    except (TypeError, ValueError):
        return 0


def stale_message_count(entries) -> int:
    """账本里还有多少条**旧排版**的消息条目（只读：不改条目、不补写 flags、不重渲染）。

    只数 kind=message：其余条目（缺口/便签/通知/摘要）不是消息块，重写它们没有意义。
    没有 render_version 的（v2 之前落的）按 0 算——这正是它们该被数到的原因。
    """
    return sum(1 for entry in entries or ()
               if (entry.get("kind") or "") == "message"
               and entry_render_version(entry) < RENDER_VERSION)


def migration_notice(entries) -> str | None:
    """账本里有旧排版消息、而且这段账本还没投过这条通知 → 返回通知正文；否则 None。

    两条判据都是**读账本**得出的，不依赖写入侧去重：旧排版还在（该提示）且
    `ref=NOTICE_REF` 的条目还没有（没提示过）。历史上第二条件是靠"同 ref 同正文
    就不落"间接实现的，那层已删除——幂等要写明，不能藏在另一处的比对里。
    旧排版在 compact 重写之后自然消失，所以这条通知也是自限的。

    **只建议，不逼**：旧排版可读，不为格式单独烧一轮压缩。所以通知只说"方便时
    （例如下一次 compact）调一次 compress_context"——真正的重渲染在
    context_sync.rewrite_context，那是全仓唯一合法的重写点。
    唯一会**立刻用到**新排版的是取旧附件：v3 起附件段尾巴带 `file_id`，旧排版没有，
    file_fetch / send_file 的 file_ids 无从填写。通知里把这条例外写明，别的理由都不写。
    """
    if not stale_message_count(entries):
        return None
    if any((e.get("ref") or "") == NOTICE_REF for e in entries or ()):
        return None
    return (
        f"【格式变更通知 · render v1→v{RENDER_VERSION}】消息块升级为 v4："
        "附件段带 〔file_id=N〕，文档与文本附件的索引摘要写入附件段下方。"
        "之前的历史仍是旧排版，**能正常理解，不必因此改变行为**；"
        "旧排版里的图片和文件没有编号，文档也没有持久索引；"
        "要按编号取图或转发（file_fetch / send_file 的 file_ids）或补索引，"
        "先调一次 compress_context：compact 会把保留的历史按新排版重写。"
    )

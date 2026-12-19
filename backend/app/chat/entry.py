"""一条消息 → 账本条目：群聊与私信共用的唯一装配点（文档 §4.3）

群和私信的差别只该有"名字怎么查、正文怎么折"，**块的写法一处都不许分叉**：分叉的后果是
同一句话在群里一套排版、在私信里另一套，AI 学到的形态就成了两套。

调用方（gm / dm）负责把这四件事办好再进来：

- speaker：用 `message_block.speaker_label` 拼好的说话人；
- text：正文（@ 注脚、超长折叠都做过；撤回时传空串）；
- attachments / transcripts：附件快照与文件级文稿；
- reply：被回复的那条（业务层查好的 `ReplyTarget`）。

这里不做任何 IO，也不读时钟——**渲染即落库**要求同样的输入永远得到同样的字节。
"""
from __future__ import annotations

from app.utils.multimodal import attachment_segments
from app.utils.pure.history import make_entry, revoked_text
from app.utils.pure.message_block import (
    RENDER_VERSION, ReplyTarget, Segment, render_block, text_segment,
)


def message_entry(*, time: str, speaker: str, message_id: int | None, actor: str,
                  text: str = "", attachments=None,
                  transcripts: dict[int, str] | None = None,
                  details: dict[int, str] | None = None,
                  reply: ReplyTarget | None = None, revoked: bool = False) -> dict:
    """渲染成账本条目（content = 最终字节），并盖上 `flags.render_version`。

    段顺序由 message_block 定：回复段恒第一，其余按"正文 → 附件"的出现顺序。
    撤回的只留占位：回复段与附件段都不再提——撤回是"这条不算数了"，不是"体积变小了"。
    """
    segments: list[Segment] = []
    if revoked:
        segments.append(text_segment(revoked_text()))
    else:
        if reply is not None:
            segments.append(reply.segment())
        if text:
            segments.append(text_segment(text))
        segments.extend(attachment_segments(
            attachments, transcripts=transcripts, details=details))
    rendered = render_block(time=time, speaker=speaker, message_id=message_id,
                           segments=segments)
    return make_entry("message", rendered, actor=actor, ref=str(message_id or ""),
                      flags={"render_version": RENDER_VERSION})

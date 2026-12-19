"""按需读取附件正文的共享逻辑（主站 attachment_read 与世界 attachment_read 共用）。

两个工具的消息来源不同（主站群聊/私信、世界对话），但参数契约、选区口径、分页与结果
字段一致；这里收「按消息附件选出一个附件」与「读取正文并分页」两段，
工具层只负责各自会话范围的归属校验与返回形状转换。
"""
from __future__ import annotations

from app.utils.multimodal import file_id_of, is_file_attachment

READ_PARAMETERS = {
    "file_id": {"type": "integer",
                "description": "附件 id（上下文附件段里的 〔file_id=N〕）"},
    "message_id": {"type": "integer",
                   "description": "可选：当前会话的消息 id；配合 indexes 取该消息里的附件"},
    "indexes": {"type": "array", "items": {"type": "integer"},
                "description": "可选：消息里的附件编号（1 起，与附件段一致）"},
    "start_line": {"type": "integer", "description": "起始行号（1 起，默认 1）", "default": 1},
    "end_line": {"type": "integer",
                 "description": "结束行号（包含；默认 -1 读到末尾）", "default": -1},
}


def pick_attachment(
    attachments, *, indexes, message_id=None,
    empty_message: str = "当前会话里没有可读的附件消息",
) -> tuple[dict | None, str | None]:
    """按 indexes 从一条消息的附件快照里选出一个附件；失败返回 (None, 错误文案)。"""
    from app.services.content.attachment_source import select_for_fetch

    selection = select_for_fetch(attachments, indexes=indexes)
    if selection.missing_indexes:
        missing = "、".join(str(n) for n in selection.missing_indexes)
        have = "、".join(str(n) for n in selection.available_indexes) or "无"
        return None, f"消息里没有第 {missing} 个附件；可读的编号是：{have}"
    if selection.is_empty:
        if message_id:
            return None, f"消息 {int(message_id)} 不存在、不属于当前会话或没有附件"
        return None, empty_message
    if len(selection.file_ids) > 1:
        have = "、".join(str(n) for n in selection.available_indexes)
        if indexes:
            return None, f"一次只能读取一个附件；请只指定一个 index（可读编号：{have}）"
        return None, (
            f"这条消息有 {len(selection.file_ids)} 个附件，"
            f"请用 indexes 指定要读第几个（可读编号：{have}）"
        )
    target_fid = selection.file_ids[0]
    att = next(
        (a for a in attachments if is_file_attachment(a) and file_id_of(a) == target_fid),
        None,
    )
    if att is None:
        return None, "找不到这个附件：它不在当前会话的可见消息里"
    return att, None


async def read_attachment_payload(db, att: dict, *, args: dict, data_dir: str | None = None):
    """解析行号、读取正文并按行分页。成功返回 (结果字段, None)，失败返回 (None, 错误文案)。"""
    from app.services.content.attachment_content import attachment_body
    from app.utils.pure.pagination import paginate_text, parse_line_range

    try:
        start_line, end_line = parse_line_range(args)
    except (TypeError, ValueError):
        return None, "start_line / end_line 必须是整数"
    name = str(att.get("name") or att.get("path") or "附件")
    try:
        body = await attachment_body(db, att, data_dir=data_dir)
    except ValueError as e:
        return None, f"{name}：无法读取正文（{e}）"
    page = paginate_text(body, start_line=start_line, end_line=end_line)
    payload = {
        "file_id": file_id_of(att),
        "name": name,
        "content": page["content"],
        "total_lines": page["total_lines"],
        "start_line": page["start_line"],
        "end_line": page["end_line"],
        "truncated": page["truncated"],
    }
    if page["truncated"]:
        payload["note"] = (
            f"本次返回达到字符上限，可继续用 start_line={page['end_line'] + 1} 读取后续行"
        )
    elif page["content"] and page["end_line"] < page["total_lines"]:
        payload["note"] = f"还有后续行，可用 start_line={page['end_line'] + 1} 继续读取"
    return payload, None

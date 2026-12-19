"""
通用消息序列化器
将 Message(群聊)和 DMMessage(私信)ORM 对象统一转为 dict,
消除 dm_service 和 group_service 中的重复序列化逻辑。

v2.0: 支持统一 Sender 模型
"""
import json

from sqlalchemy import select

from app.models.sender import Sender


import re
from app.utils.pure.message_block import duration_label
from app.utils.pure.timeutil import to_iso

# 引用摘要正文的字符上限：超过上限时截断，且截断点不落在 <@!id> 令牌内部。
REPLY_CONTENT_LIMIT = 200


def normalize_attachments(attachments: list | str | None) -> list | None:
    """统一归一化 attachments：Text 列（JSON 字符串）转 list。"""
    if isinstance(attachments, str):
        try:
            return json.loads(attachments)
        except (json.JSONDecodeError, TypeError):
            return None
    return attachments


async def mention_names(db, contents) -> dict[int, str]:
    """把若干段正文里出现过的 <@!id> 一次查成名字。

    只查真正出现过的 id（通常 0~2 个），不为此拉整张成员表；导出时一次查全，别一条一条查。
    """
    from app.utils.display_name import display_names
    from app.utils.text import iter_mention_ids

    ids = {uid for content in contents for uid in iter_mention_ids(content or "")}
    if not ids:
        return {}
    return await display_names(db, ids)


# 撤回的会话预览：与账本占位（history.revoked_text）同一语义，但列表要短。
# 一律写"谁撤回了一条消息"（完整名字，不截）：私信也一样——不再分"你/对方"，
# 少一种特判就少一处跟消息里的灰色胶囊对不齐的机会。
REVOKED_PREVIEW = "撤回了一条消息"


def revoked_preview(sender_name: str | None = None) -> str:
    """撤回那条在会话列表里怎么写：有名字就带上，没有就退回中性说法，别猜。"""
    return f"{sender_name} {REVOKED_PREVIEW}" if sender_name else REVOKED_PREVIEW


def truncate_reply_content(content: str | None, limit: int = REPLY_CONTENT_LIMIT) -> str:
    """引用摘要正文截断：不超过 limit 个字符，且不截断 <@!id> 令牌。

    截断点落在令牌内部时回退到令牌起点，保证返回值的每个 mention 令牌都完整可渲染。
    """
    from app.utils.text import MENTION_TOKEN_RE

    text = content or ""
    if len(text) <= limit:
        return text
    cut = limit
    for match in MENTION_TOKEN_RE.finditer(text):
        start, end = match.span()
        if start >= cut:
            break
        if start < cut < end:
            cut = start
            break
    return text[:cut]


def _is_image_attachment(att: dict) -> bool:
    """附件是否按图片渲染：与前端 firstImageAttachment 同口径，通用 MIME 时按文件名扩展名兜底。"""
    from app.utils.mime import guess_mime

    mime = str(att.get("mime_type") or "").strip().lower()
    if mime.startswith("image/"):
        return True
    if mime in ("", "application/octet-stream"):
        return guess_mime(str(att.get("name") or "")).startswith("image/")
    return False


def reply_image(attachments, *, revoked: bool = False) -> dict | None:
    """引用摘要的首图：{file_id, name?}；被引用消息已撤回或没有图片附件时返回 None。"""
    if revoked:
        return None
    for att in normalize_attachments(attachments) or []:
        if not isinstance(att, dict) or not att.get("file_id"):
            continue
        if not _is_image_attachment(att):
            continue
        image = {"file_id": int(att["file_id"])}
        name = att.get("name")
        if name:
            image["name"] = str(name)
        return image
    return None


def build_reply_summary(reply_id: int, target, sender_name: str | None = None) -> dict:
    """被引用的目标消息 → 引用摘要；target 为 None 表示目标不存在。

    撤回后的目标只下发 revoked 标记，content 为空串、image 为 None，不返回原文与缩略图。
    """
    if target is None:
        return {
            "id": int(reply_id),
            "sender_name": "",
            "content": "",
            "image": None,
            "revoked": False,
            "missing": True,
        }
    revoked = bool(getattr(target, "revoked_at", None))
    resolved_name = (sender_name or getattr(target, "sender_name", None) or "").strip()
    return {
        "id": int(getattr(target, "id", reply_id)),
        "sender_name": resolved_name,
        "content": "" if revoked else truncate_reply_content(getattr(target, "content", "")),
        "image": reply_image(getattr(target, "attachments", None), revoked=revoked),
        "revoked": revoked,
        "missing": False,
    }


async def reply_summaries(db, messages, *, kind: str = "group") -> dict[int, dict]:
    """给一批消息批量构造 reply 摘要：{消息 id: 摘要}，非回复消息不在结果里。

    同一批只查一次目标消息与一次发送者名字，不逐条查询。
    kind=group 读取 Message 表并要求目标与引用方同群；kind=dm 读取 DMMessage 表并要求目标与引用方同会话。
    目标不存在或不在同一会话范围内时返回 missing 摘要。
    """
    rows = [m for m in (messages or []) if getattr(m, "reply_to", None)]
    if not rows:
        return {}
    if kind == "dm":
        from app.models.dm import DMMessage
        from app.utils.display_name import display_names

        model = DMMessage
    else:
        from app.models.message import Message
        from app.utils.display_name import sender_names

        model = Message

    targets = (await db.execute(
        select(model).where(model.id.in_({int(m.reply_to) for m in rows}))
    )).scalars().all()
    by_id = {int(t.id): t for t in targets}
    scope_attr = "session_id" if kind == "dm" else "group_id"
    matched: list[tuple[int, int, object | None]] = []
    for message in rows:
        reply_id = int(message.reply_to)
        target = by_id.get(reply_id)
        if target is not None and str(getattr(target, scope_attr, None)) != str(getattr(message, scope_attr, None)):
            target = None
        matched.append((int(message.id), reply_id, target))

    valid = [target for _, _, target in matched if target is not None]
    names_by_target: dict[int, str] = {}
    if valid:
        if kind == "dm":
            names = await display_names(db, {int(t.sender_id) for t in valid})
            names_by_target = {int(t.id): names.get(int(t.sender_id), "") for t in valid}
        else:
            names = await sender_names(db, {(t.sender_type, t.sender_id) for t in valid})
            names_by_target = {
                int(t.id): names.get((t.sender_type, t.sender_id), "") for t in valid
            }

    return {
        message_id: build_reply_summary(
            reply_id, target,
            names_by_target.get(int(target.id)) if target is not None else None,
        )
        for message_id, reply_id, target in matched
    }


def voice_label(duration_ms: int | None) -> str:
    """语音在列表里的写法：[语音] / [语音 12"] / [语音 1'42"]

    时长写法与账本、与语音条的段共用 message_block.duration_label（唯一来源）：
    三处各写一遍取整，迟早在 `59.6 秒` 这种边界上一处写 1'00"、一处写 60"。

    时长缺失（老消息的快照里没有、或探测失败）就退回不带时长的写法，不显示 0'00"。
    """
    label = duration_label(duration_ms)
    return f"[语音 {label}]" if label else "[语音]"


def make_preview(content: str | None, attachments: list | str | None = None, max_len: int = 50) -> str:
    """生成消息预览文本。

    纯附件无文字：
      - 单个 → 图片 [图片]、语音 [语音]，其余显示文件名或 [文件]
      - 多个 → [N个文件]
    有文字 → 截取前 max_len 个字符（去除 HTML 标签）；彩色标签与 Markdown 先在
    text_preview 里脱掉，这里只做截断与附件占位。

    attachments 兼容 list（群聊 JSONB）和 str（私信 Text 列存 JSON）。
    """
    if content:
        plain = re.sub(r'<[^>]+>', '', content)
        preview = plain[:max_len]
        if len(plain) > max_len:
            preview += "..."
        return preview

    atts = normalize_attachments(attachments)
    if not atts:
        return ""

    count = len(atts)
    if count == 1:
        a = atts[0]
        if isinstance(a, dict):
            mime = a.get('mime_type', '') or ''
            if mime.startswith('image/'):
                return "[图片]"
            # 语音给占位而不是文件名：voice_20261114104640_1.mp3 在列表里既长又没信息
            if mime.startswith('audio/'):
                return voice_label(a.get('duration_ms'))
            name = a.get('name', '')
            if name:
                return name[:max_len] + ("..." if len(name) > max_len else "")
        return "[文件]"
    return f"[{count}个文件]"


def text_preview(
    content: str | None,
    attachments: list | str | None = None,
    *,
    names: dict[int, str] | None = None,
    max_len: int = 50,
    keep_url: bool = True,
) -> str:
    """一条消息 → 给人看的一行：@ 令牌换名字 → 去 Markdown 与彩色标签 → 截断。

    会话列表与站内浮窗共用这一份拼法（浮窗传 keep_url=False 省地方）：
    两处各写一套，就会出现「列表里露着 [blue]、浮窗里是干净的」这种对不齐。
    [blue]…[/blue] 是站内自定义文法，不脱掉的话侧栏直接显示字面量。
    """
    from app.utils.text import plainify_markdown, render_mention_names

    plain = plainify_markdown(render_mention_names(content or "", names or {}), keep_url=keep_url)
    return make_preview(plain, attachments, max_len=max_len)


def preview_of(message, names: dict[int, str] | None = None, max_len: int = 50) -> str:
    """会话列表那一行预览：撤回的只留占位，不把原文透出去。

    撤回是「这条没了」，原文只留在库里（审计/排障）。消息渲染按 revoked_at 走占位，
    列表预览也得走同一个口径——否则撤回后侧栏还挂着原话，刷新也甩不掉。
    """
    if getattr(message, "revoked_at", None):
        return REVOKED_PREVIEW
    return text_preview(
        getattr(message, "content", None),
        getattr(message, "attachments", None),
        names=names,
        max_len=max_len,
    )


def serialize_message(message, *,
                      sender_name=None,
                      sender_type=None,
                      sender_avatar_url=None,
                      sender_state=None,
                      conversation_key='group_id',
                      include_read_at=False,
                      reply_summary=None) -> dict:
    """将消息 ORM 对象序列化为字典。

    兼容 Message (群聊) 和 DMMessage (私信) 两种模型,
    通过 getattr 鸭子类型访问字段,用参数处理模型差异。

    Args:
        message: Message 或 DMMessage ORM 实例
        sender_name: 发送者名称(ORM 字段为 None 时使用)
        sender_type: 发送者类型(ORM 字段为 None 时使用)
        sender_avatar_url: 发送者头像 URL(ORM 字段为 None 时使用)
        conversation_key: 会话 ID 键名,群聊用 'group_id',私信用 'session_id'
        include_read_at: 是否包含 read_at 字段(私信有,群聊无)
        reply_summary: 本条消息的 reply 摘要（非回复消息为 None）；不传时读取发送路径挂在
            message 上的 _reply_summary，两者都没有时输出 None
    """
    # sender_name: 参数优先于 ORM 字段(联邦消息通过 ORM 字段存储)
    effective_name = sender_name or getattr(message, 'sender_name', None)

    # sender_type: 参数优先于 ORM 字段(DMMessage 无此字段,靠调用方传入)
    effective_type = sender_type or getattr(message, 'sender_type', None)

    # sender_avatar_url: ORM 优先于参数(Message 模型 ORM 存储联邦权威值),空值统一归一到 None
    # 注意:与 sender_name/type 的参数优先策略不同--avatar 在联邦场景下由 _download_remote_avatar
    # 后台下载后写入 DB,DB 值比消息中的临时 URL 更权威。
    effective_avatar = getattr(message, 'sender_avatar_url', None) or sender_avatar_url or None

    # attachments: JSONB 自动反序列化,Text 列需手动 json.loads
    attachments = normalize_attachments(getattr(message, 'attachments', None))

    conversation_value = getattr(message, conversation_key, None)

    # 撤回：正文不再下发（原文只在库里），只把"撤回过"这个事实给前端
    revoked = bool(getattr(message, "revoked_at", None))

    # 引用摘要：批量路径显式传入；发送路径在消息对象上挂 _reply_summary，
    # 使发送响应与 WS 推送走同一份摘要而不必在这里查询数据库。
    reply = reply_summary if reply_summary is not None else getattr(message, "_reply_summary", None)

    result = {
        "id": message.id,
        conversation_key: conversation_value,
        "sender_type": effective_type,
        "sender_id": message.sender_id,
        "sender_name": effective_name,
        "sender_avatar_url": effective_avatar,
        "content": "" if revoked else message.content,
        "revoked": revoked,
        "reply_to": getattr(message, 'reply_to', None),
        "reply": reply,
        "source_public_id": getattr(message, 'source_public_id', None),
        "via": getattr(message, 'via', None),
        "sender_state": sender_state,
        "attachments": attachments,
        "created_at": to_iso(message.created_at),
    }

    # message_type(DMMessage 有,Message 没有,默认 'normal')
    mt = getattr(message, 'message_type', None)
    if mt:
        result["message_type"] = mt

    if include_read_at:
        m_read_at = getattr(message, 'read_at', None)
        result["read_at"] = str(m_read_at) if m_read_at else None

    return result


def serialize_message_with_sender(message, sender: Sender, *,
                                  sender_state=None,
                                  conversation_key='group_id',
                                  include_read_at=False,
                                  reply_summary=None) -> dict:
    """使用统一 Sender 模型序列化消息。

    Args:
        message: Message 或 DMMessage ORM 实例
        sender: 统一发送者模型
        sender_state: 发送者状态(在线/离线等)
        conversation_key: 会话 ID 键名,群聊用 'group_id',私信用 'session_id'
        include_read_at: 是否包含 read_at 字段
        reply_summary: 本条消息的 reply 摘要（非回复消息为 None）；不传时读取 message._reply_summary
    """
    attachments = normalize_attachments(getattr(message, 'attachments', None))

    conversation_value = getattr(message, conversation_key, None)

    revoked = bool(getattr(message, "revoked_at", None))

    reply = reply_summary if reply_summary is not None else getattr(message, "_reply_summary", None)

    result = {
        "id": message.id,
        conversation_key: conversation_value,
        "sender": sender.to_dict(),
        "content": "" if revoked else message.content,
        "revoked": revoked,
        "reply_to": getattr(message, 'reply_to', None),
        "reply": reply,
        "source_public_id": getattr(message, 'source_public_id', None),
        "via": getattr(message, 'via', None),
        "sender_state": sender_state,
        "attachments": attachments,
        "created_at": to_iso(message.created_at),
    }

    mt = getattr(message, 'message_type', None)
    if mt:
        result["message_type"] = mt

    if include_read_at:
        m_read_at = getattr(message, 'read_at', None)
        result["read_at"] = str(m_read_at) if m_read_at else None

    return result

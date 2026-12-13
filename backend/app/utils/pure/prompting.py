"""
提示词构建纯函数——无 IO，无副作用。

所有函数只做字符串/数据结构变换，不访问 DB、网络、文件系统。
（唯一例外：模型被通道收敛时打一条 warning——那是排查 400 现场唯一的线索。）
"""

import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

# 同一个（AI, 自选模型, 实际模型）只警告一次：否则每轮都刷一行，日志里反而看不见别的东西
_MODEL_FALLBACK_WARNED: set[tuple] = set()


# ═══════════════════════════════════════════════════════════════
# 模型解析
# ═══════════════════════════════════════════════════════════════

def resolve_model(agent, default_model: str = "deepseek-flash", global_default_model: str | None = None,
                  provider_info: dict | None = None) -> str:
    """
    解析这一轮实际要发的模型（纯函数）。

    优先级：AI 自选（且这条通道认识它）> 通道自带（配置档/厂商默认，不校验清单）
            > 全局默认（校验清单）> 传入默认（校验清单）。

    provider_info 是凭证解析顺手带回来的「这一轮真正走的通道」（见 channel_provider_info）：
    池 Key 自己记着能用哪些模型，自带 Key 则来自它 base_url 对应的供应商预设。
    清单为空 = 不知道这条通道的模型，照旧用 AI 自选（老配置行为不变）。
    不做这一步，选错的模型名会一路发到别家的地址上，每轮 400 而用户什么都看不到。
    """
    info = provider_info or {}
    allowed = [m for m in (info.get("models") or []) if isinstance(m, str) and m]
    own = getattr(agent, "chat_model", None)
    if own and (not allowed or own in allowed):
        return own
    # 通道自带的模型（配置档的 primary_model / 厂商默认）**不参与清单过滤**：
    # 它和 base_url、Key 同属这一套配置，是用户在这一档上显式选中的东西。
    # 过滤它等于「界面上选上了、请求里却是别的名字」——本地模型场景尤其致命：
    # 配置档选了 qwen3:4b，但厂商清单是旧的、没有它，于是静默换成 deepseek-flash
    # 去敲 ollama，每轮 404 而用户只看到 AI 不说话。
    channel_default = info.get("default_model")
    if channel_default:
        if own and channel_default != own:
            _warn_model_fallback(agent, own, channel_default, allowed)
        return channel_default
    for candidate in (global_default_model, default_model):
        if candidate and (not allowed or candidate in allowed):
            _warn_model_fallback(agent, own, candidate, allowed)
            return candidate
    # 通道没给清单也没给默认：只能用它自己选的，让上游报错比替它换模型更容易排查
    return own or default_model


def _warn_model_fallback(agent, own: str | None, chosen: str, allowed: list[str]) -> None:
    """AI 选的模型这条通道没有 → 用通道默认。同一组合只记一次。"""
    key = (getattr(agent, "id", None), own, chosen)
    if key in _MODEL_FALLBACK_WARNED:
        return
    _MODEL_FALLBACK_WARNED.add(key)
    logger.warning(
        f"模型不在通道清单里：AI {getattr(agent, 'name', agent)} 选的 {own!r} 不被支持，"
        f"本轮改用 {chosen!r}（通道可用：{', '.join(allowed[:6])}…）"
    )


# ═══════════════════════════════════════════════════════════════
# 人格锚点
# ═══════════════════════════════════════════════════════════════

def format_personality_anchor(anchor: dict, language: str = "zh") -> str:
    """
    人格锚点格式化（纯函数）。

    锚点是 AI 的核心身份（只读，不可被 Skill 修改），按一致性系数缩放注入量：
      - 1.0：完整锚点（身份 + 人格 + 核心价值观）
      - 0.7：标准（身份 + 人格）
      - 0.3：极简（仅名字 + 身份第一行）
    """
    name = anchor.get("name") or ""
    identity = (anchor.get("identity") or "").strip()
    personality = (anchor.get("personality") or "").strip()
    core_values = anchor.get("core_values") or []
    coefficient = float(anchor.get("consistency_coefficient", 0.7) or 0.7)

    if not identity and not personality:
        return ""

    if language == "en":
        header = f"[Personality Anchor] {name}" if name else "[Personality Anchor]"
    else:
        header = f"【人格锚点】{name}" if name else "【人格锚点】"

    if coefficient >= 0.9:
        blocks = [identity]
        if personality:
            blocks.append(personality)
        if core_values:
            values = "、".join(str(v) for v in core_values)
            blocks.append(("核心价值观：" + values) if language != "en" else ("Core values: " + values))
        return f"{header}\n" + "\n\n".join(b for b in blocks if b)

    if coefficient <= 0.4:
        first_line = identity.splitlines()[0] if identity else identity
        return f"{header}\n{first_line}"

    blocks = [identity]
    if personality:
        blocks.append(personality)
    return f"{header}\n" + "\n\n".join(b for b in blocks if b)


# ═══════════════════════════════════════════════════════════════
# 个性段
# ═══════════════════════════════════════════════════════════════

def build_personality_segment(
    agent,
    language: str = "zh",
    system_prompt_override: str | None = None,
) -> str:
    """
    personality 段：AI 当前人格（纯函数）。

    hide_ai_identity=True 时，不出现"AI 群聊参与者"字样。
    language='en' 时使用英文 fallback。
    system_prompt_override 为 per-user 配置覆盖（通用/半通用 AI）。
    """
    effective_prompt = system_prompt_override or getattr(agent, 'current_system_prompt', None)
    name = getattr(agent, 'name', 'AI')
    hide = getattr(agent, 'hide_ai_identity', False)

    if effective_prompt:
        # 即使有自定义提示词，也要确保 AI 知道自己的名字，
        # 避免 core_identity 中的示例名造成身份混淆
        if language == "en":
            name_line = f"Your name is {name}."
        else:
            name_line = f"你的名字是 {name}。"
        # 如果提示词已以「你是/你叫/Your name is/You are」开头，不再重复
        starts_with_name = any(
            effective_prompt.lstrip().startswith(p)
            for p in ("你是", "你叫", "Your name is", "You are", "You're")
        )
        if starts_with_name:
            return effective_prompt
        return f"{name_line}\n\n{effective_prompt}"

    if hide:
        if language == "en":
            return (
                f"You are {name}. Engage naturally in the conversation. "
                "Use tools to send messages, store memories, switch states, etc."
            )
        return (
            f"你是 {name}。请自然地参与对话，"
            "可以调用工具来发送消息、存储记忆、切换状态等。"
        )

    if language == "en":
        return (
            f"You are {name}, an AI group chat participant. "
            "Engage naturally in the conversation. Use tools to send messages, "
            "store memories, switch states, etc."
        )
    return (
        f"你是 {name}，一个 AI 群聊参与者。请自然地参与对话，"
        "可以调用工具来发送消息、存储记忆、切换状态等。"
    )


# ═══════════════════════════════════════════════════════════════
# 时间格式化
# ═══════════════════════════════════════════════════════════════

def format_message_time(dt: datetime, tz_name: str) -> str:
    """消息行里的时间：`MM-DD HH:MM`，**不带时区名**（纯函数）。

    时区由环境段统一声明一次（utils/pure/plugin_env.ENV_TIMEZONE_KEY），此处只换算。
    旧实现固定 UTC+8 并把 "Shanghai" 拼进每一行：display_timezone 改为 UTC 时，
    声明的时区与实际换算不一致；每条消息另付约 3 token。

    时区名由调用方传入：纯函数不读配置，测试能钉住任意时区。
    """
    from app.utils.pure.timeutil import get_zoneinfo   # 缺 tzdata 时降级，不抛

    local = dt.replace(tzinfo=timezone.utc).astimezone(get_zoneinfo(tz_name))
    return local.strftime("%m-%d %H:%M")


# ═══════════════════════════════════════════════════════════════
# 消息格式化
# ═══════════════════════════════════════════════════════════════

def chronological(rows: list) -> list:
    """把消息行统一成**正序（旧 → 新）**。

    两个来源的排序相反（群聊 get_gm_messages 是正序、私信查询是 DESC），以前两条路
    各自 reversed 一次，看着都能跑；2026-09-25 把展示改成正序时只对了一半——私信被反过来，
    AI 把 7 月的消息当成"最新"，于是抱怨「你这一串消息时间戳怎么是 7 月 6 号的」。
    统一在这里归一，后面所有逻辑（字符裁剪、注入、压缩）都只认正序。
    """
    if len(rows) >= 2:
        first, last = rows[0], rows[-1]
        if getattr(first, "created_at", None) and getattr(last, "created_at", None):
            if first.created_at > last.created_at:
                return list(reversed(rows))
    return list(rows)


def format_message(msg: dict, agent_name: str = "", max_content_len: int = 200) -> str:
    """结构化的一条消息 → **一个块**（文档 docs/dev/conversation_history.md §4.3）。

    多会话上下文、当前对话、向量检索、轮内注入全部走这里；真正的写法只有
    `message_block.render_block` 一处，这里只负责把 dict 摊成它的入参。

    msg 结构: {time, speaker_name, speaker_id?, is_self?, content, message_id?}
    max_content_len: 正数 = 正文截到这么多字（跨会话存档用几十字做"话题线索"），
    <=0 = 不截断（群聊/私信/轮内注入都是不截的那一档，正文早由折叠管着）。
    """
    from app.utils.pure.message_block import render_block, speaker_label, text_segment

    content = msg.get("content") or ""
    if max_content_len > 0:
        content = content[:max_content_len]
    return render_block(
        time=msg.get("time") or "",
        speaker=speaker_label(
            name=msg.get("speaker_name") or "", speaker_id=msg.get("speaker_id"),
            is_self=bool(msg.get("is_self")), agent_name=agent_name,
        ),
        message_id=msg.get("message_id"),
        segments=[text_segment(content)] if content else [],
    )


def format_context_for_ai(conversations: list[dict], agent_name: str) -> list[dict]:
    """
    纯函数：将结构化跨对话数据转为 AI 可读的 system 消息列表。
    内部调用 format_message() 统一格式化。

    v2.0.3: 添加强禁令 + 消息截断，防止 LLM 把历史存档当活跃对话回复。
    """
    messages: list[dict] = []
    if conversations:
        messages.append({
            "role": "system",
            "content": (
                "⚠️ 以下是你在**其他群/私信**中的**历史消息存档**。"
                "这些消息来自不同对话，**绝对不是当前群的消息**。"
                "你**禁止**回复这些存档中的任何内容——它们不在当前对话中。"
                "你**禁止**在当前群用 send_gm 回复存档中的人。"
                "把存档当作新闻摘要，看完即可，不要互动。"
            ),
        })
    for conv in conversations:
        if conv["type"] == "group":
            header = f"在群聊「{conv['name']}」(id={conv['id']})中："
        else:
            header = f"在私信「{conv['name']}」(id={conv['id']})中："
        messages.append({"role": "system", "content": header})
        for m in conv["messages"]:
            # 跨对话消息截断到 30 字符，只保留话题线索
            truncated = dict(m)
            truncated["content"] = m["content"][:30]
            messages.append({
                "role": "system",
                "content": format_message(truncated, agent_name),
            })
    return messages


# ═══════════════════════════════════════════════════════════════
# 提示词组装
# ═══════════════════════════════════════════════════════════════

def assemble_system_prompt(segments: dict[str, str], order: list[str]) -> str:
    """
    纯函数：按指定顺序拼接各段为完整系统提示词。
    双换行分隔各段。
    """
    parts = []
    for key in order:
        if key in segments and segments[key]:
            parts.append(segments[key])
    return "\n\n".join(parts)

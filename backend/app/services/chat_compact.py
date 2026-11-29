"""会话压缩的公共半截 —— 群世界机器人（world_chat_compact）与创建助手共用。

为什么抽出来：两边要的是同一件事——把「窗口之外」的对话喂给模型生成摘要，再带着旧摘要
（它是更早内容的唯一载体）合并。窗口账、输入拼法、调模型取摘要这三步只要抄两遍，
下次改「喂多少条」「怎么提取摘要」就必然只改一边。

各业务自己的部分不在这里：群世界的凭证/模型/配置落点、创建助手的 draft 摘要与边界
（对应群世界的 chat_summaries / chat_summary_bounds）由调用方负责。
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

# 一次压缩最多喂多少条给摘要模型：超长会话别把「生成摘要」这次调用本身顶爆
COMPACT_INPUT_MAX = 300

# 群世界把 AI 消息存成 role="ai"，创建助手存成 "assistant"：进 LLM 前统一映射。
# 其它角色（user/tool/note）原样交给调用方的过滤逻辑——tool/note 本来就不该进摘要。
DEFAULT_ROLE_MAP = {"ai": "assistant"}


def _llm_role(row: dict, mapping: dict[str, str]) -> str:
    """存储角色 → LLM 角色；不认识的按 user（tool/note 本来不该进来，进来也只会让请求体非法）。"""
    role = str(row.get("role") or "")
    if role in mapping:
        return mapping[role]
    return role if role in ("user", "assistant", "system") else "user"


def window_plan(total: int, keep_last: int) -> dict:
    """窗口账（纯函数）：真实对话多少条、保留几条、窗口外几条可压"""
    return {"real_messages": total, "keep_last": keep_last, "compressible": max(0, total - keep_last)}


def build_compact_input(rows: list[dict], summary: str = "", *, keep_last: int,
                        cap: int = COMPACT_INPUT_MAX, header: str = "对话",
                        role_map: dict[str, str] | None = None) -> list[dict]:
    """拼给 compress_messages 的输入：占位 system + 旧摘要 + 窗口外的对话（最近 cap 条）。

    - **旧摘要必须带上**：它是更早内容的唯一载体，不带就等于这次压缩把历史抹掉
    - 只喂窗口外的部分：窗口内最近 N 条聊天本来就会原样带上
    - role_map 把存储层的角色翻成 LLM 角色（群世界的 ai → assistant）
    """
    mapping = {**DEFAULT_ROLE_MAP, **(role_map or {})}
    payload = [{"role": "system", "content": header}]
    if summary:
        payload.append({"role": "system", "content": f"【此前的上下文摘要】\n{summary}"})
    outside = rows[:max(0, len(rows) - keep_last)][-cap:]
    payload += [
        {"role": _llm_role(r, mapping), "content": str(r.get("content") or "")}
        for r in outside
    ]
    return payload


def summary_of(new_messages: list[dict], stats: dict | None = None) -> str:
    """从压缩结果里取摘要正文：stats 里有就先用它（唯一真源），否则按标记回查消息。"""
    if isinstance(stats, dict) and (stats.get("summary") or "").strip():
        return str(stats["summary"]).strip()
    return next(
        (str(m.get("content") or "") for m in (new_messages or [])
         if m.get("role") == "system" and "上下文摘要" in str(m.get("content") or "")),
        "",
    )


async def summarize_rows(rows: list[dict], *, previous_summary: str, keep_last: int,
                         api_base_url: str, api_key: str | None, model: str,
                         header: str = "对话", role_map: dict[str, str] | None = None,
                         cap: int = COMPACT_INPUT_MAX) -> tuple[str, dict]:
    """把窗口外的对话交给模型压成摘要，返回 (摘要正文, 压缩统计)。

    摘要为空/调用失败时抛 RuntimeError：调用方自己决定是报错还是回退到规则摘要。
    """
    from app.services.memory.context_compression_service import compress_messages

    payload = build_compact_input(
        rows, previous_summary, keep_last=keep_last, cap=cap,
        header=header, role_map=role_map,
    )
    new_messages, stats = await compress_messages(
        messages=payload, api_base_url=api_base_url, api_key=api_key, model=model,
        keep_system=True,
        keep_last_n=0,        # 窗口内的消息不在这份输入里，这里的全部内容都该被摘要
    )
    if not stats.get("compressed"):
        raise RuntimeError(str(stats.get("reason") or "压缩未执行"))
    summary = summary_of(new_messages, stats)
    if not summary:
        raise RuntimeError("摘要提取失败")
    return summary, stats

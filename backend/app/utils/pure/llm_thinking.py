"""DeepSeek thinking 模式的历史思考回传适配。

DeepSeek API 规定：请求携带 tools 参数时，历史 assistant 消息必须回传
reasoning_content，否则返回 400（见 https://api-docs.deepseek.com/guides/thinking_mode/）。
账本只保存渲染后的对话文本，不保存私有思考正文；跨轮历史缺少该字段时，在请求构造层补空
字符串。同轮工具循环中已携带的 reasoning_content 原样保留。
"""
from __future__ import annotations


def backfill_reasoning_content(messages: list[dict]) -> list[dict]:
    """为缺失 reasoning_content 的 assistant 消息补空字符串，返回新列表。

    不修改入参消息；已有 reasoning_content（含空字符串）原样保留。兼容层返回的
    reasoning 字段在没有 reasoning_content 时作为回传值。
    """
    out: list[dict] = []
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "assistant":
            out.append(message)
            continue
        if message.get("reasoning_content") is None:
            message = {
                **message,
                "reasoning_content": message.get("reasoning") or "",
            }
        out.append(message)
    return out

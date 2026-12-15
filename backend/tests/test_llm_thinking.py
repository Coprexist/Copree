"""DeepSeek thinking 模式带 tools 时的历史思考回填。

回归背景：2026-12-16 00:29 私信第二轮请求返回 400，
The reasoning_content in the thinking mode must be passed back to the API。
原请求已复现：为历史 assistant 补空字符串后返回 200。
"""
from __future__ import annotations

import pytest

from app.ai.llm import _build_chat_payload
from app.utils.pure.llm_thinking import backfill_reasoning_content

TOOLS = [{
    "type": "function",
    "function": {
        "name": "get_time",
        "description": "返回当前时间",
        "parameters": {"type": "object", "properties": {}},
    },
}]


def _payload(messages, **overrides):
    params = dict(
        model="deepseek-flash",
        temperature=0.8,
        top_p=0.9,
        max_tokens=64,
        tools=TOOLS,
        thinking_enabled=True,
        provider_supports_thinking=True,
        api_base_url="https://api.deepseek.com",
    )
    params.update(overrides)
    return _build_chat_payload(messages=messages, **params)


def test_backfill_adds_missing_field_for_assistant_only():
    messages = [
        {"role": "system", "content": "规则"},
        {"role": "assistant", "content": "上一轮回复"},
        {"role": "user", "content": "新消息"},
    ]
    out = backfill_reasoning_content(messages)

    assert [m["role"] for m in out] == ["system", "assistant", "user"]
    assert out[1]["reasoning_content"] == ""
    assert "reasoning_content" not in out[0]
    assert "reasoning_content" not in out[2]
    assert "reasoning_content" not in messages[1], "不修改入参消息"


def test_backfill_keeps_existing_value_and_reads_alias():
    messages = [
        {"role": "assistant", "reasoning_content": "已有思考", "content": "A"},
        {"role": "assistant", "reasoning": "兼容层思考", "content": "B"},
        {"role": "assistant", "reasoning_content": "", "reasoning": "别名", "content": "C"},
    ]
    out = backfill_reasoning_content(messages)

    assert out[0]["reasoning_content"] == "已有思考"
    assert out[1]["reasoning_content"] == "兼容层思考"
    assert out[2]["reasoning_content"] == "", "已有空字符串不被别名覆盖"


def test_payload_backfills_history_when_thinking_with_tools():
    messages = [
        {"role": "system", "content": "规则"},
        {"role": "assistant", "content": "历史回复"},
        {"role": "user", "content": "当前消息"},
    ]
    body = _payload(messages)

    assistants = [m for m in body["messages"] if m["role"] == "assistant"]
    assert [m["reasoning_content"] for m in assistants] == [""]
    assert "reasoning_content" not in messages[1]


def test_payload_preserves_tool_loop_reasoning():
    messages = [
        {"role": "assistant", "reasoning_content": "调用前的思考",
         "content": None, "tool_calls": [{"id": "c1", "type": "function",
                                          "function": {"name": "get_time", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "12:00"},
    ]
    body = _payload(messages)

    assert body["messages"][0]["reasoning_content"] == "调用前的思考"
    assert body["messages"][1] == messages[1]


@pytest.mark.parametrize(
    "overrides",
    [
        {"tools": None},
        {"thinking_enabled": False},
        {"provider_supports_thinking": False},
        {"api_base_url": "http://127.0.0.1:11434/v1"},
    ],
    ids=["no-tools", "thinking-off", "unsupported", "local-endpoint"],
)
def test_payload_leaves_other_channels_untouched(overrides):
    messages = [
        {"role": "system", "content": "规则"},
        {"role": "assistant", "content": "历史回复"},
        {"role": "user", "content": "当前消息"},
    ]
    body = _payload(messages, **overrides)

    assert "reasoning_content" not in body["messages"][1]


def test_payload_backfills_with_leading_system_layout():
    messages = [
        {"role": "system", "content": "稳定"},
        {"role": "system", "content": "动态"},
        {"role": "assistant", "content": "历史回复"},
        {"role": "user", "content": "当前消息"},
    ]
    body = _payload(messages, system_layout="leading")

    assistants = [m for m in body["messages"] if m["role"] == "assistant"]
    assert [m["reasoning_content"] for m in assistants] == [""]

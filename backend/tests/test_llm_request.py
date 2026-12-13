"""LlmRequest 的结构契约：派生只差一处、字段一个不漏。

这组测试不检查"某个具体字段值对不对"，而是钉住**形状**：
- 加字段忘了让 request_body 带上 → 第一条红；
- 派生时顺手改了别的字段 → 第二条红；
- chat_completion 改了参数名 / 删了参数 → 最后一条红。

为什么值得单独存在：这套约束原本靠"记得两份一起改"，而它已经漏过一次
（压缩侧手抄 8 个字段，漏了 provider_supports_thinking）。
"""
from __future__ import annotations

import dataclasses
import inspect

import pytest

from app.ai.llm_request import LlmRequest


def _req(**kw) -> LlmRequest:
    base = dict(model="deepseek-v4-pro", tools=[{"type": "function"}],
                temperature=0.8, top_p=0.9, presence_penalty=0.5, frequency_penalty=0.5,
                thinking_enabled=True, provider_supports_thinking=False,
                stream=True, system_layout="leading")
    base.update(kw)
    return LlmRequest(**base).with_prompt([{"role": "user", "content": "hi"}])


def test_request_body_covers_every_field():
    """request_body 必须恰好是全部字段：少一个就是下一次缓存不命中的地方。"""
    body = _req().request_body()
    assert set(body) == {f.name for f in dataclasses.fields(LlmRequest)}


def test_with_prompt_changes_only_messages():
    """压缩派生 prompt 时，其余字段必须逐项相同——这是前缀缓存能命中的前提。"""
    before = _req()
    after = before.with_prompt([*before.messages, {"role": "user", "content": "总结"}])

    changed = {k for k, v in after.request_body().items()
               if v != before.request_body()[k]}
    assert changed == {"messages"}


def test_with_max_tokens_changes_only_the_budget():
    before = _req()
    after = before.with_max_tokens(1234)

    changed = {k for k, v in after.request_body().items()
               if v != before.request_body()[k]}
    assert changed == {"max_tokens"}
    assert after.max_tokens == 1234
    assert before.max_tokens != 1234, "原对象不能被改（frozen）"


def test_request_is_frozen():
    """派生返回新对象，原对象不变——避免压缩把本轮的参数改坏。"""
    req = _req()
    with pytest.raises(dataclasses.FrozenInstanceError):
        req.temperature = 1.0  # type: ignore[misc]


def test_request_body_refuses_half_built_request():
    """没有 messages 的请求发不出去：宁可当场报错，也不要发一份缺内容的请求体。"""
    with pytest.raises(ValueError):
        LlmRequest(model="deepseek-v4-pro").request_body()


def test_every_body_key_is_accepted_by_chat_completion():
    """request_body 的每个键都必须是 chat_completion 的形参。

    chat_completion 改了参数名或删了参数，这条会红——比等到线上 TypeError 早一步。
    """
    from app.ai.llm import chat_completion

    params = {
        name for name, p in inspect.signature(chat_completion).parameters.items()
        if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
    }
    assert set(_req().request_body()) <= params

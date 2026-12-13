"""一次模型请求的请求体参数：不可变，只能派生。

压缩不是另一种请求，它是「同一份请求 + 末尾追加一条指令 + 更大的 max_tokens」。要让前缀
缓存命中，两份请求体必须逐字节相同，所以压缩只能从本轮请求**派生**，不能自己拼一份。

这个对象存在的理由就是把这条约束变成结构：字段长在对象上，派生时天然带上；手抄一份字段
清单一定会漏。2026-12-13 之前是字典加逐项手抄，连着漏了 user_id、temperature、thinking、
stream、system_layout、tools；改成字典单一来源之后，压缩侧仍然漏着
provider_supports_thinking——它决定 thinking 字段发不发，漏了在非 DeepSeek 通道上就是另一份
请求体，而当时没有任何测试会发现。

对象比字典高级不是理由；**手抄会漏、派生不会**才是。
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields, replace

from app.utils.pure.chat_template import ANYWHERE

# 默认最大输出 token 数（唯一出处：llm.py 的签名从这里取）
LLM_MAX_TOKENS_DEFAULT = 64000


@dataclass(frozen=True)
class LlmRequest:
    """影响请求体的全部参数。

    运行时句柄（api_key / pool_key_id / db / on_tool_call / agent_id）不在这里：它们不参与
    请求体，也不该被压缩派生时带走。放进来的每一项都必须能在请求指纹里找到。
    """

    model: str
    messages: list[dict] = field(default_factory=list)
    max_tokens: int = LLM_MAX_TOKENS_DEFAULT
    tools: list[dict] | None = None
    temperature: float = 0.8
    top_p: float = 0.9
    presence_penalty: float = 0.5
    frequency_penalty: float = 0.5
    response_format: dict | None = None
    thinking_enabled: bool | None = None
    provider_supports_thinking: bool | None = None
    stream: bool = False
    system_layout: str = ANYWHERE

    def with_prompt(self, messages: list[dict]) -> "LlmRequest":
        """只换聊天内容：压缩在末尾追加指令时用，其余字段一个不动。"""
        return replace(self, messages=messages)

    def with_max_tokens(self, max_tokens: int) -> "LlmRequest":
        """只换输出预算：压缩要把摘要撑到写得下。"""
        return replace(self, max_tokens=int(max_tokens))

    def request_body(self) -> dict:
        """发给 chat_completion 的请求参数（**唯一出口**）。

        字段用 dataclasses.fields 现取，不另写第二份清单——手写的那份就是下一次漏字段的地方。
        正常对话与压缩都必须从这里取。
        """
        if not self.messages:
            raise ValueError("LlmRequest 还没有 messages：先 with_prompt() 再发请求")
        return {f.name: getattr(self, f.name) for f in fields(self)}

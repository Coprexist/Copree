"""工具定义的语义与编码 —— 一份声明，多种对外形状。

一个工具的**语义**是平台资产：叫什么、给模型看的说明、收哪些参数、哪些必填。
**编码**是某个对外面的方言：OpenAI Function Calling 的 `{type: "function", ...}`、
MCP 的 `{name, description, inputSchema}`。两者以前一起长在
`ToolPlugin.to_definition()` 里，于是每多一个对外面，就得从 OpenAI 的壳里反解
字段——壳一变，反解静默错位。更实际的问题是**按会话条件裁剪工具**：以前只裁得到
OpenAI 那一份，换个方言就把本该隐藏的能力原样报给客户端。

收成 `ToolSpec` 之后：加一种方言 = 加一个编码函数，工具声明一行不改；
条件裁剪在语义上做一次，所有方言天然一致。

`segment` 是 Copree 的技能段，不是协议语义——`openai_definition()` 保留它是因为
既有契约（前端与插件系统直接读 `definition["segment"]`，改它要同时动前端与插件 SDK，
属于另一件事），`mcp_tool()` 不输出它（MCP 没有分段概念）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence


@dataclass(frozen=True)
class ToolSpec:
    """一个工具的语义描述。

    不可变：按条件裁剪（如禁用某类技能时收掉对应参数枚举）产生新对象，
    绝不改注册表里那一份——注册表是全局单例，改它等于改了所有会话。
    """

    name: str
    description: str
    #: JSON Schema 的 properties（参数名 → schema），与 required 一起构成 inputSchema
    parameters: Mapping[str, Any]
    required: Sequence[str] = ()
    #: Copree 技能段 key；编码器自行决定是否输出（见模块说明）
    segment: str = ""


def input_schema(spec: ToolSpec) -> dict[str, Any]:
    """`ToolSpec` → 一份 JSON Schema object。

    OpenAI 的 `parameters` 与 MCP 的 `inputSchema` 都是它，只是挂在不同的键名下，
    所以两种编码共用这个构造器——schema 只有一份来源，不会一种方言对、另一种忘改。
    """
    return {
        "type": "object",
        "properties": dict(spec.parameters),
        "required": list(spec.required),
    }


def openai_definition(spec: ToolSpec) -> dict[str, Any]:
    """OpenAI Function Calling 格式的工具定义。

    发给 LLM 的 tools 与技能目录、管理面板都读这个形状。`segment` 是 Copree 私货，
    原样保留（见模块说明）。
    """
    return {
        "type": "function",
        "segment": spec.segment,
        "function": {
            "name": spec.name,
            "description": spec.description,
            "parameters": input_schema(spec),
        },
    }


def mcp_tool(spec: ToolSpec) -> dict[str, Any]:
    """MCP `tools/list` 里的一个工具。

    形状取自 MCP 规范（2025-11-25）的 `Tool`：`name` / `description` / `inputSchema`。
    没有 OpenAI 的 `type` / `function` 外壳，也没有 `segment`。
    """
    return {
        "name": spec.name,
        "description": spec.description,
        "inputSchema": input_schema(spec),
    }

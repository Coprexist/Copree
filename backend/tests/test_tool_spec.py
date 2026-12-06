"""工具定义的语义层与编码层。

这次拆分的两条验收线：

1. **不改行为**：OpenAI 定义逐字段与拆分前相同——前端、插件 SDK、技能目录、
   管理面板都在读 `{type, segment, function}` 这个壳，形状一动就是全线回归。
2. **只多不少**：同一份语义能编码成 MCP 的 `Tool`（`inputSchema`），并且按会话
   做的裁剪在两种编码里一致。以前裁剪直接改编好码的 OpenAI 壳，换一个对外面就会
   把被禁的能力重新报给客户端，客户端照着调用、平台在最后一跳才拒。
"""
from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from app.utils.pure.tool_spec import (
    ToolSpec,
    input_schema,
    mcp_tool,
    openai_definition,
)


def _spec() -> ToolSpec:
    return ToolSpec(
        name="send_gm",
        description="在群里发言",
        parameters={"content": {"type": "string", "description": "内容"}},
        required=["content"],
        segment="chat_social",
    )


def test_openai_definition_keeps_existing_shape():
    """OpenAI 壳是既有契约：type / segment / function.parameters 缺一不可。"""
    d = openai_definition(_spec())
    assert d["type"] == "function"
    assert d["segment"] == "chat_social"
    assert d["function"]["name"] == "send_gm"
    assert d["function"]["description"] == "在群里发言"
    assert d["function"]["parameters"] == {
        "type": "object",
        "properties": {"content": {"type": "string", "description": "内容"}},
        "required": ["content"],
    }


def test_mcp_tool_uses_input_schema_key():
    """MCP 用 inputSchema 装同一份 JSON Schema，没有 OpenAI 的外壳与 segment。"""
    tool = mcp_tool(_spec())
    assert set(tool) == {"name", "description", "inputSchema"}
    assert tool["name"] == "send_gm"
    assert tool["inputSchema"]["type"] == "object"
    assert tool["inputSchema"]["properties"]["content"]["type"] == "string"
    assert tool["inputSchema"]["required"] == ["content"]


def test_both_codecs_share_one_schema():
    """schema 只有一份来源：两种编码不能各自长出一份会漂移的副本。"""
    spec = _spec()
    assert openai_definition(spec)["function"]["parameters"] == mcp_tool(spec)["inputSchema"]
    assert openai_definition(spec)["function"]["parameters"] == input_schema(spec)


def test_spec_is_immutable():
    """裁剪必须产生新对象：注册表里那份是全局共享的，改它等于改所有会话。"""
    canary = _spec()
    with pytest.raises(FrozenInstanceError):
        setattr(canary, "name", "hijacked")


def test_tool_without_parameters_keeps_empty_required():
    """无参数工具输出 required=[]，不能省成缺键：两种协议都要求这个键在。"""
    spec = ToolSpec(name="end_turn", description="结束本轮", parameters={})
    assert openai_definition(spec)["function"]["parameters"]["required"] == []
    assert mcp_tool(spec)["inputSchema"] == {
        "type": "object", "properties": {}, "required": [],
    }


def test_registry_specs_and_definitions_stay_in_sync():
    """一个注册表、两个视图：名字、顺序、参数三者必须一致。"""
    from app.tools.base import ToolRegistry

    specs = ToolRegistry.get_allowed_specs("active", thinking_enabled=False)
    tools = ToolRegistry.get_allowed_tools("active", thinking_enabled=False)
    assert len(specs) > 50
    assert [s.name for s in specs] == [t["function"]["name"] for t in tools]
    assert [openai_definition(s) for s in specs] == tools


def test_delay_reply_trimming_happens_in_semantics():
    """禁用延迟回复时两种编码都收掉那两个选项，且编码结果一致。"""
    from app.tools.base import ToolRegistry

    specs = ToolRegistry.get_allowed_specs("active", delay_reply_allowed=False)
    manage = next(s for s in specs if s.name == "manage_skills")
    enum = manage.parameters["skill_type"]["enum"]
    assert "delay_reply" not in enum and "typing_indicator" not in enum

    encoded = next(
        t for t in ToolRegistry.get_allowed_tools("active", delay_reply_allowed=False)
        if t["function"]["name"] == "manage_skills"
    )
    encoded_enum = encoded["function"]["parameters"]["properties"]["skill_type"]["enum"]
    assert encoded_enum == enum


def test_delay_reply_trimming_does_not_leak_into_registry():
    """裁剪过一次之后，默认视图不能跟着变——否则下一次会话就白丢两个能力。"""
    from app.tools.base import ToolRegistry

    ToolRegistry.get_allowed_specs("active", delay_reply_allowed=False)
    manage = next(
        s for s in ToolRegistry.get_allowed_specs("active", delay_reply_allowed=True)
        if s.name == "manage_skills"
    )
    assert "delay_reply" in manage.parameters["skill_type"]["enum"]
    assert "typing_indicator" in manage.parameters["skill_type"]["enum"]


def test_world_tools_share_the_same_codec():
    """世界工具也是工具：同一份编码器，不另写一套 schema 外壳。"""
    import app.tools  # noqa: F401 —— 导入即发现世界工具
    from app.tools.world import WorldToolRegistry

    definitions = WorldToolRegistry.definitions()
    assert len(definitions) > 20
    for definition in definitions:
        name = definition["function"]["name"]
        plugin = WorldToolRegistry.get(name)
        assert openai_definition(plugin.tool_spec()) == definition

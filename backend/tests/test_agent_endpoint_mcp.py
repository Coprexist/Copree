"""MCP 编解码：协议形状与错误码。

这一层没有 DB、没有群，所以每个字节该长什么样都能钉死。守三件事：

1. 版本协商不假装支持——客户端请求的版本不在列表里就回自己的，不声称兼容；
2. `tools/list` 的形状由 ToolSpec 的 MCP 编码器决定，不在路由里另拼一遍；
3. 错误分两层——协议错误走 JSON-RPC 的 `error` 对象，工具的业务错误走 `isError`。
   混在一起客户端就没法区分"我调错了"和"工具说做不了"。
"""
from __future__ import annotations

import pytest

from app.services.agent_endpoint import mcp
from app.utils.pure.tool_spec import ToolSpec


def _spec() -> ToolSpec:
    return ToolSpec(
        name="send_gm",
        description="在群里发言",
        parameters={"content": {"type": "string"}},
        required=["content"],
        segment="chat_social",
    )


def test_negotiate_prefers_a_supported_client_version():
    assert mcp.negotiate_version("2025-06-18") == "2025-06-18"


def test_negotiate_falls_back_to_latest():
    """未来版本（2026-07-28）不能假装支持：回自己的版本，由客户端决定是否继续。"""
    assert mcp.negotiate_version("2026-07-28") == mcp.LATEST_PROTOCOL_VERSION
    assert mcp.negotiate_version(None) == mcp.LATEST_PROTOCOL_VERSION


def test_initialize_declares_only_the_tool_capability():
    result = mcp.initialize_result(
        requested_version="2025-11-25",
        server_name="copree-agent-endpoint",
        server_version="1.0.0",
    )
    assert result["protocolVersion"] == "2025-11-25"
    assert result["capabilities"] == {"tools": {"listChanged": False}}
    assert result["serverInfo"]["name"] == "copree-agent-endpoint"
    assert result["instructions"], "给模型的用法说明不能是空串"


def test_tools_list_uses_input_schema():
    tools = mcp.tools_list_result([_spec()])["tools"]
    assert [t["name"] for t in tools] == ["fetch_events", "send_gm"]
    assert tools[1]["inputSchema"]["properties"]["content"]["type"] == "string"
    assert "function" not in tools[1]


def test_fetch_events_tool_is_always_present_and_transport_free():
    """取事件是协议工具：不依赖任何平台工具，字段只有 after / limit。"""
    tool = mcp.FETCH_EVENTS_TOOL
    assert tool["name"] == "fetch_events"
    assert set(tool["inputSchema"]["properties"]) == {"after", "limit"}
    assert "required" not in tool["inputSchema"] or tool["inputSchema"]["required"] == []


def test_tool_call_success_dual_writes():
    """成功结果同时给结构化内容与序列化文本（规范要求二者一致）。"""
    result = mcp.tool_call_result({"ok": True, "count": 2})
    assert result["isError"] is False
    assert result["structuredContent"] == {"ok": True, "count": 2}
    assert result["content"][0]["type"] == "text"
    assert '"count": 2' in result["content"][0]["text"]


def test_tool_call_error_sets_is_error():
    result = mcp.tool_call_result({"error": True, "message": "不在可用范围内"})
    assert result["isError"] is True
    assert "不在可用范围内" in result["content"][0]["text"]


def test_list_payload_has_no_structured_content():
    """structuredContent 规定是 object：工具返回列表时只给文本，不硬塞。"""
    result = mcp.tool_call_result([1, 2, 3])
    assert "structuredContent" not in result
    assert result["content"][0]["text"] == "[1, 2, 3]"


def test_long_text_is_truncated_with_a_marker():
    text = mcp.to_text("x" * (mcp.MAX_TEXT_CHARS + 10))
    assert len(text) > mcp.MAX_TEXT_CHARS
    assert text.endswith("…（结果过长，已截断）")


@pytest.mark.parametrize("body", [
    None,
    [],
    "not a dict",
    {"jsonrpc": "1.0", "method": "tools/list", "id": 1},
    {"jsonrpc": "2.0", "method": "", "id": 1},
    {"jsonrpc": "2.0", "method": "tools/list", "params": "bad", "id": 1},
])
def test_parse_request_rejects_bad_envelopes(body):
    request, error = mcp.parse_request(body)
    assert request is None
    assert error is not None
    assert error["jsonrpc"] == "2.0"


def test_parse_request_accepts_notifications():
    request, error = mcp.parse_request(
        {"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert error is None
    assert mcp.is_notification(request)


@pytest.mark.parametrize("params", [
    None,
    {},
    {"name": ""},
    {"name": "send_gm", "arguments": "bad"},
])
def test_call_arguments_rejects_bad_params(params):
    name, arguments, error = mcp.call_arguments(params)
    assert name is None
    assert arguments == {}
    assert error is not None


def test_call_arguments_defaults_to_empty_object():
    name, arguments, error = mcp.call_arguments({"name": "send_gm"})
    assert (name, arguments, error) == ("send_gm", {}, None)


def test_error_and_result_envelopes():
    err = mcp.error(7, mcp.METHOD_NOT_FOUND, "不支持")
    assert err == {
        "jsonrpc": "2.0",
        "id": 7,
        "error": {"code": -32601, "message": "不支持"},
    }
    ok = mcp.result(7, {"tools": []})
    assert ok == {"jsonrpc": "2.0", "id": 7, "result": {"tools": []}}


def test_tool_call_result_turns_image_data_urls_into_content_blocks():
    """图片 data URL 转成 MCP image 内容块；文本与结构化结果只保留元数据。"""
    result = mcp.tool_call_result({
        "success": True,
        "kind": "attachment",
        "images": [{
            "id": "original",
            "url": "data:image/png;base64,AAAA",
            "label": "图片 deyi.jpg",
        }],
        "note": "已返回原图。",
    })
    assert result["isError"] is False
    assert result["content"][0]["type"] == "text"
    assert "data:image/" not in result["content"][0]["text"]
    assert result["content"][1] == {
        "type": "image", "data": "AAAA", "mimeType": "image/png",
    }
    structured = result["structuredContent"]
    assert structured["images"] == [{
        "id": "original", "label": "图片 deyi.jpg", "media_type": "image/png",
    }]
    assert "url" not in structured["images"][0]


def test_tool_call_result_keeps_non_data_image_urls_in_text():
    """非 data URL 的图片地址不转内容块，文本与结构化结果保持原样。"""
    payload = {"success": True, "images": [{"id": "x", "url": "https://example.test/a.png"}]}
    result = mcp.tool_call_result(payload)
    assert len(result["content"]) == 1
    assert result["structuredContent"] == payload

"""MCP 编解码 —— 把平台的工具语义翻译成 MCP 的 JSON-RPC 形状。

这一层只做协议校验与编码，不碰数据库、不碰业务。因此它能在没有会话、没有群、
没有 AI 的情况下单测（见 tests/test_agent_endpoint_mcp.py），也能被其他对外面复用
（世界 AI、桌面端）——协议知识只有一份，不散落在路由里。

版本口径：按 2025-11-25 的 `Tool` 形状回答（name / description / inputSchema），
同时声明支持 2025-06-18——两者工具面形状相同。2026-07-28 去掉了协议级会话与 GET 流，
而多数客户端（含 DSH 的 mcp-client）还在旧形状上，先不追（见 docs/dev/agent_endpoint.md §2.1）。
"""
from __future__ import annotations

import json
from typing import Any, Iterable

from app.utils.pure.tool_spec import ToolSpec, mcp_tool

# 顺序即优先级：请求的版本在列表里就用它，否则回第一个（MCP 允许服务端回自己的版本）
SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = ("2025-11-25", "2025-06-18")
LATEST_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]

JSONRPC_VERSION = "2.0"

# JSON-RPC 2.0 标准错误码，不要自定义数字：客户端按码分流，认不出就一律当断线
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

# 工具返回文本的上限：MCP 客户端会把整段塞进上下文，一次送几 MB 就是烧对方的窗口
MAX_TEXT_CHARS = 200_000

# 取事件是协议的固定工具，不属于平台工具表：它由「外驻」这层提供，任何外部运行时
# 都该看到它。与平台工具的差别只有这一点——所以放在所有工具最前面，位置稳定。
# 游标由运行时自己保存：平台每次只回答"after 之后有哪些"，不替它记进度。
FETCH_EVENTS_TOOL: dict[str, Any] = {
    "name": "fetch_events",
    "description": (
        "取出你还没看过的事件（新消息、到期的闹钟等），按发生顺序返回。"
        "把上次返回的 next_cursor 作为 after 传进来；第一次传 0。"
        "平台不替你保存游标——请自己记住 next_cursor。"
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "after": {"type": "integer", "description": "上次返回的 next_cursor；首次传 0"},
            "limit": {"type": "integer", "description": "本次最多几条（1–200，默认 50）"},
        },
    },
}


def negotiate_version(requested: str | None) -> str:
    """客户端请求的版本在支持列表里就用它，否则回我们最新的一个。"""
    return requested if requested in SUPPORTED_PROTOCOL_VERSIONS else LATEST_PROTOCOL_VERSION


def initialize_result(
    *, requested_version: str | None, server_name: str, server_version: str,
) -> dict[str, Any]:
    """`initialize` 的响应。`instructions` 是给模型看的用法说明，不是给人看的文档。"""
    return {
        "protocolVersion": negotiate_version(requested_version),
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": server_name, "version": server_version},
        "instructions": (
            "这是 Copree 里一个 AI 的工具面。这里的工具调用会真实作用于它的群、记忆与文件，"
            "与它在平台内自己调用时走同一条执行路径、同一套准入。"
        ),
    }


def tools_list_result(specs: Iterable[ToolSpec]) -> dict[str, Any]:
    """`tools/list` 的响应。

    取事件固定排在第一位，然后是平台工具。不带 `nextCursor`：工具清单是一个整体，
    分页只会让客户端在两次调用之间看到不一致的半份名单。
    """
    return {"tools": [FETCH_EVENTS_TOOL, *[mcp_tool(spec) for spec in specs]]}


def to_text(payload: Any) -> str:
    """把工具结果变成给人/模型读的一段文本（不保证是合法 JSON，见 MAX_TEXT_CHARS）。"""
    if isinstance(payload, str):
        text = payload
    else:
        try:
            text = json.dumps(payload, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            text = str(payload)
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS] + "…（结果过长，已截断）"
    return text


def _split_image_blocks(payload: Any) -> tuple[list[dict[str, Any]], Any]:
    """把工具结果中的图片 data URL 转成 MCP 图片内容块。

    图片内容块只携带 base64 数据与 MIME。结构化结果与文本结果保留图片元数据，
    去掉 data URL 副本，避免同一张图片在响应里出现两次。
    没有可转换的图片时原样返回载荷。
    """
    if not isinstance(payload, dict):
        return [], payload
    images = payload.get("images")
    if not isinstance(images, list) or not images:
        return [], payload
    blocks: list[dict[str, Any]] = []
    meta: list[Any] = []
    for item in images:
        if not isinstance(item, dict):
            meta.append(item)
            continue
        url = item.get("url")
        if not isinstance(url, str) or not url.startswith("data:image/"):
            meta.append(item)
            continue
        header, separator, data = url.partition(",")
        if not separator or ";base64" not in header or not data:
            meta.append(item)
            continue
        media_type = header[len("data:"):].split(";", 1)[0].strip().lower()
        if not media_type.startswith("image/"):
            meta.append(item)
            continue
        blocks.append({"type": "image", "data": data, "mimeType": media_type})
        meta.append({**{k: v for k, v in item.items() if k != "url"}, "media_type": media_type})
    if not blocks:
        return [], payload
    return blocks, {**payload, "images": meta}


def tool_call_result(payload: Any) -> dict[str, Any]:
    """一次工具调用的结果（MCP 的 `CallToolResult`）。

    `{"error": True, ...}` 是平台工具约定的业务错误形状（见 tools/base._build_tool_error），
    在 MCP 里对应 `isError: true`；其余一律成功。

    `structuredContent` 与 `content` 双写：规范要求「返回结构化内容时同时给一份序列化
    文本」，客户端不认结构化字段时仍能读到同一份 JSON。工具结果带图片时，图片以 MCP
    `image` 内容块返回；结构化结果与文本结果保留图片元数据，去掉 data URL 副本。
    """
    is_error = isinstance(payload, dict) and payload.get("error") is True
    blocks: list[dict[str, Any]] = []
    text_payload = payload
    if not is_error:
        blocks, text_payload = _split_image_blocks(payload)
    result: dict[str, Any] = {
        "content": [{"type": "text", "text": to_text(text_payload)}, *blocks],
        "isError": is_error,
    }
    if isinstance(text_payload, dict):
        result["structuredContent"] = text_payload
    return result


def is_notification(request: dict[str, Any]) -> bool:
    """JSON-RPC 通知：没有 id，服务端不回应任何 JSON-RPC 响应。"""
    return "id" not in request


def parse_request(body: Any) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """校验一条 JSON-RPC 2.0 请求，返回 `(request, error)` 之一。"""
    if not isinstance(body, dict):
        return None, error(None, INVALID_REQUEST, "请求体必须是 JSON 对象")
    if body.get("jsonrpc") != JSONRPC_VERSION:
        return None, error(body.get("id"), INVALID_REQUEST,
                           f"jsonrpc 必须是 {JSONRPC_VERSION}")
    method = body.get("method")
    if not isinstance(method, str) or not method:
        return None, error(body.get("id"), INVALID_REQUEST, "method 必须是非空字符串")
    params = body.get("params")
    if params is not None and not isinstance(params, (dict, list)):
        return None, error(body.get("id"), INVALID_PARAMS, "params 必须是对象或数组")
    return body, None


def call_arguments(params: Any) -> tuple[str | None, dict[str, Any], dict[str, Any] | None]:
    """从 `tools/call` 的 params 里取出 `(工具名, 参数, 错误)`。"""
    if not isinstance(params, dict):
        return None, {}, error(None, INVALID_PARAMS, "tools/call 的 params 必须是对象")
    name = params.get("name")
    if not isinstance(name, str) or not name:
        return None, {}, error(None, INVALID_PARAMS, "tools/call 缺少工具名 name")
    arguments = params.get("arguments")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return None, {}, error(None, INVALID_PARAMS, "tools/call 的 arguments 必须是对象")
    return name, arguments, None


def result(request_id: Any, payload: Any) -> dict[str, Any]:
    return {"jsonrpc": JSONRPC_VERSION, "id": request_id, "result": payload}


def error(
    request_id: Any, code: int, message: str, data: Any = None,
) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": JSONRPC_VERSION, "id": request_id, "error": err}

"""外部 AI 接入点：把 AI 的工具面接到用户自己的运行时上。

模块分工：
- `service`：令牌、准入、执行（要 DB）
- `mcp`：MCP 协议的编解码（纯函数，可单测）

HTTP 入口在 `app/routers/agent_endpoint.py`。语义见 docs/spec/presence-runtime.md，
落地设计见 docs/dev/agent_endpoint.md。
"""

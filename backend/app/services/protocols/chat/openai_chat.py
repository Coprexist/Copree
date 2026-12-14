"""OpenAI 兼容 /chat/completions。

DeepSeek、OpenAI、Kimi、Qwen、智谱、硅基流动等十几家共用这一形状：
请求体是 messages 数组，流式是 SSE 的 data: 行。差别只有地址、Key 与模型名。

端点规则不在这里重写：url 的唯一来源是 utils/pure/llm_endpoint.py
（base_url 末段已有版本号就不补 /v1，这条规则被几家 404 教训过一次）。
"""
from __future__ import annotations

from app.services.protocols.base import ChatAdapter
from app.utils.pure.llm_endpoint import chat_completions_url


def request_url_and_headers(api_base_url: str, api_key: str | None) -> tuple[str, dict[str, str]]:
    """一次聊天请求的 URL 与头（流式与非流式共用）。"""
    url = chat_completions_url(api_base_url)
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return url, headers


ADAPTER = ChatAdapter(
    key="openai-chat",
    label="OpenAI 兼容 /chat/completions",
    summary="请求体为 messages 数组，流式走 SSE。DeepSeek、Kimi、Qwen、智谱等多数厂商共用这一协议。",
    request_url_and_headers=request_url_and_headers,
)

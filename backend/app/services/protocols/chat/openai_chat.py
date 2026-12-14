"""OpenAI 兼容文字族（openai-chat）：POST /chat/completions，Bearer 鉴权，流式走 SSE。

族写共性：端点拼接、请求头骨架与鉴权；分支只声明不同点（见 azure_openai_chat.py）。
端点规则不在这里重写：url 的唯一来源是 utils/pure/llm_endpoint.py
（base_url 末段已有版本号就不补 /v1，这条规则被几家 404 教训过一次）。
"""
from __future__ import annotations

from app.services.protocols.base import ChatAdapter
from app.utils.pure.llm_endpoint import chat_completions_url


def build_request(*, auth_header: str = "Authorization", auth_prefix: str = "Bearer "):
    """按鉴权头生成 request_url_and_headers；分支只传自己的头名与前缀。"""

    def request_url_and_headers(
        api_base_url: str, api_key: str | None,
    ) -> tuple[str, dict[str, str]]:
        url = chat_completions_url(api_base_url)
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if api_key:
            headers[auth_header] = f"{auth_prefix}{api_key}"
        return url, headers

    return request_url_and_headers


ADAPTER = ChatAdapter(
    key="openai-chat",
    family="openai-chat",
    branch="openai",
    branch_label="OpenAI 官方",
    branch_summary="Bearer 鉴权；地址末尾已有版本段时不再补 /v1。",
    request_url_and_headers=build_request(),
)

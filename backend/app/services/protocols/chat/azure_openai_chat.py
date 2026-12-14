"""Azure OpenAI 的 v1 兼容端点：OpenAI 形状，鉴权走 api-key 头。

base_url 形如 https://<resource>.openai.azure.com/openai/v1，模型名是 Azure 侧先建好的部署名。
端点拼接沿用 utils/pure/llm_endpoint.py 的唯一规则（末尾已有 /v1 时不再补）。
"""
from __future__ import annotations

from app.services.protocols.base import ChatAdapter
from app.utils.pure.llm_endpoint import chat_completions_url


def request_url_and_headers(api_base_url: str, api_key: str | None) -> tuple[str, dict[str, str]]:
    """一次聊天请求的 URL 与头：URL 与 OpenAI 相同，鉴权头换成 api-key。"""
    url = chat_completions_url(api_base_url)
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["api-key"] = api_key
    return url, headers


ADAPTER = ChatAdapter(
    key="azure-openai-chat",
    label="Azure OpenAI（v1 兼容）",
    summary="OpenAI 形状的 /chat/completions，鉴权改用 api-key 头；模型名填 Azure 上的部署名。",
    request_url_and_headers=request_url_and_headers,
)

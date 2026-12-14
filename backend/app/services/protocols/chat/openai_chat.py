"""OpenAI 兼容文字族（openai-chat）：POST /chat/completions，Bearer 鉴权，流式走 SSE。

族写共性：端点拼接与鉴权头骨架；分支只声明不同点（见 azure_openai_chat.py）。
认证方案为 api-key：Key 放在哪个头由分支的放置参数决定。
端点规则不在这里重写：url 的唯一来源是 utils/pure/llm_endpoint.py
（base_url 末段已有版本号就不补 /v1，这条规则被几家 404 教训过一次）。
"""
from __future__ import annotations

from typing import Mapping

from app.services.protocols.auth import apply_auth_sync
from app.services.protocols.auth.api_key import SCHEME as API_KEY_SCHEME, header_placement
from app.services.protocols.auth.base import AuthRequest
from app.services.protocols.base import ChatAdapter
from app.utils.pure.llm_endpoint import chat_completions_url


def build_request(placement: Mapping[str, str] | None = None):
    """按凭据放置参数生成 request_url_and_headers；分支只传自己的头名与前缀。"""
    config = dict(placement or header_placement())

    def request_url_and_headers(
        api_base_url: str, credentials: Mapping[str, str],
    ) -> tuple[str, dict[str, str]]:
        url = chat_completions_url(api_base_url)
        req = AuthRequest("POST", url, {"Content-Type": "application/json"})
        req = apply_auth_sync(API_KEY_SCHEME, req, credentials or {}, config)
        return req.url, dict(req.headers)

    return request_url_and_headers


ADAPTER = ChatAdapter(
    key="openai-chat",
    family="openai-chat",
    branch="openai",
    branch_label="OpenAI 官方",
    branch_summary="Bearer 鉴权；地址末尾已有版本段时不再补 /v1。",
    auth_scheme="api-key",
    auth_params=header_placement(),
    request_url_and_headers=build_request(),
)

"""Azure OpenAI 文字分支：OpenAI 兼容文字族，差别只有凭据放置位置。

base_url 形如 https://<resource>.openai.azure.com/openai/v1，模型名是 Azure 侧先建好的部署名。
端点拼接沿用族的唯一规则（末尾已有 /v1 时不再补）；认证方案仍为 api-key，Key 放进 api-key 头。
"""
from __future__ import annotations

from app.services.protocols.auth.api_key import header_placement
from app.services.protocols.base import ChatAdapter
from app.services.protocols.chat.openai_chat import build_request

ADAPTER = ChatAdapter(
    key="azure-openai-chat",
    family="openai-chat",
    branch="azure",
    branch_label="Azure OpenAI",
    branch_summary="凭据放进 api-key 头；模型名填 Azure 上的部署名。",
    auth_scheme="api-key",
    auth_params=header_placement("api-key", ""),
    request_url_and_headers=build_request(header_placement("api-key", "")),
)

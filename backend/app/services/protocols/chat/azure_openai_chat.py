"""Azure OpenAI 文字分支：OpenAI 兼容文字族，差别只有鉴权头。

base_url 形如 https://<resource>.openai.azure.com/openai/v1，模型名是 Azure 侧先建好的部署名。
端点拼接沿用族的唯一规则（末尾已有 /v1 时不再补）。
"""
from __future__ import annotations

from app.services.protocols.base import ChatAdapter
from app.services.protocols.chat.openai_chat import build_request

ADAPTER = ChatAdapter(
    key="azure-openai-chat",
    family="openai-chat",
    branch="azure",
    branch_label="Azure OpenAI",
    branch_summary="鉴权改走 api-key 头；模型名填 Azure 上的部署名。",
    request_url_and_headers=build_request(auth_header="api-key", auth_prefix=""),
)

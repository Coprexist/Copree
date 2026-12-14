"""Azure AI Speech 认证方案：订阅密钥与区域。

两个字段都属于接通所需：区域决定 {region}.tts.speech.microsoft.com 的端点，订阅密钥放
Ocp-Apim-Subscription-Key 请求头。语音名称决定语言与音色，不在这份凭据里。
"""
from __future__ import annotations

from dataclasses import replace
from typing import Mapping

from app.services.protocols.auth.base import (
    FIELD_SECRET, FIELD_TEXT, AuthRequest, AuthScheme, CredentialField,
)

FIELDS = (
    CredentialField(key="subscription_key", label="订阅密钥", type=FIELD_SECRET),
    CredentialField(
        key="region", label="区域", type=FIELD_TEXT,
        hint="例如 eastus、japaneast、southeastasia",
    ),
)


def apply(req: AuthRequest, values: Mapping[str, str], params: Mapping[str, str]) -> AuthRequest:
    key = str(values.get("subscription_key") or "")
    if not key:
        return req
    headers = dict(req.headers)
    headers["Ocp-Apim-Subscription-Key"] = key
    return replace(req, headers=headers)


SCHEME = AuthScheme(
    key="azure-speech",
    label="Azure Speech 订阅",
    summary="订阅密钥与区域；密钥放进 Ocp-Apim-Subscription-Key，区域用于拼区域端点。",
    fields=FIELDS,
    apply=apply,
)

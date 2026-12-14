"""认证方案：凭据字段声明与鉴权实现。

一个协议分支目前只引用一种认证方案。官方同时支持多种认证方式的产品（讯飞、百度、火山、
Azure Speech、Google Cloud、Gemini Live、AWS 凭据链）只实现了一种，没有建立同一分支可选
多种方案的选择层；原因与扩展方式见 docs/dev/api_config_chain.md §2.3。
"""
from app.services.protocols.auth.base import (
    FIELD_SECRET, FIELD_TEXT, AuthRequest, AuthScheme, CredentialField,
)
from app.services.protocols.auth.registry import (
    AUTH_SCHEMES, apply_auth, apply_auth_sync, incomplete_fields,
    normalize_credentials, scheme_for, scheme_info, unknown_fields,
)

__all__ = [
    "AUTH_SCHEMES",
    "AuthRequest",
    "AuthScheme",
    "CredentialField",
    "FIELD_SECRET",
    "FIELD_TEXT",
    "apply_auth",
    "apply_auth_sync",
    "incomplete_fields",
    "normalize_credentials",
    "scheme_for",
    "scheme_info",
    "unknown_fields",
]

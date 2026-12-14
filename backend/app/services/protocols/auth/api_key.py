"""API Key 认证方案：一个 Key，按协议分支声明的放置参数放进请求头或查询参数。

放置参数由分支声明，例如 OpenAI 用 Authorization: Bearer，Azure 用 api-key，
Gemini 用查询参数 key。同一把 Key 换位置属于协议差异，不属于认证方案差异。
"""
from __future__ import annotations

from dataclasses import replace
from typing import Mapping

from app.services.protocols.auth.base import (
    FIELD_SECRET, AuthRequest, AuthScheme, CredentialField, append_query,
)

FIELDS = (CredentialField(key="api_key", label="API Key", type=FIELD_SECRET),)


def header_placement(name: str = "Authorization", prefix: str = "Bearer ") -> dict[str, str]:
    """把 Key 放进请求头：<name>: <prefix><key>。"""
    return {"in": "header", "name": name, "prefix": prefix}


def query_placement(name: str = "key") -> dict[str, str]:
    """把 Key 放进查询参数：?<name>=<key>。"""
    return {"in": "query", "name": name}


def apply(req: AuthRequest, values: Mapping[str, str], params: Mapping[str, str]) -> AuthRequest:
    key = str(values.get("api_key") or "")
    if not key:
        return req
    if params.get("in") == "query":
        return replace(req, url=append_query(req.url, {params.get("name") or "key": key}))
    headers = dict(req.headers)
    headers[params.get("name") or "Authorization"] = f"{params.get('prefix', '')}{key}"
    return replace(req, headers=headers)


SCHEME = AuthScheme(
    key="api-key",
    label="API Key",
    summary="单个 API Key；协议分支声明放在请求头还是查询参数，以及参数名与前缀。",
    fields=FIELDS,
    apply=apply,
)

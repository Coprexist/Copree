"""讯飞 WebSocket 签名认证方案。

握手地址携带 authorization、date、host 三个查询参数：
authorization_origin = "host: {host}\ndate: {date}\nGET {path} HTTP/1.1"，
用 APISecret 做 HMAC-SHA256 后 base64，再与 APIKey 一起拼成授权串做第二次 base64。
AppID 不参与签名，由协议分支放入请求体或首帧。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
from dataclasses import replace
from datetime import datetime, timezone
from email.utils import format_datetime
from typing import Mapping
from urllib.parse import urlsplit

from app.services.protocols.auth.base import (
    FIELD_SECRET, FIELD_TEXT, AuthRequest, AuthScheme, CredentialField, append_query,
)

FIELDS = (
    CredentialField(key="app_id", label="AppID", type=FIELD_TEXT, hint="讯飞开放平台应用的 AppID"),
    CredentialField(key="api_key", label="APIKey", type=FIELD_SECRET),
    CredentialField(key="api_secret", label="APISecret", type=FIELD_SECRET),
)


def signed_ws_url(url: str, *, api_key: str, api_secret: str, date: str | None = None) -> str:
    parts = urlsplit(url)
    host = parts.netloc
    path = parts.path or "/"
    stamp = date or format_datetime(datetime.now(timezone.utc), usegmt=True)
    origin = f"host: {host}\ndate: {stamp}\nGET {path} HTTP/1.1"
    signature = base64.b64encode(
        hmac.new(api_secret.encode("utf-8"), origin.encode("utf-8"), hashlib.sha256).digest()
    ).decode("ascii")
    authorization = base64.b64encode(
        (
            f'api_key="{api_key}", algorithm="hmac-sha256", '
            f'headers="host date request-line", signature="{signature}"'
        ).encode("utf-8")
    ).decode("ascii")
    return append_query(url, {"authorization": authorization, "date": stamp, "host": host})


def apply(req: AuthRequest, values: Mapping[str, str], params: Mapping[str, str]) -> AuthRequest:
    return replace(req, url=signed_ws_url(
        req.url,
        api_key=str(values.get("api_key") or ""),
        api_secret=str(values.get("api_secret") or ""),
    ))


SCHEME = AuthScheme(
    key="iflytek-ws",
    label="讯飞 WebSocket 签名",
    summary="AppID、APIKey 与 APISecret；握手地址用 APISecret 生成 HMAC-SHA256 授权参数。",
    fields=FIELDS,
    apply=apply,
)

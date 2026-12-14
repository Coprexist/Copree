"""AWS Signature Version 4 认证方案。

按官方 SigV4 流程签名：CanonicalRequest、StringToSign 与派生签名密钥；
签名覆盖 content-type、host、x-amz-date，凭据含临时令牌时追加 x-amz-security-token。
协议分支传入 `service`（例如 polly）；`region` 取自凭据字段。
"""
from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import replace
from typing import Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit

from app.services.protocols.auth.base import (
    FIELD_SECRET, FIELD_TEXT, AuthRequest, AuthScheme, CredentialField,
)

FIELDS = (
    CredentialField(key="access_key_id", label="Access Key ID", type=FIELD_SECRET),
    CredentialField(key="secret_access_key", label="Secret Access Key", type=FIELD_SECRET),
    CredentialField(key="region", label="地域", type=FIELD_TEXT, default="us-east-1"),
    CredentialField(
        key="session_token", label="Session Token", type=FIELD_SECRET,
        required=False, hint="使用临时凭据时填写",
    ),
)

ALGORITHM = "AWS4-HMAC-SHA256"


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _canonical_query(query: str) -> str:
    pairs = sorted(parse_qsl(query, keep_blank_values=True))
    return urlencode(pairs)


def sign(
    req: AuthRequest,
    *,
    access_key_id: str,
    secret_access_key: str,
    region: str,
    service: str,
    session_token: str = "",
    now: float | None = None,
) -> AuthRequest:
    """对一次请求应用 SigV4 签名；now 只给测试固定时间。"""
    stamp = time.gmtime(now if now is not None else time.time())
    amz_date = time.strftime("%Y%m%dT%H%M%SZ", stamp)
    date = amz_date[:8]
    parts = urlsplit(req.url)
    host = parts.netloc
    path = parts.path or "/"
    headers = dict(req.headers)
    headers.setdefault("X-Amz-Date", amz_date)
    if session_token:
        headers.setdefault("X-Amz-Security-Token", session_token)
    content_type = headers.get("Content-Type")
    canonical: list[tuple[str, str]] = [("host", host), ("x-amz-date", amz_date)]
    if content_type is not None:
        canonical.append(("content-type", str(content_type).strip()))
    if session_token:
        canonical.append(("x-amz-security-token", session_token.strip()))
    canonical.sort()
    canonical_headers = "".join(f"{name}:{value.strip()}\n" for name, value in canonical)
    signed_headers = ";".join(name for name, _ in canonical)
    payload_hash = _sha256_hex(req.body or b"")
    canonical_request = (
        f"{req.method.upper()}\n{path}\n{_canonical_query(parts.query)}\n"
        f"{canonical_headers}\n{signed_headers}\n{payload_hash}"
    )
    credential_scope = f"{date}/{region}/{service}/aws4_request"
    string_to_sign = (
        f"{ALGORITHM}\n{amz_date}\n{credential_scope}\n"
        f"{_sha256_hex(canonical_request.encode('utf-8'))}"
    )
    signing_key = _hmac(("AWS4" + secret_access_key).encode("utf-8"), date)
    signing_key = _hmac(signing_key, region)
    signing_key = _hmac(signing_key, service)
    signing_key = _hmac(signing_key, "aws4_request")
    signature = hmac.new(
        signing_key, string_to_sign.encode("utf-8"), hashlib.sha256,
    ).hexdigest()
    headers["Authorization"] = (
        f"{ALGORITHM} Credential={access_key_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return replace(req, headers=headers)


def apply(req: AuthRequest, values: Mapping[str, str], params: Mapping[str, str]) -> AuthRequest:
    service = params.get("service")
    if not service:
        raise ValueError("SigV4 认证缺少协议参数：service")
    return sign(
        req,
        access_key_id=str(values.get("access_key_id") or ""),
        secret_access_key=str(values.get("secret_access_key") or ""),
        region=str(values.get("region") or "us-east-1"),
        service=str(service),
        session_token=str(values.get("session_token") or ""),
    )


SCHEME = AuthScheme(
    key="aws-sigv4",
    label="AWS SigV4 签名",
    summary="Access Key ID、Secret Access Key 与地域按 AWS Signature Version 4 签名；可选临时令牌。",
    fields=FIELDS,
    apply=apply,
)

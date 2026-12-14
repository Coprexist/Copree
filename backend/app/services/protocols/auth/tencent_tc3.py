"""腾讯云 TC3-HMAC-SHA256 认证方案。

签名串按官方 TC3 规范生成：CanonicalRequest 覆盖请求方法、路径、查询串、
参与签名的请求头与请求体哈希；StringToSign 使用 UTC 日期与
<date>/<service>/tc3_request 凭证范围。

协议分支传入参数：`service`、`action`、`version`；`region` 取自凭据字段，为空时不发送也不参与签名。
"""
from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import replace
from typing import Mapping
from urllib.parse import urlsplit

from app.services.protocols.auth.base import (
    FIELD_SECRET, FIELD_TEXT, AuthRequest, AuthScheme, CredentialField,
)

FIELDS = (
    CredentialField(key="secret_id", label="SecretId", type=FIELD_SECRET),
    CredentialField(key="secret_key", label="SecretKey", type=FIELD_SECRET),
    CredentialField(
        key="region", label="地域", type=FIELD_TEXT, required=False, default="",
        hint="部分接口需要，例如 ap-guangzhou；语音合成可不填",
    ),
)

ALGORITHM = "TC3-HMAC-SHA256"


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hmac_sha256(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _canonical_query(query: str) -> str:
    if not query:
        return ""
    pairs = sorted(
        (k, v) for k, v in (item.split("=", 1) if "=" in item else (item, "")
                            for item in query.split("&"))
    )
    return "&".join(f"{k}={v}" for k, v in pairs)


def sign(
    req: AuthRequest,
    *,
    secret_id: str,
    secret_key: str,
    service: str,
    action: str,
    version: str,
    region: str = "",
    now: float | None = None,
) -> AuthRequest:
    """对一次请求应用 TC3-HMAC-SHA256 签名；now 只给测试固定时间。"""
    timestamp = int(now if now is not None else time.time())
    date = time.strftime("%Y-%m-%d", time.gmtime(timestamp))
    parts = urlsplit(req.url)
    host = parts.netloc
    path = parts.path or "/"
    content_type = str(req.headers.get("Content-Type") or "application/json; charset=utf-8")
    headers = dict(req.headers)
    headers["Content-Type"] = content_type
    headers["X-TC-Action"] = action
    headers["X-TC-Version"] = version
    headers["X-TC-Timestamp"] = str(timestamp)
    # 官方签名示例把 x-tc-action 一起签入；服务端按 SignedHeaders 列表校验
    canonical_headers = (
        f"content-type:{content_type}\nhost:{host}\nx-tc-action:{action}\n"
    )
    signed_names = ["content-type", "host", "x-tc-action"]
    if region:
        headers["X-TC-Region"] = region
        canonical_headers += f"x-tc-region:{region}\n"
        signed_names.append("x-tc-region")
    signed_headers = ";".join(sorted(signed_names))

    canonical_request = (
        f"{req.method.upper()}\n{path}\n{_canonical_query(parts.query)}\n"
        f"{canonical_headers}\n{signed_headers}\n{_sha256_hex(req.body or b'')}"
    )
    credential_scope = f"{date}/{service}/tc3_request"
    string_to_sign = (
        f"{ALGORITHM}\n{timestamp}\n{credential_scope}\n"
        f"{_sha256_hex(canonical_request.encode('utf-8'))}"
    )
    secret_date = _hmac_sha256(("TC3" + secret_key).encode("utf-8"), date)
    secret_service = _hmac_sha256(secret_date, service)
    secret_signing = _hmac_sha256(secret_service, "tc3_request")
    signature = hmac.new(
        secret_signing, string_to_sign.encode("utf-8"), hashlib.sha256,
    ).hexdigest()
    headers["Authorization"] = (
        f"{ALGORITHM} Credential={secret_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return replace(req, headers=headers)


def apply(req: AuthRequest, values: Mapping[str, str], params: Mapping[str, str]) -> AuthRequest:
    required = ("service", "action", "version")
    missing = [name for name in required if not params.get(name)]
    if missing:
        raise ValueError(f"TC3 认证缺少协议参数：{', '.join(missing)}")
    return sign(
        req,
        secret_id=str(values.get("secret_id") or ""),
        secret_key=str(values.get("secret_key") or ""),
        service=str(params["service"]),
        action=str(params["action"]),
        version=str(params["version"]),
        region=str(values.get("region") or ""),
    )


SCHEME = AuthScheme(
    key="tencent-tc3",
    label="腾讯云 TC3 签名",
    summary="SecretId 与 SecretKey 按 TC3-HMAC-SHA256 生成 Authorization；地域可选。",
    fields=FIELDS,
    apply=apply,
)

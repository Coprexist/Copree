"""腾讯云 MPS 实时语音认证方案：查询参数上的 TC3-HMAC-SHA256 签名。

签名覆盖 URL 中除 signature 外的全部查询参数（按参数名升序、值做 URL 编码），
规范请求的请求方法固定为小写 post，路径 /ete/v1/<appid>，签名头固定 content-type 与 host。
appid 取自凭据字段并替换 ws_url 中的 <appid> 占位符。
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import replace
from typing import Mapping
from urllib.parse import parse_qsl, quote, urlsplit, urlunsplit

from app.services.protocols.auth.base import (
    FIELD_SECRET, FIELD_TEXT, AuthRequest, AuthScheme, CredentialField,
)

FIELDS = (
    CredentialField(key="secret_id", label="SecretId", type=FIELD_SECRET),
    CredentialField(key="secret_key", label="SecretKey", type=FIELD_SECRET),
    CredentialField(
        key="appid", label="AppID", type=FIELD_TEXT,
        hint="腾讯云账号的 AppID，与 SecretId 属于同一根账号",
    ),
)

ALGORITHM = "TC3-HMAC-SHA256"


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hmac_sha256(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _encode(value: str) -> str:
    """与浏览器的 encodeURIComponent 对齐：保留 -_.!~*'()，其余字符按 UTF-8 编码。"""
    return quote(str(value), safe="-_.!~*'()")


def sign_url(
    url: str,
    *,
    secret_id: str,
    secret_key: str,
    appid: str,
    timeout_seconds: int | None = None,
    now: float | None = None,
    nonce: str | None = None,
) -> str:
    """在 URL 上追加 secretId、timeStamp、expired、nonce 与 signature。

    now 与 nonce 只给测试固定输入，运行时由当前时间与随机数生成。
    """
    timestamp = int(now if now is not None else time.time())
    parts = urlsplit(url)
    path = parts.path
    if appid:
        encoded_appid = quote(appid, safe="")
        path = path.replace("<appid>", encoded_appid).replace("{appid}", encoded_appid)
    elif "<appid>" in path or "{appid}" in path:
        raise ValueError("MPS 认证缺少凭据字段：appid")
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.pop("signature", None)
    query["secretId"] = secret_id
    query["timeStamp"] = str(timestamp)
    query["expired"] = str(timestamp + 300)
    query["nonce"] = nonce or secrets.token_hex(8)
    if timeout_seconds:
        query["timeoutSec"] = str(timeout_seconds)
    canonical_query = "&".join(
        f"{key}={_encode(value)}" for key, value in sorted(query.items())
    )
    host = parts.netloc
    canonical_request = "\n".join([
        "post", path, canonical_query,
        "content-type:application/json; charset=utf-8",
        f"host:{host}", "", "content-type;host", "",
    ])
    date = time.strftime("%Y-%m-%d", time.gmtime(timestamp))
    credential_scope = f"{date}/mps/tc3_request"
    string_to_sign = (
        f"{ALGORITHM}\n{timestamp}\n{credential_scope}\n"
        f"{_sha256_hex(canonical_request.encode('utf-8'))}"
    )
    secret_date = _hmac_sha256(("TC3" + secret_key).encode("utf-8"), date)
    secret_service = _hmac_sha256(secret_date, "mps")
    secret_signing = _hmac_sha256(secret_service, "tc3_request")
    signature = hmac.new(
        secret_signing, string_to_sign.encode("utf-8"), hashlib.sha256,
    ).hexdigest()
    query["signature"] = signature
    final_query = "&".join(f"{key}={_encode(value)}" for key, value in sorted(query.items()))
    return urlunsplit((parts.scheme, host, path, final_query, parts.fragment))


def apply(req: AuthRequest, values: Mapping[str, str], params: Mapping[str, str]) -> AuthRequest:
    timeout_value = str(params.get("timeoutSec") or "").strip()
    try:
        timeout_seconds = int(timeout_value) if timeout_value else None
    except ValueError:
        timeout_seconds = None
    return replace(req, url=sign_url(
        req.url,
        secret_id=str(values.get("secret_id") or ""),
        secret_key=str(values.get("secret_key") or ""),
        appid=str(values.get("appid") or ""),
        timeout_seconds=timeout_seconds,
    ))


SCHEME = AuthScheme(
    key="tencent-mps",
    label="腾讯云 MPS 签名",
    summary="SecretId、SecretKey 与 AppID；按 TC3-HMAC-SHA256 为 WebSocket 地址生成查询参数签名。",
    fields=FIELDS,
    apply=apply,
)

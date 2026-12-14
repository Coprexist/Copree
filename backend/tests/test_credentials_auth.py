"""认证方案与凭据封装：字段表、签名串、放置参数与整组回落。

这些测试只验证纯函数与固定的时间输入，不连网、不依赖真实密钥。
"""
import base64
import hashlib
import hmac
import time
from urllib.parse import parse_qsl, quote, urlsplit

import pytest

from app.services.protocols.auth import (
    AUTH_SCHEMES, api_key, apply_auth_sync, aws_sigv4, azure_speech, elevenlabs_convai,
    iflytek_ws, scheme_for, tencent_mps, tencent_tc3,
)
from app.services.protocols.auth.base import AuthRequest
from app.utils.credential_payload import decrypt_credentials, encrypt_credentials


def test_credential_payload_roundtrip():
    encrypted = encrypt_credentials({"api_key": "sk-abc", "region": "us-east-1"})
    assert encrypted and "sk-abc" not in encrypted
    assert decrypt_credentials(encrypted) == {"api_key": "sk-abc", "region": "us-east-1"}
    assert encrypt_credentials({}) is None
    assert encrypt_credentials({"api_key": "  "}) is None


def test_api_key_placement_header_and_query():
    req = AuthRequest("POST", "https://example.test/v1/speech", {"Content-Type": "application/json"})
    signed = apply_auth_sync(api_key.SCHEME, req, {"api_key": "sk-1"}, api_key.header_placement())
    assert signed.headers["Authorization"] == "Bearer sk-1"

    query = apply_auth_sync(
        api_key.SCHEME, req, {"api_key": "sk-1"}, api_key.query_placement("key"),
    )
    assert query.url.endswith("?key=sk-1")
    assert "Authorization" not in query.headers

    untouched = apply_auth_sync(api_key.SCHEME, req, {}, api_key.header_placement())
    assert "Authorization" not in untouched.headers


def test_tencent_tc3_matches_documented_canonical_request():
    body = b'{"Text":"hi"}'
    timestamp = 1700000000
    req = AuthRequest(
        "POST", "https://tts.tencentcloudapi.com/",
        {"Content-Type": "application/json; charset=utf-8"}, body,
    )
    signed = tencent_tc3.sign(
        req, secret_id="AKID", secret_key="key", service="tts",
        action="TextToVoice", version="2019-08-23", now=timestamp,
    )
    date = time.strftime("%Y-%m-%d", time.gmtime(timestamp))
    canonical_headers = (
        "content-type:application/json; charset=utf-8\n"
        "host:tts.tencentcloudapi.com\n"
        "x-tc-action:TextToVoice\n"
    )
    canonical_request = (
        "POST\n/\n\n" + canonical_headers + "\n"
        "content-type;host;x-tc-action\n" + hashlib.sha256(body).hexdigest()
    )
    scope = f"{date}/tts/tc3_request"
    string_to_sign = (
        "TC3-HMAC-SHA256\n" + str(timestamp) + "\n" + scope + "\n"
        + hashlib.sha256(canonical_request.encode()).hexdigest()
    )
    def _hmac(key, msg):
        return hmac.new(key, msg.encode(), hashlib.sha256).digest()
    secret_date = _hmac(("TC3" + "key").encode(), date)
    secret_service = _hmac(secret_date, "tts")
    secret_signing = _hmac(secret_service, "tc3_request")
    expected = hmac.new(secret_signing, string_to_sign.encode(), hashlib.sha256).hexdigest()
    assert signed.headers["Authorization"] == (
        f"TC3-HMAC-SHA256 Credential=AKID/{scope}, "
        "SignedHeaders=content-type;host;x-tc-action, "
        f"Signature={expected}"
    )
    assert signed.headers["X-TC-Action"] == "TextToVoice"
    assert signed.headers["X-TC-Version"] == "2019-08-23"
    assert signed.headers["X-TC-Timestamp"] == str(timestamp)


def test_tencent_tc3_includes_region_when_given():
    req = AuthRequest("POST", "https://tts.tencentcloudapi.com/", {}, b"{}")
    signed = tencent_tc3.sign(
        req, secret_id="AKID", secret_key="key", service="tts",
        action="TextToVoice", version="2019-08-23", region="ap-guangzhou",
        now=1700000000,
    )
    assert "SignedHeaders=content-type;host;x-tc-action;x-tc-region" in signed.headers["Authorization"]
    assert signed.headers["X-TC-Region"] == "ap-guangzhou"


def test_tencent_mps_sign_url_matches_documented_canonical_request():
    url = "wss://mps.tencentcloud.com/ete/v1/<appid>?model=audio-og-realtime-2.1&timeoutSec=120"
    signed = tencent_mps.sign_url(
        url, secret_id="sid", secret_key="skey", appid="1250000000",
        timeout_seconds=120, now=1700000000, nonce="abc123",
    )
    parts = urlsplit(signed)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    assert parts.path == "/ete/v1/1250000000"
    assert query["secretId"] == "sid"
    assert query["timeStamp"] == "1700000000"
    assert "skey" not in signed
    safe_chars = "-_.!~*'()"
    encoded = "&".join(
        f"{key}={quote(str(value), safe=safe_chars)}"
        for key, value in sorted(
            (key, value) for key, value in query.items() if key != "signature"
        )
    )
    canonical_request = "\n".join([
        "post", parts.path, encoded,
        "content-type:application/json; charset=utf-8",
        "host:mps.tencentcloud.com", "", "content-type;host", "",
    ])
    date = time.strftime("%Y-%m-%d", time.gmtime(1700000000))
    scope = f"{date}/mps/tc3_request"
    string_to_sign = (
        "TC3-HMAC-SHA256\n1700000000\n" + scope + "\n"
        + hashlib.sha256(canonical_request.encode()).hexdigest()
    )
    def _hmac(key, msg):
        return hmac.new(key, msg.encode(), hashlib.sha256).digest()
    secret_date = _hmac(("TC3" + "skey").encode(), date)
    secret_service = _hmac(secret_date, "mps")
    secret_signing = _hmac(secret_service, "tc3_request")
    expected = hmac.new(secret_signing, string_to_sign.encode(), hashlib.sha256).hexdigest()
    assert query["signature"] == expected


def test_iflytek_signed_url_contains_authorization():
    stamp = "Wed, 02 Oct 2024 12:00:00 GMT"
    url = iflytek_ws.signed_ws_url(
        "wss://tts-api.xfyun.cn/v2/tts", api_key="key", api_secret="secret", date=stamp,
    )
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    assert query["host"] == "tts-api.xfyun.cn"
    assert query["date"] == stamp
    origin = (
        f"host: tts-api.xfyun.cn\ndate: {stamp}\nGET /v2/tts HTTP/1.1"
    )
    signature = base64.b64encode(
        hmac.new(b"secret", origin.encode(), hashlib.sha256).digest()
    ).decode()
    expected = base64.b64encode(
        (
            f'api_key="key", algorithm="hmac-sha256", '
            f'headers="host date request-line", signature="{signature}"'
        ).encode()
    ).decode()
    assert query["authorization"] == expected


def test_aws_sigv4_matches_documented_canonical_request():
    body = b'{"Text":"hello"}'
    timestamp = 1700000000
    req = AuthRequest(
        "POST", "https://polly.us-east-1.amazonaws.com/v1/speech",
        {"Content-Type": "application/json"}, body,
    )
    signed = aws_sigv4.sign(
        req, access_key_id="AKID", secret_access_key="SK", region="us-east-1",
        service="polly", now=timestamp,
    )
    amz_date = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(timestamp))
    date = amz_date[:8]
    canonical_headers = (
        "content-type:application/json\n"
        "host:polly.us-east-1.amazonaws.com\n"
        f"x-amz-date:{amz_date}\n"
    )
    canonical_request = (
        "POST\n/v1/speech\n\n" + canonical_headers + "\n"
        "content-type;host;x-amz-date\n" + hashlib.sha256(body).hexdigest()
    )
    scope = f"{date}/us-east-1/polly/aws4_request"
    string_to_sign = (
        "AWS4-HMAC-SHA256\n" + amz_date + "\n" + scope + "\n"
        + hashlib.sha256(canonical_request.encode()).hexdigest()
    )
    def _hmac(key, msg):
        return hmac.new(key, msg.encode(), hashlib.sha256).digest()
    key = _hmac(("AWS4" + "SK").encode(), date)
    key = _hmac(key, "us-east-1")
    key = _hmac(key, "polly")
    key = _hmac(key, "aws4_request")
    expected = hmac.new(key, string_to_sign.encode(), hashlib.sha256).hexdigest()
    assert signed.headers["X-Amz-Date"] == amz_date
    assert signed.headers["Authorization"] == (
        f"AWS4-HMAC-SHA256 Credential=AKID/{scope}, "
        "SignedHeaders=content-type;host;x-amz-date, "
        f"Signature={expected}"
    )


def test_aws_sigv4_adds_session_token_when_given():
    req = AuthRequest("POST", "https://polly.us-east-1.amazonaws.com/v1/speech",
                      {"Content-Type": "application/json"}, b"{}")
    signed = aws_sigv4.sign(
        req, access_key_id="AKID", secret_access_key="SK", region="us-east-1",
        service="polly", session_token="token-1", now=1700000000,
    )
    assert signed.headers["X-Amz-Security-Token"] == "token-1"
    assert "x-amz-security-token" in signed.headers["Authorization"]


def test_azure_speech_and_convai_scheme_shapes():
    req = AuthRequest("POST", "https://eastus.tts.speech.microsoft.com/cognitiveservices/v1")
    signed = apply_auth_sync(
        azure_speech.SCHEME, req,
        {"subscription_key": "sub-key", "region": "eastus"},
    )
    assert signed.headers["Ocp-Apim-Subscription-Key"] == "sub-key"

    convai = AuthRequest("GET", "wss://api.elevenlabs.io/v1/convai/conversation")
    prepared = apply_auth_sync(
        elevenlabs_convai.SCHEME, convai,
        {"api_key": "key", "agent_id": "agent", "signed_url": "wss://signed.test/ct"},
    )
    assert prepared.url == "wss://signed.test/ct"
    assert prepared.headers == {}


def test_all_registered_schemes_have_fields():
    assert {"api-key", "tencent-tc3", "iflytek-ws", "aws-sigv4", "tencent-mps",
            "elevenlabs-convai", "azure-speech"} <= set(AUTH_SCHEMES)
    for scheme in AUTH_SCHEMES.values():
        assert scheme.fields and scheme.label and scheme.summary
        assert callable(scheme.apply)
        assert scheme_for(scheme.key) is scheme

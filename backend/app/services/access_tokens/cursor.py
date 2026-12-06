"""列表游标：把「上一页最后一条」编码成一个不可篡改的串。

为什么要签名：游标出现在 URL 里，不签名就等于让调用方随意指定翻页位置。虽只影响
分页、不泄露数据，但令牌列表这种界面不该出现「改一个字节翻到别处」的观感，而且
签名成本是零。

key 与确认票据同源（JWT 密钥）但用不同标签派生——同一把密钥的两套用途不能共用
一个标签，否则一处实现错了另一处跟着失守。
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac

from app.config import settings

_TAG = b"token-cursor-v1"


def _key() -> bytes:
    return hmac.new(settings.jwt_secret_key.encode("utf-8"), _TAG, hashlib.sha256).digest()


def encode(*, created_at_epoch: int, kind: str, item_id: int) -> str:
    """把排序键编成游标（base64url，无填充）。"""
    payload = f"{created_at_epoch}|{kind}|{item_id}"
    signature = hmac.new(_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    raw = f"{payload}|{signature}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode(cursor: str) -> tuple[int, str, int] | None:
    """解出排序键；签名不对或形态不对一律 None（调用方回 422）。"""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        epoch_text, kind, id_text, signature = raw.rsplit("|", 3)
        payload = f"{epoch_text}|{kind}|{id_text}"
        expected = hmac.new(_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(signature, expected):
            return None
        if kind not in ("endpoint", "user"):
            return None
        return int(epoch_text), kind, int(id_text)
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return None

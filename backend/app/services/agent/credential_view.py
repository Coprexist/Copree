"""凭据的对外回显：按认证方案的字段表返回字段状态。

密钥字段只回末四位；普通字段回原值。接口与测试共用这一份，避免各处各写一套脱敏。
"""
from __future__ import annotations

from typing import Mapping

from app.services.protocols.auth import FIELD_SECRET, AuthScheme
from app.utils.credential_payload import decrypt_credentials


def values_of(encrypted: str | None) -> dict[str, str]:
    """解密一列凭据；密文损坏时返回空字典，错误详情不进接口。"""
    if not encrypted:
        return {}
    try:
        return decrypt_credentials(encrypted)
    except Exception:
        return {}


def credential_state(values: Mapping[str, str], scheme: AuthScheme) -> dict[str, dict]:
    """按字段表回显：密钥字段给末四位，普通字段给原值。"""
    state: dict[str, dict] = {}
    for field in scheme.fields:
        value = str(values.get(field.key) or "")
        item: dict = {"has": bool(value)}
        if value:
            if field.type == FIELD_SECRET:
                item["last4"] = value[-4:]
            else:
                item["value"] = value
        state[field.key] = item
    return state


def first_secret_last4(values: Mapping[str, str], scheme: AuthScheme) -> str:
    """第一个已填密钥字段的末四位；没有则返回空串。"""
    for field in scheme.fields:
        if field.type == FIELD_SECRET:
            value = str(values.get(field.key) or "")
            if value:
                return value[-4:]
    return ""


__all__ = ["credential_state", "first_secret_last4", "values_of"]

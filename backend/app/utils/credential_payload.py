"""凭据集的加密存取格式：整组凭据序列化为 JSON，再由 Fernet 加密成一列。

键由认证方案的字段表决定；本模块不校验字段，也不认识任何方案。
接口与调用方都不直接读写明文 JSON：写入端调用 encrypt_credentials，读取端调用 decrypt_credentials。
"""
from __future__ import annotations

import json
from typing import Mapping

from app.utils.crypto import decrypt_secret, encrypt_secret


def encrypt_credentials(values: Mapping[str, str] | None) -> str | None:
    """把一组凭据加密成一列文本；没有有效值时返回 None。"""
    cleaned = {
        str(key): str(value).strip()
        for key, value in (values or {}).items()
        if str(value or "").strip()
    }
    if not cleaned:
        return None
    raw = json.dumps(cleaned, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return encrypt_secret(raw)


def decrypt_credentials(encrypted: str | None) -> dict[str, str]:
    """解密一列凭据文本；空值返回空字典，密文或 JSON 损坏时抛异常由调用方归类。"""
    if not encrypted:
        return {}
    payload = json.loads(decrypt_secret(encrypted))
    if not isinstance(payload, dict):
        raise ValueError("凭据内容不是 JSON 对象")
    return {
        str(key): str(value)
        for key, value in payload.items()
        if str(value or "").strip()
    }


__all__ = ["decrypt_credentials", "encrypt_credentials"]

"""认证方案注册表：按 key 取方案、返回字段声明、校验凭据完整性。

登记即生效：协议分支的 `auth_scheme` 必须指向这里已登记的方案，测试会核对。
"""
from __future__ import annotations

from typing import Mapping

from app.services.protocols.auth import (
    api_key, aws_sigv4, azure_speech, elevenlabs_convai, iflytek_ws, tencent_mps,
    tencent_tc3,
)
from app.services.protocols.auth.base import AuthRequest, AuthScheme, CredentialField

AUTH_SCHEMES: dict[str, AuthScheme] = {
    scheme.key: scheme
    for scheme in (
        api_key.SCHEME, tencent_tc3.SCHEME, iflytek_ws.SCHEME, aws_sigv4.SCHEME,
        tencent_mps.SCHEME, elevenlabs_convai.SCHEME, azure_speech.SCHEME,
    )
}


def scheme_for(key: str) -> AuthScheme:
    scheme = AUTH_SCHEMES.get(key)
    if scheme is None:
        raise KeyError(f"未知的认证方案：{key}（可用：{', '.join(sorted(AUTH_SCHEMES))}）")
    return scheme


def scheme_info(scheme: AuthScheme) -> dict:
    """方案的对外声明：前端据此渲染凭据表单。"""
    return {
        "key": scheme.key,
        "label": scheme.label,
        "summary": scheme.summary,
        "fields": [field.as_dict() for field in scheme.fields],
    }


def unknown_fields(scheme: AuthScheme, values: Mapping[str, str] | None) -> list[str]:
    """提交了方案未声明的字段时返回这些键，由调用方拒绝保存。"""
    declared = {field.key for field in scheme.fields}
    return sorted(key for key in (values or {}) if key not in declared)


def normalize_credentials(
    scheme: AuthScheme, values: Mapping[str, str] | None,
) -> dict[str, str]:
    """补齐默认值、去掉空值，只保留方案声明的字段。"""
    raw = values or {}
    out: dict[str, str] = {}
    for field in scheme.fields:
        value = str(raw.get(field.key) or "").strip()
        if not value and field.default:
            value = field.default
        if value:
            out[field.key] = value
    return out


def incomplete_fields(
    scheme: AuthScheme, values: Mapping[str, str] | None,
) -> tuple[CredentialField, ...]:
    """必填但缺失的字段；空元组表示凭据完整。"""
    raw = values or {}
    return tuple(
        field for field in scheme.fields
        if field.required and not str(raw.get(field.key) or "").strip()
    )


def apply_auth_sync(
    scheme: AuthScheme, req: AuthRequest, values: Mapping[str, str],
    params: Mapping[str, str] | None = None,
) -> AuthRequest:
    return scheme.apply(req, values, params or {})


async def apply_auth(
    scheme: AuthScheme, req: AuthRequest, values: Mapping[str, str],
    params: Mapping[str, str] | None = None,
) -> AuthRequest:
    """应用凭据：先执行方案的前置换算（如需），再应用鉴权。"""
    current = dict(values)
    if scheme.prepare is not None:
        current = dict(await scheme.prepare(current))
    return scheme.apply(req, current, params or {})

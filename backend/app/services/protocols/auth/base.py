"""认证方案：凭据字段与把凭据应用到请求上的接口。

认证方案回答「身份怎么证明」：需要哪几个字段、字段值如何进入请求（请求头、查询参数或签名）。
协议分支回答「请求与响应怎么传」，引用一个认证方案，并声明与方案相关的放置参数。

字段定义只有这一份：协议接口返回方案的字段表，前端按字段表渲染表单；后端按字段键读值、校验完整性。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Awaitable, Callable, Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# 字段类型：secret 的明文只在后端内存中出现，接口只回末四位；text 原样回显。
FIELD_SECRET = "secret"
FIELD_TEXT = "text"

# apply：把凭据应用到一次请求上，返回应用后的请求。
# 参数依次是请求、凭据字段值、协议分支声明的放置参数。
ApplyFn = Callable[
    ["AuthRequest", Mapping[str, str], Mapping[str, str]],
    "AuthRequest",
]
# prepare：在应用之前把凭据换算成另一组值（例如用 API Key 与 Secret Key 换取访问令牌）。
PrepareFn = Callable[[Mapping[str, str]], Awaitable[Mapping[str, str]]]


@dataclass(frozen=True)
class CredentialField:
    """凭据方案的一个字段。"""

    key: str
    label: str
    type: str = FIELD_SECRET
    required: bool = True
    default: str = ""
    hint: str = ""

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "type": self.type,
            "required": self.required,
            "default": self.default,
            "hint": self.hint,
        }


@dataclass(frozen=True)
class AuthRequest:
    """尚未应用凭据的一次请求。"""

    method: str
    url: str
    headers: Mapping[str, str] = field(default_factory=dict)
    body: bytes = b""


@dataclass(frozen=True)
class AuthScheme:
    """一种认证方案：字段表 + 应用函数（可选的前置换算）。"""

    key: str
    label: str
    summary: str
    fields: tuple[CredentialField, ...]
    apply: ApplyFn
    prepare: PrepareFn | None = None


def append_query(url: str, extra: Mapping[str, str]) -> str:
    """在 URL 上追加查询参数；同名参数以新值为准。"""
    parts = urlsplit(url)
    current = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in extra]
    current.extend((k, v) for k, v in extra.items())
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(current), parts.fragment))

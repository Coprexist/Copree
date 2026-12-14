"""ElevenLabs ConvAI 认证方案：API Key 换取一次性签名地址。

私有 Agent 不允许把 API Key 直接放进浏览器或连接地址：服务端用 xi-api-key 请求
`/v1/convai/conversation/get-signed-url?agent_id=...`，再用返回的 signed_url 建立连接。
agent_id 属于凭据字段：它决定连到哪个 Agent，与 API Key 一一配套。
"""
from __future__ import annotations

from dataclasses import replace
from typing import Mapping

import httpx

from app.services.protocols.auth.base import (
    FIELD_SECRET, FIELD_TEXT, AuthRequest, AuthScheme, CredentialField, append_query,
)
from app.utils.outbound_http import BlockedFetch, request_pinned

SIGNED_URL_ENDPOINT = "https://api.elevenlabs.io/v1/convai/conversation/get-signed-url"

FIELDS = (
    CredentialField(key="api_key", label="API Key", type=FIELD_SECRET),
    CredentialField(
        key="agent_id", label="Agent ID", type=FIELD_TEXT,
        hint="ElevenLabs 控制台里的 Agent ID，写入连接地址",
    ),
)


async def prepare(values: Mapping[str, str]) -> dict[str, str]:
    api_key = str(values.get("api_key") or "")
    agent_id = str(values.get("agent_id") or "")
    if not api_key or not agent_id:
        return dict(values)
    url = append_query(SIGNED_URL_ENDPOINT, {"agent_id": agent_id})
    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            resp = await request_pinned(client, "GET", url, headers={"xi-api-key": api_key})
        except BlockedFetch as exc:
            raise ValueError(f"ElevenLabs 签名地址获取失败：{exc}") from exc
    if resp.status_code != 200:
        raise ValueError(f"ElevenLabs 签名地址获取失败（HTTP {resp.status_code}）")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise ValueError("ElevenLabs 返回的不是 JSON") from exc
    signed_url = str((payload or {}).get("signed_url") or "")
    if not signed_url:
        raise ValueError("ElevenLabs 没有返回签名地址")
    out = dict(values)
    out["signed_url"] = signed_url
    return out


def apply(req: AuthRequest, values: Mapping[str, str], params: Mapping[str, str]) -> AuthRequest:
    signed_url = str(values.get("signed_url") or "")
    if not signed_url:
        raise ValueError("ElevenLabs 缺少签名地址")
    return replace(req, url=signed_url, headers={})


SCHEME = AuthScheme(
    key="elevenlabs-convai",
    label="ElevenLabs ConvAI",
    summary="API Key 与 Agent ID；服务端用 API Key 换取签名地址后建立连接。",
    fields=FIELDS,
    apply=apply,
    prepare=prepare,
)

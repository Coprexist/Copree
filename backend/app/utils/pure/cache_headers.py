"""响应缓存策略：未显式声明缓存的响应与重定向一律 no-store。

接口响应随用户与会话状态变化；浏览器或中间代理缓存旧响应时，加载请求会拿到过期数据。
3xx 重定向被缓存后旧 Location 会长期留在浏览器里，表现为重定向循环。
显式声明 Cache-Control 的资源（头像、文件等）保持原样。
"""
from __future__ import annotations

from collections.abc import MutableMapping


def apply_default_cache_policy(status_code: int, headers: MutableMapping[str, str]) -> None:
    """重定向一律 no-store；其它响应只在没有显式 Cache-Control 时补 no-store。"""
    if 300 <= status_code < 400:
        for key in [k for k in headers if k.lower() == "cache-control"]:
            del headers[key]
        headers["Cache-Control"] = "no-store"
        return
    if not any(k.lower() == "cache-control" for k in headers):
        headers["Cache-Control"] = "no-store"

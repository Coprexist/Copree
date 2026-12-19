"""响应缓存策略：未声明缓存与重定向默认 no-store，显式缓存保持原样。"""
from __future__ import annotations

from starlette.datastructures import MutableHeaders

from app.utils.pure.cache_headers import apply_default_cache_policy


def test_json_response_without_cache_header_gets_no_store():
    headers = MutableHeaders()
    apply_default_cache_policy(200, headers)
    assert headers["cache-control"] == "no-store"


def test_explicit_cache_header_is_preserved():
    headers = MutableHeaders({"Cache-Control": "public, max-age=604800"})
    apply_default_cache_policy(200, headers)
    assert headers["cache-control"] == "public, max-age=604800"


def test_error_response_without_cache_header_gets_no_store():
    headers = MutableHeaders()
    apply_default_cache_policy(503, headers)
    assert headers["cache-control"] == "no-store"


def test_redirect_without_cache_header_gets_no_store():
    headers = MutableHeaders()
    apply_default_cache_policy(302, headers)
    assert headers["cache-control"] == "no-store"


def test_redirect_overrides_cached_redirect_response():
    headers = MutableHeaders({"Cache-Control": "public, max-age=3600"})
    apply_default_cache_policy(301, headers)
    assert headers.getlist("cache-control") == ["no-store"]

"""Tests for the redCacti MCP client layer (mock HTTP, no network)."""

from __future__ import annotations

import httpx
import pytest

from redcacti_mcp.client import RedcactiClient, RedcactiError
from redcacti_mcp.config import Config


def make_config(**overrides) -> Config:
    base = dict(
        base_url="https://api.example.test",
        api_key="rc_live_abcdef1234567890",
        default_site_id=None,
        timeout_s=30.0,
        log_level="INFO",
    )
    base.update(overrides)
    return Config(**base)


def mock_client(handler) -> RedcactiClient:
    transport = httpx.MockTransport(handler)
    return RedcactiClient(make_config(), transport=transport)


def test_client_adds_api_key_header():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["key"] = request.headers.get("X-API-Key")
        seen["path"] = request.url.path
        return httpx.Response(200, json=[])

    with mock_client(handler) as client:
        client.list_sites()

    assert seen["key"] == "rc_live_abcdef1234567890"
    assert seen["path"] == "/sites/"


def test_401_maps_to_invalid_key():
    def handler(request):
        return httpx.Response(401, json={"detail": "Invalid or revoked API key"})

    with mock_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            client.list_sites()

    assert "Invalid or revoked API key" in exc.value.message
    assert exc.value.status_code == 401


def test_403_maps_to_missing_scope():
    def handler(request):
        return httpx.Response(403, json={"detail": "Missing scope: read:analysis"})

    with mock_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            client.get_site("11111111-1111-1111-1111-111111111111")

    assert "scope" in exc.value.message.lower()
    assert exc.value.status_code == 403


def test_404_passes_detail():
    def handler(request):
        return httpx.Response(404, json={"detail": "Site not found"})

    with mock_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            client.get_site("11111111-1111-1111-1111-111111111111")

    assert exc.value.message == "Site not found"
    assert exc.value.status_code == 404


def test_429_surfaces_retry_after():
    def handler(request):
        return httpx.Response(429, headers={"Retry-After": "12"}, json={})

    with mock_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            client.list_sites()

    assert exc.value.status_code == 429
    assert exc.value.retry_after == "12"
    assert "12" in exc.value.message


def test_timeout_maps_to_clear_error():
    def handler(request):
        raise httpx.ConnectTimeout("boom")

    with mock_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            client.list_sites()

    assert "timed out" in exc.value.message.lower()


def test_error_never_leaks_api_key():
    def handler(request):
        return httpx.Response(500, json={"detail": "Internal error"})

    with mock_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            client.list_sites()

    assert "rc_live_abcdef1234567890" not in exc.value.message

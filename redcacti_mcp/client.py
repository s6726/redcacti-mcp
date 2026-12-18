"""Thin httpx wrapper around the redCacti public API.

Adds ``X-API-Key`` to every request and maps HTTP failures to clear,
agent-readable errors. No token refresh - API keys don't expire in v1.
"""

from __future__ import annotations

from typing import Any

import httpx

from .config import Config, redact


class RedcactiError(RuntimeError):
    """A recoverable, agent-readable API error.

    ``message`` is safe to surface to the calling agent. It never contains the
    API key or raw response bodies that might echo secrets.
    """

    def __init__(self, message: str, *, status_code: int | None = None,
                 retry_after: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after


class RedcactiClient:
    """Synchronous redCacti API client (MCP tool handlers are sync-friendly)."""

    def __init__(self, config: Config, *, transport: httpx.BaseTransport | None = None) -> None:
        self._config = config
        headers = {
            "X-API-Key": config.api_key,
            "Accept": "application/json",
            "User-Agent": "redcacti-mcp/0.1.0",
        }
        self._client = httpx.Client(
            base_url=config.base_url,
            headers=headers,
            timeout=config.timeout_s,
            transport=transport,
        )

    # -- lifecycle -------------------------------------------------------- #

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "RedcactiClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- request plumbing ------------------------------------------------- #

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.TimeoutException as exc:
            raise RedcactiError(
                f"Request to redCacti timed out after "
                f"{self._config.timeout_s:g}s. Try again or raise "
                f"REDCACTI_TIMEOUT_S."
            ) from exc
        except httpx.HTTPError as exc:
            raise RedcactiError(
                f"Could not reach redCacti at {self._config.base_url}: "
                f"{type(exc).__name__}."
            ) from exc

        if response.is_success:
            if response.status_code == 204 or not response.content:
                return None
            try:
                return response.json()
            except ValueError as exc:
                raise RedcactiError(
                    "redCacti returned a non-JSON response "
                    f"(HTTP {response.status_code})."
                ) from exc

        raise self._map_error(response)

    @staticmethod
    def _map_error(response: httpx.Response) -> RedcactiError:
        status = response.status_code
        detail = _extract_detail(response)

        if status == 401:
            return RedcactiError(
                "Invalid or revoked API key. Check REDCACTI_API_KEY.",
                status_code=status,
            )
        if status == 403:
            msg = "API key is missing a required scope"
            if detail:
                msg += f": {detail}"
            else:
                msg += " (e.g. read:analysis)."
            return RedcactiError(msg, status_code=status)
        if status == 404:
            return RedcactiError(
                detail or "Not found.", status_code=status
            )
        if status == 429:
            retry_after = response.headers.get("Retry-After")
            msg = "Rate limit exceeded."
            if retry_after:
                msg += f" Retry after {retry_after}s."
            else:
                msg += " Slow down and retry shortly."
            return RedcactiError(msg, status_code=status, retry_after=retry_after)
        if status >= 500:
            return RedcactiError(
                detail or f"redCacti server error (HTTP {status}).",
                status_code=status,
            )
        return RedcactiError(
            detail or f"redCacti request failed (HTTP {status}).",
            status_code=status,
        )

    # -- endpoints -------------------------------------------------------- #

    def list_sites(self) -> Any:
        return self._request("GET", "/sites/")

    def get_site(self, site_id: str) -> Any:
        return self._request("GET", f"/sites/{site_id}")

    def get_crawl_status(self, crawl_id: str) -> Any:
        return self._request("GET", f"/crawls/{crawl_id}")

    def get_page_metrics(self, page_id: str, include_links: bool = True) -> Any:
        return self._request(
            "GET",
            f"/crawls/pages/{page_id}/metrics",
            params={"include_links": include_links},
        )

    def compare_crawls(
        self,
        site_id: str,
        from_crawl_id: str | None = None,
        to_crawl_id: str | None = None,
    ) -> Any:
        params: dict[str, Any] = {}
        if from_crawl_id:
            params["from_crawl_id"] = from_crawl_id
        if to_crawl_id:
            params["to_crawl_id"] = to_crawl_id
        return self._request(
            "GET", f"/crawls/sites/{site_id}/crawls/diff", params=params or None
        )

    def get_page_suggestions(self, page_id: str, min_score: float = 0.70) -> Any:
        return self._request(
            "GET",
            f"/suggestions/pages/{page_id}/suggestions",
            params={"min_score": min_score},
        )

    def search_pages(self, site_id: str, query: str, limit: int = 5) -> Any:
        return self._request(
            "GET",
            f"/crawls/site/{site_id}/pages",
            params={"search": query, "page_size": limit, "page": 1},
        )

    def analyze_article(self, site_id: str, payload: dict[str, Any]) -> Any:
        return self._request(
            "POST",
            f"/articles/sites/{site_id}/articles/analyze",
            json=payload,
        )


def _extract_detail(response: httpx.Response) -> str | None:
    """Pull a human-readable ``detail`` from a FastAPI error body, if any."""
    try:
        body = response.json()
    except ValueError:
        return None
    if isinstance(body, dict):
        detail = body.get("detail")
        if isinstance(detail, str):
            return detail
        if isinstance(detail, list) and detail:
            # FastAPI validation errors: [{"loc": [...], "msg": "..."}]
            first = detail[0]
            if isinstance(first, dict) and "msg" in first:
                loc = ".".join(str(p) for p in first.get("loc", []) if p != "body")
                return f"{loc}: {first['msg']}" if loc else str(first["msg"])
    return None


__all__ = ["RedcactiClient", "RedcactiError", "redact"]

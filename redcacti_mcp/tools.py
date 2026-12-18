"""MCP tool handlers for redCacti (read-only).

Tool names, descriptions, and schemas are written as *prompts* for an LLM:
each description says what the tool does, when to use it, and what it returns.
Output is compact JSON - only fields an agent needs, never page bodies or
embeddings.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from .client import RedcactiClient, RedcactiError

# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

# Fields kept from each suggestion - the agent does not need the rest.
_SUGGESTION_FIELDS = (
    "target_page_url",
    "target_page_title",
    "suggested_anchor_text",
    "anchor_start_pos",
    "anchor_end_pos",
    "paragraph_index",
    "sentence_index",
    "similarity_score",
    "placement_confidence",
    "impact_score",
    "impact_level",
    "relevance_explanation",
)


def _validate_uuid(value: str, field: str) -> str:
    """Validate a UUID client-side; raise a clear, recoverable error."""
    try:
        return str(UUID(str(value)))
    except (ValueError, AttributeError, TypeError) as exc:
        raise RedcactiError(
            f"{field} must be a valid UUID (got {value!r}). "
            f"Use list_sites to find site ids."
        ) from exc


def _compact_suggestion(s: dict[str, Any]) -> dict[str, Any]:
    return {k: s.get(k) for k in _SUGGESTION_FIELDS if k in s}


# Fields kept from one per-page suggestion (trim helper, applied client-side).
_PAGE_SUGGESTION_FIELDS = (
    "target_page_url",
    "suggested_anchor_text",
    "similarity_percentage",
    "impact_level",
    "impact_score",
    "is_canonical_recommendation",
    "existing_link",
)


# --------------------------------------------------------------------------- #
# Tool implementations (pure functions over the client - easy to unit test)
# --------------------------------------------------------------------------- #

def analyze_article(
    client: RedcactiClient,
    *,
    title: str,
    content: str,
    site_id: str | None = None,
    default_site_id: str | None = None,
    content_format: str = "markdown",
    max_suggestions: int = 10,
    min_similarity: float = 0.65,
    min_confidence: float = 0.50,
    meta_description: str | None = None,
) -> dict[str, Any]:
    """Analyze a draft and return internal-link placement suggestions."""
    resolved_site = site_id or default_site_id
    if not resolved_site:
        raise RedcactiError(
            "No site_id given and REDCACTI_DEFAULT_SITE_ID is not set. "
            "Call list_sites to choose a site."
        )
    resolved_site = _validate_uuid(resolved_site, "site_id")

    if content_format not in ("text", "html", "markdown"):
        raise RedcactiError(
            "content_format must be one of: text, html, markdown."
        )

    payload: dict[str, Any] = {
        "title": title,
        "content": content,
        "content_format": content_format,
        "max_suggestions": max_suggestions,
        "min_similarity": min_similarity,
        "min_confidence": min_confidence,
    }
    if meta_description is not None:
        payload["meta_description"] = meta_description

    result = client.analyze_article(resolved_site, payload)

    suggestions = [_compact_suggestion(s) for s in result.get("suggestions", [])]
    out: dict[str, Any] = {
        "site_id": resolved_site,
        "article_id": result.get("article_id"),
        "total_suggestions": result.get("total_suggestions", len(suggestions)),
        "cached": result.get("cached", False),
        "suggestions": suggestions,
    }
    if not suggestions:
        out["hint"] = (
            "No placements met the thresholds. The site may have too few "
            "crawled pages, or try lowering min_similarity (e.g. 0.55) or "
            "min_confidence (e.g. 0.4)."
        )
    return out


def list_sites(client: RedcactiClient) -> dict[str, Any]:
    """List the account's sites (discovery)."""
    sites = client.list_sites() or []
    compact = [
        {
            "id": s.get("id"),
            "url": s.get("url"),
            "domain": s.get("domain"),
            "is_verified": s.get("is_verified"),
        }
        for s in sites
    ]
    return {"count": len(compact), "sites": compact}


def get_site(client: RedcactiClient, *, site_id: str) -> dict[str, Any]:
    """Get one site's detail (pages_crawled, health_score, is_crawling)."""
    site_id = _validate_uuid(site_id, "site_id")
    site = client.get_site(site_id) or {}
    out = {
        "id": site.get("id"),
        "url": site.get("url"),
        "domain": site.get("domain"),
        "pages_crawled": site.get("pages_crawled", 0),
        "health_score": site.get("health_score"),
        "is_crawling": site.get("is_crawling", False),
        "last_crawl_at": site.get("last_crawl_at"),
    }
    if out["pages_crawled"] == 0:
        out["hint"] = (
            "This site has no crawled pages yet. Run a crawl in the redCacti "
            "dashboard before analyzing articles against it."
        )
    return out


def get_crawl_status(client: RedcactiClient, *, crawl_id: str) -> dict[str, Any]:
    """Poll a crawl job's status."""
    crawl_id = _validate_uuid(crawl_id, "crawl_id")
    crawl = client.get_crawl_status(crawl_id) or {}
    return {
        "id": crawl.get("id"),
        "site_id": crawl.get("site_id"),
        "status": crawl.get("status"),
        "pages_crawled": crawl.get("pages_crawled"),
        "pages_total": crawl.get("pages_total"),
        "started_at": crawl.get("started_at"),
        "completed_at": crawl.get("completed_at"),
        "error_message": crawl.get("error_message"),
    }


def get_page_metrics(
    client: RedcactiClient,
    *,
    page_id: str,
    include_links: bool = True,
) -> dict[str, Any]:
    """Get one page's full diagnostic bundle."""
    page_id = _validate_uuid(page_id, "page_id")
    result = client.get_page_metrics(page_id, include_links=include_links) or {}
    return result


def compare_crawls(
    client: RedcactiClient,
    *,
    site_id: str,
    from_crawl_id: str | None = None,
    to_crawl_id: str | None = None,
) -> dict[str, Any]:
    """Diff a site's two most recent completed crawls (or a named pair)."""
    site_id = _validate_uuid(site_id, "site_id")
    if from_crawl_id:
        from_crawl_id = _validate_uuid(from_crawl_id, "from_crawl_id")
    if to_crawl_id:
        to_crawl_id = _validate_uuid(to_crawl_id, "to_crawl_id")
    if bool(from_crawl_id) != bool(to_crawl_id):
        raise RedcactiError(
            "provide both from_crawl_id and to_crawl_id, or neither "
            "(defaults to the two latest completed crawls)."
        )
    return client.compare_crawls(
        site_id, from_crawl_id=from_crawl_id, to_crawl_id=to_crawl_id
    ) or {}


def get_page_suggestions(
    client: RedcactiClient,
    *,
    page_id: str,
    min_score: float = 0.70,
    impact_level: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Get the internal-link suggestions computed for one page."""
    page_id = _validate_uuid(page_id, "page_id")
    if impact_level is not None and impact_level not in ("High", "Medium", "Low"):
        raise RedcactiError("impact_level must be one of: High, Medium, Low.")
    if limit < 1 or limit > 25:
        raise RedcactiError("limit must be between 1 and 25.")

    rows = client.get_page_suggestions(page_id, min_score=min_score) or []

    items: list[dict[str, Any]] = []
    total = 0
    source_page_url = None
    for row in rows:
        if source_page_url is None:
            source_page_url = row.get("source_page_url")
        if row.get("existing_link") is True:
            continue
        if impact_level is not None and row.get("impact_level") != impact_level:
            continue
        total += 1
        if len(items) < limit:
            items.append({k: row.get(k) for k in _PAGE_SUGGESTION_FIELDS})

    # An empty (or fully-filtered) result set must still report the page's URL.
    # The suggestions endpoint only carries it on rows, so fall back to the
    # page's own metrics record, which always has ``url``.
    if source_page_url is None:
        metrics = client.get_page_metrics(page_id, include_links=False) or {}
        source_page_url = metrics.get("url")

    return {
        "page_id": page_id,
        "source_page_url": source_page_url,
        "total": total,
        "items": items,
        "note": (
            "Suggestions already linked (existing_link=true) are hidden by "
            "default; the response carries the remaining fields per item."
        ),
    }


def search_page(
    client: RedcactiClient,
    *,
    site_id: str,
    query: str,
    limit: int = 5,
) -> dict[str, Any]:
    """Find a site's pages whose URL or title contains ``query``."""
    site_id = _validate_uuid(site_id, "site_id")
    if not query or not query.strip():
        raise RedcactiError("query must be a non-empty string.")
    query = query.strip()
    if len(query) > 200:
        raise RedcactiError("query must be 200 characters or fewer.")
    if limit < 1 or limit > 10:
        raise RedcactiError("limit must be between 1 and 10.")

    result = client.search_pages(site_id, query, limit=limit) or {}
    items = result.get("items") or []
    matches = [
        {
            "page_id": p.get("id"),
            "url": p.get("url"),
            "title": p.get("title"),
            "word_count": p.get("word_count"),
            "status_code": p.get("status_code"),
        }
        for p in items
    ]
    out: dict[str, Any] = {
        "site_id": site_id,
        "query": query,
        "total": result.get("total", len(matches)),
        "matches": matches,
    }
    if not matches:
        out["hint"] = (
            "No page URL or title matched. Try a shorter substring, check the "
            "site_id (list_sites), or confirm the site has been crawled."
        )
    return out


__all__ = [
    "analyze_article",
    "list_sites",
    "get_site",
    "get_crawl_status",
    "get_page_metrics",
    "compare_crawls",
    "get_page_suggestions",
    "search_page",
]

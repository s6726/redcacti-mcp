"""redCacti MCP server - stdio entrypoint.

Registers eight read-only tools and runs over stdio. Start with:

    python -m redcacti_mcp.server

Configuration comes from the environment (see ``config.py``). The server fails
fast at startup if ``REDCACTI_API_KEY`` is missing.
"""

from __future__ import annotations

import logging
import sys
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from . import __version__
from .client import RedcactiClient, RedcactiError
from .config import Config, ConfigError, redact
from . import tools

_log = logging.getLogger("redcacti_mcp")

_READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=True,
)


def build_server(config: Config, client: RedcactiClient | None = None) -> FastMCP:
    """Construct the FastMCP server with all eight tools registered.

    ``client`` is injectable for tests; production passes ``None`` and the
    server builds its own client from ``config``.
    """
    mcp = FastMCP(
        "redcacti",
        instructions=(
            "Read-only access to redCacti's site health and internal-linking "
            "engine. Use "
            "list_sites to discover sites, get_site to check a site's crawl "
            "state, and analyze_article to get placement-ready internal-link "
            "suggestions for a draft. Use get_page_metrics to diagnose a single "
            "page, compare_crawls to see what changed between two crawls, and "
            "get_page_suggestions for a page's computed link suggestions, and "
            "search_page to turn a URL or title into a page id. All "
            "tools are read-only."
        ),
    )

    owned_client = client is None
    _client = client or RedcactiClient(config)

    def _run(fn: Any, **kwargs: Any) -> Any:
        try:
            return fn(_client, **kwargs)
        except RedcactiError as exc:
            # Business-rule / API failures become recoverable tool errors.
            raise ValueError(exc.message) from exc

    @mcp.tool(
        name="analyze_article",
        title="Analyze article for internal links",
        annotations=_READ_ONLY,
    )
    def analyze_article(
        title: str,
        content: str,
        site_id: str | None = None,
        content_format: str = "markdown",
        max_suggestions: int = 10,
        min_similarity: float = 0.65,
        min_confidence: float = 0.50,
        meta_description: str | None = None,
    ) -> dict[str, Any]:
        """Analyze a draft article and return internal-link placement suggestions.

        Use this when writing or editing an article and you want to insert links
        to the site's existing pages. Send the draft text; get back a ranked
        shortlist of placements, each with the anchor text to use and the
        character offsets where it belongs.

        Args:
            title: The article title (1-512 chars).
            content: The full article body.
            site_id: Target site UUID. Falls back to REDCACTI_DEFAULT_SITE_ID.
            content_format: One of "text", "html", "markdown" (default markdown).
            max_suggestions: Max placements to return (1-30, default 10).
            min_similarity: Minimum semantic similarity 0.5-1.0 (default 0.65).
            min_confidence: Minimum placement confidence 0.3-1.0 (default 0.50).
            meta_description: Optional meta description for the article.

        Returns:
            Compact JSON: suggestions[] (anchor text, offsets, scores,
            impact_level, explanation), total_suggestions, cached, article_id.
        """
        return _run(
            tools.analyze_article,
            title=title,
            content=content,
            site_id=site_id,
            default_site_id=config.default_site_id,
            content_format=content_format,
            max_suggestions=max_suggestions,
            min_similarity=min_similarity,
            min_confidence=min_confidence,
            meta_description=meta_description,
        )

    @mcp.tool(
        name="list_sites",
        title="List redCacti sites",
        annotations=_READ_ONLY,
    )
    def list_sites() -> dict[str, Any]:
        """List the account's sites with their ids, urls, and domains.

        Use this first to discover site ids, then pass one to get_site or
        analyze_article. Read-only.
        """
        return _run(tools.list_sites)

    @mcp.tool(
        name="get_site",
        title="Get site detail",
        annotations=_READ_ONLY,
    )
    def get_site(site_id: str) -> dict[str, Any]:
        """Get one site's detail: pages_crawled, health_score, is_crawling.

        Use this to check whether a site is ready for analysis. If
        pages_crawled is 0, the site needs a crawl before analyze_article can
        return useful placements. Read-only.

        Args:
            site_id: The site UUID (from list_sites).
        """
        return _run(tools.get_site, site_id=site_id)

    @mcp.tool(
        name="get_crawl_status",
        title="Get crawl status",
        annotations=_READ_ONLY,
    )
    def get_crawl_status(crawl_id: str) -> dict[str, Any]:
        """Poll a crawl job's status and page counts.

        Use this to check progress of a crawl started in the dashboard.
        Read-only.

        Args:
            crawl_id: The crawl job UUID.
        """
        return _run(tools.get_crawl_status, crawl_id=crawl_id)

    @mcp.tool(
        name="get_page_metrics",
        title="Get per-page metrics and diagnostics",
        annotations=_READ_ONLY,
    )
    def get_page_metrics(
        page_id: str,
        include_links: bool = True,
    ) -> dict[str, Any]:
        """Get one page's full diagnostic bundle.

        Returns link health (internal/content/external/broken counts), metadata
        coverage (title, meta description, h1, Open Graph, Twitter, schema types,
        canonical), image alt coverage, content flags (orphan/stale/page_type/
        word count), and the page's outgoing broken links. Use this to answer
        "what is wrong with THIS page". Read-only.

        Args:
            page_id: The page UUID.
            include_links: Include outgoing broken links (max 20); default true.
        """
        return _run(tools.get_page_metrics, page_id=page_id, include_links=include_links)

    @mcp.tool(
        name="compare_crawls",
        title="Diff two crawls of a site",
        annotations=_READ_ONLY,
    )
    def compare_crawls(
        site_id: str,
        from_crawl_id: str | None = None,
        to_crawl_id: str | None = None,
    ) -> dict[str, Any]:
        """Diff a site's two most recent completed crawls (or a named pair).

        Returns the aggregate delta (health score, pages crawled, broken links,
        orphan pages, missing titles/meta descriptions, suggestions) plus
        precomputed 'regressions' and 'improvements'. Use this to answer "what
        changed since the last crawl". Per-page history is unavailable. Read-only.

        Args:
            site_id: The site UUID (from list_sites).
            from_crawl_id: Optional baseline crawl UUID (with to_crawl_id).
            to_crawl_id: Optional newer crawl UUID (with from_crawl_id).
        """
        return _run(
            tools.compare_crawls,
            site_id=site_id,
            from_crawl_id=from_crawl_id,
            to_crawl_id=to_crawl_id,
        )

    @mcp.tool(
        name="get_page_suggestions",
        title="Get internal-link suggestions for a page",
        annotations=_READ_ONLY,
    )
    def get_page_suggestions(
        page_id: str,
        min_score: float = 0.70,
        impact_level: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Get the internal-link suggestions redCacti computed for one page.

        Returns target URL, suggested anchor text, similarity percentage, impact
        level/score, and canonical/existing-link flags per suggestion. One page at
        a time, not a site-wide dump. Read-only.

        Args:
            page_id: The source page UUID.
            min_score: Minimum similarity score 0-1 (default 0.70).
            impact_level: Optional filter: High, Medium, or Low.
            limit: Max suggestions to return (1-25, default 10).
        """
        return _run(
            tools.get_page_suggestions,
            page_id=page_id,
            min_score=min_score,
            impact_level=impact_level,
            limit=limit,
        )

    @mcp.tool(
        name="search_page",
        title="Find a page by URL or title",
        annotations=_READ_ONLY,
    )
    def search_page(
        site_id: str,
        query: str,
        limit: int = 5,
    ) -> dict[str, Any]:
        """Find a site's pages whose URL or title contains a query string.

        Use this to turn a URL or title into the page_id that get_page_metrics
        and get_page_suggestions need. Matches on a substring, so 'pricing' or
        'https://example.com/pricing/' both work. Read-only.

        Args:
            site_id: The site UUID (from list_sites).
            query: Substring to match against page URL or title (1-200 chars).
            limit: Max matches to return (1-10, default 5).
        """
        return _run(tools.search_page, site_id=site_id, query=query, limit=limit)

    if owned_client:
        # Close the client when the server shuts down.
        import atexit

        atexit.register(_client.close)

    return mcp


def main() -> None:
    try:
        config = Config.from_env()
    except ConfigError as exc:
        print(f"redcacti-mcp: configuration error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    _log.info(
        "starting redcacti-mcp v%s (base_url=%s, key=%s)",
        __version__,
        config.base_url,
        redact(config.api_key),
    )

    server = build_server(config)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()

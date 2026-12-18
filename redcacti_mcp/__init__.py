"""redCacti MCP server - read-only site health and internal-linking tools over stdio.

A thin MCP wrapper around the redCacti public API. Authenticates with an
``X-API-Key`` and exposes read-only tools:

- ``analyze_article``       - draft in, internal-link placements out
- ``list_sites``            - discovery
- ``get_site``              - site detail (pages_crawled, health_score, ...)
- ``get_crawl_status``      - poll a crawl job
- ``get_page_metrics``      - one page's full diagnostic bundle
- ``compare_crawls``        - diff two crawls of a site
- ``get_page_suggestions``  - a page's computed link suggestions
- ``search_page``           - find a page id by URL or title

No write/mutating tools.
"""

__version__ = "0.1.0"

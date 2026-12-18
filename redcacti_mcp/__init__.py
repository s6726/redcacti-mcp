"""redCacti MCP server - read-only internal-linking tools over stdio.

A thin MCP wrapper around the redCacti public API. Authenticates with an
``X-API-Key`` (Phase 1) and exposes read-only tools:

- ``analyze_article``  - draft in, internal-link placements out (the wedge)
- ``list_sites``       - discovery
- ``get_site``         - site detail (pages_crawled, health_score, ...)
- ``get_crawl_status`` - poll a crawl job

No write/mutating tools. No token refresh (API keys don't expire in v1).
"""

__version__ = "0.1.0"

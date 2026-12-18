"""Tests for the redCacti MCP tool handlers (mock HTTP, no network)."""

from __future__ import annotations

import httpx
import pytest

from redcacti_mcp import tools
from redcacti_mcp.client import RedcactiClient, RedcactiError
from redcacti_mcp.config import Config

SITE_ID = "11111111-1111-1111-1111-111111111111"
CRAWL_ID = "22222222-2222-2222-2222-222222222222"


def make_client(handler) -> RedcactiClient:
    config = Config(
        base_url="https://api.example.test",
        api_key="rc_live_abcdef1234567890",
        default_site_id=None,
        timeout_s=30.0,
        log_level="INFO",
    )
    return RedcactiClient(config, transport=httpx.MockTransport(handler))


# --------------------------------------------------------------------------- #
# analyze_article
# --------------------------------------------------------------------------- #

def test_analyze_happy_path_returns_compact_suggestions():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/articles/sites/{SITE_ID}/articles/analyze"
        return httpx.Response(
            200,
            json={
                "article_id": "art-1",
                "total_suggestions": 1,
                "cached": False,
                "article_stats": {"word_count": 500},
                "processing_time_ms": 42,
                "expires_at": None,
                "suggestions": [
                    {
                        "target_page_id": "p1",
                        "target_page_url": "https://example.com/blog/a",
                        "target_page_title": "A",
                        "suggested_anchor_text": "internal linking",
                        "anchor_start_pos": 10,
                        "anchor_end_pos": 26,
                        "sentence_index": 0,
                        "paragraph_index": 0,
                        "context_before": "see ",
                        "context_after": " for more",
                        "full_sentence": "see internal linking for more",
                        "similarity_score": 0.81,
                        "placement_confidence": 0.7,
                        "impact_score": 0.9,
                        "impact_level": "High",
                        "relevance_explanation": "topical match",
                    }
                ],
            },
        )

    with make_client(handler) as client:
        out = tools.analyze_article(
            client, site_id=SITE_ID, title="T", content="body"
        )

    assert out["total_suggestions"] == 1
    assert out["cached"] is False
    s = out["suggestions"][0]
    assert s["suggested_anchor_text"] == "internal linking"
    assert s["anchor_start_pos"] == 10 and s["anchor_end_pos"] == 26
    # Compact: page body / full_sentence must not leak through.
    assert "full_sentence" not in s
    assert "context_before" not in s


def test_analyze_empty_suggestions_adds_hint():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "article_id": None,
                "total_suggestions": 0,
                "cached": True,
                "article_stats": {},
                "processing_time_ms": 1,
                "expires_at": None,
                "suggestions": [],
            },
        )

    with make_client(handler) as client:
        out = tools.analyze_article(
            client, site_id=SITE_ID, title="T", content="body"
        )

    assert out["suggestions"] == []
    assert "min_similarity" in out["hint"]


def test_analyze_uses_default_site_id():
    def handler(request):
        assert request.url.path == f"/articles/sites/{SITE_ID}/articles/analyze"
        return httpx.Response(
            200,
            json={"suggestions": [], "total_suggestions": 0, "cached": False,
                  "article_stats": {}, "processing_time_ms": 0, "expires_at": None},
        )

    with make_client(handler) as client:
        out = tools.analyze_article(
            client,
            title="T",
            content="body",
            default_site_id=SITE_ID,
        )

    assert out["site_id"] == SITE_ID


def test_analyze_missing_site_id_errors():
    def handler(request):  # pragma: no cover - should not be called
        raise AssertionError("no request expected")

    with make_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            tools.analyze_article(client, title="T", content="body")

    assert "site_id" in exc.value.message


def test_analyze_malformed_site_id_errors():
    def handler(request):  # pragma: no cover
        raise AssertionError("no request expected")

    with make_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            tools.analyze_article(
                client, site_id="not-a-uuid", title="T", content="body"
            )

    assert "UUID" in exc.value.message


def test_analyze_bad_content_format_errors():
    def handler(request):  # pragma: no cover
        raise AssertionError("no request expected")

    with make_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            tools.analyze_article(
                client, site_id=SITE_ID, title="T", content="body",
                content_format="pdf",
            )

    assert "content_format" in exc.value.message


# --------------------------------------------------------------------------- #
# list_sites / get_site / get_crawl_status
# --------------------------------------------------------------------------- #

def test_list_sites_compacts():
    def handler(request):
        return httpx.Response(
            200,
            json=[
                {"id": SITE_ID, "url": "https://example.com", "domain": "example.com",
                 "is_verified": True, "settings": {"a": 1}},
            ],
        )

    with make_client(handler) as client:
        out = tools.list_sites(client)

    assert out["count"] == 1
    assert out["sites"][0]["domain"] == "example.com"
    assert "settings" not in out["sites"][0]


def test_get_site_pages_crawled_zero_adds_hint():
    def handler(request):
        return httpx.Response(
            200,
            json={"id": SITE_ID, "url": "https://example.com", "domain": "example.com",
                  "pages_crawled": 0, "health_score": 100.0, "is_crawling": False},
        )

    with make_client(handler) as client:
        out = tools.get_site(client, site_id=SITE_ID)

    assert out["pages_crawled"] == 0
    assert "run a crawl" in out["hint"].lower()


def test_get_site_with_pages_has_no_hint():
    def handler(request):
        return httpx.Response(
            200,
            json={"id": SITE_ID, "url": "https://example.com", "domain": "example.com",
                  "pages_crawled": 120, "health_score": 88.0, "is_crawling": False},
        )

    with make_client(handler) as client:
        out = tools.get_site(client, site_id=SITE_ID)

    assert out["pages_crawled"] == 120
    assert "hint" not in out


def test_get_crawl_status_shape():
    def handler(request):
        assert request.url.path == f"/crawls/{CRAWL_ID}"
        return httpx.Response(
            200,
            json={"id": CRAWL_ID, "site_id": SITE_ID, "status": "RUNNING",
                  "pages_crawled": 30, "pages_total": 100, "started_at": "t0",
                  "completed_at": None, "error_message": None},
        )

    with make_client(handler) as client:
        out = tools.get_crawl_status(client, crawl_id=CRAWL_ID)

    assert out["status"] == "RUNNING"
    assert out["pages_crawled"] == 30
    assert out["pages_total"] == 100


# --------------------------------------------------------------------------- #
# get_page_metrics / compare_crawls / get_page_suggestions
# --------------------------------------------------------------------------- #

PAGE_ID = "33333333-3333-3333-3333-333333333333"


def test_get_page_metrics_passes_through_and_hits_path():
    def handler(request: httpx.Request):
        assert request.url.path == f"/crawls/pages/{PAGE_ID}/metrics"
        assert request.url.params.get("include_links") == "true"
        return httpx.Response(
            200,
            json={
                "page_id": PAGE_ID,
                "url": "https://example.com/blog/post",
                "metadata_coverage": {"title": True, "meta_description": False},
                "broken_links": [
                    {"target_url": "https://example.com/dead", "status_code": 404,
                     "link_type": "internal"},
                ],
            },
        )

    with make_client(handler) as client:
        out = tools.get_page_metrics(client, page_id=PAGE_ID)

    assert out["page_id"] == PAGE_ID
    assert out["metadata_coverage"]["meta_description"] is False
    assert out["broken_links"][0]["status_code"] == 404


def test_get_page_metrics_bad_uuid_errors():
    def handler(request):  # pragma: no cover
        raise AssertionError("no request expected")

    with make_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            tools.get_page_metrics(client, page_id="not-a-uuid")
    assert "UUID" in exc.value.message


def test_compare_crawls_defaults_omit_query_params():
    def handler(request: httpx.Request):
        assert request.url.path == f"/crawls/sites/{SITE_ID}/crawls/diff"
        assert "from_crawl_id" not in request.url.params
        assert "to_crawl_id" not in request.url.params
        return httpx.Response(
            200,
            json={
                "site_id": SITE_ID,
                "from": {"health_score": 72.1, "broken_links": 41},
                "to": {"health_score": 68.4, "broken_links": 58},
                "delta": {"health_score": -3.7, "broken_links": 17},
                "regressions": ["health_score", "broken_links"],
                "improvements": [],
            },
        )

    with make_client(handler) as client:
        out = tools.compare_crawls(client, site_id=SITE_ID)

    assert out["delta"]["broken_links"] == 17
    assert "health_score" in out["regressions"]


def test_compare_crawls_named_pair_sends_params():
    def handler(request: httpx.Request):
        assert request.url.params.get("from_crawl_id") == CRAWL_ID
        assert request.url.params.get("to_crawl_id") == "44444444-4444-4444-4444-444444444444"
        return httpx.Response(200, json={"delta": {}, "regressions": [], "improvements": []})

    with make_client(handler) as client:
        tools.compare_crawls(
            client,
            site_id=SITE_ID,
            from_crawl_id=CRAWL_ID,
            to_crawl_id="44444444-4444-4444-4444-444444444444",
        )


def test_compare_crawls_one_id_only_errors():
    def handler(request):  # pragma: no cover
        raise AssertionError("no request expected")

    with make_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            tools.compare_crawls(client, site_id=SITE_ID, from_crawl_id=CRAWL_ID)
    assert "both" in exc.value.message


def test_get_page_suggestions_trims_and_hides_existing_links():
    def handler(request: httpx.Request):
        assert request.url.path == f"/suggestions/pages/{PAGE_ID}/suggestions"
        assert request.url.params.get("min_score") == "0.7"
        return httpx.Response(
            200,
            json=[
                {
                    "target_page_url": "https://example.com/a",
                    "suggested_anchor_text": "Alpha",
                    "similarity_percentage": 88,
                    "impact_level": "High",
                    "impact_score": 0.9,
                    "is_canonical_recommendation": False,
                    "existing_link": False,
                    "source_page_url": "https://example.com/source",
                    "full_sentence": "should not leak",
                },
                {
                    "target_page_url": "https://example.com/b",
                    "similarity_percentage": 80,
                    "impact_level": "Low",
                    "existing_link": True,
                    "source_page_url": "https://example.com/source",
                },
            ],
        )

    with make_client(handler) as client:
        out = tools.get_page_suggestions(client, page_id=PAGE_ID)

    assert out["source_page_url"] == "https://example.com/source"
    assert out["total"] == 1
    assert len(out["items"]) == 1
    assert out["items"][0]["similarity_percentage"] == 88
    # Compact: unrecognized fields must not leak through.
    assert "full_sentence" not in out["items"][0]


def test_get_page_suggestions_impact_filter():
    def handler(request):
        return httpx.Response(
            200,
            json=[
                {"target_page_url": "https://example.com/a", "impact_level": "High",
                 "existing_link": False, "source_page_url": "https://example.com/source"},
                {"target_page_url": "https://example.com/b", "impact_level": "Low",
                 "existing_link": False, "source_page_url": "https://example.com/source"},
            ],
        )

    with make_client(handler) as client:
        out = tools.get_page_suggestions(client, page_id=PAGE_ID, impact_level="High")

    assert out["total"] == 1
    assert out["items"][0]["target_page_url"] == "https://example.com/a"


def test_get_page_suggestions_limit_applied():
    def handler(request):
        return httpx.Response(
            200,
            json=[
                {"target_page_url": f"https://example.com/{i}", "existing_link": False,
                 "source_page_url": "https://example.com/source"}
                for i in range(5)
            ],
        )

    with make_client(handler) as client:
        out = tools.get_page_suggestions(client, page_id=PAGE_ID, limit=2)

    assert out["total"] == 5
    assert len(out["items"]) == 2


def test_get_page_suggestions_bad_limit_errors():
    def handler(request):  # pragma: no cover
        raise AssertionError("no request expected")

    with make_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            tools.get_page_suggestions(client, page_id=PAGE_ID, limit=100)
    assert "limit" in exc.value.message


def test_get_page_suggestions_empty_still_reports_source_url():
    """Regression: empty results must not null out source_page_url."""
    def handler(request: httpx.Request):
        if request.url.path == f"/suggestions/pages/{PAGE_ID}/suggestions":
            return httpx.Response(200, json=[])
        if request.url.path == f"/crawls/pages/{PAGE_ID}/metrics":
            assert request.url.params.get("include_links") == "false"
            return httpx.Response(200, json={"page_id": PAGE_ID,
                                             "url": "https://example.com/source"})
        raise AssertionError(f"unexpected path {request.url.path}")

    with make_client(handler) as client:
        out = tools.get_page_suggestions(client, page_id=PAGE_ID, min_score=0.99)

    assert out["total"] == 0
    assert out["items"] == []
    assert out["source_page_url"] == "https://example.com/source"


def test_get_page_suggestions_all_filtered_still_reports_source_url():
    def handler(request: httpx.Request):
        if request.url.path == f"/suggestions/pages/{PAGE_ID}/suggestions":
            return httpx.Response(200, json=[
                {"target_page_url": "https://example.com/a", "existing_link": True,
                 "source_page_url": "https://example.com/source"},
            ])
        raise AssertionError("metrics lookup should not be needed when a row carries the url")

    with make_client(handler) as client:
        out = tools.get_page_suggestions(client, page_id=PAGE_ID)

    assert out["total"] == 0
    assert out["source_page_url"] == "https://example.com/source"


def test_search_page_compacts_matches():
    def handler(request: httpx.Request):
        assert request.url.path == f"/crawls/site/{SITE_ID}/pages"
        assert request.url.params.get("search") == "pricing"
        assert request.url.params.get("page_size") == "5"
        return httpx.Response(200, json={
            "total": 1,
            "items": [{
                "id": PAGE_ID, "url": "https://example.com/pricing/",
                "title": "Pricing", "word_count": 853, "status_code": 200,
                "meta_description": "should not leak",
            }],
        })

    with make_client(handler) as client:
        out = tools.search_page(client, site_id=SITE_ID, query="pricing")

    assert out["total"] == 1
    assert out["matches"][0]["page_id"] == PAGE_ID
    assert "meta_description" not in out["matches"][0]


def test_search_page_no_match_adds_hint():
    def handler(request):
        return httpx.Response(200, json={"total": 0, "items": []})

    with make_client(handler) as client:
        out = tools.search_page(client, site_id=SITE_ID, query="zzz")

    assert out["matches"] == []
    assert "hint" in out


def test_search_page_empty_query_errors():
    def handler(request):  # pragma: no cover
        raise AssertionError("no request expected")

    with make_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            tools.search_page(client, site_id=SITE_ID, query="   ")
    assert "query" in exc.value.message


def test_search_page_bad_limit_errors():
    def handler(request):  # pragma: no cover
        raise AssertionError("no request expected")

    with make_client(handler) as client:
        with pytest.raises(RedcactiError) as exc:
            tools.search_page(client, site_id=SITE_ID, query="x", limit=50)
    assert "limit" in exc.value.message

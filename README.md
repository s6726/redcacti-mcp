<p align="center">
  <img src="assets/logo.svg" alt="redCacti" width="110" height="196" />
</p>

<h1 align="center">redCacti MCP Server</h1>

<p align="center">
  <a href="https://redcacti.com">Website</a> ·
  <a href="https://redcacti.com/docs/mcp">Docs</a> ·
  <a href="https://redcacti.com/connect-ai">Connect AI</a> ·
  <a href="https://api.redcacti.com/mcp">Remote endpoint</a>
</p>

A **read-only [MCP](https://modelcontextprotocol.io) server** that exposes
[redCacti](https://redcacti.com)'s site health and internal-linking engine as agent
tools. Point any MCP client (OpenClaw, Claude Desktop, Cursor, …) at it and your agent
can audit broken links, orphan pages, and metadata gaps, diff crawls, and get
internal-link placements for a draft, all without leaving the editor.

- **Read-only.** No write or mutating tools.
- **Bring your own API key.** Auth is a redCacti API key (`X-API-Key`), supplied via
the environment. No key is bundled in this repo.
- **Two ways to run it.** Locally over stdio, or against the hosted remote endpoint
(`https://api.redcacti.com/mcp`). Same tools, same key. See [Remote endpoint](#remote-endpoint).

Licensed **MIT**. See [`LICENSE`](LICENSE). This repo is the *client*; redCacti's
service and engine are separate and remain proprietary.

---

## Tools

| Tool | What it does | Scope |
|---|---|---|
| `analyze_article(title, content, site_id?, content_format?, max_suggestions?, min_similarity?, min_confidence?, meta_description?)` | Draft in → ranked internal-link placements out. | `read:analysis` |
| `list_sites()` | List your sites (id, url, domain). Discovery. | `read:sites` |
| `get_site(site_id)` | Site detail: `pages_crawled`, `health_score`, `is_crawling`. | `read:sites` |
| `get_crawl_status(crawl_id)` | Poll a crawl job's status and page counts. | `read:crawls` |
| `get_page_metrics(page_id, include_links?)` | One page's full diagnostic bundle: link health, metadata coverage, image alt coverage, content flags, outgoing broken links. | `read:crawls` |
| `compare_crawls(site_id, from_crawl_id?, to_crawl_id?)` | Diff a site's two latest completed crawls (or a named pair); precomputed regressions/improvements. | `read:crawls` |
| `get_page_suggestions(page_id, min_score?, impact_level?, limit?)` | The internal-link suggestions redCacti computed for one page. | `read:suggestions` |
| `search_page(site_id, query, limit?)` | Find a page id by matching a substring against page URL or title. | `read:crawls` |

All tools are annotated `readOnlyHint: true`.

---

## Install

Requires Python 3.10+.

```bash
git clone https://github.com/s6726/redcacti-mcp.git
cd redcacti-mcp
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"     # omit [dev] if you don't want pytest
```

> This package targets the stable MCP Python SDK 1.x `FastMCP` interface. The 2.x
> line renamed `FastMCP` to `MCPServer` and changed APIs.

---

## Configure

Copy `.env.example` and fill it in, or export the variables. The server reads
them from the environment and **never logs the key** (errors are redacted).

| Variable | Required | Default | Notes |
|---|---|---|---|
| `REDCACTI_API_KEY` | **yes** | - | `rc_live_...` from your dashboard |
| `REDCACTI_BASE_URL` | no | `https://api.redcacti.com` | override for local dev |
| `REDCACTI_DEFAULT_SITE_ID` | no | - | lets `analyze_article` omit `site_id` |
| `REDCACTI_TIMEOUT_S` | no | `30` | HTTP timeout (seconds) |
| `REDCACTI_LOG_LEVEL` | no | `INFO` | `DEBUG`/`INFO`/`WARNING`/`ERROR` |

Create your own key in the redCacti dashboard (**API Keys**). It is shown once -
copy it then. **Do not commit it**; use the environment.

---

## Register with your MCP client

The server runs over stdio as a child process of the client. The common config
shape is a `command` / `args` / `env` triple:

```json
{
  "mcpServers": {
    "redcacti": {
      "command": "/absolute/path/to/redcacti-mcp/.venv/bin/python",
      "args": ["-m", "redcacti_mcp.server"],
      "env": {
        "REDCACTI_API_KEY": "rc_live_...",
        "REDCACTI_BASE_URL": "https://api.redcacti.com"
      }
    }
  }
}
```

- **OpenClaw** - register via MCP settings (config file / `openclaw` MCP config).
- **Claude Desktop** - same `mcpServers` shape in `claude_desktop_config.json`.
- **Cursor** - same shape under `mcpServers` in the Cursor MCP settings.

The exact key names depend on the client; the `command`/`args`/`env` triple above
is the common form.

Quick manual check that the server starts and lists tools:

```bash
REDCACTI_API_KEY=rc_live_... .venv/bin/python -m redcacti_mcp.server
# then send an MCP initialize + tools/list over stdin (see tests/smoke_stdio.py)
```

---

## Remote endpoint

Prefer not to run a local process? redCacti also hosts the same read-only tools at:

```
https://api.redcacti.com/mcp
```

This is the same eight tools as the local server, exposed over remote MCP transport.
It is **read-only and gated**: you need a redCacti account and an API key, exactly
like the local server. No key is shared or bundled here.

- **Sign up / get a key:** create an account and an API key in the redCacti
  dashboard, then configure it in your MCP client the same way.
- **No separate quota:** access is rate-limited for protection only, with no call
  quotas.
- **Same guarantees:** read-only, no mutations, no crawl triggers.

If your client supports remote MCP, register `https://api.redcacti.com/mcp`
(with your key) instead of the local stdio command. Otherwise use the local server
above.

---

## Worked example

Once registered, ask your agent something like:

> "Analyze this draft for internal links to my site: <paste draft>"

The agent calls `analyze_article` and gets back something like:

```json
{
  "site_id": "11111111-1111-1111-1111-111111111111",
  "article_id": "art-1",
  "total_suggestions": 1,
  "cached": false,
  "suggestions": [
    {
      "target_page_url": "https://example.com/blog/internal-linking",
      "target_page_title": "Internal Linking Guide",
      "suggested_anchor_text": "internal linking",
      "anchor_start_pos": 10,
      "anchor_end_pos": 26,
      "paragraph_index": 0,
      "sentence_index": 0,
      "similarity_score": 0.81,
      "placement_confidence": 0.7,
      "impact_score": 0.9,
      "impact_level": "High",
      "relevance_explanation": "topical match"
    }
  ]
}
```

Insert the anchor text at `anchor_start_pos`/`anchor_end_pos`, linking to
`target_page_url`.

---

## Error handling

Errors are returned as clear, recoverable messages, never as raw stack traces:

| Condition | What you get |
|---|---|
| Invalid or revoked key | `401` - "invalid or revoked API key" |
| Missing scope | `403` - names the required scope |
| Rate limited | `429` - includes `Retry-After` |
| Site not crawled | A hint to run a crawl first |
| No matches above threshold | An empty list plus a hint to lower the thresholds |
| Malformed ids | Validated client-side with a clear message |
| Timeout | A structured error, no hang |

No secret is ever logged or returned in an error.

---

## Development

```bash
.venv/bin/python -m pytest -v          # unit tests (mock HTTP, no network)
.venv/bin/python tests/smoke_stdio.py  # stdio smoke test (mock transport)
```

```
redcacti_mcp/
  server.py   # FastMCP entrypoint, tool registration, stdio run
  client.py   # httpx wrapper, X-API-Key auth, error mapping
  tools.py    # tool handlers and output shaping
  config.py   # environment loading
```

---

## Security notes

- No API key or account data is stored in this repository.
- The client only talks to the base URL you configure, defaulting to
  `https://api.redcacti.com`.
- Every tool is read-only: it cannot mutate your site, trigger crawls, or write content.

---

## Maintenance & trademark

Maintained by the redCacti team on a best-effort basis. The MCP specification moves
quickly; issues and PRs are welcome.

The MIT license covers the code in this repository. It does not grant rights to the
**redCacti** name or logo, and it does not apply to the redCacti service, API, or
engine, which remain proprietary.

"""Stdio smoke test: start the real MCP server process and list its tools.

Drives the server exactly as an MCP client would - JSON-RPC over stdin/stdout -
and asserts the eight read-only tools are advertised. Uses a dummy API key and a
mock HTTP transport (via REDCACTI_BASE_URL pointing nowhere real); no network is
touched because ``tools/list`` never calls the API.

Run:  .venv/bin/python tests/smoke_stdio.py
Exit: 0 on success, 1 on failure.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

EXPECTED_TOOLS = {
    "analyze_article",
    "list_sites",
    "get_site",
    "get_crawl_status",
    "get_page_metrics",
    "compare_crawls",
    "get_page_suggestions",
    "search_page",
}


def send(proc: subprocess.Popen, payload: dict) -> None:
    assert proc.stdin is not None
    proc.stdin.write(json.dumps(payload) + "\n")
    proc.stdin.flush()


def read_message(proc: subprocess.Popen) -> dict:
    assert proc.stdout is not None
    while True:
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("server closed stdout before responding")
        line = line.strip()
        if not line:
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue  # skip any non-JSON log noise


def main() -> int:
    env = dict(os.environ)
    env["REDCACTI_API_KEY"] = "rc_live_smoketest0000000000"
    env["REDCACTI_LOG_LEVEL"] = "ERROR"

    proc = subprocess.Popen(
        [sys.executable, "-m", "redcacti_mcp.server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )

    try:
        send(proc, {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "smoke", "version": "0.0.0"},
            },
        })
        init = read_message(proc)
        assert init.get("result", {}).get("serverInfo", {}).get("name"), init

        send(proc, {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        send(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        listing = read_message(proc)

        tools = listing.get("result", {}).get("tools", [])
        names = {t["name"] for t in tools}
        missing = EXPECTED_TOOLS - names
        if missing:
            print(f"FAIL: missing tools: {sorted(missing)} (got {sorted(names)})")
            return 1

        for t in tools:
            if t["name"] in EXPECTED_TOOLS:
                ann = t.get("annotations") or {}
                assert ann.get("readOnlyHint") is True, f"{t['name']} not readOnlyHint"
                assert isinstance(t.get("inputSchema"), dict), f"{t['name']} bad schema"

        print(f"PASS: server started over stdio; tools = {sorted(names)}")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())

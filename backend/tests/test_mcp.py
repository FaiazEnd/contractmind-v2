"""MCP server tests (official MCP SDK over Streamable HTTP): auth challenge,
protected-resource metadata, initialize, tool listing with annotations, and
owner-scoped tool calls including the Deal Map tools."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.security import llm_rate_limiter  # noqa: E402
from app.main import app  # noqa: E402

MCP_HEADERS = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"}


@pytest.fixture()
def client():
    llm_rate_limiter.reset()
    with TestClient(app) as c:
        yield c


def _token(client):
    return client.post("/api/v1/auth/guest").json()["access_token"]


def _rpc(client, token, method, params=None, rid=1):
    r = client.post("/mcp", headers={**MCP_HEADERS, "Authorization": f"Bearer {token}"},
                    json={"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
    assert r.status_code == 200, r.text
    return r.json()


def _tool(client, token, name, args):
    res = _rpc(client, token, "tools/call", {"name": name, "arguments": args})["result"]
    assert not res.get("isError"), res
    return res.get("structuredContent") or json.loads(res["content"][0]["text"])


def test_mcp_requires_bearer_token_and_publishes_resource_metadata(client) -> None:
    r = client.post("/mcp", headers=MCP_HEADERS, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401
    assert "resource_metadata=" in r.headers["www-authenticate"]
    bad = client.post("/mcp", headers={**MCP_HEADERS, "Authorization": "Bearer nope"},
                      json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert bad.status_code == 401
    meta = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert meta["resource"].endswith("/mcp") and meta["scopes_supported"] == ["contracts"]


def test_mcp_initialize_and_tool_list(client) -> None:
    tok = _token(client)
    init = _rpc(client, tok, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                            "clientInfo": {"name": "pytest", "version": "1"}})["result"]
    assert init["serverInfo"]["name"] == "contractmind" and "tools" in init["capabilities"]
    tools = {t["name"]: t for t in _rpc(client, tok, "tools/list")["result"]["tools"]}
    assert {"analyze_contract", "query_contract_rag", "query_legal_precedents", "get_effective_terms",
            "simulate_deal_event", "list_deal_maps"} <= set(tools)
    assert tools["get_effective_terms"]["annotations"]["readOnlyHint"] is True
    assert "readOnlyHint" not in (tools["analyze_contract"].get("annotations") or {}) or \
        tools["analyze_contract"]["annotations"]["readOnlyHint"] is False


def test_mcp_tools_are_owner_scoped_and_deal_tools_work(client) -> None:
    alice, bob = _token(client), _token(client)
    deal = client.post("/api/v1/deals/demo", headers={"Authorization": f"Bearer {alice}"}).json()

    terms = _tool(client, alice, "get_effective_terms", {"deal_id": deal["id"]})
    topics = {t["topic"] for t in (terms["result"] if isinstance(terms, dict) and "result" in terms else terms)}
    assert "Limitation of liability" in topics

    sim = _tool(client, alice, "simulate_deal_event",
                {"deal_id": deal["id"], "event": "data_breach", "start_date": "2026-12-15"})
    assert any(s["citation"]["doc_type"] == "DPA" for s in sim["steps"])

    prec = _tool(client, alice, "query_legal_precedents", {"query": "cap on liability", "n_results": 2})
    items = prec["result"] if isinstance(prec, dict) and "result" in prec else prec
    assert items and all(p["license"] == "CC BY 4.0" for p in items)

    # Bob sees nothing of Alice's
    res = _rpc(client, bob, "tools/call", {"name": "get_effective_terms", "arguments": {"deal_id": deal["id"]}})
    assert res.get("error") or res["result"].get("isError")
    mine = _tool(client, bob, "list_deal_maps", {})
    assert (mine["result"] if isinstance(mine, dict) and "result" in mine else mine) == []

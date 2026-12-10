# MCP server: conformance and interoperability evidence

ContractMind exposes its tools over the **Model Context Protocol** at `/mcp`, built on the
official MCP Python SDK (`mcp` 2.3.0, `MCPServer`). This page records how it was checked.
Raw outputs are in [`docs/evidence/mcp_conformance/`](evidence/mcp_conformance/).

## What the server is

| Item | Value |
|---|---|
| Transport | Streamable HTTP, stateless, JSON responses (works on serverless) |
| Protocol version | 2025-11-25 |
| Auth | Bearer token required. A missing or invalid token gets `401` with `WWW-Authenticate: Bearer ... resource_metadata=...` |
| Discovery | OAuth Protected Resource Metadata (RFC 9728) at `/.well-known/oauth-protected-resource/mcp` |
| Scope | `contracts`. Every tool only sees the caller's own contracts and deal maps |
| DNS-rebinding protection | On when `MCP_ALLOWED_HOSTS` is set (Host/Origin allow-list) |
| Tools | 10. Nine are marked `readOnlyHint`; `analyze_contract` writes analysis results |

Tools: `list_contracts`, `analyze_contract`, `query_contract_rag`, `query_legal_precedents`,
`check_playbook_compliance`, `detect_deal_room_conflicts`, `export_obligations_ics`,
`list_deal_maps`, `get_effective_terms`, `simulate_deal_event`.

## 1. Official MCP conformance suite

Tool: `@modelcontextprotocol/conformance` 0.1.16, run 2026-12-10 against a local server
(SQLite, `MCP_ALLOWED_HOSTS=localhost:8766,127.0.0.1:8766`).

| Scenario | Checks | Result |
|---|---|---|
| `server-initialize` | initialize handshake | 1/1 passed |
| `ping` | ping utility | 1/1 passed |
| `tools-list` | tool list structure | 1/1 passed |
| `dns-rebinding-protection` | foreign Host rejected, valid Host accepted | 2/2 passed |

0 failures, 0 warnings.

**Note on auth.** The conformance runner cannot send a bearer token, and our server refuses
every unauthenticated request. So the runs went through a small local proxy,
[`backend/scripts/mcp_auth_proxy.py`](../backend/scripts/mcp_auth_proxy.py), which adds a
guest token and passes the Host header through unchanged. The proxy changes nothing else.

The other scenarios in the suite test the reference "everything" server's fixture tools,
prompts and resources (for example `tools-call-simple-text`, `resources-read`). ContractMind
does not have those fixtures, so they do not apply and were not run.

## 2. MCP Inspector (official client)

Tool: `@modelcontextprotocol/inspector` 2.18.0 in CLI mode, Streamable HTTP, through the same proxy.

- `tools/list` returned 10 tools with their schemas and annotations
  ([inspector_tools_list.json](evidence/mcp_conformance/inspector_tools_list.json)).
- `tools/call query_legal_precedents` ("liability shall not exceed fees paid") returned real
  CUAD clauses with source contract and licence (CC BY 4.0)
  ([inspector_query_legal_precedents.json](evidence/mcp_conformance/inspector_query_legal_precedents.json)).
- `tools/call simulate_deal_event` (sample deal, termination for convenience of the MSA, notice
  on 2026-12-15) returned a dated cascade across MSA, SOW, DPA and NDA, each step citing its section
  ([inspector_simulate_deal_event.json](evidence/mcp_conformance/inspector_simulate_deal_event.json)).

## 3. Automated tests (run on every change)

`backend/tests/test_mcp.py` and `backend/tests/test_security.py`:

- no token or a bad token gets 401, and the resource metadata is published;
- `initialize` and `tools/list` work, with read-only annotations;
- the Deal Map tools work over MCP;
- user B cannot read user A's deal map or contract through any MCP tool.

## How to repeat

```bash
cd backend
MCP_ALLOWED_HOSTS="localhost:8766,127.0.0.1:8766" uvicorn app.main:app --port 8765 &
TOKEN=$(curl -s -XPOST localhost:8765/api/v1/auth/guest | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
FORWARD_HOST=1 TOKEN=$TOKEN uvicorn --app-dir scripts mcp_auth_proxy:app --port 8766 &
npx -y @modelcontextprotocol/conformance server --url http://localhost:8766/mcp --scenario server-initialize
npx -y @modelcontextprotocol/inspector --cli http://localhost:8766/mcp --transport http --method tools/list
```

## Known limits

- Tokens are ContractMind's own signed JWTs (one issuer, one resource). There is no external
  OAuth authorization server yet, so the SDK's cross-resource audience check is switched off.
- Guest tokens make the demo easy. A production deployment should use real accounts.

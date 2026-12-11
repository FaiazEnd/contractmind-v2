"""Security baseline tests (milestone M1): authentication, ownership, admin-only
settings, rate limiting, upload limits and production secret checks."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import DEFAULT_SECRET_KEY, Settings  # noqa: E402
from app.core.security import llm_rate_limiter  # noqa: E402
from app.main import app  # noqa: E402

PROTECTED_ROUTES = [
    ("get", "/api/v1/contracts/"),
    ("post", "/api/v1/contracts/demo/msa"),
    ("get", "/api/v1/playbook/"),
    ("get", "/api/v1/analysis/audit/summary"),
    ("delete", "/api/v1/analysis/audit/reset"),
    ("get", "/api/v1/analysis/llm/config"),
    ("post", "/api/v1/analysis/llm/config"),
    ("post", "/api/v1/analysis/deal-room/conflicts"),
    ("get", "/api/v1/analysis/some-id/redlines"),
    ("post", "/api/v1/copilot/some-id/chat"),
    ("get", "/api/v1/stream/some-id"),
    ("delete", "/api/v1/contracts/some-id"),
    ("get", "/api/v1/auth/me"),
    ("post", "/mcp"),
]


@pytest.fixture()
def client():
    llm_rate_limiter.reset()
    with TestClient(app) as c:
        yield c
    llm_rate_limiter.reset()


def _guest(client: TestClient) -> dict[str, str]:
    r = client.post("/api/v1/auth/guest")
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.mark.parametrize("method,path", PROTECTED_ROUTES)
def test_routes_reject_missing_token(client: TestClient, method: str, path: str) -> None:
    r = getattr(client, method)(path)
    assert r.status_code == 401, f"{method.upper()} {path} returned {r.status_code}"


def test_routes_reject_forged_token(client: TestClient) -> None:
    bad = {"Authorization": "Bearer not-a-real-token"}
    assert client.get("/api/v1/contracts/", headers=bad).status_code == 401
    assert client.get("/api/v1/auth/me", headers=bad).status_code == 401


def test_health_and_studio_stay_public(client: TestClient) -> None:
    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200


def test_me_reports_real_user(client: TestClient) -> None:
    h = _guest(client)
    me = client.get("/api/v1/auth/me", headers=h).json()
    assert me["guest"] is True and me["role"] == "guest" and me["user_id"]


def test_user_cannot_see_or_change_another_users_contract(client: TestClient) -> None:
    alice, bob = _guest(client), _guest(client)
    cid = client.post("/api/v1/contracts/demo/nda", headers=alice).json()["id"]

    # Bob cannot list, read, analyse, chat with, export or delete Alice's contract
    assert cid not in [c["id"] for c in client.get("/api/v1/contracts/", headers=bob).json()]
    assert client.get(f"/api/v1/contracts/{cid}", headers=bob).status_code == 404
    assert client.get(f"/api/v1/analysis/{cid}/redlines", headers=bob).status_code == 404
    assert client.post(f"/api/v1/analysis/{cid}/trigger", headers=bob).status_code == 404
    assert (
        client.post(f"/api/v1/copilot/{cid}/chat", headers=bob, json={"message": "hi"}).status_code
        == 404
    )
    assert client.get(f"/api/v1/analysis/{cid}/export/docx", headers=bob).status_code == 404
    assert client.delete(f"/api/v1/contracts/{cid}", headers=bob).status_code == 404

    # Deal Room ignores contracts the caller does not own
    other = client.post("/api/v1/contracts/demo/msa", headers=bob).json()["id"]
    r = client.post("/api/v1/analysis/deal-room/conflicts", headers=bob, json=[cid, other])
    assert r.status_code == 404

    # MCP tools are scoped the same way
    r = client.post(
        "/mcp",
        headers={**bob, "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
              "params": {"name": "export_obligations_ics", "arguments": {"contract_id": cid}}},
    )
    body = r.json()
    assert body.get("error") or body["result"].get("isError") is True
    assert "not found" in str(body).lower()

    # Alice still has it
    assert client.get(f"/api/v1/contracts/{cid}", headers=alice).status_code == 200
    assert client.delete(f"/api/v1/contracts/{cid}", headers=alice).status_code == 200


def test_llm_config_and_audit_reset_are_admin_only(client: TestClient) -> None:
    h = _guest(client)
    r = client.post(
        "/api/v1/analysis/llm/config",
        headers=h,
        json={"provider": "ollama", "ollama_base_url": "http://attacker.example:11434"},
    )
    assert r.status_code == 403
    status_after = client.get("/api/v1/analysis/llm/config", headers=h).json()
    assert "attacker.example" not in str(status_after)
    assert client.delete("/api/v1/analysis/audit/reset", headers=h).status_code == 403


def test_llm_routes_are_rate_limited(client: TestClient) -> None:
    h = _guest(client)
    cid = client.post("/api/v1/contracts/demo/nda", headers=h).json()["id"]
    limit = llm_rate_limiter.max_calls
    codes = [
        client.post(f"/api/v1/copilot/{cid}/chat", headers=h, json={"message": "summary"}).status_code
        for _ in range(limit + 1)
    ]
    assert codes[-1] == 429
    assert all(c == 200 for c in codes[: limit - 1])


def test_upload_rejects_wrong_type_and_oversize(client: TestClient) -> None:
    h = _guest(client)
    fake_pdf = {"file": ("contract.pdf", b"MZ\x90\x00 not a pdf", "application/pdf")}
    assert client.post("/api/v1/contracts/upload", headers=h, files=fake_pdf).status_code == 415

    exe = {"file": ("tool.exe", b"MZ\x90\x00", "application/octet-stream")}
    assert client.post("/api/v1/contracts/upload", headers=h, files=exe).status_code == 415

    big = b"%PDF-1.4\n" + b"0" * (11 * 1024 * 1024)
    r = client.post("/api/v1/contracts/upload", headers=h, files={"file": ("big.pdf", big, "application/pdf")})
    assert r.status_code == 413


def test_production_refuses_default_secret() -> None:
    with pytest.raises(RuntimeError):
        Settings(ENVIRONMENT="production", SECRET_KEY=DEFAULT_SECRET_KEY).validate_security()
    with pytest.raises(RuntimeError):
        Settings(ENVIRONMENT="production", SECRET_KEY="short").validate_security()
    Settings(ENVIRONMENT="production", SECRET_KEY="x" * 40).validate_security()
    Settings(ENVIRONMENT="development").validate_security()  # local dev still works

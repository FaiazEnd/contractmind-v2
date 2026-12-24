"""Tests for the multi-page Phone Camera Document Scanner endpoint (/api/v1/contracts/scan)."""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.llm_client import LLMResult, llm_gateway
from app.main import app

# Minimal valid JPEG magic-byte payload for testing image signature checks
MINIMAL_JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"


def _guest_headers(client: TestClient) -> dict[str, str]:
    r = client.post("/api/v1/auth/guest")
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_scan_requires_auth() -> None:
    with TestClient(app) as client:
        r = client.post(
            "/api/v1/contracts/scan",
            files=[("files", ("page_1.jpg", MINIMAL_JPEG, "image/jpeg"))],
        )
        assert r.status_code == 401


def test_scan_rejects_non_image_file() -> None:
    with TestClient(app) as client:
        headers = _guest_headers(client)
        r = client.post(
            "/api/v1/contracts/scan",
            headers=headers,
            files=[("files", ("page_1.jpg", b"not actually a jpeg", "image/jpeg"))],
        )
        assert r.status_code == 415


def test_scan_rejects_too_many_pages() -> None:
    with TestClient(app) as client:
        headers = _guest_headers(client)
        files = [("files", (f"page_{i}.jpg", MINIMAL_JPEG, "image/jpeg")) for i in range(9)]
        r = client.post("/api/v1/contracts/scan", headers=headers, files=files)
        assert r.status_code == 400


def test_scan_extracts_redacts_pii_and_indexes(monkeypatch) -> None:
    async def fake_ocr(images, max_tokens=8192, timeout=35.0):
        assert len(images) == 2
        assert images[0][0] == "image/jpeg"
        return LLMResult(
            text=(
                "1. Parties\n"
                "Client SSN is 123-45-6789 and agrees to the terms herein.\n\n"
                "2. Indemnification\n"
                "Client shall indemnify Provider without limitation for all claims."
            ),
            provider="gemini",
            model="gemini-3.1-flash-lite",
            prompt_tokens=120,
            completion_tokens=45,
            total_tokens=165,
            latency_ms=420.0,
            estimated_cost_usd=0.0001,
            is_fallback=False,
            role="ocr",
        )

    monkeypatch.setattr(llm_gateway, "extract_text_from_images", fake_ocr)

    with TestClient(app) as client:
        owner_headers = _guest_headers(client)
        other_headers = _guest_headers(client)

        r = client.post(
            "/api/v1/contracts/scan",
            headers=owner_headers,
            data={"title": "Signed Vendor Agreement", "auto_analyze": "false"},
            files=[
                ("files", ("page_1.jpg", MINIMAL_JPEG, "image/jpeg")),
                ("files", ("page_2.jpg", MINIMAL_JPEG, "image/jpeg")),
            ],
        )
        assert r.status_code == 201, r.text
        body = r.json()
        cid = body["id"]
        assert body["title"] == "Signed Vendor Agreement"
        assert body["original_filename"] == "scanned_contract_2p.txt"
        assert body["status"] == "uploaded"
        assert "123-45-6789" not in body["raw_text"]
        assert "[REDACTED_SSN]" in body["raw_text"]
        assert len(body["extracted_sections"]) >= 2

        # Another workspace cannot view the scanned contract
        r_other = client.get(f"/api/v1/contracts/{cid}", headers=other_headers)
        assert r_other.status_code == 404

        # OCR call is recorded in audit telemetry
        r_audit = client.get("/api/v1/analysis/audit/summary", headers=owner_headers)
        assert r_audit.status_code == 200
        ocr_logs = [
            log for log in r_audit.json()["recent_logs"]
            if log["contract_id"] == cid and log["agent_name"] == "Document Scanner OCR"
        ]
        assert len(ocr_logs) == 1
        assert ocr_logs[0]["action"] == "ocr_scan_pages"

        # Cleanup
        r_del = client.delete(f"/api/v1/contracts/{cid}", headers=owner_headers)
        assert r_del.status_code == 200


def test_scan_returns_503_when_ocr_unavailable(monkeypatch) -> None:
    async def fake_ocr_fail(images, max_tokens=8192, timeout=35.0):
        return LLMResult(
            text="",
            provider="simulation",
            model="contractmind-legal-sim",
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            latency_ms=1.0,
            estimated_cost_usd=0.0,
            is_fallback=True,
            role="ocr",
            errors=["GEMINI_API_KEY not configured"],
        )

    monkeypatch.setattr(llm_gateway, "extract_text_from_images", fake_ocr_fail)

    with TestClient(app) as client:
        headers = _guest_headers(client)
        r = client.post(
            "/api/v1/contracts/scan",
            headers=headers,
            files=[("files", ("page_1.jpg", MINIMAL_JPEG, "image/jpeg"))],
        )
        assert r.status_code == 503
        # Verify no broken contract record was left behind
        r_list = client.get("/api/v1/contracts/", headers=headers)
        assert r_list.status_code == 200
        assert len(r_list.json()) == 0

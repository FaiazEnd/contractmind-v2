"""End-to-end integration tests covering all REST endpoints, DOCX Track Changes, Clean DOCX, ICS, Copilot, Deal Room, Playbook, and MCP."""
from __future__ import annotations

import io
import re
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.v1 import contracts
from app.main import app
from app.models.contract import Contract
from app.services.demo_analysis import load_saved_analysis, saved_analysis_provenance
from app.services.sample_contracts import SAMPLE_CONTRACTS


def test_saved_demo_analyses_are_used_without_live_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    async def unexpected_live_analysis(*args, **kwargs):
        pytest.fail("Opening a saved sample called the live analysis pipeline")

    monkeypatch.setattr(contracts, "run_contract_analysis", unexpected_live_analysis)
    with TestClient(app) as client:
        token = client.post("/api/v1/auth/guest").json()["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"

        samples = {}
        for key, spec in SAMPLE_CONTRACTS.items():
            response = client.post(f"/api/v1/contracts/demo/{key}")
            assert response.status_code == 201
            detail = response.json()
            assert detail["status"] == "completed"
            assert detail["saved_analysis_at"]
            assert detail["risk_summary"]["detection"]["ai_ran"] is True
            snapshot = load_saved_analysis(key, spec["text"])
            assert snapshot is not None
            assert all(model.startswith("gemini-") for model in snapshot.models)
            assert detail["saved_analysis_provenance"] == {
                "models": snapshot.models,
                "reviewer_edits": snapshot.reviewer_edits,
            }
            sections = {section["section_number"]: section["text"].strip() for section in detail["extracted_sections"]}
            redline_sections = [redline["section_number"] for redline in detail["redlines"]]
            assert len(redline_sections) == len(set(redline_sections))
            assert set(redline_sections) == {risk["section_number"] for risk in detail["identified_risks"]}
            for redline in detail["redlines"]:
                assert redline["original_text"] == sections[redline["section_number"]]
                references = re.findall(r"\bSections?\s+(\d+(?:\.\d+)*)", redline["suggested_text"], re.IGNORECASE)
                assert set(references) <= sections.keys()
            assert client.get(f"/api/v1/contracts/{detail['id']}").json() == detail
            samples[key] = detail

        ai_training = "AI Model Training on Proprietary Data"
        ma = samples["ma"]
        assert any("unsupported Section 6 reference" in edit for edit in ma["saved_analysis_provenance"]["reviewer_edits"])
        ma_risks = ma["identified_risks"]
        assert all(risk["category"] != ai_training for risk in ma_risks)
        assert all("train external ai/ml" not in redline["legal_rationale"].lower() for redline in ma["redlines"])
        assert all(
            entry["category"] != ai_training and "training" not in entry["argument"].lower()
            for entry in ma["debate_transcript"]
        )
        assert ma["risk_summary"]["critical"] == sum(risk["severity"] == "CRITICAL" for risk in ma_risks)
        assert ma["overall_risk_score"] == round(sum(risk["score"] for risk in ma_risks) / len(ma_risks), 1)
        assert any(risk["category"] == ai_training for risk in samples["cloud_dpa"]["identified_risks"])

        sample = samples["msa"]
        redline_id = sample["redlines"][0]["id"]
        assert client.patch(
            f"/api/v1/analysis/{sample['id']}/redlines/{redline_id}", json={"accepted": True}
        ).status_code == 200
        copy = client.post(
            "/api/v1/contracts/demo/msa", params={"playbook_name": "Cloud & GDPR Privacy Playbook"}
        ).json()
        assert copy["id"] != sample["id"]
        assert copy["playbook_name"] == "Cloud & GDPR Privacy Playbook"
        assert copy["saved_analysis_at"] == sample["saved_analysis_at"]
        assert copy["redlines"][0]["id"] != redline_id
        assert copy["redlines"][0]["accepted"] is None
        assert client.get("/api/v1/analysis/audit/summary").json()["total_runs"] == 0


def test_legacy_saved_analysis_provenance_distinguishes_corrected_copies() -> None:
    spec = SAMPLE_CONTRACTS["ma"]
    contract = Contract(original_filename=spec["filename"], saved_analysis_at="2026-12-10T21:34:55.925987+00:00")
    models = ["qwen2.5-0.5b-instruct", "qwen2.5-1.5b-instruct"]
    assert saved_analysis_provenance(contract) == {"models": models, "reviewer_edits": []}

    contract.risk_summary = {"detection": {"ai_dropped_by_review": 1}}
    provenance = saved_analysis_provenance(contract)
    assert provenance is not None
    assert provenance["models"] == models
    assert "Codex removed one unsupported AI-training finding" in provenance["reviewer_edits"][0]

    contract.saved_analysis_at = "2025-01-01T00:00:00+00:00"
    assert saved_analysis_provenance(contract) is None


def test_full_e2e_workflow() -> None:
    with TestClient(app) as client:
        # 0. Open a private guest workspace; every API call below carries its token
        r_guest = client.post("/api/v1/auth/guest")
        assert r_guest.status_code == 200
        client.headers["Authorization"] = f"Bearer {r_guest.json()['access_token']}"

        # 1. Health & UI Studio
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "healthy"

        r_ui = client.get("/")
        assert r_ui.status_code == 200
        assert "ContractMind" in r_ui.text

        # 2. Load two benchmark deals (MSA + Cloud DPA)
        r_msa = client.post("/api/v1/contracts/demo/msa")
        assert r_msa.status_code == 201
        msa = r_msa.json()
        msa_id = msa["id"]
        assert msa["status"] == "completed"
        assert len(msa["redlines"]) >= 3

        r_dpa = client.post("/api/v1/contracts/demo/cloud_dpa")
        assert r_dpa.status_code == 201
        dpa = r_dpa.json()
        dpa_id = dpa["id"]

        # 3. Filter redlines by severity
        r_crit = client.get(f"/api/v1/analysis/{msa_id}/redlines?risk_severity=CRITICAL")
        assert r_crit.status_code == 200
        assert r_crit.json()["filtered_count"] >= 1

        # 4. Accept first redline, reject second if present
        first_rl_id = msa["redlines"][0]["id"]
        r_accept = client.patch(
            f"/api/v1/analysis/{msa_id}/redlines/{first_rl_id}",
            json={"accepted": True},
        )
        assert r_accept.status_code == 200
        assert r_accept.json()["redline"]["accepted"] is True

        if len(msa["redlines"]) > 1:
            second_rl_id = msa["redlines"][1]["id"]
            r_reject = client.patch(
                f"/api/v1/analysis/{msa_id}/redlines/{second_rl_id}",
                json={"accepted": False},
            )
            assert r_reject.status_code == 200
            assert r_reject.json()["redline"]["accepted"] is False

        # 5. AI Prompt Rewriting on first redline (resets to pending)
        r_regen = client.post(
            f"/api/v1/analysis/{msa_id}/redlines/{first_rl_id}/regenerate",
            json={"custom_prompt": "Cap indemnity at 2x fees and require 30-day cure"},
        )
        assert r_regen.status_code == 200
        regen_rl = r_regen.json()["redline"]
        assert regen_rl["accepted"] is None
        assert "2x" in regen_rl["suggested_text"] or "capped" in regen_rl["suggested_text"].lower()

        # Re-accept for Clean DOCX export verification
        client.patch(
            f"/api/v1/analysis/{msa_id}/redlines/{first_rl_id}",
            json={"accepted": True},
        )

        # 6. Export Track Changes DOCX & verify OpenXML <w:del> and <w:ins>
        r_docx = client.get(f"/api/v1/analysis/{msa_id}/export/docx")
        assert r_docx.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_docx.content)) as zf:
            doc_xml = zf.read("word/document.xml").decode("utf-8")
            assert "w:del" in doc_xml
            assert "w:ins" in doc_xml
            assert "ContractMind Legal AI" in doc_xml

        # 7. Export Clean DOCX & verify zero <w:del> / <w:ins>
        r_clean = client.get(f"/api/v1/analysis/{msa_id}/export/clean")
        assert r_clean.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_clean.content)) as zf:
            clean_xml = zf.read("word/document.xml").decode("utf-8")
            assert "<w:del " not in clean_xml
            assert "<w:ins " not in clean_xml

        # 8. Export RFC 5545 .ics calendar
        r_ics = client.get(f"/api/v1/analysis/{msa_id}/export/calendar")
        assert r_ics.status_code == 200
        assert "BEGIN:VCALENDAR" in r_ics.text
        assert "BEGIN:VEVENT" in r_ics.text
        assert "STATUS:CONFIRMED" in r_ics.text

        # 9. Playbook Compliance Check
        r_pb = client.get(f"/api/v1/analysis/{msa_id}/compliance/playbook")
        assert r_pb.status_code == 200
        pb_data = r_pb.json()
        assert 0.0 <= pb_data["adherence_score"] <= 100.0
        assert pb_data["total_rules"] >= 4

        # 10. Grounded Legal AI Copilot
        r_cop = client.post(
            f"/api/v1/copilot/{msa_id}/chat",
            json={"message": "Generate a CFO Risk Summary"},
        )
        assert r_cop.status_code == 200
        cop = r_cop.json()
        assert cop["citations"]
        assert len(cop["precedents"]) >= 1

        # 11. Deal Room Cross-Contract Conflict Analyzer
        r_dr = client.post(
            "/api/v1/analysis/deal-room/conflicts",
            json=[msa_id, dpa_id],
        )
        assert r_dr.status_code == 200
        dr = r_dr.json()
        assert dr["conflict_count"] >= 2
        assert 0.0 <= dr["deal_alignment_score"] <= 100.0

        # 12. MCP server (official MCP SDK, Streamable HTTP)
        mcp_headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"}
        r_mcp_list = client.post(
            "/mcp", headers=mcp_headers,
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert r_mcp_list.status_code == 200
        assert len(r_mcp_list.json()["result"]["tools"]) == 10

        r_mcp_call = client.post(
            "/mcp", headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "query_legal_precedents",
                    "arguments": {"query": "indemnification cap", "n_results": 2},
                },
            },
        )
        assert r_mcp_call.status_code == 200
        call = r_mcp_call.json()["result"]
        assert not call.get("isError")
        assert len(call["structuredContent"]["result"]) == 2

        # 13. Uploaded copies of sample text still run the live pipeline.
        r_upload = client.post(
            "/api/v1/contracts/upload",
            files={"file": ("msa.txt", SAMPLE_CONTRACTS["msa"]["text"], "text/plain")},
        )
        assert r_upload.status_code == 201
        uploaded = r_upload.json()
        assert uploaded["status"] == "completed"
        assert uploaded["saved_analysis_at"] is None
        assert uploaded["saved_analysis_provenance"] is None

        # 14. Audit Summary & Cleanup
        r_audit = client.get("/api/v1/analysis/audit/summary")
        assert r_audit.status_code == 200
        upload_logs = [log for log in r_audit.json()["recent_logs"] if log["contract_id"] == uploaded["id"]]
        assert len(upload_logs) >= 4

        r_trigger = client.post(f"/api/v1/analysis/{msa_id}/trigger")
        assert r_trigger.status_code == 200
        refreshed = client.get(f"/api/v1/contracts/{msa_id}").json()
        assert refreshed["saved_analysis_at"] is None
        assert refreshed["saved_analysis_provenance"] is None

        assert client.delete(f"/api/v1/contracts/{msa_id}").status_code == 200
        assert client.delete(f"/api/v1/contracts/{dpa_id}").status_code == 200
        assert client.delete(f"/api/v1/contracts/{uploaded['id']}").status_code == 200

"""Tests for LLM risk classification: evidence guardrail, verifier and rule baseline.
The LLM is replaced by a scripted fake so tests run offline and deterministically."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents import clause_classifier  # noqa: E402
from app.agents.llm_client import LLMResult, parse_json_loose  # noqa: E402
from app.agents.nodes import auditor_agent  # noqa: E402
from app.agents.nodes.auditor_agent import RISK_RULES, auditor_node  # noqa: E402

TAXONOMY = [{"category": r["category"], "definition": r["legal_rationale"]} for r in RISK_RULES]

SECTIONS = [
    {"section_number": "1", "title": "Indemnity",
     "text": "Customer shall indemnify and hold harmless Vendor from all claims whatsoever arising from use of the Services."},
    {"section_number": "2", "title": "Data Use",
     "text": "Vendor may reuse Customer Content to improve the accuracy of its predictive algorithms for all of its other clients."},
    {"section_number": "3", "title": "Audit",
     "text": "Vendor may audit Customer's books, systems and premises at any time without notice and as often as it wishes."},
    {"section_number": "4", "title": "Fees",
     "text": "Customer shall pay invoices within thirty days."},
]


def _res(model: str, fallback: bool = False) -> LLMResult:
    return LLMResult(text="{}", provider="fake", model=model, prompt_tokens=10, completion_tokens=5,
                     total_tokens=15, latency_ms=1.0, estimated_cost_usd=0.0, is_fallback=fallback)


def test_guardrail_rejects_invented_quotes_unknown_sections_and_categories() -> None:
    raw = {"findings": [
        {"category": "AI Model Training on Proprietary Data", "section_number": "2",
         "quote": "Vendor may reuse Customer Content to improve the accuracy", "explanation": "x"},
        {"category": "Unlimited Audit Rights", "section_number": "3",
         "quote": "Vendor may inspect Customer's servers daily", "explanation": "invented"},
        {"category": "Made Up Category", "section_number": "1", "quote": "Customer shall indemnify and hold harmless"},
        {"category": "Unlimited Audit Rights", "section_number": "99", "quote": "Vendor may audit Customer's books, systems and premises"},
        {"category": "Uncapped Indemnification", "section_number": "4", "quote": "Customer shall indemnify Vendor for every loss ever"},
        {"category": "Unlimited Audit Rights", "section_number": "3", "quote": "short"},
    ]}
    accepted, rejected = clause_classifier.validate_findings(raw, SECTIONS, TAXONOMY)
    # real quote with a wrong section number is re-anchored to the section that contains it
    assert [(a["section_number"], a["section_corrected"]) for a in accepted] == [("2", False), ("3", True)]
    reasons = sorted(r["rejected_because"] for r in rejected)
    assert reasons == ["quote not found in contract", "quote not found in contract", "quote too short", "unknown category"]


def test_parse_json_loose_handles_fences_and_prose() -> None:
    assert parse_json_loose('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_loose('Here you go: {"findings": []} thanks') == {"findings": []}
    assert parse_json_loose("not json") is None


def test_auditor_merges_rules_ai_and_verifier(monkeypatch) -> None:
    calls = []

    async def fake_generate_json(prompt, system_prompt="", role="reasoning", **kw):
        calls.append(role)
        if role == "reasoning":
            return {"findings": [
                # also caught by the regex rule -> confirmed
                {"category": "Uncapped Indemnification", "section_number": "1",
                 "quote": "Customer shall indemnify and hold harmless Vendor from all claims whatsoever",
                 "explanation": "uncapped"},
                # AI-only, verifier says yes -> kept as verified
                {"category": "AI Model Training on Proprietary Data", "section_number": "2",
                 "quote": "reuse Customer Content to improve the accuracy of its predictive algorithms", "explanation": "training"},
                # AI-only, verifier says no -> dropped
                {"category": "Liquidated Damages Penalty Trap", "section_number": "4",
                 "quote": "Customer shall pay invoices within thirty days", "explanation": "wrong"},
                # invented quote -> guardrail rejects
                {"category": "Unlimited Audit Rights", "section_number": "3",
                 "quote": "Vendor may seize Customer's laptops", "explanation": "invented"},
            ]}, _res("fake-reasoner")
        return {"results": [{"id": 0, "supported": True, "reason": "trains on customer data"},
                            {"id": 1, "supported": False, "reason": "ordinary payment term"}]}, _res("fake-verifier")

    monkeypatch.setattr(clause_classifier.llm_gateway, "generate_json", fake_generate_json)
    final = asyncio.run(auditor_node({"title": "T", "sections": SECTIONS, "playbook_name": "P",
                                      "debate_transcript": [], "audit_logs": []}))
    by_cat = {r["category"]: r for r in final["identified_risks"]}

    assert by_cat["Uncapped Indemnification"]["detected_by"] == ["rules", "ai"]
    assert by_cat["AI Model Training on Proprietary Data"]["detected_by"] == ["ai"]
    assert by_cat["AI Model Training on Proprietary Data"]["verification"]["model"] == "fake-verifier"
    assert "Liquidated Damages Penalty Trap" not in by_cat
    assert all(r["evidence_quote"] for r in final["identified_risks"])

    stats = final["detection_stats"]
    assert stats["ai_rejected_by_guardrail"] == 1 and stats["ai_dropped_by_verifier"] == 1
    assert calls == ["reasoning", "verifier"]
    models = {log["model_name"] for log in final["audit_logs"]}
    assert {"fake-reasoner", "fake-verifier"} <= models


def test_auditor_falls_back_to_rules_when_no_model(monkeypatch) -> None:
    async def no_model(prompt, system_prompt="", role="reasoning", **kw):
        r = _res("contractmind-legal-sim", fallback=True)
        r.errors = ["gemini:x HTTP 429"]
        return None, r

    monkeypatch.setattr(clause_classifier.llm_gateway, "generate_json", no_model)
    final = asyncio.run(auditor_node({"title": "T", "sections": SECTIONS, "playbook_name": "P",
                                      "debate_transcript": [], "audit_logs": []}))
    assert final["identified_risks"], "regex baseline still reports risks"
    assert all(r["detected_by"] == ["rules"] for r in final["identified_risks"])
    assert final["detection_stats"]["ai_ran"] is False
    assert "HTTP 429" in final["detection_stats"]["llm_errors"][0]
    assert not any(log["action"] in ("risk_classification", "risk_verification") for log in final["audit_logs"])

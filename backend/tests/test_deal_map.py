"""Deal Map tests: fact extraction guardrail, graph edges with evidence, effective
terms resolved by the deal's own precedence clauses, cascade simulation and API."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.security import llm_rate_limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.services import deal_graph  # noqa: E402
from app.services.pdf_processor import process_raw_text  # noqa: E402
from app.services.sample_deal import DEAL_DOCUMENTS  # noqa: E402

TYPES = [d["doc_type"] for d in DEAL_DOCUMENTS]


def _docs():
    docs = []
    for d in DEAL_DOCUMENTS:
        doc = {"id": d["key"], "doc_type": d["doc_type"], "title": d["title"], "text": d["text"],
               "sections": process_raw_text(d["text"])["sections"]}
        doc["facts"] = deal_graph.extract_facts_rules(doc, TYPES)
        docs.append(doc)
    return docs


def _cites(row):
    return {f"{c['doc_type']}§{c['section']}" for c in row["governed_by"]}


def test_effective_liability_is_layered_by_the_deals_own_clauses() -> None:
    terms = {t["topic"]: t for t in deal_graph.effective_terms(_docs())}
    rows = {r["scope"]: r for r in terms["Limitation of liability"]["rows"]}
    assert rows["General claims"]["value"] == "1x fees" and _cites(rows["General claims"]) == {"MSA§3"}
    assert rows["Data migration"]["value"] == "2x fees" and _cites(rows["Data migration"]) == {"SOW§3"}
    # allowed because the SOW names MSA §3 and the MSA lets a SOW override a named section
    assert {"SOW§3", "MSA§1"} <= {f"{c['doc_type']}§{c['section']}" for c in rows["Data migration"]["because"]}
    assert rows["Personal data breaches"]["value"] == "unlimited"
    assert {f"{c['doc_type']}§{c['section']}" for c in rows["Personal data breaches"]["because"]} == {"MSA§1"}


def test_unresolvable_conflict_is_flagged_not_guessed() -> None:
    terms = {t["topic"]: t for t in deal_graph.effective_terms(_docs())}
    law = terms["Governing law"]
    assert law["status"] == "conflict"
    assert "review" in law["rows"][-1]["note"].lower()
    pay = terms["Payment terms"]
    assert pay["status"] == "resolved" and all(r["value"] == "30 days" for r in pay["rows"])


def test_every_edge_has_quoted_evidence_found_in_the_documents() -> None:
    docs = _docs()
    graph = deal_graph.build_graph(docs)
    texts = {d["id"]: deal_graph._norm(d["text"]) for d in docs}
    kinds = {e["kind"] for e in graph["edges"]}
    assert {"precedence", "override", "supersedes", "triggers", "conflict", "references"} <= kinds
    for e in graph["edges"]:
        assert e["evidence"], e
        for c in e["evidence"]:
            assert deal_graph._norm(c["quote"]) in texts[c["document_id"]]


def test_terminating_the_msa_cascades_with_dated_cited_steps() -> None:
    sim = deal_graph.simulate(_docs(), "terminate_convenience", "MSA", date(2026, 12, 15))
    by_title = {s["title"]: s for s in sim["steps"]}
    assert by_title["MSA terminates"]["date"] == "2027-03-15"  # 90 days' notice
    assert by_title["SOW terminates automatically"]["date"] == "2027-03-15"
    deletion = next(s for s in sim["steps"] if "delete" in s["title"].lower())
    assert deletion["date"] == "2027-04-14" and deletion["citation"]["doc_type"] == "DPA"
    conf = next(s for s in sim["steps"] if s["title"].startswith("Confidentiality"))
    assert conf["date"] == "2032-03-15"
    assert all(s["citation"] and s["citation"]["quote"] for s in sim["steps"])
    ics = deal_graph.cascade_ics(sim, "Deal")
    assert ics.count("BEGIN:VEVENT") == len(sim["steps"]) and "DTSTART;VALUE=DATE:20270414" in ics


def test_ai_fact_guardrail_rejects_invented_quotes() -> None:
    doc = _docs()[2]  # DPA
    raw = {"facts": [
        {"type": "notification_duty", "section": "9", "value": {"event": "personal data breach", "hours": 48},
         "quote": "Processor shall notify Controller of any personal data breach without undue delay"},
        {"type": "notification_duty", "section": "2", "value": {"event": "personal data breach", "hours": 24},
         "quote": "Processor shall notify Controller within twenty-four hours"},
        {"type": "made_up", "section": "2", "value": {}, "quote": "Processor shall notify Controller"},
    ]}
    ok, rejected = deal_graph._validate_facts(raw, doc)
    assert len(ok) == 1 and ok[0]["section"] == "2" and ok[0]["source"] == "ai"  # re-anchored from §9
    assert rejected == 2


@pytest.fixture()
def client():
    llm_rate_limiter.reset()
    with TestClient(app) as c:
        yield c


def _guest(client):
    return {"Authorization": f"Bearer {client.post('/api/v1/auth/guest').json()['access_token']}"}


def test_deal_map_api_demo_simulate_ics_and_ownership(client) -> None:
    h = _guest(client)
    assert client.post("/api/v1/deals/demo").status_code == 401
    r = client.post("/api/v1/deals/demo", headers=h)
    assert r.status_code == 201
    deal = r.json()
    assert len(deal["documents"]) == 4 and deal["graph"]["edges"] and deal["effective_terms"]
    assert all("method" in d["extraction"] for d in deal["documents"])

    sim = client.post(f"/api/v1/deals/{deal['id']}/simulate", headers=h,
                      json={"event": "data_breach", "document_type": "MSA", "start_date": "2026-12-15"}).json()
    assert any("48 hours" in s["detail"] for s in sim["steps"])
    ics = client.get(f"/api/v1/deals/{deal['id']}/simulate.ics?event=terminate_convenience&start_date=2026-12-15", headers=h)
    assert ics.status_code == 200 and "BEGIN:VCALENDAR" in ics.text

    other = _guest(client)
    assert client.get(f"/api/v1/deals/{deal['id']}", headers=other).status_code == 404
    assert client.post(f"/api/v1/deals/{deal['id']}/simulate", headers=other,
                       json={"event": "data_breach"}).status_code == 404
    # the four documents are ordinary contracts in the owner's workspace
    owned = {c["id"] for c in client.get("/api/v1/contracts/", headers=h).json()}
    assert set(deal["contract_ids"]) <= owned

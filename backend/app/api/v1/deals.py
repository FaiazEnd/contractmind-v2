"""Deal Map API: build a cited knowledge graph across a deal's documents, show the
effective terms, and simulate what happens after an event."""
from __future__ import annotations

import json
import uuid
from datetime import date
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user, llm_rate_limiter
from app.database import get_db
from app.models.contract import Contract
from app.models.deal import DealMap
from app.models.user import User
from app.services import deal_graph
from app.services.pdf_processor import process_raw_text
from app.services.rag_engine import rag_engine
from app.services.sample_deal import DEAL_DOCUMENTS, DEAL_TITLE

router = APIRouter(prefix="/deals", tags=["deal-map"])

DEMO_FACTS_PATH = Path(__file__).resolve().parents[2] / "app" / "data" / "demo_deal_facts.json"


class DealCreate(BaseModel):
    title: str = Field(default="Deal Map", max_length=255)
    contract_ids: list[str] = Field(min_length=2, max_length=8)


class SimulateRequest(BaseModel):
    event: str
    document_type: str = "MSA"
    start_date: Optional[date] = None


def _doc_payload(c: Contract, doc_type: str | None = None) -> dict[str, Any]:
    return {
        "id": c.id,
        "doc_type": doc_type or deal_graph.detect_doc_type(c.title, c.raw_text or ""),
        "title": c.title,
        "text": c.raw_text or "",
        "sections": c.extracted_sections or [],
    }


async def _build(
    db: AsyncSession, user: User, title: str, docs: list[dict[str, Any]], mode: str,
    cached: dict[str, Any] | None = None,
) -> DealMap:
    """mode: "ai" (live model extraction), "rules", or "cached" (stored AI extraction)."""
    types = [d["doc_type"] for d in docs]
    for d in docs:
        if mode == "cached" and cached and d.get("key") in cached.get("documents", {}):
            entry = cached["documents"][d["key"]]
            d["facts"] = entry["facts"]
            d["extraction"] = {**cached.get("meta", {}), "method": f"saved AI extraction ({cached['meta'].get('model')}, {cached['meta'].get('generated')})"}
        elif mode == "ai":
            d["facts"], d["extraction"] = await deal_graph.extract_facts(d, types)
        else:
            d["facts"] = deal_graph.extract_facts_rules(d, types)
            d["extraction"] = {"method": "rules"}
            continue
        # Cross-references ("this SOW is issued under the MSA") are found by a simple text
        # check and added to model-extracted facts if the model did not list them.
        have = {(f["type"], f["value"].get("target_doc")) for f in d["facts"]}
        d["facts"] += [f for f in deal_graph.extract_facts_rules(d, types)
                       if f["type"] == "references" and (f["type"], f["value"].get("target_doc")) not in have]
    graph = deal_graph.build_graph(docs)
    terms = deal_graph.effective_terms(docs)
    deal = DealMap(
        owner_id=user.id,
        title=title,
        contract_ids=[d["id"] for d in docs],
        documents=[
            {
                "id": d["id"], "doc_type": d["doc_type"], "title": d["title"],
                "sections": [{"section_number": str(s.get("section_number")), "title": s.get("title", "")} for s in d["sections"]],
                "facts": d["facts"], "extraction": d["extraction"],
            }
            for d in docs
        ],
        graph=graph,
        effective_terms=terms,
    )
    db.add(deal)
    await db.commit()
    await db.refresh(deal)
    return deal


def _out(deal: DealMap) -> dict[str, Any]:
    return {
        "id": deal.id, "title": deal.title, "contract_ids": deal.contract_ids,
        "documents": deal.documents, "graph": deal.graph, "effective_terms": deal.effective_terms,
        "events": deal_graph.EVENTS,
        "created_at": deal.created_at.isoformat() if deal.created_at else None,
    }


async def _owned_deal(db: AsyncSession, deal_id: str, user: User) -> DealMap:
    res = await db.execute(select(DealMap).where(DealMap.id == deal_id, DealMap.owner_id == user.id))
    deal = res.scalars().first()
    if not deal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deal map not found")
    return deal


@router.post("/demo", status_code=status.HTTP_201_CREATED)
async def create_demo_deal(
    mode: str = Query("cached", pattern="^(cached|ai|rules)$"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Load the four-document sample deal into the caller's workspace and map it.

    mode=cached uses an AI extraction saved in the repo (instant, labelled with the model
    and date that produced it); mode=ai re-runs the extraction live; mode=rules uses the
    rule-based extractor only.
    """
    if mode == "ai":
        llm_rate_limiter.check(user.id)
    cached = json.loads(DEMO_FACTS_PATH.read_text()) if DEMO_FACTS_PATH.exists() else None
    if mode == "cached" and not cached:
        mode = "rules"
    docs = []
    for spec in DEAL_DOCUMENTS:
        parsed = process_raw_text(spec["text"])
        c = Contract(
            id=str(uuid.uuid4()), owner_id=user.id, title=spec["title"], original_filename=spec["filename"],
            file_path="", status="uploaded", raw_text=parsed["raw_text"], extracted_sections=parsed["sections"],
            playbook_name="Standard Corporate Playbook",
        )
        db.add(c)
        await db.commit()
        await rag_engine.index_contract(db, c.id, parsed["sections"])
        docs.append({**_doc_payload(c, spec["doc_type"]), "key": spec["key"]})
    deal = await _build(db, user, DEAL_TITLE, docs, mode, cached)
    return _out(deal)


@router.post("", status_code=status.HTTP_201_CREATED)
@router.post("/", status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_deal(
    payload: DealCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Map a set of the caller's own contracts with live AI extraction."""
    llm_rate_limiter.check(user.id)
    res = await db.execute(
        select(Contract).where(Contract.id.in_(payload.contract_ids), Contract.owner_id == user.id)
    )
    contracts = list(res.scalars().all())
    if len(contracts) < 2:
        raise HTTPException(status_code=404, detail="Provide at least 2 of your contracts")
    docs = [_doc_payload(c) for c in contracts]
    deal = await _build(db, user, payload.title, docs, "ai")
    return _out(deal)


@router.get("")
@router.get("/", include_in_schema=False)
async def list_deals(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    res = await db.execute(select(DealMap).where(DealMap.owner_id == user.id).order_by(DealMap.created_at.desc()))
    return [{"id": d.id, "title": d.title, "documents": len(d.documents), "created_at": d.created_at.isoformat() if d.created_at else None}
            for d in res.scalars().all()]


@router.get("/{deal_id}")
async def get_deal(deal_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, Any]:
    return _out(await _owned_deal(db, deal_id, user))


def _docs_for_sim(deal: DealMap) -> list[dict[str, Any]]:
    return [{**d, "text": ""} for d in deal.documents]


@router.post("/{deal_id}/simulate")
async def simulate_event(
    deal_id: str, payload: SimulateRequest,
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict[str, Any]:
    deal = await _owned_deal(db, deal_id, user)
    if payload.event not in deal_graph.EVENTS:
        raise HTTPException(status_code=422, detail=f"event must be one of {list(deal_graph.EVENTS)}")
    return deal_graph.simulate(_docs_for_sim(deal), payload.event, payload.document_type,
                               payload.start_date or date.today())


@router.get("/{deal_id}/simulate.ics")
async def simulate_ics(
    deal_id: str, event: str, document_type: str = "MSA", start_date: Optional[date] = None,
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> Response:
    deal = await _owned_deal(db, deal_id, user)
    if event not in deal_graph.EVENTS:
        raise HTTPException(status_code=422, detail="unknown event")
    sim = deal_graph.simulate(_docs_for_sim(deal), event, document_type, start_date or date.today())
    return Response(
        content=deal_graph.cascade_ics(sim, deal.title), media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="deal_cascade_{event}.ics"'},
    )

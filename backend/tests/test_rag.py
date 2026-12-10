"""Tests for semantic chunking, the CUAD precedent corpus, hybrid retrieval and
persisted contract indexes."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import AsyncSessionLocal, init_db  # noqa: E402
from app.models.contract import Contract  # noqa: E402
from app.services.lexical import BM25, tokenize  # noqa: E402
from app.services.rag_engine import RAGEngine, chunk_section_text, split_sentences  # noqa: E402


def test_cuad_corpus_is_real_and_attributed() -> None:
    engine = RAGEngine()
    count = engine.index_knowledge_base()
    assert count > 7000
    info = engine.corpus_info
    assert info["dataset"] == "CUAD v1" and info["license"] == "CC BY 4.0"
    assert len({r["category"] for r in engine._corpus}) == 36
    assert all(r["source_contract"] and r["source"].startswith("CUAD") for r in engine._corpus)
    assert engine._corpus_vecs is not None and engine._corpus_vecs.shape == (count, 256)


def test_precedent_search_returns_matching_category() -> None:
    engine = RAGEngine()
    hits = engine.query_knowledge_base("cap on liability limited to fees paid", n_results=5)
    assert len(hits) == 5
    assert hits[0]["category"] in {"Cap On Liability", "Uncapped Liability"}
    assert hits[0]["license"] == "CC BY 4.0" and hits[0]["source_contract"]
    hits = engine.query_knowledge_base("exclusive governing law of the State of Delaware", n_results=3)
    assert hits[0]["category"] == "Governing Law"


def test_bm25_ignores_stopwords_and_stems() -> None:
    assert "the" not in tokenize("the Indemnification obligations")
    assert tokenize("terminating terminated")[0] == tokenize("terminating terminated")[1]
    scores = BM25(["the party shall pay fees", "termination for convenience on notice"]).scores(
        "terminated for convenience"
    )
    assert scores[1] > scores[0]


def test_sentence_split_and_semantic_chunking() -> None:
    assert len(split_sentences("Party A pays. Party B delivers; Notice applies.")) == 3
    body = (
        "Each party's total liability shall not exceed the fees paid in the prior twelve months. "
        "Neither party is liable for indirect or consequential damages. "
        "SSN 123-45-6789 is redacted. "
    ) * 12
    chunks = chunk_section_text("4.2", "Limitation of Liability", body)
    assert len(chunks) >= 2
    for ch in chunks:
        assert ch["text"].startswith("[Section 4.2: Limitation of Liability] ")
        assert len(ch["text"]) <= 900 + 60
        assert "123-45-6789" not in ch["text"]
        assert "[REDACTED_SSN]" in ch["text"]


def test_contract_index_is_persisted_queried_and_purged() -> None:
    async def run() -> None:
        await init_db()
        engine = RAGEngine()
        async with AsyncSessionLocal() as db:
            c = Contract(title="RAG test", original_filename="t.txt", file_path="", raw_text="x",
                         extracted_sections=[], status="uploaded")
            db.add(c)
            await db.commit()
            sections = [
                {"section_number": "3", "title": "AI Data Rights",
                 "text": "Provider shall not train machine learning models on Customer Data."},
                {"section_number": "7", "title": "Fees",
                 "text": "Customer shall pay all invoices within thirty days of receipt."},
            ]
            assert await engine.index_contract(db, c.id, sections) == 2

        # A fresh engine and session (as on another server instance) sees the same index
        async with AsyncSessionLocal() as db:
            other = RAGEngine()
            hits = await other.query_similar(db, c.id, "using customer data to train AI models", 2)
            assert hits[0]["section_number"] == "3"
            assert hits[0]["dense"] is not None
            assert await other.delete_contract_index(db, c.id) is True
            assert await other.query_similar(db, c.id, "training", 2) == []
            await db.delete(await db.get(Contract, c.id))
            await db.commit()

    asyncio.run(run())

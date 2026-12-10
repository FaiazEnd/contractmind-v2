"""Retrieval engine: section-aware chunking, BM25 + dense vectors, weighted rank fusion.

Two indexes:

1. Contract index (per uploaded contract). Each section is split into sentences and
   packed into chunks of up to 900 characters; chunks never cut a sentence or cross a
   section boundary, and keep a "[Section N: Title]" prefix. Chunks and their
   embeddings are stored in the database (a pgvector column on PostgreSQL), so every
   server instance shares the same index and it survives restarts.

2. Precedent corpus: 7,393 real clauses from 382 commercial contracts filed on SEC
   EDGAR, labelled by the Atticus Project (CUAD v1, CC BY 4.0). Built offline by
   scripts/build_cuad_corpus.py with precomputed embeddings; loaded read-only.

Queries are ranked by BM25 (exact legal terms) and, when its weight is above 0, by
dense similarity; the rankings are fused with weighted Reciprocal Rank Fusion. With
the bundled local embedding model, dense ranking did not help on CUAD (dev and test
splits), so both weights are 0 and ranking is BM25. Embeddings are still stored so a
stronger model can be measured and enabled by weight. See docs/RETRIEVAL_BENCHMARK.md.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import Float, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services.embeddings import EMBEDDING_MODEL, embed_query, embed_texts, embeddings_available
from app.services.lexical import BM25, reciprocal_rank_fusion
from app.services.pdf_processor import redact_pii

logger = logging.getLogger(__name__)

CORPUS_PATH = Path(__file__).resolve().parent.parent / "data" / "cuad_precedents.json"
CORPUS_EMB_PATH = CORPUS_PATH.with_name("cuad_precedents_emb.npy")

MAX_CHUNK_CHARS = 900
MIN_CHUNK_CHARS = 200
TOPIC_SHIFT_THRESHOLD = 0.35  # cosine similarity between neighbouring sentences
SENTENCE_RE = re.compile(r"(?<=[.;:!?])\s+(?=[A-Z(\"'])|\n{2,}")


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in SENTENCE_RE.split(text or "")]
    out: list[str] = []
    for p in parts:
        if not p:
            continue
        # Very long "sentences" (lists, run-on clauses) are cut at word boundaries.
        while len(p) > MAX_CHUNK_CHARS:
            cut = p.rfind(" ", 0, MAX_CHUNK_CHARS)
            cut = cut if cut > MAX_CHUNK_CHARS // 2 else MAX_CHUNK_CHARS
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            out.append(p)
    return out


def chunk_section_text(
    section_number: str, title: str, text: str, use_embeddings: bool | None = None
) -> list[dict[str, Any]]:
    """Sentence-aware chunking inside one section.

    A chunk grows sentence by sentence and is closed before it passes MAX_CHUNK_CHARS,
    so clauses are not cut mid-sentence and chunks never cross a section boundary.
    Optionally (RAG_EMBEDDING_BOUNDARIES) a chunk also closes at a topic shift, where
    neighbouring sentences' embeddings are dissimilar.
    """
    if use_embeddings is None:
        use_embeddings = settings.RAG_EMBEDDING_BOUNDARIES
    clean_text = redact_pii(text or "").strip()
    if not clean_text:
        return []
    sentences = split_sentences(clean_text)
    if not sentences:
        return []

    sims: list[float] = []
    if use_embeddings and len(sentences) > 1 and embeddings_available():
        vecs = embed_texts(sentences)
        sims = [float(vecs[i] @ vecs[i + 1]) for i in range(len(vecs) - 1)]

    groups: list[list[str]] = [[sentences[0]]]
    for i, sent in enumerate(sentences[1:]):
        current = groups[-1]
        size = sum(len(s) + 1 for s in current)
        topic_shift = bool(sims) and sims[i] < TOPIC_SHIFT_THRESHOLD and size >= MIN_CHUNK_CHARS
        if size + len(sent) > MAX_CHUNK_CHARS or topic_shift:
            groups.append([sent])
        else:
            current.append(sent)

    prefix = f"[Section {section_number}: {title}]"
    return [
        {
            "chunk_index": idx,
            "section_number": str(section_number),
            "title": title,
            "text": f"{prefix} {' '.join(g)}",
        }
        for idx, g in enumerate(groups)
    ]


def _hybrid_rank(
    query: str, texts: list[str], vectors: np.ndarray | None, k: int, dense_weight: float
) -> list[tuple[int, float, float, float]]:
    """Return (index, fused_score, bm25_score, dense_score) for the top k texts."""
    if not texts:
        return []
    bm25_scores = BM25(texts).scores(query)
    lexical_rank = [i for i in np.argsort(bm25_scores)[::-1] if bm25_scores[i] > 0]

    dense_scores = np.zeros(len(texts), dtype=np.float32)
    rankings, weights = [lexical_rank], [1.0]
    if dense_weight > 0 and vectors is not None and len(vectors) and embeddings_available():
        dense_scores = vectors @ embed_query(query)
        rankings.append(list(np.argsort(dense_scores)[::-1]))
        weights.append(dense_weight)
    if not lexical_rank and len(rankings) == 1:
        rankings = [list(range(len(texts)))]  # no keyword overlap: keep document order

    fused = reciprocal_rank_fusion(rankings, weights)
    top = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:k]
    return [(i, s, float(bm25_scores[i]), float(dense_scores[i])) for i, s in top]


class RAGEngine:
    def __init__(self) -> None:
        self._corpus: list[dict[str, Any]] = []
        self._corpus_vecs: np.ndarray | None = None
        self._corpus_bm25: BM25 | None = None
        self._corpus_meta: dict[str, Any] = {}

    @property
    def backend_name(self) -> str:
        store = "postgres-pgvector" if settings.IS_POSTGRES else "sqlite"
        dense = EMBEDDING_MODEL if embeddings_available() else "unavailable"
        return (
            f"BM25 + dense ({dense}) weighted RRF on {store}; dense weight "
            f"contract={settings.RAG_DENSE_WEIGHT_CONTRACT}, precedents={settings.RAG_DENSE_WEIGHT_PRECEDENTS}"
        )

    # ---- Contract index ------------------------------------------------------------
    async def index_contract(
        self, db: AsyncSession, contract_id: str, sections: list[dict[str, Any]]
    ) -> int:
        """(Re)build and persist the chunk index for one contract."""
        chunks: list[dict[str, Any]] = []
        for sec in sections or []:
            chunks.extend(
                chunk_section_text(
                    str(sec.get("section_number", "1")),
                    str(sec.get("title", "Clause")),
                    str(sec.get("text", "")),
                )
            )
        from app.models.chunk import ContractChunk

        await db.execute(delete(ContractChunk).where(ContractChunk.contract_id == contract_id))
        vecs = embed_texts([c["text"] for c in chunks]) if chunks and embeddings_available() else None
        for i, c in enumerate(chunks):
            db.add(
                ContractChunk(
                    contract_id=contract_id,
                    chunk_index=i,
                    section_number=c["section_number"][:32],
                    title=c["title"][:255],
                    text=c["text"],
                    embedding=vecs[i].tolist() if vecs is not None else None,
                )
            )
        await db.commit()
        return len(chunks)

    async def has_index(self, db: AsyncSession, contract_id: str) -> bool:
        from app.models.chunk import ContractChunk

        res = await db.execute(
            select(ContractChunk.id).where(ContractChunk.contract_id == contract_id).limit(1)
        )
        return res.first() is not None

    async def query_similar(
        self, db: AsyncSession, contract_id: str, query: str, n_results: int = 4
    ) -> list[dict[str, Any]]:
        """Hybrid search over one contract's chunks."""
        from app.models.chunk import ContractChunk

        res = await db.execute(
            select(ContractChunk)
            .where(ContractChunk.contract_id == contract_id)
            .order_by(ContractChunk.chunk_index)
        )
        rows = list(res.scalars().all())
        if not rows:
            return []
        weight = settings.RAG_DENSE_WEIGHT_CONTRACT
        has_vecs = all(r.embedding for r in rows)
        if weight > 0 and settings.IS_POSTGRES and embeddings_available() and has_vecs:
            ranked = await self._hybrid_rank_pgvector(db, contract_id, query, rows, n_results, weight)
        else:
            vecs = None
            if weight > 0 and has_vecs:
                vecs = np.asarray([r.embedding for r in rows], dtype=np.float32)
            ranked = _hybrid_rank(query, [r.text for r in rows], vecs, n_results, weight)
        return [
            {
                "text": rows[i].text,
                "section_number": rows[i].section_number,
                "title": rows[i].title,
                "score": round(fused, 4),
                "bm25": round(bm25, 4),
                "dense": round(dense, 4),
            }
            for i, fused, bm25, dense in ranked
        ]

    async def _hybrid_rank_pgvector(
        self, db: AsyncSession, contract_id: str, query: str, rows: list[Any], k: int,
        dense_weight: float,
    ) -> list[tuple[int, float, float, float]]:
        """Dense ranking runs inside PostgreSQL with pgvector's cosine distance operator."""
        from app.models.chunk import ContractChunk

        qvec = embed_query(query).tolist()
        distance = ContractChunk.embedding.op("<=>", return_type=Float)(qvec)  # pgvector cosine distance
        res = await db.execute(
            select(ContractChunk.id, distance.label("d"))
            .where(ContractChunk.contract_id == contract_id)
            .order_by(distance)
            .limit(max(50, k * 5))
        )
        pos = {r.id: i for i, r in enumerate(rows)}
        dense_pairs = [(pos[r.id], 1.0 - float(r.d)) for r in res.all() if r.id in pos]
        dense_rank = [i for i, _ in dense_pairs]
        dense_scores = dict(dense_pairs)

        bm25_scores = BM25([r.text for r in rows]).scores(query)
        lexical_rank = [i for i in np.argsort(bm25_scores)[::-1] if bm25_scores[i] > 0]
        fused = reciprocal_rank_fusion([lexical_rank, dense_rank], [1.0, dense_weight])
        top = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:k]
        return [(i, sc, float(bm25_scores[i]), float(dense_scores.get(i, 0.0))) for i, sc in top]

    async def delete_contract_index(self, db: AsyncSession, contract_id: str) -> bool:
        from app.models.chunk import ContractChunk

        result = await db.execute(delete(ContractChunk).where(ContractChunk.contract_id == contract_id))
        await db.commit()
        return bool(result.rowcount)

    # ---- Precedent corpus ----------------------------------------------------------
    def index_knowledge_base(self) -> int:
        """Load the CUAD precedent corpus and its precomputed embeddings (once)."""
        if self._corpus:
            return len(self._corpus)
        if not CORPUS_PATH.exists():
            logger.error("Precedent corpus missing at %s", CORPUS_PATH)
            return 0
        meta = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
        self._corpus = meta.pop("records")
        self._corpus_meta = meta
        if CORPUS_EMB_PATH.exists():
            vecs = np.load(CORPUS_EMB_PATH).astype(np.float32)
            if len(vecs) == len(self._corpus):
                self._corpus_vecs = vecs
        self._corpus_bm25 = BM25([f"{r['category']} {r['text']}" for r in self._corpus])
        return len(self._corpus)

    @property
    def corpus_info(self) -> dict[str, Any]:
        self.index_knowledge_base()
        return {**self._corpus_meta, "loaded": len(self._corpus)}

    def query_knowledge_base(self, query: str, n_results: int = 2) -> list[dict[str, Any]]:
        """Hybrid search over the CUAD precedent clauses."""
        if not self.index_knowledge_base() or self._corpus_bm25 is None:
            return []
        bm25_scores = self._corpus_bm25.scores(query)
        lexical_rank = [int(i) for i in np.argsort(bm25_scores)[::-1][:200] if bm25_scores[i] > 0]
        rankings, weights = [lexical_rank], [1.0]
        dense_scores = None
        w = settings.RAG_DENSE_WEIGHT_PRECEDENTS
        if w > 0 and self._corpus_vecs is not None and embeddings_available():
            dense_scores = self._corpus_vecs @ embed_query(query)
            rankings.append([int(i) for i in np.argsort(dense_scores)[::-1][:200]])
            weights.append(w)
        fused = reciprocal_rank_fusion(rankings, weights)
        top = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:n_results]
        out = []
        for i, score in top:
            r = self._corpus[i]
            out.append(
                {
                    "id": r["id"],
                    "text": r["text"],
                    "category": r["category"],
                    "source": r["source"],
                    "source_contract": r["source_contract"],
                    "license": r["license"],
                    "score": round(score, 4),
                    "bm25": round(float(bm25_scores[i]), 4),
                    "dense": round(float(dense_scores[i]), 4) if dense_scores is not None else None,
                }
            )
        return out


rag_engine = RAGEngine()

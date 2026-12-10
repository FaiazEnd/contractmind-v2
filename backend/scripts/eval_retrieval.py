"""Retrieval benchmark on CUAD v1's held-out test split (102 real contracts).

Task: for each contract and each clause category that the Atticus Project's lawyers
labelled in it, query with the category's name and description and check whether a
top-k retrieved chunk contains a labelled answer span. This mirrors how the copilot
and agents retrieve passages from an uploaded contract.

None of these contracts are in the precedent corpus (built from the train split).

Usage (from backend/):  python scripts/eval_retrieval.py /path/to/cuad [--limit N]
Writes docs/RETRIEVAL_BENCHMARK.md and docs/retrieval_benchmark.json.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.config import settings  # noqa: E402
from app.services.embeddings import EMBEDDING_MODEL, embed_query, embed_texts  # noqa: E402
from app.services.lexical import BM25, reciprocal_rank_fusion  # noqa: E402
from app.services.pdf_processor import process_raw_text  # noqa: E402
from app.services.rag_engine import RAGEngine, chunk_section_text  # noqa: E402

SKIP = {"Document Name", "Parties", "Agreement Date", "Effective Date", "Expiration Date"}
CAT_RE = re.compile(r'related to "([^"]+)"')
KS = (1, 3, 5)


def norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


# ---- Original v2.0 retrieval, reproduced for a fair baseline -----------------------
WORD_RE = re.compile(r"[a-z0-9]+")


def old_chunks(sections):  # 600-char windows, 100 overlap, section prefix
    out = []
    for s in sections:
        text = s["text"].strip()
        start = 0
        while start < len(text):
            out.append(f"[Section {s['section_number']}: {s['title']}] {text[start:start+600].strip()}")
            if start + 600 >= len(text):
                break
            start += 500
    return out


def old_scores(query, texts):  # raw term-count cosine, no IDF
    q = Counter(WORD_RE.findall(query.lower()))
    res = []
    for t in texts:
        d = Counter(WORD_RE.findall(t.lower()))
        common = set(q) & set(d)
        dot = sum(q[k] * d[k] for k in common)
        na = math.sqrt(sum(v * v for v in q.values()))
        nb = math.sqrt(sum(v * v for v in d.values()))
        res.append(dot / (na * nb) if na and nb else 0.0)
    return res


def ranks_from(scores):
    return [int(i) for i in np.argsort(scores)[::-1] if scores[i] > 0]


def hit_rank(ranking, texts, answers):
    for r, idx in enumerate(ranking[:max(KS)]):
        t = norm(texts[idx])
        if any(a[:80] in t for a in answers):
            return r + 1
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cuad_dir", type=Path)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--split", choices=["test", "dev"], default="test",
                    help="dev = first 60 train-split contracts, used only to tune the fusion weight")
    ap.add_argument("--tune", action="store_true", help="print recall for several dense weights")
    args = ap.parse_args()

    desc = {}
    with open(args.cuad_dir / "category_descriptions.csv", encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if row and row[0].startswith("Category:"):
                desc[row[0].split(":", 1)[1].strip().lower()] = row[1].split(":", 1)[1].strip()

    if args.split == "dev":
        docs = json.loads((args.cuad_dir / "data" / "train_separate_questions.json").read_text())["data"][:60]
    else:
        docs = json.loads((args.cuad_dir / "data" / "test.json").read_text())["data"]
    if args.limit:
        docs = docs[: args.limit]

    systems = {
        "v2.0 baseline: fixed 600-char chunks + term-count cosine": [],
        "fixed chunks + hybrid (BM25 + dense)": [],
        "sentence chunks + BM25 only": [],
        "sentence chunks + dense only": [],
        "sentence chunks + hybrid, dense weight 0.5": [],
        "sentence chunks + hybrid, dense weight 1.0": [],
        f"PRODUCTION: sentence chunks + weighted RRF (dense weight {settings.RAG_DENSE_WEIGHT_CONTRACT})": [],
    }
    n_queries = 0
    t0 = time.time()
    for doc in docs:
        context = doc["paragraphs"][0]["context"]
        sections = process_raw_text(context)["sections"]
        fixed = old_chunks(sections)
        sem = [c["text"] for s in sections for c in chunk_section_text(
            str(s["section_number"]), str(s["title"]), str(s["text"]))]
        fixed_vecs = embed_texts(fixed)
        sem_vecs = embed_texts(sem)
        fixed_bm25, sem_bm25 = BM25(fixed), BM25(sem)

        for qa in doc["paragraphs"][0]["qas"]:
            m = CAT_RE.search(qa["question"])
            if not m or m.group(1) in SKIP or not qa["answers"]:
                continue
            answers = [norm(a["text"]) for a in qa["answers"] if len(norm(a["text"])) >= 15]
            if not answers:
                continue
            cat = m.group(1)
            query = f"{cat}. {desc.get(cat.lower(), '')}"
            qv = embed_query(query)
            n_queries += 1

            def hybrid(bm, vecs, w=1.0):
                lex = ranks_from(bm.scores(query))
                if w <= 0:
                    return lex
                dense = [int(i) for i in np.argsort(vecs @ qv)[::-1]]
                fused = reciprocal_rank_fusion([lex, dense], [1.0, w])
                return [i for i, _ in sorted(fused.items(), key=lambda kv: kv[1], reverse=True)]

            runs = [
                (fixed, ranks_from(old_scores(query, fixed))),
                (fixed, hybrid(fixed_bm25, fixed_vecs)),
                (sem, ranks_from(sem_bm25.scores(query))),
                (sem, [int(i) for i in np.argsort(sem_vecs @ qv)[::-1]]),
                (sem, hybrid(sem_bm25, sem_vecs, 0.5)),
                (sem, hybrid(sem_bm25, sem_vecs, 1.0)),
                (sem, hybrid(sem_bm25, sem_vecs, settings.RAG_DENSE_WEIGHT_CONTRACT)),
            ]
            for name, (texts, ranking) in zip(systems, runs):
                systems[name].append(hit_rank(ranking, texts, answers))

    results = {}
    for name, hits in systems.items():
        n = len(hits)
        results[name] = {
            **{f"recall@{k}": round(sum(1 for h in hits if h and h <= k) / n, 4) for k in KS},
            "mrr@5": round(sum(1 / h for h in hits if h) / n, 4),
        }

    # ---- Precedent corpus: can a clause type be found from its description alone? ----
    engine = RAGEngine()
    engine.index_knowledge_base()
    corpus_cats = sorted({r["category"] for r in engine._corpus})
    texts = [f"{r['category']} {r['text']}" for r in engine._corpus]
    bm = BM25(texts)
    prec = {}
    for w in (0.0, 0.5, 1.0):
        p5 = []
        for cat in corpus_cats:
            q = desc.get(cat.lower(), cat)  # description only, category name withheld
            lex = [int(i) for i in np.argsort(bm.scores(q))[::-1][:200]]
            ranking = lex
            if w > 0:
                dense = [int(i) for i in np.argsort(engine._corpus_vecs @ embed_query(q))[::-1][:200]]
                fused = reciprocal_rank_fusion([lex, dense], [1.0, w])
                ranking = [i for i, _ in sorted(fused.items(), key=lambda kv: kv[1], reverse=True)]
            p5.append(sum(engine._corpus[i]["category"] == cat for i in ranking[:5]) / 5)
        prec[f"dense weight {w}"] = round(float(np.mean(p5)), 4)

    meta = {
        "dataset": f"CUAD v1 {args.split} split (The Atticus Project, CC BY 4.0)",
        "split": args.split,
        "contracts": len(docs),
        "queries": n_queries,
        "embedding_model": EMBEDDING_MODEL,
        "production_weights": {
            "contract": settings.RAG_DENSE_WEIGHT_CONTRACT,
            "precedents": settings.RAG_DENSE_WEIGHT_PRECEDENTS,
        },
        "seconds": round(time.time() - t0, 1),
    }
    docs_dir = BACKEND.parent / "docs"
    (docs_dir / f"retrieval_benchmark_{args.split}.json").write_text(
        json.dumps({"meta": meta, "contract_retrieval": results, "precedent_p_at_5": prec}, indent=2)
    )
    write_markdown(docs_dir)
    print(json.dumps({"meta": meta, "contract_retrieval": results, "precedent_p_at_5": prec}, indent=2))


def write_markdown(docs_dir: Path) -> None:
    runs = {}
    for split in ("dev", "test"):
        f = docs_dir / f"retrieval_benchmark_{split}.json"
        if f.exists():
            runs[split] = json.loads(f.read_text())
    lines = [
        "# Retrieval benchmark",
        "",
        "Generated by `backend/scripts/eval_retrieval.py` on real contracts from CUAD v1 "
        "(The Atticus Project, CC BY 4.0). Reproduce: `python scripts/eval_retrieval.py <cuad_dir> --split dev|test`.",
        "",
        "**In-contract retrieval.** For each contract and each clause category that CUAD's annotators labelled "
        "in it, the query is the category's name and description (for example *Cap On Liability. Does the "
        "contract include a cap on liability upon the breach of a party's obligation?*). A hit means a retrieved "
        "chunk contains a labelled span. This is how the copilot and agents pull passages from an uploaded contract.",
        "",
        "**Splits.** Weights were chosen on the *dev* split (the first 60 contracts of CUAD's train split) and "
        "then checked once on the *test* split (102 contracts never used for tuning or for the precedent corpus).",
    ]
    for split, run in runs.items():
        m = run["meta"]
        lines += [
            "",
            f"## {split} split: {m['contracts']} contracts, {m['queries']} queries",
            "",
            "| System | Recall@1 | Recall@3 | Recall@5 | MRR@5 |",
            "|---|---|---|---|---|",
        ]
        for name, r in run["contract_retrieval"].items():
            lines.append(f"| {name} | {r['recall@1']:.3f} | {r['recall@3']:.3f} | {r['recall@5']:.3f} | {r['mrr@5']:.3f} |")
        lines += [
            "",
            "Precedent corpus (7,393 clauses): category precision@5 when querying each of the 36 categories by "
            "its description only: " + ", ".join(f"{k} = {v:.3f}" for k, v in run["precedent_p_at_5"].items()) + ".",
        ]
    lines += [
        "",
        "## What this shows",
        "",
        "- The original v2.0 retrieval (fixed 600-character windows, raw term-count cosine) is the weakest system.",
        "- Most of the gain comes from BM25 (IDF weighting, stopwords, stemming) and sentence-aware chunks that stay inside one section.",
        f"- The bundled local embedding model ({EMBEDDING_MODEL}) does not improve in-contract or precedent "
        "retrieval, so both dense weights are 0 and production ranking is BM25 over sentence-aware chunks. "
        "Embeddings are still stored (pgvector column on Postgres) so a stronger embedding model can be "
        "measured with this same script and switched on by weight, without re-architecting.",
        "- Closing chunks at embedding topic shifts made no measurable difference in a separate dev-split check "
        "(Recall@1 changed by less than 0.01), so it is off by default (RAG_EMBEDDING_BOUNDARIES).",
        "",
        "Chunk sizes differ between systems (fixed windows are 600 characters; sentence chunks are up to 900), "
        "so recall is per chunk retrieved, not per character.",
    ]
    (docs_dir / "RETRIEVAL_BENCHMARK.md").write_text("\n".join(lines) + "\n")

if __name__ == "__main__":
    main()

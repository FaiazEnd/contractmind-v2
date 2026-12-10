"""Build the precedent clause corpus from CUAD v1 (The Atticus Project, CC BY 4.0).

Usage (run from backend/):
    python scripts/build_cuad_corpus.py /path/to/cuad/data

Input: the CUAD v1 release (github.com/TheAtticusProject/cuad, data.zip), which holds
CUADv1.json, train_separate_questions.json and test.json.

Output, committed to the repo so the server needs no download at runtime:
    app/data/cuad_precedents.json      clause records with source contract and licence
    app/data/cuad_precedents_emb.npy   float16 embeddings, one row per record

Only contracts in CUAD's train split go into the corpus. The 102 test-split contracts
are kept out so they can be used for evaluation (scripts/eval_retrieval.py).
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.services.embeddings import EMBEDDING_MODEL, embed_texts  # noqa: E402

# Metadata fields, not clauses: excluded from the precedent corpus.
SKIP_CATEGORIES = {"Document Name", "Parties", "Agreement Date", "Effective Date", "Expiration Date"}
MIN_CHARS, MAX_CHARS = 40, 1500
CAT_RE = re.compile(r'related to "([^"]+)"')


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def main(data_dir: Path) -> None:
    train_titles = {d["title"] for d in json.loads((data_dir / "train_separate_questions.json").read_text())["data"]}
    full = json.loads((data_dir / "CUADv1.json").read_text())["data"]

    records, seen = [], set()
    for doc in full:
        if doc["title"] not in train_titles:
            continue
        for para in doc["paragraphs"]:
            for qa in para["qas"]:
                m = CAT_RE.search(qa["question"])
                if not m or m.group(1) in SKIP_CATEGORIES:
                    continue
                category = m.group(1)
                for ans in qa["answers"]:
                    text = clean(ans["text"])
                    if not (MIN_CHARS <= len(text) <= MAX_CHARS):
                        continue
                    key = (category, text.lower())
                    if key in seen:
                        continue
                    seen.add(key)
                    rid = "cuad-" + hashlib.sha1(f"{doc['title']}|{category}|{text}".encode()).hexdigest()[:12]
                    records.append({
                        "id": rid,
                        "category": category,
                        "text": text,
                        "source_contract": doc["title"],
                        "source": "CUAD v1 (The Atticus Project)",
                        "license": "CC BY 4.0",
                    })

    records.sort(key=lambda r: (r["category"], r["id"]))
    print(f"{len(records)} clauses from {len({r['source_contract'] for r in records})} contracts, "
          f"{len({r['category'] for r in records})} categories")

    vecs = embed_texts([f"{r['category']}: {r['text']}" for r in records]).astype(np.float16)
    out_dir = BACKEND / "app" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "dataset": "CUAD v1",
        "publisher": "The Atticus Project",
        "license": "CC BY 4.0",
        "url": "https://www.atticusprojectai.org/cuad",
        "split": "train (408 contracts); test split held out for evaluation",
        "embedding_model": EMBEDDING_MODEL,
        "count": len(records),
        "records": records,
    }
    (out_dir / "cuad_precedents.json").write_text(json.dumps(meta, ensure_ascii=False))
    np.save(out_dir / "cuad_precedents_emb.npy", vecs)
    print("wrote", out_dir)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

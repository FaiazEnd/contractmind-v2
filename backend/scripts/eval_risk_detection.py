"""Accuracy of the LLM clause reviewer on CUAD v1's held-out test split.

The same pipeline the Auditor Agent uses (prompt -> JSON -> evidence guardrail) is
pointed at a set of CUAD clause categories, using CUAD's own category descriptions as
definitions. For each contract and category we compare "the model found it" with
"CUAD's annotators labelled it". We also check that the model's quote overlaps a
labelled span.

Usage (from backend/, with GEMINI_API_KEY or other role credentials set):
    python scripts/eval_risk_detection.py /path/to/cuad --contracts 20 [--role reasoning]
Writes docs/risk_detection_eval_<model>.json and updates docs/RISK_DETECTION_EVAL.md.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import re
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.agents.clause_classifier import classify_risks  # noqa: E402
from app.services.pdf_processor import process_raw_text  # noqa: E402

CATEGORIES = [
    "Cap On Liability", "Uncapped Liability", "Termination For Convenience", "Change Of Control",
    "Non-Compete", "Exclusivity", "Audit Rights", "Liquidated Damages", "Ip Ownership Assignment",
    "Anti-Assignment", "Most Favored Nation", "Covenant Not To Sue",
]
CAT_RE = re.compile(r'related to "([^"]+)"')


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip().lower()


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cuad_dir", type=Path)
    ap.add_argument("--contracts", type=int, default=20)
    ap.add_argument("--role", default="reasoning")
    ap.add_argument("--sleep", type=float, default=4.0, help="seconds between calls (free-tier rate limits)")
    args = ap.parse_args()

    desc = {}
    with open(args.cuad_dir / "category_descriptions.csv", encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if row and row[0].startswith("Category:"):
                desc[row[0].split(":", 1)[1].strip().lower()] = row[1].split(":", 1)[1].strip()
    taxonomy = [{"category": c, "definition": desc[c.lower()]} for c in CATEGORIES]

    docs = json.loads((args.cuad_dir / "data" / "test.json").read_text())["data"][: args.contracts]
    tp = fp = fn = 0
    per_cat = {c: {"tp": 0, "fp": 0, "fn": 0} for c in CATEGORIES}
    quote_overlap, rejected_total, accepted_total, failures = 0, 0, 0, []
    models_used: dict[str, int] = {}
    tokens = 0
    t0 = time.time()

    for n, doc in enumerate(docs):
        para = doc["paragraphs"][0]
        gold: dict[str, list[str]] = {}
        for qa in para["qas"]:
            m = CAT_RE.search(qa["question"])
            if m and m.group(1) in CATEGORIES and qa["answers"]:
                gold[m.group(1)] = [norm(a["text"]) for a in qa["answers"]]
        sections = process_raw_text(para["context"])["sections"]
        out = await classify_risks(doc["title"], sections, taxonomy, prompt_rules=(
            "- Flag every clause that matches a category definition, whichever party it favours.\n"))
        res = out["result"]
        if not out["ran"]:
            failures.append({"contract": doc["title"], "errors": res.errors})
            print(f"[{n+1}/{len(docs)}] FAILED {res.errors}")
            await asyncio.sleep(args.sleep)
            continue
        tokens += res.total_tokens
        for m in out["models"]:
            models_used[m] = models_used.get(m, 0) + 1
        accepted, rejected = out["accepted"], out["rejected"]
        accepted_total += len(accepted)
        rejected_total += len(rejected)
        found = {}
        for f in accepted:
            found.setdefault(f["category"], []).append(norm(f["quote"]))
        for c in CATEGORIES:
            g, p = c in gold, c in found
            if g and p:
                tp += 1; per_cat[c]["tp"] += 1
                if any(q[:60] in a or a[:60] in q for q in found[c] for a in gold[c]):
                    quote_overlap += 1
            elif p:
                fp += 1; per_cat[c]["fp"] += 1
            elif g:
                fn += 1; per_cat[c]["fn"] += 1
        print(f"[{n+1}/{len(docs)}] {doc['title'][:50]}: gold={len(gold)} found={len(found)}")
        await asyncio.sleep(args.sleep)

    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    out = {
        "dataset": "CUAD v1 test split (The Atticus Project, CC BY 4.0)",
        "contracts_evaluated": len(docs) - len(failures),
        "contracts_failed": len(failures),
        "categories": CATEGORIES,
        "model": " + ".join(f"{m} x{c}" for m, c in sorted(models_used.items(), key=lambda kv: -kv[1])),
        "models_used": models_used,
        "role": args.role,
        "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4),
        "tp": tp, "fp": fp, "fn": fn,
        "evidence_overlaps_gold_span": round(quote_overlap / tp, 4) if tp else None,
        "guardrail_rejected": rejected_total, "guardrail_accepted": accepted_total,
        "per_category": per_cat, "total_tokens": tokens,
        "seconds": round(time.time() - t0, 1), "failures": failures[:5],
    }
    docs_dir = BACKEND.parent / "docs"
    safe = f"{args.role}_{time.strftime('%Y%m%d_%H%M')}"
    (docs_dir / f"risk_detection_eval_{safe}.json").write_text(json.dumps(out, indent=2))
    write_markdown(docs_dir)
    print(json.dumps({k: v for k, v in out.items() if k != "per_category"}, indent=2))


def write_markdown(docs_dir: Path) -> None:
    runs = [json.loads(p.read_text()) for p in sorted(docs_dir.glob("risk_detection_eval_*.json"))]
    lines = [
        "# Risk detection accuracy",
        "",
        "Generated by `backend/scripts/eval_risk_detection.py`. The Auditor Agent's LLM review pipeline "
        "(prompt, JSON output, evidence guardrail) is run on contracts from CUAD v1's held-out test split, "
        "with 12 CUAD clause categories and CUAD's own category descriptions as definitions. A true positive "
        "means the model found a category that CUAD's annotators labelled in that contract.",
        "",
        "Model calls: the reasoning role tries its first model and falls back to the next if Google rate-limits "
        "or is busy, so a run can mix models. Each row lists the models that actually answered and how many "
        "model calls each served.",
        "",
        "| Model calls | Contracts | Precision | Recall | F1 | Evidence overlaps labelled span | Quotes rejected by guardrail |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in runs:
        ev = f"{r['evidence_overlaps_gold_span']:.2f}" if r["evidence_overlaps_gold_span"] is not None else "n/a"
        rej = f"{r['guardrail_rejected']} of {r['guardrail_rejected'] + r['guardrail_accepted']}"
        lines.append(f"| {r['model']} | {r['contracts_evaluated']} | {r['precision']:.3f} | {r['recall']:.3f} | {r['f1']:.3f} | {ev} | {rej} |")
    lines += ["", "Per-category counts are in the JSON files next to this page."]
    (docs_dir / "RISK_DETECTION_EVAL.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    asyncio.run(main())

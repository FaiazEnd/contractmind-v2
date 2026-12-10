"""Run the live AI fact extraction on the sample deal and save it for instant demos.

Usage (from backend/, with model credentials set): python scripts/build_demo_deal_facts.py
Writes app/data/demo_deal_facts.json, labelled with the model(s) and date. The demo
endpoint serves this file in "cached" mode and says so in the UI; "Rebuild live" runs
the same extraction again.
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.services.deal_graph import extract_facts, extract_facts_rules  # noqa: E402
from app.services.pdf_processor import process_raw_text  # noqa: E402
from app.services.sample_deal import DEAL_DOCUMENTS  # noqa: E402


async def main() -> None:
    types = [d["doc_type"] for d in DEAL_DOCUMENTS]
    out, models = {}, set()
    for spec in DEAL_DOCUMENTS:
        doc = {"id": spec["key"], "doc_type": spec["doc_type"], "title": spec["title"], "text": spec["text"],
               "sections": process_raw_text(spec["text"])["sections"]}
        facts, meta = await extract_facts(doc, types)
        if not meta["method"].startswith("ai"):
            raise SystemExit(f"{spec['key']}: no AI output ({meta}); not saving a rules result as AI")
        rules = extract_facts_rules(doc, types)
        ai_keys = {(f["type"], f["section"]) for f in facts}
        rule_keys = {(f["type"], f["section"]) for f in rules}
        models.add(meta["model"])
        out[spec["key"]] = {"facts": facts, "meta": meta,
                            "agreement_with_rules": {"both": len(ai_keys & rule_keys),
                                                     "ai_only": sorted(map(list, ai_keys - rule_keys)),
                                                     "rules_only": sorted(map(list, rule_keys - ai_keys))}}
        print(spec["key"], meta["method"], "facts", len(facts), "rejected", meta["rejected"],
              "agreement", out[spec["key"]]["agreement_with_rules"]["both"], "/", len(rule_keys))
        await asyncio.sleep(3)
    payload = {"meta": {"model": ", ".join(sorted(models)), "generated": date.today().isoformat()},
               "documents": out}
    (BACKEND / "app" / "data" / "demo_deal_facts.json").write_text(json.dumps(payload, indent=1))
    print("saved")


if __name__ == "__main__":
    asyncio.run(main())

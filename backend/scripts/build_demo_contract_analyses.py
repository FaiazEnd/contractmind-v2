"""Run the live review pipeline and save analyses of the fictional contracts.

From backend/, with the model roles and credentials configured, run
`python scripts/build_demo_contract_analyses.py`. Pass sample keys to regenerate
only those samples. The script uses an in-memory database.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.database import Base, DEFAULT_PLAYBOOKS  # noqa: E402
from app.models import AuditLog, Contract, Playbook  # noqa: E402
from app.services.demo_analysis import SavedDemoAnalysis, sample_fingerprint, snapshot_path  # noqa: E402
from app.services.orchestrator import run_contract_analysis  # noqa: E402
from app.services.pdf_processor import process_raw_text  # noqa: E402
from app.services.sample_contracts import SAMPLE_CONTRACTS  # noqa: E402


async def build_snapshots(keys: list[str]) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions() as db:
            db.add_all(Playbook(**playbook) for playbook in DEFAULT_PLAYBOOKS)
            await db.commit()
            for key in keys:
                spec = SAMPLE_CONTRACTS[key]
                parsed = process_raw_text(spec["text"])
                contract = Contract(
                    title=spec["title"],
                    original_filename=spec["filename"],
                    playbook_name=spec["playbook_name"],
                    raw_text=parsed["raw_text"],
                    extracted_sections=parsed["sections"],
                )
                db.add(contract)
                print(f"Analyzing {key} live", flush=True)
                await run_contract_analysis(db, contract)
                logs = (await db.scalars(select(AuditLog).where(AuditLog.contract_id == contract.id))).all()
                detection = contract.risk_summary["detection"]
                fallback_actions = [
                    entry.action for entry in logs
                    if entry.model_name == "contractmind-legal-sim"
                    and (entry.action != "synthesize_consensus_redlines" or contract.redlines)
                ]
                if fallback_actions or not detection["ai_ran"]:
                    raise SystemExit(f"{key}: incomplete model run ({fallback_actions}, {detection['llm_errors']})")

                snapshot = SavedDemoAnalysis(
                    generated_at=datetime.now(timezone.utc),
                    source_sha256=sample_fingerprint(spec["text"]),
                    models=sorted({entry.model_name for entry in logs if entry.model_name != "contractmind-legal-sim"}),
                    identified_risks=contract.identified_risks,
                    debate_transcript=contract.debate_transcript,
                    redlines=contract.redlines,
                    obligations=contract.obligations,
                    risk_summary=contract.risk_summary,
                    overall_risk_score=contract.overall_risk_score,
                )
                path = snapshot_path(key)
                with TemporaryDirectory(dir=path.parent) as tmp:
                    draft = Path(tmp) / path.name
                    draft.write_text(snapshot.model_dump_json(indent=2) + "\n", encoding="utf-8")
                    draft.replace(path)
                print(f"Saved {path.name} with {len(snapshot.redlines)} redlines", flush=True)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", metavar="SAMPLE", nargs="*")
    args = parser.parse_args()
    if unknown := set(args.samples).difference(SAMPLE_CONTRACTS):
        parser.error(f"unknown samples: {', '.join(sorted(unknown))}")
    asyncio.run(build_snapshots(args.samples or list(SAMPLE_CONTRACTS)))

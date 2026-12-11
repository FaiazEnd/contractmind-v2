"""Load precomputed analyses for the built-in fictional contracts."""
from __future__ import annotations

import logging
import uuid
from hashlib import sha256
from pathlib import Path
from typing import Any

from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from app.models.contract import Contract
from app.services.sample_contracts import SAMPLE_CONTRACTS

logger = logging.getLogger(__name__)
DATA_DIR = Path(__file__).resolve().parents[1] / "data"


class SavedDemoAnalysis(BaseModel):
    generated_at: AwareDatetime
    source_sha256: str
    models: list[str] = Field(min_length=1)
    identified_risks: list[dict[str, Any]]
    debate_transcript: list[dict[str, Any]]
    redlines: list[dict[str, Any]]
    obligations: list[dict[str, Any]]
    risk_summary: dict[str, Any]
    overall_risk_score: float
    reviewer_edits: list[str] = Field(default_factory=list)

    def apply_to(self, contract: Contract) -> None:
        contract.identified_risks = [
            {**risk, "id": f"risk_{uuid.uuid4().hex[:8]}"} for risk in self.identified_risks
        ]
        contract.debate_transcript = self.debate_transcript
        contract.redlines = [
            {**redline, "id": f"rl_{uuid.uuid4().hex[:8]}"} for redline in self.redlines
        ]
        contract.obligations = self.obligations
        contract.risk_summary = self.risk_summary
        contract.overall_risk_score = self.overall_risk_score
        contract.saved_analysis_at = self.generated_at.isoformat()
        contract.saved_analysis_provenance = {"models": self.models, "reviewer_edits": self.reviewer_edits}
        contract.status = "completed"


def sample_fingerprint(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def snapshot_path(sample_type: str) -> Path:
    return DATA_DIR / f"demo_analysis_{sample_type}.json"


def load_saved_analysis(sample_type: str, text: str) -> SavedDemoAnalysis | None:
    try:
        snapshot = SavedDemoAnalysis.model_validate_json(snapshot_path(sample_type).read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValidationError):
        logger.warning("Could not load saved analysis for sample %s", sample_type)
        return None
    if snapshot.source_sha256 != sample_fingerprint(text):
        logger.warning("Saved analysis for sample %s does not match the current text", sample_type)
        return None
    return snapshot


def saved_analysis_provenance(contract: Contract) -> dict[str, list[str]] | None:
    if not contract.saved_analysis_at:
        return None
    if contract.saved_analysis_provenance is not None:
        return contract.saved_analysis_provenance

    # Older contract rows only recorded the run date. Recover provenance when
    # the original snapshot is still available and matches that date exactly.
    for key, spec in SAMPLE_CONTRACTS.items():
        if spec["filename"] != contract.original_filename:
            continue
        snapshot = load_saved_analysis(key, spec["text"])
        if snapshot is None or snapshot.generated_at.isoformat() != contract.saved_analysis_at:
            return None
        detection = (contract.risk_summary or {}).get("detection", {})
        # The M&A correction kept its original run date. Its review counter
        # identifies copies created after the correction.
        edits = snapshot.reviewer_edits if detection.get("ai_dropped_by_review") else []
        return {"models": snapshot.models, "reviewer_edits": edits}
    return None

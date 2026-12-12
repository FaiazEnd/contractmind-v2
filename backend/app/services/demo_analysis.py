"""Load precomputed analyses for the built-in fictional contracts."""
from __future__ import annotations

import json
import logging
import uuid
from functools import cache
from hashlib import sha256
from pathlib import Path
from typing import Any

from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from app.models.contract import Contract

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


@cache
def _legacy_demo_provenance() -> dict[str, dict[str, dict[str, list[str]]]]:
    return json.loads((DATA_DIR / "legacy_demo_provenance.json").read_text(encoding="utf-8"))


def saved_analysis_provenance(contract: Contract) -> dict[str, list[str]] | None:
    if not contract.saved_analysis_at:
        return None
    if contract.saved_analysis_provenance is not None:
        return contract.saved_analysis_provenance

    # Older contract rows only recorded the run date, so use the original
    # metadata even after the bundled snapshot has been regenerated.
    runs = _legacy_demo_provenance().get(contract.original_filename, {})
    provenance = runs.get(contract.saved_analysis_at)
    if provenance is None:
        return None
    detection = (contract.risk_summary or {}).get("detection", {})
    # The original M&A correction retained the run date. Its review counter
    # distinguishes copies made before and after that correction.
    edits = provenance["reviewer_edits"] if detection.get("ai_dropped_by_review") else []
    return {"models": provenance["models"], "reviewer_edits": edits}

"""Load precomputed analyses for the built-in fictional contracts."""
from __future__ import annotations

import logging
import uuid
from hashlib import sha256
from pathlib import Path
from typing import Any

from pydantic import AwareDatetime, BaseModel, ValidationError

from app.models.contract import Contract

logger = logging.getLogger(__name__)
DATA_DIR = Path(__file__).resolve().parents[1] / "data"


class SavedDemoAnalysis(BaseModel):
    generated_at: AwareDatetime
    source_sha256: str
    models: list[str]
    identified_risks: list[dict[str, Any]]
    debate_transcript: list[dict[str, Any]]
    redlines: list[dict[str, Any]]
    obligations: list[dict[str, Any]]
    risk_summary: dict[str, Any]
    overall_risk_score: float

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

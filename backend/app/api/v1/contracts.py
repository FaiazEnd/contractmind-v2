"""Contracts ingestion, demo benchmark loader, listing, retrieval, and deletion endpoints."""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm_client import llm_gateway
from app.api.deps import get_contract_or_404
from app.config import settings
from app.core.security import get_current_user, rate_limit_llm
from app.database import get_db
from app.models.user import User
from app.models.audit import AuditLog
from app.models.contract import Contract
from app.schemas.contract_schemas import (
    ContractDetailResponse,
    ContractSummaryResponse,
)
from app.services.demo_analysis import load_saved_analysis, saved_analysis_provenance
from app.services.orchestrator import run_contract_analysis
from app.services.pdf_processor import clean_ocr_text, process_document_bytes, process_raw_text
from app.services.rag_engine import rag_engine
from app.services.sample_contracts import SAMPLE_CONTRACTS

router = APIRouter(prefix="/contracts", tags=["contracts"])


def _to_summary(c: Contract) -> ContractSummaryResponse:
    return ContractSummaryResponse(
        id=c.id,
        title=c.title,
        original_filename=c.original_filename,
        status=c.status,
        playbook_name=c.playbook_name,
        overall_risk_score=c.overall_risk_score,
        risk_summary=c.risk_summary or {"critical": 0, "high": 0, "medium": 0, "low": 0},
        redline_count=len(c.redlines or []),
        obligation_count=len(c.obligations or []),
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def _to_detail(c: Contract) -> ContractDetailResponse:
    return ContractDetailResponse(
        id=c.id,
        title=c.title,
        original_filename=c.original_filename,
        status=c.status,
        error_message=c.error_message,
        saved_analysis_at=c.saved_analysis_at,
        saved_analysis_provenance=saved_analysis_provenance(c),
        raw_text=c.raw_text,
        playbook_name=c.playbook_name,
        overall_risk_score=c.overall_risk_score,
        extracted_sections=c.extracted_sections or [],
        identified_risks=c.identified_risks or [],
        debate_transcript=c.debate_transcript or [],
        redlines=c.redlines or [],
        obligations=c.obligations or [],
        risk_summary=c.risk_summary or {"critical": 0, "high": 0, "medium": 0, "low": 0},
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MAX_SCAN_PAGES = 8
MAX_SCAN_TOTAL_BYTES = 4 * 1024 * 1024  # 4 MB total, safely under Vercel's 4.5 MB payload cap


def _detect_image_mime(data: bytes) -> Optional[str]:
    """Validate uploaded image type by magic bytes only."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _validate_file_type(filename: str, data: bytes) -> None:
    """Accept only PDF, DOCX and plain text, checked by extension and file signature."""
    ext = Path(filename).suffix.lower()
    ok = False
    if ext == ".pdf":
        ok = data.startswith(b"%PDF-")
    elif ext == ".docx":
        ok = data.startswith(b"PK\x03\x04")
    elif ext == ".txt":
        try:
            data[:4096].decode("utf-8")
            ok = b"\x00" not in data[:4096]
        except UnicodeDecodeError:
            ok = False
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PDF, DOCX and TXT contract files are supported.",
        )


@router.post("/upload", response_model=ContractDetailResponse, status_code=status.HTTP_201_CREATED)
async def upload_contract(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    playbook_name: str = Form("Standard Corporate Playbook"),
    auto_analyze: bool = Form(True),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(rate_limit_llm),
) -> ContractDetailResponse:
    """Ingest PDF/DOCX/TXT contract, extract tables & sections, redact PII, index RAG, and optionally analyze."""
    filename = file.filename or "uploaded_contract.pdf"
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    file_bytes = await file.read(max_bytes + 1)
    if not file_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(file_bytes) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File is larger than {settings.MAX_UPLOAD_MB} MB.",
        )
    _validate_file_type(filename, file_bytes)

    contract_id = str(uuid.uuid4())
    safe_name = Path(filename).name
    # Privacy: the original file is not written to disk. Only the extracted,
    # PII-redacted text and sections are stored.

    parsed = process_document_bytes(file_bytes, safe_name)
    derived_title = (
        title.strip()
        if title and title.strip()
        else Path(safe_name).stem.replace("_", " ").replace("-", " ").title()
    )

    contract = Contract(
        id=contract_id,
        owner_id=user.id,
        title=derived_title,
        original_filename=safe_name,
        file_path="",
        status="uploaded",
        raw_text=parsed["raw_text"],
        playbook_name=playbook_name,
        extracted_sections=parsed["sections"],
    )
    db.add(contract)
    await db.commit()
    await db.refresh(contract)

    await rag_engine.index_contract(db, contract.id, parsed["sections"])

    if auto_analyze:
        contract = await run_contract_analysis(db, contract)

    return _to_detail(contract)


@router.post("/scan", response_model=ContractDetailResponse, status_code=status.HTTP_201_CREATED)
async def scan_contract_pages(
    files: list[UploadFile] = File(...),
    title: Optional[str] = Form(None),
    playbook_name: str = Form("Standard Corporate Playbook"),
    auto_analyze: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(rate_limit_llm),
) -> ContractDetailResponse:
    """Ingest photographed contract pages, run Gemini Vision OCR, redact PII, index RAG, and optionally analyze."""
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide at least one scanned page image.",
        )
    if len(files) > MAX_SCAN_PAGES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"You can scan up to {MAX_SCAN_PAGES} pages at a time.",
        )

    images: list[tuple[str, bytes]] = []
    total_bytes = 0
    for idx, upload in enumerate(files, start=1):
        remaining = MAX_SCAN_TOTAL_BYTES - total_bytes
        if remaining < 0:
            raise HTTPException(
                status_code=413,
                detail="Scanned pages exceed the 4 MB total upload limit.",
            )
        data = await upload.read(remaining + 1)
        if not data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Scanned page {idx} is empty.",
            )
        total_bytes += len(data)
        if total_bytes > MAX_SCAN_TOTAL_BYTES:
            raise HTTPException(
                status_code=413,
                detail="Scanned pages exceed the 4 MB total upload limit. Retake fewer or smaller photos.",
            )
        mime = _detect_image_mime(data)
        if not mime:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"Scanned page {idx} is not a supported image (JPEG, PNG, or WebP).",
            )
        images.append((mime, data))

    ocr_res = await llm_gateway.extract_text_from_images(images)
    if ocr_res.is_fallback or len(ocr_res.text.strip()) < 20:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not read text from scanned pages. Ensure GEMINI_API_KEY is configured and pages are legible.",
        )

    # Clean OCR noise (footers, page numbers, markdown wrappers), then redact PII and segment sections
    parsed = process_raw_text(clean_ocr_text(ocr_res.text))
    contract_id = str(uuid.uuid4())
    derived_title = (
        title.strip()
        if title and title.strip()
        else f"Scanned Contract ({len(images)}p)"
    )

    contract = Contract(
        id=contract_id,
        owner_id=user.id,
        title=derived_title,
        original_filename=f"scanned_contract_{len(images)}p.txt",
        file_path="",
        status="uploaded",
        raw_text=parsed["raw_text"],
        playbook_name=playbook_name,
        extracted_sections=parsed["sections"],
    )
    db.add(contract)
    db.add(
        AuditLog(
            contract_id=contract_id,
            agent_name="Document Scanner OCR",
            action="ocr_scan_pages",
            model_name=ocr_res.model,
            prompt_tokens=ocr_res.prompt_tokens,
            completion_tokens=ocr_res.completion_tokens,
            total_tokens=ocr_res.total_tokens,
            latency_ms=ocr_res.latency_ms,
            estimated_cost_usd=ocr_res.estimated_cost_usd,
        )
    )
    await db.commit()
    await db.refresh(contract)

    await rag_engine.index_contract(db, contract.id, parsed["sections"])

    if auto_analyze:
        contract = await run_contract_analysis(db, contract)

    return _to_detail(contract)


@router.post("/demo/{sample_type}", response_model=ContractDetailResponse, status_code=status.HTTP_201_CREATED)
async def load_demo_contract(
    sample_type: str,
    playbook_name: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(rate_limit_llm),
) -> ContractDetailResponse:
    """Open a built-in sample with its saved analysis, or analyze live if unavailable."""
    key = sample_type.lower().strip()
    if key not in SAMPLE_CONTRACTS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown demo sample '{sample_type}'. Valid types: {', '.join(SAMPLE_CONTRACTS.keys())}",
        )

    tpl = SAMPLE_CONTRACTS[key]
    parsed = process_raw_text(tpl["text"])
    chosen_playbook = playbook_name or tpl["playbook_name"]
    saved = load_saved_analysis(key, tpl["text"])

    contract = Contract(
        id=str(uuid.uuid4()),
        owner_id=user.id,
        title=tpl["title"],
        original_filename=tpl["filename"],
        file_path="",
        status="uploaded",
        raw_text=parsed["raw_text"],
        playbook_name=chosen_playbook,
        extracted_sections=parsed["sections"],
    )
    # Risk and redline results are shared across playbooks. The compliance check
    # evaluates the selected playbook against this user's copy of the contract.
    if saved:
        saved.apply_to(contract)
    db.add(contract)
    await db.flush()
    await rag_engine.index_contract(db, contract.id, parsed["sections"])
    if not saved:
        contract = await run_contract_analysis(db, contract)
    else:
        await db.refresh(contract)
    return _to_detail(contract)


@router.get("/", response_model=list[ContractSummaryResponse])
async def list_contracts(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[ContractSummaryResponse]:
    """List the caller's contracts ordered by created_at DESC."""
    res = await db.execute(
        select(Contract)
        .where(Contract.owner_id == user.id)
        .order_by(Contract.created_at.desc())
    )
    contracts = res.scalars().all()
    return [_to_summary(c) for c in contracts]


@router.get("/{contract_id}", response_model=ContractDetailResponse)
async def get_contract(
    contract: Contract = Depends(get_contract_or_404),
) -> ContractDetailResponse:
    """Retrieve complete contract details, risks, debate transcript, redlines, and obligations."""
    return _to_detail(contract)


@router.delete("/{contract_id}")
async def delete_contract(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Delete contract record, associated audit telemetry logs, and purge ChromaDB vector index."""
    contract = await get_contract_or_404(contract_id, db, user)

    if contract.file_path:
        try:
            fp = Path(contract.file_path)
            if fp.exists():
                fp.unlink()
        except Exception:
            pass

    rag_purged = await rag_engine.delete_contract_index(db, contract_id)
    await db.execute(delete(AuditLog).where(AuditLog.contract_id == contract_id))
    await db.delete(contract)
    await db.commit()
    return {
        "deleted": True,
        "contract_id": contract_id,
        "rag_index_purged": rag_purged,
    }

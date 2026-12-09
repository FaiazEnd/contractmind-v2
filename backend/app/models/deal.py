"""A saved Deal Map: documents, extracted facts, graph and effective terms."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class DealMap(Base):
    __tablename__ = "deal_maps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    owner_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    contract_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    # [{id, doc_type, title, sections:[{section_number,title}], facts:[...], extraction:{...}}]
    documents: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    graph: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    effective_terms: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

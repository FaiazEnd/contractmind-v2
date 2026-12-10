"""Shared FastAPI dependencies."""
from __future__ import annotations

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user
from app.database import get_db
from app.models.contract import Contract
from app.models.user import User


async def get_contract_or_404(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Contract:
    """Return the contract only if it belongs to the caller.

    A contract owned by someone else is reported as not found, so callers cannot
    probe which contract ids exist.
    """
    res = await db.execute(
        select(Contract).where(Contract.id == contract_id, Contract.owner_id == user.id)
    )
    contract = res.scalars().first()
    if not contract:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Contract '{contract_id}' not found",
        )
    return contract

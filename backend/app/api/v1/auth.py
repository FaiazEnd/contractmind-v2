"""Authentication: registration, login, guest workspaces and the current-user profile."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import secrets
import uuid

from app.core.security import (
    create_access_token,
    get_current_user,
    get_password_hash,
    verify_password,
)
from app.database import get_db
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])


class AuthRegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = "Enterprise Counsel"


class AuthLoginRequest(BaseModel):
    email: str
    password: str


@router.post("/register")
async def register_user(
    payload: AuthRegisterRequest, db: AsyncSession = Depends(get_db)
) -> dict:
    existing = await db.execute(select(User).where(User.email == payload.email))
    if existing.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
        )
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=get_password_hash(payload.password),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    token = create_access_token(user.id)
    return {"access_token": token, "token_type": "bearer", "user_id": user.id}


@router.post("/token")
async def login_for_token(
    payload: AuthLoginRequest, db: AsyncSession = Depends(get_db)
) -> dict:
    res = await db.execute(select(User).where(User.email == payload.email))
    user = res.scalars().first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    token = create_access_token(user.id)
    return {"access_token": token, "token_type": "bearer", "user_id": user.id}


@router.post("/guest")
async def create_guest_workspace(db: AsyncSession = Depends(get_db)) -> dict:
    """Create a private guest workspace and return its token.

    Lets a visitor try the studio without signing up while keeping every visitor's
    contracts separate. The guest user has no usable password.
    """
    guest = User(
        email=f"guest-{uuid.uuid4().hex}@guest.contractmind.local",
        full_name="Guest Counsel",
        role="guest",
        hashed_password=get_password_hash(secrets.token_urlsafe(32)),
    )
    db.add(guest)
    await db.commit()
    await db.refresh(guest)
    token = create_access_token(guest.id)
    return {"access_token": token, "token_type": "bearer", "user_id": guest.id, "guest": True}


@router.get("/me")
async def get_workspace_profile(user: User = Depends(get_current_user)) -> dict:
    return {
        "workspace": "ContractMind Legal Studio v2.0",
        "user_id": user.id,
        "email": None if user.role == "guest" else user.email,
        "full_name": user.full_name,
        "role": user.role,
        "guest": user.role == "guest",
        "authenticated": True,
    }

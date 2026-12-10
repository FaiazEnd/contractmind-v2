"""ContractMind v2.0 FastAPI application entrypoint."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1 import deals, analysis, auth, contracts, copilot, playbook, stream
from app.config import settings
from app.core.security import get_current_user
from app.database import init_db
from app.mcp_server.fastserver import router as mcp_router
from app.services.rag_engine import rag_engine


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Check security settings, create the schema and default playbooks, and index the precedent corpus."""
    settings.validate_security()
    await init_db()
    rag_engine.index_knowledge_base()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Autonomous Multi-Agent Legal Intelligence, Negotiation & Deal Room Suite",
    lifespan=lifespan,
)

# Auth uses bearer tokens, not cookies, so credentials are not needed for CORS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGIN_LIST,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Admin-Token"],
)

# API v1 routers. Every router except auth requires a signed-in (or guest) user;
# individual routes additionally check that the contract belongs to that user.
_require_user = [Depends(get_current_user)]
app.include_router(contracts.router, prefix="/api/v1", dependencies=_require_user)
app.include_router(analysis.router, prefix="/api/v1", dependencies=_require_user)
app.include_router(copilot.router, prefix="/api/v1", dependencies=_require_user)
app.include_router(playbook.router, prefix="/api/v1", dependencies=_require_user)
app.include_router(stream.router, prefix="/api/v1", dependencies=_require_user)
app.include_router(deals.router, prefix="/api/v1", dependencies=_require_user)
app.include_router(auth.router, prefix="/api/v1")

# Model Context Protocol (MCP) server: requires a bearer token as well
app.include_router(mcp_router, dependencies=_require_user)


@app.get("/health")
async def health_check() -> dict[str, str]:
    if settings.IS_POSTGRES:
        storage = "postgresql (persistent)"
    elif settings.VERCEL:
        storage = "sqlite in /tmp (temporary: lost on cold start; set DATABASE_URL)"
    else:
        storage = "sqlite (local file)"
    return {"status": "healthy", "version": settings.APP_VERSION, "storage": storage}


# Vendored front-end libraries (e.g. Cytoscape.js, MIT) served locally: no CDN needed
# during a live demo. On Vercel the same files are served from frontend/public/vendor.
_vendor_dir = settings.STATIC_DIR / "vendor"
if _vendor_dir.exists():
    app.mount("/vendor", StaticFiles(directory=_vendor_dir), name="vendor")


@app.get("/", response_model=None)
@app.get("/studio", response_model=None)
async def serve_studio() -> FileResponse | HTMLResponse:
    index_path = settings.STATIC_DIR / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return HTMLResponse(
        "<h1>ContractMind v2.0</h1><p>Studio frontend not found at backend/static/index.html.</p>"
    )

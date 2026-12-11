"""ContractMind MCP server, built on the official MCP Python SDK (mcp 2.x).

- Transport: Streamable HTTP at /mcp, stateless with JSON responses, so any serverless
  instance can answer any request. The SDK speaks the current protocol revision
  (2026-07-28) and still serves 2025-era clients.
- Auth: bearer token required. The SDK's RequireAuthMiddleware rejects missing or
  invalid tokens with 401 and points clients to the protected-resource metadata
  (RFC 9728). Tokens are ContractMind's own JWTs (POST /api/v1/auth/guest or login),
  verified by `ContractMindTokenVerifier`.
- Scoping: every tool only sees contracts and deal maps owned by the token's user.
- Tools: contract analysis, RAG search, precedent search, playbook compliance,
  Deal Room conflicts, obligation calendar, and the Deal Map (effective terms and
  cascade simulation). Read-only tools carry readOnlyHint annotations.
"""
from __future__ import annotations

import contextlib
from datetime import date
from typing import Any

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from sqlalchemy import select

from app.config import settings
from app.core.security import decode_access_token, llm_rate_limiter
from app.database import AsyncSessionLocal
from app.models.contract import Contract, Playbook
from app.models.deal import DealMap
from app.models.user import User
from app.services import deal_graph
from app.services.calendar_service import generate_obligations_ics
from app.services.cross_contract_service import analyze_deal_room_conflicts
from app.services.orchestrator import run_contract_analysis
from app.services.playbook_engine import evaluate_playbook_compliance
from app.services.rag_engine import rag_engine

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


class ContractMindTokenVerifier:
    """Accept ContractMind JWTs issued to active users."""

    async def verify_token(self, token: str) -> AccessToken | None:
        user_id = decode_access_token(token)
        if not user_id:
            return None
        async with AsyncSessionLocal() as db:
            user = await db.get(User, user_id)
        if not user or not user.is_active:
            return None
        return AccessToken(token=token, client_id="contractmind", scopes=["contracts"], subject=user_id)


def _user_id() -> str:
    tok = get_access_token()
    if tok is None or not tok.subject:
        raise ToolError("Not authenticated")
    return tok.subject


async def _owned_contract(db, contract_id: str, user_id: str) -> Contract:  # type: ignore[no-untyped-def]
    res = await db.execute(select(Contract).where(Contract.id == contract_id, Contract.owner_id == user_id))
    contract = res.scalars().first()
    if not contract:
        raise ToolError(f"Contract '{contract_id}' not found")
    return contract


async def _owned_deal(db, deal_id: str, user_id: str) -> DealMap:  # type: ignore[no-untyped-def]
    res = await db.execute(select(DealMap).where(DealMap.id == deal_id, DealMap.owner_id == user_id))
    deal = res.scalars().first()
    if not deal:
        raise ToolError(f"Deal map '{deal_id}' not found")
    return deal


def build_mcp_server() -> MCPServer:
    base = settings.PUBLIC_BASE_URL.rstrip("/")
    mcp = MCPServer(
        name="contractmind",
        title="ContractMind Legal Intelligence",
        version=settings.APP_VERSION,
        instructions=(
            "Contract review tools. Every answer is grounded in quoted contract text. "
            "Contract and deal IDs come from list_contracts and list_deal_maps."
        ),
        token_verifier=ContractMindTokenVerifier(),
        # Tokens are ContractMind's own signed JWTs (one issuer, one resource), checked by
        # ContractMindTokenVerifier, so the SDK's cross-resource audience check is not used.
        auth=AuthSettings(
            issuer_url=base,
            resource_server_url=f"{base}/mcp",
            required_scopes=["contracts"],
            validate_token_resource=False,
        ),
    )

    @mcp.tool(description="List the caller's contracts with their analysis status.", annotations=READ_ONLY)
    async def list_contracts() -> list[dict[str, Any]]:
        uid = _user_id()
        async with AsyncSessionLocal() as db:
            res = await db.execute(select(Contract).where(Contract.owner_id == uid).order_by(Contract.created_at.desc()))
            return [{"id": c.id, "title": c.title, "status": c.status, "overall_risk_score": c.overall_risk_score}
                    for c in res.scalars().all()]

    @mcp.tool(description="Run the four-agent review (AI risk review with quoted evidence, opposing counsel, "
                          "redlines, obligations) on one of the caller's contracts.")
    async def analyze_contract(contract_id: str) -> dict[str, Any]:
        uid = _user_id()
        llm_rate_limiter.check(uid)
        async with AsyncSessionLocal() as db:
            contract = await _owned_contract(db, contract_id, uid)
            updated = await run_contract_analysis(db, contract)
            return {
                "contract_id": updated.id,
                "overall_risk_score": updated.overall_risk_score,
                "risks": [
                    {"category": r.get("category"), "severity": r.get("severity"), "section": r.get("section_number"),
                     "evidence_quote": r.get("evidence_quote"), "detected_by": r.get("detected_by")}
                    for r in (updated.identified_risks or [])
                ],
                "redline_count": len(updated.redlines or []),
            }

    @mcp.tool(description="Search one of the caller's contracts for the passages most relevant to a question.",
              annotations=READ_ONLY)
    async def query_contract_rag(contract_id: str, query: str, n_results: int = 4) -> list[dict[str, Any]]:
        uid = _user_id()
        async with AsyncSessionLocal() as db:
            await _owned_contract(db, contract_id, uid)
            return await rag_engine.query_similar(db, contract_id, query, n_results=max(1, min(n_results, 10)))

    @mcp.tool(description="Search 7,393 real precedent clauses from 382 EDGAR-filed contracts "
                          "(CUAD v1, The Atticus Project, CC BY 4.0). Returns clause text, category and source.",
              annotations=READ_ONLY)
    async def query_legal_precedents(query: str, n_results: int = 3) -> list[dict[str, Any]]:
        _user_id()
        return rag_engine.query_knowledge_base(query, n_results=max(1, min(n_results, 10)))

    @mcp.tool(description="Check one of the caller's contracts against its assigned corporate playbook.",
              annotations=READ_ONLY)
    async def check_playbook_compliance(contract_id: str) -> dict[str, Any]:
        uid = _user_id()
        async with AsyncSessionLocal() as db:
            contract = await _owned_contract(db, contract_id, uid)
            pb = (await db.execute(select(Playbook).where(Playbook.name == contract.playbook_name))).scalars().first()
            return evaluate_playbook_compliance(contract, pb)

    @mcp.tool(description="Find contradictions between two or more of the caller's contracts.", annotations=READ_ONLY)
    async def detect_deal_room_conflicts(contract_ids: list[str]) -> dict[str, Any]:
        uid = _user_id()
        async with AsyncSessionLocal() as db:
            res = await db.execute(select(Contract).where(Contract.id.in_(contract_ids), Contract.owner_id == uid))
            contracts = list(res.scalars().all())
            if len(contracts) < 2:
                raise ToolError("Provide at least 2 of your contract IDs")
            return analyze_deal_room_conflicts(contracts)

    @mcp.tool(description="Export a contract's obligations as an iCalendar (RFC 5545) file body.",
              annotations=READ_ONLY)
    async def export_obligations_ics(contract_id: str) -> str:
        uid = _user_id()
        async with AsyncSessionLocal() as db:
            return generate_obligations_ics(await _owned_contract(db, contract_id, uid))

    @mcp.tool(description="List the caller's Deal Maps (cited knowledge graphs of multi-document deals).",
              annotations=READ_ONLY)
    async def list_deal_maps() -> list[dict[str, Any]]:
        uid = _user_id()
        async with AsyncSessionLocal() as db:
            res = await db.execute(select(DealMap).where(DealMap.owner_id == uid).order_by(DealMap.created_at.desc()))
            return [{"id": d.id, "title": d.title, "documents": [x["doc_type"] for x in d.documents]}
                    for d in res.scalars().all()]

    @mcp.tool(description="For a Deal Map, return which clause actually governs each topic (liability, payment, "
                          "governing law, confidentiality), with the quoted clauses that decide it. Conflicts no "
                          "clause resolves are reported for lawyer review.", annotations=READ_ONLY)
    async def get_effective_terms(deal_id: str) -> list[dict[str, Any]]:
        uid = _user_id()
        async with AsyncSessionLocal() as db:
            return (await _owned_deal(db, deal_id, uid)).effective_terms

    @mcp.tool(description="Simulate an event across a Deal Map and return dated consequences, each citing its "
                          "clause. event: terminate_convenience | terminate_breach | change_of_control | data_breach; "
                          "document_type: e.g. MSA; start_date: YYYY-MM-DD (default today).", annotations=READ_ONLY)
    async def simulate_deal_event(deal_id: str, event: str, document_type: str = "MSA",
                                  start_date: str | None = None) -> dict[str, Any]:
        uid = _user_id()
        if event not in deal_graph.EVENTS:
            raise ToolError(f"event must be one of {sorted(deal_graph.EVENTS)}")
        try:
            start = date.fromisoformat(start_date) if start_date else date.today()
        except ValueError as exc:
            raise ToolError("start_date must be YYYY-MM-DD") from exc
        async with AsyncSessionLocal() as db:
            deal = await _owned_deal(db, deal_id, uid)
            docs = [{**d, "text": ""} for d in deal.documents]
            return deal_graph.simulate(docs, event, document_type, start)

    return mcp


def build_mcp_asgi(mcp: MCPServer):  # type: ignore[no-untyped-def]
    """Streamable HTTP app served at the mount point's root ("/mcp" when mounted)."""
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=bool(settings.MCP_ALLOWED_HOSTS),
        allowed_hosts=[h.strip() for h in settings.MCP_ALLOWED_HOSTS.split(",") if h.strip()],
        allowed_origins=[o for o in settings.CORS_ORIGIN_LIST if o != "*"],
    )
    return mcp.streamable_http_app(
        streamable_http_path="/", stateless_http=True, json_response=True, transport_security=security,
    )


class LazyMCPApp:
    """ASGI wrapper that serves MCP whether or not the host ran the app lifespan.

    Normally FastAPI's lifespan starts the SDK session manager once. If a serverless
    host skips lifespan events, each request gets a fresh stateless server instead.
    """

    def __init__(self) -> None:
        self.server = build_mcp_server()
        self.app = build_mcp_asgi(self.server)
        self.running = False

    @contextlib.asynccontextmanager
    async def run(self):  # type: ignore[no-untyped-def]
        """Start a fresh SDK session manager for one app lifespan (a manager can only run once)."""
        self.server = build_mcp_server()
        self.app = build_mcp_asgi(self.server)
        async with self.server.session_manager.run():
            self.running = True
            try:
                yield
            finally:
                self.running = False

    async def __call__(self, scope, receive, send):  # type: ignore[no-untyped-def]
        if scope["type"] == "lifespan":
            return
        if self.running:
            await self.app(scope, receive, send)
            return
        fresh = build_mcp_server()
        app = build_mcp_asgi(fresh)
        async with fresh.session_manager.run():
            await app(scope, receive, send)


mcp_app = LazyMCPApp()

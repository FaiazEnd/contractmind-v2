# 🏛️ ContractMind v2.0 — The Ultimate Master Architecture & Reproduction Prompt (A-Z)

> **Document Version:** 2.2.0  
> **Target Project:** ContractMind v2.0 (Autonomous Multi-Agent Legal Intelligence, Negotiation, Deal Map & Deal Room Suite)  
> **Track:** JusticeSphere_AI — AI Builders Congress 2026  
> **Repository:** [https://github.com/FaiazEnd/contractmind-v2](https://github.com/FaiazEnd/contractmind-v2)

---

```markdown
You are an elite Principal AI Systems Architect and Legal Tech Engineer.
Build "ContractMind v2.0" from scratch: an enterprise-grade, autonomous multi-agent legal intelligence platform that ingests commercial contracts, runs whole-contract AI risk review with verbatim-quote evidence guardrails and independent model verification alongside a deterministic regex baseline, conducts adversarial negotiation debate, synthesizes consensus redlines with authentic Word Track Changes, extracts structured obligation matrices, builds cited multi-document Deal Map knowledge graphs with effective-term resolution and event cascade simulation, enables side-by-side synchronized document review, provides an in-studio Grounded Legal AI Copilot backed by 7,393 real CUAD v1 clauses, evaluates custom playbook compliance scores, enforces JWT authentication with per-user ownership isolation and rate limiting, and empowers lawyers to filter redlines, interactively accept/reject clause revisions, and rewrite prompt instructions to regenerate redlines on demand.

Implement the system strictly following the exact architectural specifications, data models, agent graphs, security controls, styling design system, and API protocols below.

================================================================================
TABLE OF CONTENTS
================================================================================
1. High-Level Architecture & Technical Stack
2. Directory Structure & File Hierarchy
3. Database Models & Schema Specifications
4. Security, Authentication, Ownership Isolation & Abuse Controls
5. PDF Ingestion, Table Extraction & PII Redaction
6. Retrieval Engine & CUAD v1 Precedent Corpus (Measured Benchmarks)
7. Multi-Agent StateGraph Pipeline, Evidence Guardrails & Verifier Role
8. Role-Based Multi-Provider LLM Gateway & Fallback Simulator
9. Word (.docx) OpenXML Track Changes & Clean Executable Export Engine
10. RFC 5545 iCalendar (.ics) Obligation & Cascade Deadlines Sync Engine
11. Model Context Protocol (MCP) Server
12. Token & Cost Telemetry Engine
13. Interactive Redline Decisions, AI Prompt Rewriting & Risk-Level Filtering
14. Synchronized Dual-Pane Document Canvas & Side-by-Side Review
15. Grounded Legal AI Copilot & CFO Briefing Generator
16. Deal Map Cited Knowledge Graph, Cascade Simulator & Deal Room Analyzer
17. Playbook Rule Adherence & Policy Deviation Scorer
18. FastAPI REST API & Streaming Endpoints
19. Frontend: Alpine.js, Compiled Tailwind CSS & Cytoscape.js Deal Map Studio
20. Deployment, Evaluation Scripts & Verification Checklist

================================================================================
1. HIGH-LEVEL ARCHITECTURE & TECHNICAL STACK
================================================================================
- Backend Framework: FastAPI (Python 3.10+) with async endpoints and lifespan startup (security validation, schema init, and CUAD precedent indexing).
- Database:
  - Production / Cloud: PostgreSQL via async SQLAlchemy 2.0 + `asyncpg` + `pgvector` (`DATABASE_URL` / `POSTGRES_URL`, `NullPool` + `statement_cache_size=0` for Neon/PgBouncer, `pg_advisory_xact_lock` for safe serverless cold-start migrations).
  - Local Dev / Fallback: SQLite via `aiosqlite` (`backend/data/contractmind.db`, or `/tmp/contractmind.db` if `VERCEL=1` without `DATABASE_URL`).
- Retrieval & Precedent Engine:
  - Section- and sentence-aware chunking (up to 900 chars, never splitting mid-sentence or across sections) persisted in `contract_chunks` (`pgvector` `vector(256)` on Postgres, JSON + numpy on SQLite).
  - BM25 lexical ranking + optional dense embeddings (`wordllama`) fused via weighted Reciprocal Rank Fusion (RRF). Dense weights default to `0.0` based on CUAD v1 dev/test benchmarks (`docs/RETRIEVAL_BENCHMARK.md`).
  - Precedent corpus: **7,393 real commercial contract clauses** from **CUAD v1** (The Atticus Project, CC BY 4.0) stored in `backend/app/data/cuad_precedents.json` + precomputed `cuad_precedents_emb.npy`.
- Document Processing: PyMuPDF (`pymupdf>=1.24.10,<2` to stay within Vercel bundle limits) for text and Markdown table extraction, `python-docx` with custom OpenXML manipulation for Track Changes and Clean execution drafts.
- Security & Multi-Tenancy:
  - Mandatory Bearer JWT authentication across all `/api/v1/*` (except `/api/v1/auth/*`) and `/mcp*` routes, with automatic private guest workspaces (`POST /api/v1/auth/guest`) for zero-friction studio demos.
  - Direct `bcrypt` password hashing (72-byte UTF-8 safe, compatible with `bcrypt>=4.0` / `5.x`), per-user `owner_id` ownership checks (returning 404 on foreign IDs), `ADMIN_TOKEN` / `role == "admin"` guards on global config/reset routes, sliding-window LLM rate limiting (`20/min`), upload file-signature + size validation (`MAX_UPLOAD_MB=10`), and production startup refusal if `SECRET_KEY` is default or `< 32` chars.
- Agent Architecture: Sequential `StateGraph` with 4 specialized nodes:
  1. Auditor Agent: Whole-contract batched LLM risk classifier (`clause_classifier.py`) with verbatim-quote evidence guardrail + independent `verifier` model + 10-category deterministic regex baseline.
  2. Opposing Counsel Agent: Counterparty negotiator defending commercial vendor leverage.
  3. Redline Synthesizer Agent: Consensus arbiter drafting balanced redlines (batched for speed, grounded in CUAD v1 precedents) and computing word-level diffs + composite risk score.
  4. Obligation Extractor Agent: Calendar matrix, obligor/recipient roles, triggers, and breach penalties.
- Multi-Document Intelligence:
  - **Deal Map**: Cited cross-document knowledge graph (MSA, SOW, DPA, Order Form, etc.), effective-term resolution across precedence/amendments, and dated event cascade simulator with `.ics` export.
  - **Deal Room Contradiction Analyzer**: Fast deterministic cross-contract conflict audit (liability caps, governing law, termination cure windows, order of precedence, AI data training leaks).
- Protocol: Model Context Protocol server built on the official MCP Python SDK (`mcp>=2.3`, `MCPServer`) at `/mcp` — Streamable HTTP (stateless, JSON responses), Bearer-token auth with RFC 9728 protected-resource metadata, 10 owner-scoped tools including the Deal Map tools.
- Frontend: Single-Page Application (SPA) built with Alpine.js 3.14, **compiled Tailwind CSS** (`frontend/styles/tailwind.config.js` → `vendor/app.css`, no Play CDN), vendored **Cytoscape.js** (`vendor/cytoscape.min.js`) for Deal Map graphs, FontAwesome 6, Plus Jakarta Sans, and JetBrains Mono.
- Deployment: Configured for both local 1-click launch (`launch.py` / `run_contractmind.bat`) and Vercel Multi-Service deployment (`vercel.json`).

================================================================================
2. DIRECTORY STRUCTURE & FILE HIERARCHY
================================================================================
Create and maintain the following directory layout:
├── backend/
│   ├── app/
│   │   ├── agents/
│   │   │   ├── nodes/
│   │   │   │   ├── auditor_agent.py
│   │   │   │   ├── obligation_agent.py
│   │   │   │   ├── opposing_agent.py
│   │   │   │   └── redline_agent.py
│   │   │   ├── clause_classifier.py
│   │   │   ├── graph.py
│   │   │   ├── llm_client.py
│   │   │   └── state.py
│   │   ├── api/
│   │   │   ├── v1/
│   │   │   │   ├── analysis.py
│   │   │   │   ├── auth.py
│   │   │   │   ├── contracts.py
│   │   │   │   ├── copilot.py
│   │   │   │   ├── deals.py
│   │   │   │   ├── playbook.py
│   │   │   │   └── stream.py
│   │   │   └── deps.py
│   │   ├── core/
│   │   │   └── security.py
│   │   ├── data/
│   │   │   ├── ATTRIBUTION.md
│   │   │   ├── cuad_precedents.json
│   │   │   ├── cuad_precedents_emb.npy
│   │   │   └── demo_deal_facts.json
│   │   ├── mcp_server/
│   │   │   └── server.py
│   │   ├── models/
│   │   │   ├── audit.py
│   │   │   ├── chunk.py
│   │   │   ├── contract.py
│   │   │   ├── deal.py
│   │   │   └── user.py
│   │   ├── schemas/
│   │   │   ├── contract_schemas.py
│   │   │   ├── obligation_schemas.py
│   │   │   ├── playbook_schemas.py
│   │   │   └── risk_schemas.py
│   │   ├── services/
│   │   │   ├── calendar_service.py
│   │   │   ├── cross_contract_service.py
│   │   │   ├── deal_graph.py
│   │   │   ├── diff_engine.py
│   │   │   ├── embeddings.py
│   │   │   ├── export_service.py
│   │   │   ├── lexical.py
│   │   │   ├── orchestrator.py
│   │   │   ├── pdf_processor.py
│   │   │   ├── playbook_engine.py
│   │   │   ├── rag_engine.py
│   │   │   ├── sample_contracts.py
│   │   │   └── sample_deal.py
│   │   ├── config.py
│   │   ├── database.py
│   │   └── main.py
│   ├── scripts/
│   │   ├── build_cuad_corpus.py
│   │   ├── build_demo_deal_facts.py
│   │   ├── eval_retrieval.py
│   │   └── eval_risk_detection.py
│   ├── static/
│   │   ├── vendor/
│   │   │   ├── app.css
│   │   │   ├── cytoscape.LICENSE
│   │   │   └── cytoscape.min.js
│   │   └── index.html
│   ├── tests/
│   │   ├── test_agents.py
│   │   ├── test_api_e2e.py
│   │   ├── test_classifier.py
│   │   ├── test_deal_map.py
│   │   ├── test_pdf_processing.py
│   │   ├── test_rag.py
│   │   └── test_security.py
│   ├── .env.example
│   └── requirements.txt
├── docs/
│   ├── RETRIEVAL_BENCHMARK.md
│   ├── RISK_DETECTION_EVAL.md
│   ├── retrieval_benchmark_dev.json
│   ├── retrieval_benchmark_test.json
│   └── risk_detection_eval_reasoning_20261210_run1.json
├── frontend/
│   ├── app/
│   │   └── route.ts
│   ├── public/
│   │   ├── vendor/
│   │   │   ├── app.css
│   │   │   ├── cytoscape.LICENSE
│   │   │   └── cytoscape.min.js
│   │   └── index.html
│   ├── styles/
│   │   ├── input.css
│   │   └── tailwind.config.js
│   ├── package.json
│   └── next.config.js
├── launch.py
├── run_contractmind.bat
└── vercel.json

================================================================================
3. DATABASE MODELS & SCHEMA SPECIFICATIONS
================================================================================
Implement in `backend/app/models/`:
1. `User` (`user.py`):
   - `id`: String(36), UUID primary key
   - `email`: String(255), unique
   - `full_name`: String(255)
   - `hashed_password`: String(255) (direct `bcrypt`)
   - `role`: String(50) (`"user"`, `"guest"`, `"admin"`)
   - `is_active`: Boolean, default True
2. `Contract` (`contract.py`):
   - `id`: String(36), UUID primary key
   - `owner_id`: String(36), indexed, nullable (enforced for per-user isolation)
   - `title`: String(255)
   - `original_filename`: String(255)
   - `file_path`: String(500)
   - `status`: String(50), default `"uploaded"`
   - `error_message`: Text, nullable
   - `raw_text`: Text (PII-redacted)
   - `playbook_name`: String(100), default `"Standard Corporate Playbook"`
   - `overall_risk_score`: Float, default `0.0` (0–100 scale)
   - `extracted_sections`, `identified_risks`, `debate_transcript`, `redlines`, `obligations`, `risk_summary`: JSON
   - `created_at`, `updated_at`: DateTime with UTC timezone
3. `ContractChunk` (`chunk.py`):
   - `id`: Integer, autoincrement primary key
   - `contract_id`: String(36), ForeignKey(`contracts.id`, `ondelete="CASCADE"`), indexed
   - `chunk_index`: Integer
   - `section_number`: String(32)
   - `title`: String(255)
   - `text`: Text
   - `embedding`: `EmbeddingType` (`pgvector` `Vector(256)` on PostgreSQL, JSON list on SQLite)
4. `DealMap` (`deal.py`):
   - `id`: String(36), UUID primary key
   - `owner_id`: String(36), indexed, nullable=False
   - `title`: String(255)
   - `contract_ids`: JSON (list of contract IDs)
   - `documents`: JSON (list of doc payloads with extracted facts & extraction metadata)
   - `graph`: JSON (nodes and cited edges)
   - `effective_terms`: JSON (resolved effective terms & conflict flags)
   - `created_at`: DateTime with UTC timezone
5. `Playbook` (`contract.py`):
   - `id`: String(36), UUID primary key
   - `name`: String(100), unique
   - `description`: Text
   - `rules`: JSON (category, standard_requirement, unacceptable_terms, preferred_fallback, severity_if_missing)
   - `is_default`: Boolean, default False
6. `AuditLog` (`audit.py`):
   - `id`: String(36), UUID primary key
   - `contract_id`: String(36), indexed
   - `agent_name`, `action`, `model_name`: String(100)
   - `prompt_tokens`, `completion_tokens`, `total_tokens`: Integer
   - `latency_ms`, `estimated_cost_usd`: Float
   - `timestamp`: DateTime with UTC timezone

================================================================================
4. SECURITY, AUTHENTICATION, OWNERSHIP ISOLATION & ABUSE CONTROLS
================================================================================
Implement in `backend/app/core/security.py`, `backend/app/api/deps.py`, and `backend/app/api/v1/auth.py`:
- Password Hashing: Direct `bcrypt` (`bcrypt.hashpw` / `bcrypt.checkpw`) with UTF-8 72-byte slicing (`_bcrypt_secret`) for `bcrypt>=4.0` / `5.x` compatibility without `passlib`.
- JWT Bearer Auth: `create_access_token` / `decode_access_token` (HS256, `ACCESS_TOKEN_EXPIRE_MINUTES=1440`).
- Route Protection:
  - Every `/api/v1/*` router (except `/api/v1/auth/*`) and `/mcp*` requires `Depends(get_current_user)`.
  - Public routes remain `/health`, `/`, `/studio`, `/vendor/*`, and `/api/v1/auth/{register,token,guest}`.
  - Seamless Demo UX: Frontend automatically requests a private guest workspace token via `POST /api/v1/auth/guest` and stores it in `localStorage` (`cm_token`).
- Ownership Isolation: `get_contract_or_404` filters by `(Contract.id == contract_id, Contract.owner_id == user.id)` and returns `404` for foreign IDs to prevent ID enumeration. `DealMap` queries enforce `DealMap.owner_id == user.id`.
- Admin Protection: `require_admin` allows `user.role == "admin"` or constant-time `hmac.compare_digest` match on `X-Admin-Token` (`ADMIN_TOKEN`) for global LLM config updates and audit log resets.
- Abuse & Upload Controls:
  - `RateLimiter` (`rate_limit_llm`, default `LLM_RATE_LIMIT_PER_MINUTE=20`) enforces sliding-window per-user rate limits (429 + `Retry-After`) on LLM-triggering routes.
  - Upload validation checks extension + magic bytes (`%PDF-`, `PK\x03\x04` for DOCX, valid non-binary UTF-8 for TXT) and `MAX_UPLOAD_MB` (default 10 MB).
  - Production startup guard (`settings.validate_security()`): Refuses to boot when `VERCEL=1` or `ENVIRONMENT=production` if `SECRET_KEY` is still default or `< 32` characters.
  - CORS: Configured via `CORS_ORIGINS` (`allow_credentials=False` since auth uses Bearer headers).

================================================================================
5. PDF INGESTION, TABLE EXTRACTION & PII REDACTION
================================================================================
Implement in `backend/app/services/pdf_processor.py`:
- Use PyMuPDF (`fitz` / `pymupdf>=1.24.10,<2`).
- Table Extraction: Call `page.find_tables()`, format extracted tables into valid GitHub Flavored Markdown tables.
- PII Redactor (`redact_pii`):
  - US SSN: `\b\d{3}-\d{2}-\d{4}\b` → `[REDACTED_SSN]`
  - Tax ID / EIN: `\b\d{2}-\d{7}\b` → `[REDACTED_EIN]`
  - Credit Card: `\b(?:\d{4}[ -]?){3}\d{4}\b` → `[REDACTED_CC]`
  - Bank Account Number: `\b\d{8,17}\b` → `[REDACTED_BANK_ACCT]`
- Section Segmentation: Match `Section X`, `Article X`, or numeric headers (`1.`, `2.1`, `3.1.2`), preserving page offsets and returning redacted `raw_text` and structured `sections`.

================================================================================
6. RETRIEVAL ENGINE & CUAD v1 PRECEDENT CORPUS (MEASURED BENCHMARKS)
================================================================================
Implement in `backend/app/services/rag_engine.py`, `lexical.py`, and `embeddings.py`:
- Sentence-Aware Chunking (`chunk_section_text`):
  - Splits sections into sentences and packs chunks up to `MAX_CHUNK_CHARS = 900` without cutting mid-sentence or crossing section boundaries, prefixed with `[Section {num}: {title}]`.
  - Redacts PII before chunking and persists chunks + embeddings in `contract_chunks` (DB-backed so multiple serverless instances share the same index; purged via cascade/delete on contract removal).
- CUAD v1 Precedent Corpus (`backend/app/data/cuad_precedents.json`, `cuad_precedents_emb.npy`, `ATTRIBUTION.md`):
  - Built offline via `backend/scripts/build_cuad_corpus.py` from 408 CUAD v1 train-split contracts (The Atticus Project, CC BY 4.0): **7,393 real commercial clauses** (102 test-split contracts held out strictly for evaluation).
- Hybrid Ranking & Measured Benchmarks (`backend/scripts/eval_retrieval.py`, `docs/RETRIEVAL_BENCHMARK.md`):
  - Ranks via BM25 (`lexical.py`, stopwords + stemming) fused with optional dense embeddings (`wordllama-l2-supercat-256`) using weighted Reciprocal Rank Fusion (RRF).
  - Measured on **102 held-out CUAD test contracts (799 queries)**: improved from v2.0 baseline (`Recall@1: 0.145`, `Recall@5: 0.332`, `MRR@5: 0.208`) to **`Recall@1: 0.499`, `Recall@5: 0.773`, `MRR@5: 0.607`** (`RAG_DENSE_WEIGHT_CONTRACT=0.0`, `RAG_DENSE_WEIGHT_PRECEDENTS=0.0`).

================================================================================
7. MULTI-AGENT STATEGRAPH PIPELINE, EVIDENCE GUARDRAILS & VERIFIER ROLE
================================================================================
Implement in `backend/app/agents/`:
Four persona nodes running sequentially through `StateGraph` (`graph.py`):
1. `auditor_node` (`auditor_agent.py` + `clause_classifier.py`):
   - **Whole-Contract AI Classification**: Splits sections into batches (up to 3 batches × 60k chars, splitting long sections at 12k chars) and runs the `reasoning` model to return structured JSON risk findings with verbatim quotes.
   - **Evidence Guardrail**: Keeps a finding only if its category is in the taxonomy, its section exists (re-anchoring misattributed quotes if found in another section), and its verbatim quote (≥ 20 normalized chars) actually appears in the contract. Invented quotes are rejected.
   - **Independent Verifier Role**: A separate `verifier` model checks AI-only findings (not also caught by regex) using only the quote and category definition.
   - **Deterministic Regex Baseline**: 10 enterprise risk categories (Uncapped Indemnification, Consequential Damages Waiver Missing, AI Model Training on Proprietary Data, Auto-Renewal Without Notice Trap, Immediate Termination Without Cure Window, Unlimited Audit Rights, Asymmetric Attorney Fee Shifting, Non-Compete / Exclusivity Overbreadth, Broad Data Exfiltration / Subprocessor Shield, Liquidated Damages Penalty Trap). Findings caught by both AI and rules are marked confirmed; rule-only findings remain when offline/fallback.
   - **Measured Accuracy (`backend/scripts/eval_risk_detection.py`, `docs/RISK_DETECTION_EVAL.md`)**: Evaluated on 18 held-out CUAD test contracts (12 categories) → **Precision `0.862`, Recall `0.848`, F1 `0.855`**, `0.94` evidence overlap, 14/83 ungrounded quotes rejected by guardrail.
2. `opposing_node` (`opposing_agent.py`):
   - Formulates counterparty commercial rebuttals using the `fast` model role and logs arguments to `debate_transcript`.
3. `redline_node` (`redline_agent.py`):
   - Queries CUAD v1 precedents and synthesizes balanced consensus redlines (batched for lower latency), computes word-level diff tokens via `diff_engine`, and computes composite `overall_risk_score`.
4. `obligation_node` (`obligation_agent.py`):
   - Extracts structured operational commitments (Payment, Security Audit, Data Deletion, Insurance, Service Credits, Notice Requirements) with timeline hints, obligors, recipients, and breach penalties.

================================================================================
8. ROLE-BASED MULTI-PROVIDER LLM GATEWAY & FALLBACK SIMULATOR
================================================================================
Implement in `backend/app/agents/llm_client.py` and `backend/app/config.py`:
- Role-Based Candidate Lists (`provider:model` comma-separated):
  - `reasoning`: Risk classification, redline synthesis, Copilot Q&A (default: `gemini:gemini-3.5-flash,gemini:gemini-3.1-flash-lite,gemini:gemini-3.8-flash`).
  - `verifier`: Independent check of AI-only findings (default: `gemini:gemini-3.5-flash-lite,gemini:gemini-3.1-flash-lite`).
  - `fast`: Short narrative statements and summaries (default: `gemini:gemini-3.1-flash-lite,gemini:gemini-3.5-flash-lite`).
  - `GEMINI_THINKING_LEVEL=low` for interactive latency.
- Supported Providers:
  1. Google Gemini (`GEMINI_API_KEY`)
  2. Local Ollama (`OLLAMA_BASE_URL`, e.g. `qwen3.5:4b`, `llama3.2`, `mistral`)
  3. OpenAI (`OPENAI_API_KEY`)
  4. Anthropic (`ANTHROPIC_API_KEY`)
  5. OpenAI-Compatible (`compat` via `OPENAI_COMPAT_BASE_URL` & `OPENAI_COMPAT_API_KEY` — Groq, GitHub Models, OpenRouter, etc.)
- Transparent Retries & Deterministic Fallback: Retries transient failures, logs and surfaces provider errors on `LLMResult.errors`, and falls back to caller-supplied deterministic templates (`is_fallback=True`, `model="contractmind-legal-sim"`) so offline/unkeyed environments never break.

================================================================================
9. WORD (.DOCX) OPENXML TRACK CHANGES & CLEAN EXECUTABLE EXPORT ENGINE
================================================================================
Implement in `backend/app/services/export_service.py`:
1. Track Changes DOCX (`export_to_docx`):
   - Injects native OpenXML `<w:del>` (crimson `#DC2626` strikethrough) and `<w:ins>` (emerald `#16A34A` underline) revisions authored by `"ContractMind Legal AI"`.
   - Includes summary overview table (Section, Severity, Redline Type, Decision Status) and respects Accept/Reject decisions.
2. Clean Executable DOCX (`export_clean_docx`):
   - Bakes accepted/recommended redlines directly into final execution-ready contract text with zero markup tags.

================================================================================
10. RFC 5545 iCALENDAR (.ICS) OBLIGATION & CASCADE DEADLINES SYNC ENGINE
================================================================================
Implement in `backend/app/services/calendar_service.py`:
- Generates RFC 5545 `.ics` calendar events from extracted contract obligations (`GET /api/v1/analysis/{id}/export/calendar`) and from Deal Map simulated cascade timelines (`GET /api/v1/deals/{deal_id}/simulate.ics`).
- Standard `SUMMARY`, `DESCRIPTION` (clause citation, obligor, recipient, trigger, breach penalty), `DTSTART`/`DTEND`, and `STATUS: CONFIRMED`.

================================================================================
11. MODEL CONTEXT PROTOCOL (MCP) SERVER
================================================================================
Implement in `backend/app/mcp_server/server.py` using the official MCP Python SDK (`mcp>=2.3,<3`, `MCPServer`):
- Transport: Streamable HTTP at `/mcp`, `stateless_http=True`, `json_response=True` (no sticky sessions, works on serverless). The SDK session manager is started in the FastAPI lifespan; a lazy per-request fallback covers runtimes that skip lifespan.
- Mounting (`backend/app/main.py`): a small ASGI dispatcher sends `/mcp` and `/mcp/*` to the MCP app and `/.well-known/oauth-protected-resource*` to its metadata route; everything else goes to the FastAPI app. `vercel.json` rewrites `/.well-known/oauth-protected-resource(.*)` to the backend.
- Auth: `ContractMindTokenVerifier` validates ContractMind's own JWTs (same tokens as the REST API, incl. guest tokens) and grants scope `contracts`. `AuthSettings(issuer_url=PUBLIC_BASE_URL, resource_server_url=PUBLIC_BASE_URL + "/mcp", required_scopes=["contracts"], validate_token_resource=False)`. Missing/invalid token → `401` with `WWW-Authenticate: Bearer ... resource_metadata=...`; metadata served at `/.well-known/oauth-protected-resource/mcp` (RFC 9728).
- DNS-rebinding protection: `TransportSecuritySettings` enabled when `MCP_ALLOWED_HOSTS` (comma-separated Host values) is set.
- 10 tools, all scoped to the caller's own contracts and deal maps (foreign IDs → "not found"); 9 carry `readOnlyHint=True`, `analyze_contract` writes analysis results:
  `list_contracts`, `analyze_contract`, `query_contract_rag`, `query_legal_precedents`, `check_playbook_compliance`, `detect_deal_room_conflicts`, `export_obligations_ics`, `list_deal_maps`, `get_effective_terms`, `simulate_deal_event`.
- Evidence: official conformance suite (`@modelcontextprotocol/conformance` 0.1.16: server-initialize, ping, tools-list, dns-rebinding-protection all pass) and MCP Inspector CLI tool calls — see `docs/MCP_CONFORMANCE.md` and `docs/evidence/mcp_conformance/`. `backend/scripts/mcp_auth_proxy.py` is a local test proxy that adds a bearer token for tools that cannot send one.

================================================================================
12. TOKEN & COST TELEMETRY ENGINE
================================================================================
Implement in `backend/app/models/audit.py`:
- Tracks measured `time.time()` latency, prompt/completion/total tokens, and estimated USD cost per agent/role invocation in `AuditLog`.
- Pricing table supports Gemini Flash/Pro, OpenAI GPT-4o/mini, Anthropic Claude, and `$0.00` for local Ollama / simulation fallback.

================================================================================
13. INTERACTIVE REDLINE DECISIONS, AI PROMPT REWRITING & RISK-LEVEL FILTERING
================================================================================
1. Risk & Decision Filtering: Filter pills (`ALL`, `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`) and decision pills (`ALL`, `PENDING`, `ACCEPTED`, `REJECTED`) with live badge counters.
2. Clause-Level Decisions: `PATCH /api/v1/analysis/{contract_id}/redlines/{redline_id}` (`{"accepted": true | false | null}`) and `POST /api/v1/analysis/{contract_id}/redlines/accept-all`.
3. On-Demand Prompt Rewriting: `POST /api/v1/analysis/{contract_id}/redlines/{redline_id}/regenerate` with `{"custom_prompt": "..."}` — calls `reasoning` LLM grounded in CUAD precedents, recomputes word-level diff tokens, resets decision to Pending, and logs to `debate_transcript`.

================================================================================
14. SYNCHRONIZED DUAL-PANE DOCUMENT CANVAS & SIDE-BY-SIDE REVIEW
================================================================================
Implement in `backend/static/index.html` (synced to `frontend/public/index.html`):
- Dual-column synchronized canvas: Original ingested sections (left) alongside consensus redline working draft with `.diff-del` (crimson) and `.diff-ins` (emerald) tokens (right).

================================================================================
15. GROUNDED LEGAL AI COPILOT & CFO BRIEFING GENERATOR
================================================================================
Implement in `backend/app/api/v1/copilot.py`:
- Endpoint: `POST /api/v1/copilot/{contract_id}/chat` (authenticated + rate-limited).
- Grounded in contract retrieval chunks (`rag_engine.query_similar`), synthesized redlines, and CUAD v1 precedents (`rag_engine.query_knowledge_base`).
- Returns answer, section citations (`[Section X]`), precedent excerpts, model used, and quick action chips (CFO Risk Summary, Pushback Email, Uncapped Indemnity Trap Check).

================================================================================
16. DEAL MAP CITED KNOWLEDGE GRAPH, CASCADE SIMULATOR & DEAL ROOM ANALYZER
================================================================================
1. **Deal Map (`backend/app/api/v1/deals.py`, `backend/app/services/deal_graph.py`, `sample_deal.py`, `demo_deal_facts.json`)**:
   - Extracts typed, verbatim-cited facts across 2–8 deal documents (MSA, SOW, DPA, Order Form, etc.) in `"ai"`, `"rules"`, or `"cached"` modes with quote guardrails.
   - Builds a cited cross-document knowledge graph (nodes + quoted evidence edges) rendered interactively with Cytoscape.js.
   - Resolves **effective terms** across precedence/amendment hierarchy and flags unresolvable conflicts instead of guessing.
   - **Cascade Simulator**: Simulates downstream multi-document consequences and dated deadlines for triggering events (e.g. MSA termination, breach, non-renewal) and exports `.ics` timelines.
2. **Deal Room Contradiction Analyzer (`backend/app/services/cross_contract_service.py`)**:
   - Endpoint: `POST /api/v1/analysis/deal-room/conflicts` evaluating 2+ user-owned contracts for conflicting liability caps, governing law discrepancies, termination cure asymmetries, missing order-of-precedence clauses, and cross-agreement AI data training leaks.

================================================================================
17. PLAYBOOK RULE ADHERENCE & POLICY DEVIATION SCORER
================================================================================
Implement in `backend/app/services/playbook_engine.py`:
- Endpoint: `GET /api/v1/analysis/{contract_id}/compliance/playbook`.
- Audits contract text and redline remediation against assigned corporate playbook rules, computing Adherence Score (0–100%), verdict (`STRONG COMPLIANCE`, `ACCEPTABLE WITH REDLINES`, `HIGH DEVIATION / HIGH RISK`), and rule-by-rule checklist.

================================================================================
18. FASTAPI REST API & STREAMING ENDPOINTS
================================================================================
Expose in `backend/app/main.py` and `api/v1/`:
- Auth (public except `/me`):
  - `POST /api/v1/auth/register`, `POST /api/v1/auth/token`, `POST /api/v1/auth/guest`, `GET /api/v1/auth/me`
- Contracts (authenticated, owner-scoped):
  - `POST /api/v1/contracts/upload` (rate-limited, file-signature + size validated)
  - `POST /api/v1/contracts/demo/{sample_type}` (`ma`, `cloud_dpa`, `joint_ip`, `msa`, `saas`, `nda`)
  - `GET /api/v1/contracts/`, `GET /api/v1/contracts/{id}`, `DELETE /api/v1/contracts/{id}` (purges file, DB row, audit logs, and `contract_chunks`)
- Analysis, Redlines, Compliance, Export & Telemetry (authenticated, owner-scoped; admin-only for global config/reset):
  - `POST /api/v1/analysis/{id}/trigger`, `GET /api/v1/stream/{id}`
  - `GET /api/v1/analysis/{id}/redlines`, `PATCH /api/v1/analysis/{id}/redlines/{redline_id}`, `POST /api/v1/analysis/{id}/redlines/accept-all`, `POST /api/v1/analysis/{id}/redlines/{redline_id}/regenerate`
  - `GET /api/v1/analysis/{id}/export/docx`, `GET /api/v1/analysis/{id}/export/clean`, `GET /api/v1/analysis/{id}/export/calendar`
  - `GET /api/v1/analysis/{id}/compliance/playbook`
  - `POST /api/v1/analysis/deal-room/conflicts`
  - `GET /api/v1/analysis/audit/summary`, `DELETE /api/v1/analysis/audit/reset` (admin)
  - `GET /api/v1/analysis/llm/config`, `POST /api/v1/analysis/llm/config` (admin)
- Deal Map (authenticated, owner-scoped):
  - `POST /api/v1/deals/demo`, `POST /api/v1/deals`, `GET /api/v1/deals`, `GET /api/v1/deals/{deal_id}`, `POST /api/v1/deals/{deal_id}/simulate`, `GET /api/v1/deals/{deal_id}/simulate.ics`
- Copilot & Playbooks (authenticated):
  - `POST /api/v1/copilot/{contract_id}/chat`, `GET/POST/DELETE /api/v1/playbook/*`
- MCP & System:
  - `POST /mcp` (MCP Streamable HTTP, Bearer token), `GET /.well-known/oauth-protected-resource/mcp`
  - `GET /health` (returns `status`, `version`, and `storage` mode), `GET /`, `GET /studio`, `/vendor/*`

================================================================================
19. FRONTEND: ALPINE.JS, COMPILED TAILWIND CSS & CYTOSCAPE.JS DEAL MAP STUDIO
================================================================================
Implement in `backend/static/index.html` and sync to `frontend/public/index.html`:
- **Compiled Tailwind CSS (No Play CDN)**:
  - Configured in `frontend/styles/tailwind.config.js` (resolving content paths relative to config) and `frontend/styles/input.css`, compiled into `backend/static/vendor/app.css` and `frontend/public/vendor/app.css`.
  - Vendored `cytoscape.min.js` served from `/vendor/cytoscape.min.js` (zero external CDN dependency for live demos).
- **Warm Editorial Alabaster, Terracotta & Espresso Design System**:
  - Canvas `#F6F3EE` (`sand-100`), pure white cards `#FFFFFF`, soft linen `#FAF8F5` (`sand-50`), hairline taupe `#EAE4DC` (`sand-200`), Terracotta accent `#8E5333` (`brand-600`), Deep Espresso `#1D1A18` (`ink-900`), semantic diff emerald `#059669` and crimson `#DC2626`.
- **Automatic Guest Auth & Navigation**:
  - `ensureToken()` obtains and persists a private guest Bearer token (`POST /api/v1/auth/guest`) so all authenticated API requests work seamlessly out of the box.
  - Views: **Ingestion Studio**, **Contract Studio** (Redlines, Side-by-Side, Playbook Check, AI Debate, Deadlines & Duties), **Deal Map** (Cytoscape.js cited graph, effective terms, cascade simulator + `.ics` download), and **Telemetry & Audits**, plus grounded Copilot drawer, Deal Room modal, 7-step guided tour, and frosted floating bottom dock.

================================================================================
20. DEPLOYMENT, EVALUATION SCRIPTS & VERIFICATION CHECKLIST
================================================================================
1. Local 1-Click Launch:
   - `run_contractmind.bat` / `python launch.py`: Initializes DB, starts Uvicorn on `0.0.0.0:8000`, opens `http://localhost:8000`.
2. Vercel Multi-Service Deployment (`vercel.json`):
   - Routes `/api/*`, `/mcp*`, `/health` to `backend` FastAPI service and `/*` to `frontend` Next.js service.
   - Required production env vars: `SECRET_KEY` (≥ 32 random chars), `DATABASE_URL` (PostgreSQL/Neon with `pgvector`), and at least one LLM key (e.g. `GEMINI_API_KEY`) or Ollama/compat config; optional `ADMIN_TOKEN`, `CORS_ORIGINS`, `PUBLIC_BASE_URL` (used in MCP auth metadata) and `MCP_ALLOWED_HOSTS`.
3. Reproducible Benchmarks (`backend/scripts/`):
   - `eval_retrieval.py` → `docs/RETRIEVAL_BENCHMARK.md`
   - `eval_risk_detection.py` → `docs/RISK_DETECTION_EVAL.md`
   - `build_cuad_corpus.py`, `build_demo_deal_facts.py`
4. Verification Checklist:
   1. [x] Zero hardcoded API keys in tracked files (`.env.example` documents all vars).
   2. [x] Production startup refuses default/short `SECRET_KEY`.
   3. [x] Mandatory JWT auth, private guest workspaces, per-user `owner_id` isolation, admin guards, and LLM rate limiting (`test_security.py`).
   4. [x] Direct `bcrypt` password hashing compatible with `bcrypt>=4.0` / `5.x`.
   5. [x] PyMuPDF table extraction to Markdown and PII redaction before DB storage and retrieval (`test_pdf_processing.py`).
   6. [x] Persistent Postgres + `pgvector` support with local SQLite fallback and cascade chunk purge on contract deletion (`test_rag.py`).
   7. [x] CUAD v1 corpus (7,393 clauses, CC BY 4.0 attribution) with measured BM25/RRF retrieval benchmark (`Recall@5 = 0.773`).
   8. [x] Whole-contract AI risk review with verbatim-quote evidence guardrail, independent verifier role, regex baseline, and measured CUAD eval (`F1 = 0.855`, `test_classifier.py`).
   9. [x] Interactive clause Accept/Reject, Accept-All, custom prompt rewriting, Track Changes `.docx`, Clean `.docx`, and `.ics` calendar exports (`test_api_e2e.py`).
   10. [x] Deal Map cited knowledge graph, effective-term resolution, cascade simulator + `.ics` export, and Cytoscape.js UI (`test_deal_map.py`).
   11. [x] Compiled Tailwind CSS (`vendor/app.css`) and synced `backend/static/index.html` ↔ `frontend/public/index.html`.
   12. [x] Full backend test suite (`pytest -v` in `backend/`) passes all 45 tests (incl. `tests/test_mcp.py`).
```

# ContractMind v2 master build prompt

- **Product** ContractMind v2.0 for JusticeSphere AI, AI Builders Congress 2026
- **Reference version** `labib-improvements` at `503945785e420c07dcf032d85eae714e18c7e6c3`
- **Repository** [FaiazEnd/contractmind-v2](https://github.com/FaiazEnd/contractmind-v2/tree/503945785e420c07dcf032d85eae714e18c7e6c3)

## 1. Build and verify the project in one run

Build a working contract review studio. A guest must be able to open a fictional contract and review its saved analysis, upload and analyze a new contract, compare edits, and export Word files. A guest must also be able to open a fictional deal, follow each Deal Map link back to a quoted clause, and simulate a deal event. Finish the build, run the checks in section 10, fix failures within scope, and report the commands and results you actually ran.

For an exact rebuild, use the reference commit for code, sample text, saved AI results, CUAD data, test cases, and visual assets. In an existing checkout, start by reading `AGENTS.md`, checking the branch and current changes, and keeping user edits. For a new checkout, run these commands from a parent directory with room for a new `contractmind-v2` folder.

```sh
git clone --branch labib-improvements https://github.com/FaiazEnd/contractmind-v2.git
cd contractmind-v2
git switch --detach 503945785e420c07dcf032d85eae714e18c7e6c3
```

This commit fixes the source version for reproduction. The frontend uses a lockfile. The Python requirements use version ranges, so later installs may pick different package releases. Use the current `labib-improvements` checkout for ongoing work. Read `AGENTS.md` before edits or commits. Keep secrets in local or host settings. Ask before changing the deployed app or the competition form. Keep private planning files outside the repo.

If starting with an empty repo and the reference code is unavailable, use sections 2–10 as the implementation spec. Implement in this order.

1. Set up configuration, database tables, auth, and file parsing.
2. Add chunk storage, CUAD search, the four review steps, and saved-demo loading.
3. Add review decisions, Word and calendar exports, Copilot, playbooks, and Deal Map.
4. Connect the REST routes, MCP tools, and browser studio. Add the startup and test workflow.
5. Run section 10 as a single acceptance pass. Record any check or file that could not be reproduced.

For that fallback, recover authentic data and assets from their sources where available. If provider access is missing, use the supplied saved files or the app's labeled fallback. The exact historical model output, review edits, and benchmark evidence require the original files. New runs can differ. Treat references to test counts and benchmark values as records of the reference version.

## 2. Source layout and runtime

- `backend/app/main.py` exports the ASGI app at `app.main:app`. FastAPI serves REST, `/health`, and the local studio. A small dispatcher passes MCP and MCP metadata requests to the SDK server. The FastAPI lifespan checks settings, initializes the database, loads precedents, and starts the MCP session manager.
- `backend/app/config.py` and `backend/.env.example` define settings. `backend/app/database.py` holds table setup and default playbooks. Put SQLAlchemy models under `models/` and Pydantic API types under `schemas/`.
- `backend/app/api/v1/` contains auth, contracts, analysis, Copilot, deal maps, playbooks, and progress streaming. Keep auth, owner checks, and data access shared between API paths. Put parsing, retrieval, orchestration, exports, and deal logic in `backend/app/services/`.
- `backend/app/agents/` contains the custom sequential StateGraph, model gateway, quote checks, and four review steps. `backend/app/mcp_server/server.py` serves the official MCP SDK tools.
- `backend/app/data/` holds `cuad_precedents.json`, `cuad_precedents_emb.npy`, `ATTRIBUTION.md`, `demo_deal_facts.json`, six `demo_analysis_<key>.json` files, and `legacy_demo_provenance.json`. The original fictional contract and deal text lives in `backend/app/services/sample_contracts.py` and `sample_deal.py`.
- `backend/scripts/` holds the corpus and demo builders, CUAD evaluators, and the local MCP test proxy. `backend/tests/` covers agents, quotes, file parsing, retrieval, security, REST, deal maps, and MCP. `.github/workflows/tests.yml` runs backend tests on pushes to `labib-improvements`.
- `backend/static/index.html` is the source for the Alpine.js studio. Keep it identical to `frontend/public/index.html`. Both public folders carry the same compiled Tailwind CSS, Cytoscape.js, and its license. `frontend/app/route.ts` serves that HTML from a small Next.js app for the Vercel layout.
- Use async SQLAlchemy, `aiosqlite`, `asyncpg`, pgvector, PyMuPDF, python-docx, lxml, WordLlama, NumPy, and the official MCP SDK. Use the versions in `backend/requirements.txt` and the committed frontend lockfile. Use Python 3.11 for the tested setup and keep PyMuPDF below 2 to fit the host's bundle limit.

### Storage and access

| Record | Fields and behavior to keep |
| --- | --- |
| User | UUID, unique email, full name, bcrypt password hash, role, and active flag |
| Contract | UUID, indexed owner ID, title, original filename, legacy file path, status and error, redacted text, playbook, risk score, the review data in JSON, saved run fields, and created and updated times |
| ContractChunk | Contract foreign key with cascade, chunk order, section ID and title, text, and a 256-number vector in pgvector or JSON on SQLite |
| DealMap | UUID, required owner ID, title, contract IDs, document facts and extraction details, cited graph, effective terms, and created time |
| Playbook | UUID, unique name, description, default flag, and rules with category, standard, unacceptable terms, fallback text, and severity |
| AuditLog | UUID, contract ID, agent, action, model, input and output token counts and total, time in milliseconds, estimated USD cost, and timestamp |

Prefer `DATABASE_URL`, then `POSTGRES_URL`, read from the process environment. For PostgreSQL, normalize hosted URLs for asyncpg, use the pooler-safe connection settings from `database.py`, and take a transaction-level advisory lock before schema setup and `CREATE EXTENSION IF NOT EXISTS vector`. Seed the default playbooks. SQLite uses `backend/data/contractmind.db` locally. Vercel's SQLite fallback uses `/tmp/contractmind.db` and loses data on a cold start. Add the missing `owner_id`, `saved_analysis_at`, and `saved_analysis_provenance` columns when opening older contract tables. Keep saved fields nullable.

Issue signed HS256 bearer tokens with a default 24-hour lifetime. Hash passwords with direct bcrypt and its 72-byte input handling. Use a separate user and token for each guest. Require an active user for protected REST calls and scope contracts, deals, review jobs, exports, audit reads, and MCP calls to their owner. Return 404 for a foreign contract or deal ID. Playbooks are shared among signed-in workspaces in this version.

Use `require_admin` for global settings changes and audit reset. The API accepts an admin user or a valid `X-Admin-Token` checked in constant time. Signed-in users can see model status without receiving API key values. The studio enables edits only for an admin profile, with disabled fields and a short message for other users. Apply the default 20 AI requests per minute per user per server instance with a 429 and `Retry-After` when exceeded. Keep bearer CORS support via `CORS_ORIGINS`. In production or on Vercel, reject the default signing secret and values under 32 characters.

## 3. Ingest, store, and search contracts

Accept multipart PDF, DOCX, and TXT on the upload route. Use file extension and signature or UTF-8 checks. Reject empty files and enforce the default 10 MB limit. Use PyMuPDF for PDF text and tables, python-docx for Word paragraphs and tables, and direct decoding for TXT. Convert tables to Markdown. Mask patterns for US Social Security numbers, US tax IDs, payment cards, and 8–17 digit account-like numbers. Keep section numbers, headings, and page references where available. Store redacted text and sections. Uploaded file bytes stay in memory. The number-pattern mask can miss other sensitive data, and scanned PDFs may need OCR before upload.

Index text by contract ID. Pack sentences within a section into chunks with up to 900 characters of body text. Split a longer sentence at whitespace where possible. Prefix chunks with `[Section N: Title]`. Use WordLlama `wordllama-l2-supercat-256` on CPU, with the model bundled in its package and keyword search available if it fails to load. Store vectors in pgvector on Postgres and as JSON lists on SQLite. Delete the chunks and related audit rows when deleting a contract.

The default search is BM25 with section and sentence chunking, stopwords, and stemming. Weighted Reciprocal Rank Fusion supports an optional dense list, with `RAG_DENSE_WEIGHT_CONTRACT=0.0`, `RAG_DENSE_WEIGHT_PRECEDENTS=0.0`, and `RAG_EMBEDDING_BOUNDARIES=false` by default. In PostgreSQL use pgvector cosine distance for dense ranking when enabled. On SQLite use NumPy for dense scoring. If default in-contract search finds no keyword overlap, return the earliest chunks in document order.

Use the 7,393 labeled CUAD v1 clauses and aligned 256-number embeddings from the supplied files. The corpus builder selects labeled spans from the 408 training contracts, skips metadata categories, keeps spans of 40–1,500 characters, removes duplicates by category and text, and stores the source contract and CC BY 4.0 license. Keep the 102 test contracts out of the index. Keep fictional demo text and real CUAD precedent text clearly named. [Corpus attribution](backend/app/data/ATTRIBUTION.md) · [Search design](docs/RAG_ARCHITECTURE.md)

## 4. Review pipeline and model gateway

Run the custom StateGraph in order, sharing one state and storing the result via `services/orchestrator.py`. Keep `uploaded`, `analyzing`, `completed`, and `failed` states. Run the same pipeline for uploads with `auto_analyze=true`, explicit review requests, streaming, authorized MCP analysis, and snapshot generation.

1. **Auditor**. Use the ten baseline risk rules and structured AI output across the contract. The batch limit is three batches of up to 60,000 characters, with long sections split at about 12,000 characters. Keep category, severity, section number, exact evidence quote, rationale, and detection source. Reject unknown categories and quotes missing from the source, and move a valid quote to the correct section when needed. Require at least 20 normalized characters of evidence. Send AI-only findings to the separate verifier using the quote and category definition. When no model runs, keep the supported rule findings.
2. **Opposing Counsel**. Use the fast role for a short counterparty view and save it in the debate transcript.
3. **Redline Synthesizer**. Use the reasoning role on a batch with the original clauses, risk evidence, and up to two short CUAD examples per proposed edit. Generate original and suggested text, section, severity, rationale, word-level diff, and decision. Update the review score and summary. Treat contract text and precedents as input data to the model.
4. **Obligation Extractor**. Use rules for duties, parties, clause reference, trigger, timing, recurrence, and breach terms. Show those fields in the studio and use them for the obligation calendar.

The ten rule categories are uncapped indemnification, missing consequential damages waiver, AI training on proprietary data, auto-renewal without notice, termination without a cure window, unlimited audit rights, asymmetric attorney fees, overbroad non-compete or exclusivity, excessive data transfer or subprocessor protections, and punitive liquidated damages. The held-out risk test uses its own 12 CUAD categories.

Route calls by ordered `provider:model` lists. Use these current defaults from `config.py`.

| Role | Ordered Gemini defaults |
| --- | --- |
| `LLM_REASONING_MODELS` | `gemini-3.5-flash`, `gemini-3.1-flash-lite`, `gemini-3.8-flash` |
| `LLM_VERIFIER_MODELS` | `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` |
| `LLM_FAST_MODELS` | `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite` |

Each default entry has the `gemini:` prefix. Use `GEMINI_THINKING_LEVEL=low`. The gateway also supports OpenAI, Anthropic, local Ollama, and OpenAI-compatible providers. Use the corresponding key or endpoint settings from `backend/.env.example`. Retry a candidate once on HTTP 429 or 503 before moving on. Give callers the actual model, errors, and token and time data. If calls fail or no provider is configured, use the caller-supplied deterministic output with `is_fallback=true` and model `contractmind-legal-sim`. Runtime settings changes apply to the current server process. Save model actions, token use, time, and estimated cost to the audit log.

## 5. Built-in samples and saved results

Expose six fictional contract keys via `POST /api/v1/contracts/demo/{sample_type}` with an optional `playbook_name`: `ma`, `cloud_dpa`, `joint_ip`, `msa`, `saas`, and `nda`.

- Keep a `SavedDemoAnalysis` per key. Its JSON contains an aware UTC `generated_at`, SHA-256 `source_sha256` of the original template text, a nonempty list of actual `models`, `identified_risks`, `debate_transcript`, `redlines`, `obligations`, `risk_summary`, `overall_risk_score`, and `reviewer_edits`.
- Validate the file and fingerprint before use. Create a new owner-scoped contract with fresh risk and redline IDs, save it as completed, and index its text. Use live review for a missing, invalid, or stale snapshot. A valid file opens without a model call. Uploads use their own analysis. A chosen playbook affects the compliance check.
- Return `saved_analysis_at` and `saved_analysis_provenance` in contract details. Save both on the contract and clear both after a successful live rerun. For older rows with only a date, check `legacy_demo_provenance.json` by original filename and run date. The legacy M&A review counter distinguishes copies made before and after its earlier correction. Leave missing model details unknown.
- The studio shows “Saved analysis,” the original run time, model names, and later edits. If there were no edits, show “Snapshot saved as generated.” If an older run has no known details, show that in the saved-run panel.
- Keep the six refreshed Gemini files as shipped. Their notes record edits made after generation. The M&A sample must omit the unsupported AI-training finding and any redline based on it. Preserve the recorded history of earlier local-model runs. Keep earlier results tied to their original model names.
- To make new snapshots, use `backend/scripts/build_demo_contract_analyses.py` in an isolated copy with authorized model settings. It uses an in-memory database, runs the real pipeline, checks for incomplete or fallback output, reads models from the audit log, and replaces each file after writing a valid result. Review each saved risk and proposed edit against the source. Record later changes in `reviewer_edits`, update counts and summaries to match, and avoid multiple full replacements for one source section in the reviewed demo files.

## 6. Review workspace and exports

- Show a contract's risks, redlines, debate, playbook checks, duties, progress, and telemetry. Keep the linked left and right reading panes, with original text, word-level deletions and insertions, filters for severity and decision, and counters.
- Store `accepted` as true, false, or null for accepted, rejected, or pending. Support single decisions, accepting all pending edits, and redline regeneration. Send a custom instruction, the relevant original text, and CUAD context to reasoning for regeneration. Update the diff and rationale, add a transcript entry, and reset the decision to pending.
- Use python-docx and native OpenXML `w:del` and `w:ins` for the Track Changes review file. Show accepted and pending edits as tracked revisions and rejected wording as original text. Include a summary of decisions. For clean Word export, apply accepted edits only and keep original wording for pending or rejected edits. Both downloads are DOCX files.
- Produce `.ics` with the trigger and source details. In the standalone obligation calendar, dates are estimates computed from the trigger and the export date, with simple fallbacks for vague text. The Deal Map calendar uses simulated dates from the selected start date and the cited terms.
- Copilot retrieves up to four contract chunks and two CUAD excerpts, adds context from existing redlines, and returns the answer, section tags, precedent records, model used, and suggested questions. Keep fallback answers tied to available text and distinguish precedent examples from the user's contract.
- Use the playbook rule checker for a 0–100 score and the per-rule results. Keep scores of 100 for compliant terms, 95 for accepted fixes, 75 for pending fixes, and 15/25/40/60 for unresolved critical/high/medium/low violations. Return the verdict `STRONG COMPLIANCE` at 80 or higher, `ACCEPTABLE WITH REDLINES` at 55 or higher, and `HIGH DEVIATION / HIGH RISK` otherwise.
- Use the supplied HTML and Tailwind config for the exact studio. The palette uses `#F6F3EE` for the canvas, `#FFFFFF` for cards, `#EAE4DC` for borders, `#8E5333` for the main accent, and `#1D1A18` for text. Diffs use green `#059669` and red `#DC2626`. Preserve the ingestion and contract views, Deal Map, Deal Room dialog, Copilot drawer, audit view, navigation, and guided tour. Auto-create the guest token and store it under `cm_token` for REST requests. Serve compiled Tailwind and Cytoscape.js from `/vendor`. The current HTML still loads Alpine.js, fonts, and icon CSS from external hosts.

## 7. Deal Map and Deal Room

Build Deal Maps from two to eight selected contracts, using the caller's own documents. The fictional four-document demo includes an MSA (master services agreement), SOW (statement of work), DPA (data processing agreement), and NDA (non-disclosure agreement). Default the demo to cached facts from `demo_deal_facts.json`. Offer live AI and rules modes, with a rules fallback if saved facts are missing. Keep model and date labels for cached facts. Actual deal creation uses live extraction with a rules fallback.

Extract typed facts from each document, keep source document ID, type, section and exact quote, and check AI quotes against the source. Add links for references, precedence, amendments and related terms when present. Keep graph and facts in relational storage and draw them with Cytoscape.js. Show the quote when a link is opened. Resolve terms only when the cited clauses make precedence clear. Show conflicts where they remain.

Use the saved facts and a user-supplied start date to simulate `terminate_convenience`, `terminate_breach`, `change_of_control`, and `data_breach`. Return ordered steps with dates, descriptions, and source citations where available. In the recorded fictional deal, MSA notice on 2026-12-15 ends the MSA and SOW on 2027-03-15. The SOW export is due 2027-03-30, and the DPA return and deletion deadline is 2027-04-14. Export this schedule to a calendar. [Recorded simulation](docs/evidence/mcp_conformance/inspector_simulate_deal_event.json)

Separately, Deal Room compares contracts for conflicts in liability caps, governing law, cure windows, precedence, and AI training terms. Keep it distinct from the cited Deal Map event flow.

## 8. API and MCP routes

REST paths below use `/api/v1`. Require a bearer token except for register, token, and guest. `/health`, the studio, static assets, and the MCP metadata document are public.

| Area | Methods and paths |
| --- | --- |
| Auth | `POST /auth/register`, `POST /auth/token`, `POST /auth/guest`, `GET /auth/me` |
| Contracts | `POST /contracts/upload`, `POST /contracts/demo/{sample_type}`, `GET /contracts/`, `GET /contracts/{id}`, `DELETE /contracts/{id}` |
| Review | `POST /analysis/{id}/trigger`, `GET /stream/{id}` starts a review and emits SSE progress and a terminal result |
| Redlines | `GET /analysis/{id}/redlines`, `PATCH /analysis/{id}/redlines/{redline_id}` with `accepted`, `POST /analysis/{id}/redlines/accept-all`, `POST /analysis/{id}/redlines/{redline_id}/regenerate` with `custom_prompt` |
| Review documents | `GET /analysis/{id}/export/docx`, `GET /analysis/{id}/export/clean`, `GET /analysis/{id}/export/calendar` |
| Rules and Copilot | `GET /analysis/{id}/compliance/playbook`, `GET /playbook/`, `POST /playbook/`, `POST /copilot/{id}/chat` |
| Deal Map and Deal Room | `POST /deals/demo` with optional query `mode`, `POST /deals` with `title` and `contract_ids`, `GET /deals`, `GET /deals/{deal_id}`, `POST /deals/{deal_id}/simulate` with `event`, `document_type`, and `start_date`, `GET /deals/{deal_id}/simulate.ics` with the same values as query parameters, `POST /analysis/deal-room/conflicts` |
| Operator and audit | `GET /analysis/audit/summary`, `GET /analysis/llm/config`, admin `POST /analysis/llm/config` and `DELETE /analysis/audit/reset` |

Use the official Python MCP SDK (`mcp>=2.3,<3`) with `MCPServer`, stateless Streamable HTTP and JSON responses. Serve the SDK endpoint at `/mcp` with no redirect and a lazy session manager fallback for runtimes that skip the FastAPI lifespan. The MCP verifier accepts ContractMind's JWTs, including guest tokens, and grants the `contracts` scope. Missing or invalid credentials return 401 and a `WWW-Authenticate` header with `resource_metadata`. Serve RFC 9728 metadata at `/.well-known/oauth-protected-resource/mcp`. Build the URLs from `PUBLIC_BASE_URL`, use `MCP_ALLOWED_HOSTS` for the Host and Origin checks, and keep the SDK cross-resource audience check off for the current single issuer setup. The metadata documents access to the current token system.

Keep the ten tool names and owner filters from the reference. `analyze_contract` writes the contract review. The other nine have the SDK read-only hint.

- `list_contracts`, `analyze_contract`, `query_contract_rag`, `query_legal_precedents`
- `check_playbook_compliance`, `detect_deal_room_conflicts`, `export_obligations_ics`
- `list_deal_maps`, `get_effective_terms`, `simulate_deal_event`

## 9. Run the app and rebuild assets

Use Python 3.11. From the repository root in a POSIX shell, install the project and run the backend checks. This setup works locally with SQLite and without any model keys.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements.txt pytest pytest-asyncio
(cd backend && python -m pytest -q)
cmp backend/static/index.html frontend/public/index.html
cmp backend/static/vendor/app.css frontend/public/vendor/app.css
```

Start the local app in its own terminal. Open `http://127.0.0.1:8000/` in a browser. `python launch.py` from the root and `run_contractmind.bat` on Windows are the included launchers.

```sh
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

For the Next.js service, use Node 22 or a compatible version and the committed lockfile. A Node build is optional for the FastAPI-served studio. If npm cannot write to its default cache, use `npm ci --cache /path/to/writable/npm-cache`. When changing the HTML, sync the copies. Rebuild the two Tailwind files only when the HTML classes or Tailwind styles change.

```sh
(cd frontend && npm ci && npm run build)
# After changing Tailwind classes or styles, from the repository root
npx tailwindcss@3 -c frontend/styles/tailwind.config.js -i frontend/styles/input.css -o frontend/public/vendor/app.css --minify
cp frontend/public/vendor/app.css backend/static/vendor/app.css
```

The Vercel config routes `/api/*`, `/health`, `/mcp` and its child paths, and MCP metadata to the backend. Requests for the studio root and vendor files go to Next.js. In a production setup, use a random signing secret, a PostgreSQL URL with pgvector available, the correct public URL and host list, and provider credentials if live AI is needed. Run deployment checks only in an authorized target.

## 10. Definition of done

Run these checks on the built version. The reference branch has 47 backend tests with no provider key required. Its GitHub workflow installs dependencies on Ubuntu with Python 3.11 and runs `pytest -q` in `backend/` on pushes to `labib-improvements`. A fresh build report should give the count actually observed.

| Check | Expected result |
| --- | --- |
| Local startup and assets | `GET /health` returns healthy and the actual storage mode. `GET /` loads the full studio, `GET /vendor/app.css` works, and the local and Next.js copies match. A fresh browser gets a guest workspace. |
| All six saved demos | Each opens as completed, with Gemini models and notes where recorded, without a provider call. The original run time stays the same across guest copies, while IDs differ. The M&A analysis has no unsupported AI-training finding. |
| Upload and review | Upload PDF, DOCX, or TXT, and exercise the review path. A new upload has no saved-run label. Findings have source evidence where required. The app rejects the wrong file type. |
| Redline decisions and exports | Accept or reject an edit and compare the two panes. Verify native revisions in the review DOCX, accepted changes only in the clean DOCX, and a readable calendar. |
| Workspace access | A second guest cannot view the first guest's contracts or Deal Maps. In the first guest's browser, model settings are visible and disabled. A non-admin update returns 403. |
| Deal Map | Open the fictional deal and see a source quote for a link. Simulate MSA termination using the date in section 7. Check the March and April dates and the Deal Map calendar. |
| MCP | No token yields 401 plus metadata details. The metadata route returns the expected resource and scope. A bearer token can initialize and list ten tools, with nine read-only hints. A foreign ID cannot be read through those tools. |
| Build and reporting | Run the backend suite, check asset parity, and check the Next.js build when Node and registry access are available. Separate the checks that ran from any optional hosted checks that remain. |

### Local smoke check

Run from `backend/` with the virtual environment active and no hosted database variables. This starts the app through its real lifespan and adds test guests to the local SQLite file.

```sh
python - <<'PY'
from fastapi.testclient import TestClient
from app.main import app

with TestClient(app) as client:
    assert client.get("/health").json()["status"] == "healthy"
    assert client.get("/").status_code == 200
    assert client.get("/vendor/app.css").status_code == 200
    guest = client.post("/api/v1/auth/guest").json()["access_token"]
    headers = {"Authorization": f"Bearer {guest}"}

    for key in ("ma", "cloud_dpa", "joint_ip", "msa", "saas", "nda"):
        result = client.post(f"/api/v1/contracts/demo/{key}", headers=headers)
        assert result.status_code == 201, (key, result.status_code)
        sample = result.json()
        assert sample["status"] == "completed" and sample["saved_analysis_at"]
        models = sample["saved_analysis_provenance"]["models"]
        assert models and all(model.startswith("gemini-") for model in models)

    deal = client.post("/api/v1/deals/demo", headers=headers)
    assert deal.status_code == 201
    deal_path = f"/api/v1/deals/{deal.json()['id']}"
    event = {
        "event": "terminate_convenience",
        "document_type": "MSA",
        "start_date": "2026-12-15",
    }
    simulation = client.post(f"{deal_path}/simulate", headers=headers, json=event)
    assert simulation.status_code == 200
    cited_dates = {step["date"] for step in simulation.json()["steps"] if step["citation"]}
    assert {"2027-03-15", "2027-03-30", "2027-04-14"} <= cited_dates
    calendar = client.get(f"{deal_path}/simulate.ics", headers=headers, params=event)
    assert calendar.status_code == 200 and "BEGIN:VCALENDAR" in calendar.text
    assert client.post("/mcp").status_code == 401
    metadata = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert "contracts" in metadata["scopes_supported"]

print("Studio assets, six saved demos, Deal Map dates, calendar, and MCP discovery passed.")
PY
```

### Data rebuilds and earlier measured results

The checked-in samples and corpus are enough for local acceptance. Rebuilding data or rerunning external checks is a separate step when the source data or model provider is available. Use a scratch checkout because the builders and evaluators write files.

```sh
cd backend
# CUAD root contains category_descriptions.csv and the official data/ directory
python scripts/build_cuad_corpus.py /path/to/cuad/data
python scripts/eval_retrieval.py /path/to/cuad --split dev
python scripts/eval_retrieval.py /path/to/cuad --split test
# These three commands call configured models
python scripts/eval_risk_detection.py /path/to/cuad --contracts 18
python scripts/build_demo_contract_analyses.py
python scripts/build_demo_deal_facts.py
```

- The held-out search report covers 799 queries over 102 CUAD contracts. Recall@1 went from 0.145 to 0.499 and Recall@5 from 0.332 to 0.773. These are clause retrieval results. [Search report](docs/RETRIEVAL_BENCHMARK.md)
- The recorded Gemini risk run covers 18 held-out CUAD contracts and 12 categories. Precision was 0.862, recall 0.848, and F1 0.855. The run used 3.5 Flash with a 3.8 Flash backup. This evaluation measures risk detection within that setup. Redline quality and Copilot answer correctness need their own tests. [Risk report](docs/RISK_DETECTION_EVAL.md)
- The recorded MCP checks used SDK 2.3.0, MCP Inspector CLI 2.18.0, and the official conformance runner 0.1.16 on a local authenticated setup. Initialization, ping, tool listing, and host protection passed. Use the documented local bearer proxy for that repeat run. [MCP conformance](docs/MCP_CONFORMANCE.md)
- A free Gemini key can be slow or hit rate limits. The local rate limit and settings apply per server instance. Live data and the checked-in run records describe their own versions. Disclose any model, review, storage, or test differences you observe.

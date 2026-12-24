# ContractMind v2

ContractMind reviews commercial contracts, proposes clause revisions, and maps how terms interact across deal documents. The FastAPI backend serves the Alpine.js studio locally. The repository also includes a Next.js frontend for the Vercel setup. [Architecture overview](MASTER_PROMPT.md)

- **Contract Studio** accepts PDF, DOCX, and TXT and streams live 4-agent progress over Server-Sent Events (`/api/v1/stream/{contract_id}`). The review combines whole-contract AI classification, checks that findings cite actual contract text, verifies AI-only findings with a second model, and applies baseline rules. Opposing Counsel and Redline Synthesizer run concurrently with bounded timeouts so multi-page uploads stay within serverless time limits; Obligation extraction is deterministic and runs in milliseconds. Reviewers can accept, reject, or regenerate redlines, check a playbook, and export Word Track Changes, clean DOCX, or obligation calendars.
- **Workspace UI** includes a fixed desktop navigation sidebar, dedicated **Reports & Analytics** (composite risk score, severity breakdown, filterable obligations table, and token/cost audits), **Playbooks** (rule-by-rule compliance library + custom playbook creation), and **Settings** (workspace isolation, read-only AI model roles for non-admins, and telemetry).
- **Deal Map** links quoted facts across a deal’s agreements, resolves effective terms where precedence is clear, and flags conflicts. The cascade simulator shows the effects of a proposed event and exports dated deadlines as `.ics`. The Deal Room separately checks multiple contracts for common contradictions.
- **Copilot and redlines** draw on **7,393 labeled CUAD v1 clauses** from public commercial contracts. Contract retrieval uses BM25 over sentence-aware chunks that stay within each section. Weighted Reciprocal Rank Fusion supports optional dense rankings, with the dense weights set to zero based on the benchmark. [Retrieval architecture](docs/RAG_ARCHITECTURE.md) · [CUAD attribution](backend/app/data/ATTRIBUTION.md)
- **Sample contracts** open with saved Gemini analyses and display the original run date, models used, and any edits to the saved run. The risk detection benchmark measures a Gemini run on held-out CUAD contracts. The sample contracts and sample deal are fictional. Uploads go through the live analysis pipeline when auto-analysis is enabled. [Risk detection evaluation](docs/RISK_DETECTION_EVAL.md)

## Run locally

Use Python 3.10 or newer. From the repository root on Linux or macOS, run the following commands.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python launch.py
```

Open the studio at [http://localhost:8000](http://localhost:8000). On Windows, `run_contractmind.bat` installs the dependencies and starts the same launcher. The studio automatically creates a private guest workspace.

The app starts with SQLite and can open the sample analyses without model credentials. For new analyses, configure a provider to use live model output. When every configured candidate fails or is unavailable, the affected steps return deterministic fallback output.

## Configuration

Use `backend/.env.example` as the template for `backend/.env`. Set database connection URLs in the backend process environment. Set the same variables in the hosting environment for a Vercel deployment. [Environment template](backend/.env.example)

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Signs bearer tokens. For production, generate a random value of at least 32 characters, for example with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. |
| `ENVIRONMENT` | Set to `production` to enforce the production signing-secret check. Vercel enables the check automatically. |
| `ADMIN_TOKEN` | Optional operator token for API admin operations via the `X-Admin-Token` header. The browser’s AI settings are editable for admin accounts. |
| `CORS_ORIGINS` | Comma-separated allowed browser origins. The development default is `*`. |
| `LLM_RATE_LIMIT_PER_MINUTE` | AI request limit per user and per server instance. Defaults to `20`. |
| `MAX_UPLOAD_MB` | Maximum upload size in megabytes. Defaults to `10`. |
| `DATABASE_URL`, `POSTGRES_URL` | PostgreSQL connection string. `DATABASE_URL` takes priority. The database must support the `vector` extension. |
| `LLM_REASONING_MODELS` | Ordered `provider:model` candidates for risk classification, redlines, and Copilot answers. |
| `LLM_VERIFIER_MODELS` | Ordered candidates for independent review of AI-only risk findings. |
| `LLM_FAST_MODELS` | Ordered candidates for short agent statements and summaries. |
| `GEMINI_THINKING_LEVEL` | Gemini 3 thinking level. Defaults to `low`. |
| `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Credentials for the corresponding hosted providers. |
| `OPENAI_COMPAT_NAME`, `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY` | Display name, API base URL, and credential for a `compat` provider. |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Local Ollama base URL and legacy model setting. Use an `ollama:<model-tag>` entry in the desired role list to select a model. |
| `PUBLIC_BASE_URL` | The application’s public URL for MCP protected-resource metadata. Defaults to `http://localhost:8000`. |
| `MCP_ALLOWED_HOSTS` | Comma-separated allowed MCP Host header values. Setting it enables DNS-rebinding protection. |

Production startup rejects the default signing secret and values shorter than 32 characters. REST and MCP use bearer tokens, and contracts and deal maps are scoped to the caller. Uploads are checked for size and file signature, and only extracted, redacted content is stored. Global AI configuration and telemetry reset require admin access. Gateway settings changed at runtime apply to the current server process.

PostgreSQL with pgvector provides persistent storage and accepts a pooled connection string. Local SQLite stores data in `backend/data/contractmind.db`. On Vercel, the SQLite fallback uses `/tmp/contractmind.db` and loses its data on cold start. Gemini can be slow and rate limited on the free tier. The gateway retries a candidate once on HTTP `429` or `503` (1.5s backoff) and enforces bounded per-call timeouts before failing over to faster candidates or deterministic fallbacks. [Configuration code](backend/app/config.py)

## Model Context Protocol

ContractMind serves MCP at `/mcp` with the official Python SDK. It uses stateless Streamable HTTP and requires the same bearer token as the REST API, including guest tokens. Discovery metadata is available at `/.well-known/oauth-protected-resource/mcp`. Tools can list and analyze contracts, search contract chunks and CUAD precedents, check playbooks, compare deal terms, and simulate deal events within the caller’s workspace. [MCP tools and conformance evidence](docs/MCP_CONFORMANCE.md)

## Tests and benchmarks

Install the test dependencies in the same virtual environment and run the backend suite.

```sh
python -m pip install pytest pytest-asyncio
cd backend
pytest -q
```

To reproduce the benchmarks, download CUAD v1 and its split files. The path passed to the scripts should contain `category_descriptions.csv`, `data/train_separate_questions.json`, and `data/test.json`. The retrieval benchmark runs locally. Risk detection evaluation makes model calls using the configured reasoning candidates. Run the commands from `backend/`. [CUAD v1 download](https://www.atticusprojectai.org/cuad)

```sh
python scripts/eval_retrieval.py /path/to/cuad --split dev
python scripts/eval_retrieval.py /path/to/cuad --split test
python scripts/eval_risk_detection.py /path/to/cuad --contracts 20
```

The reports and result files are in `docs/`. [Retrieval results](docs/RETRIEVAL_BENCHMARK.md) · [Risk detection results](docs/RISK_DETECTION_EVAL.md)

From `backend/`, run `python scripts/build_demo_contract_analyses.py` with model providers configured to regenerate the fictional sample analyses. Pass one or more sample keys to refresh individual snapshots. Each file records the generation time and models used. [Snapshot generator](backend/scripts/build_demo_contract_analyses.py)

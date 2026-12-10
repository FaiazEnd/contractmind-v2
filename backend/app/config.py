"""Application configuration with Vercel serverless path fallback."""
from __future__ import annotations

import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SECRET_KEY = "contractmind-local-dev-secret-change-in-prod"


def normalize_postgres_url(raw: str) -> tuple[str, bool]:
    """Turn a provider URL (postgres://...?sslmode=require) into an asyncpg URL.

    asyncpg does not accept libpq's sslmode/channel_binding query parameters, so they
    are removed and SSL is returned as a separate flag.
    """
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    parts = urlsplit(raw)
    query = dict(parse_qsl(parts.query))
    sslmode = query.pop("sslmode", "")
    query.pop("channel_binding", None)
    ssl = sslmode in {"require", "verify-ca", "verify-full"}
    scheme = "postgresql+asyncpg"
    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)), ssl


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "ContractMind v2.0"
    APP_VERSION: str = "2.0.0"
    VERCEL: bool = os.getenv("VERCEL", "0") == "1"

    DEFAULT_LLM_PROVIDER: str = "gemini"  # legacy; roles below decide which models run
    DEFAULT_LLM_MODEL: str = "gemini-3.5-flash"
    # Ordered "provider:model" candidates per role; the first that answers is used.
    # Checked against the live Gemini API on 2026-12-09: gemini-2.5-* is no longer
    # served to new API keys; 3.8-flash was overloaded (50 s+), 3.5-flash ~14 s,
    # 3.5-flash-lite ~2 s. Reasoning and verifier use different models.
    LLM_REASONING_MODELS: str = "gemini:gemini-3.5-flash,gemini:gemini-3.1-flash-lite,gemini:gemini-3.8-flash"
    LLM_VERIFIER_MODELS: str = "gemini:gemini-3.5-flash-lite,gemini:gemini-3.1-flash-lite"
    # Short narrative text (agent opening statements, summaries): fastest models.
    LLM_FAST_MODELS: str = "gemini:gemini-3.1-flash-lite,gemini:gemini-3.5-flash-lite"
    # Gemini 3 "thinking" depth: low keeps latency acceptable for interactive use.
    GEMINI_THINKING_LEVEL: str = "low"
    # Any OpenAI-compatible endpoint (Groq, GitHub Models, OpenRouter, ...), used as
    # provider "compat" in the role lists above.
    OPENAI_COMPAT_NAME: str = ""
    OPENAI_COMPAT_BASE_URL: str = ""
    OPENAI_COMPAT_API_KEY: str = ""

    GEMINI_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen3.5:4b"

    SECRET_KEY: str = DEFAULT_SECRET_KEY
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # Security
    ENVIRONMENT: str = "development"  # "production" refuses insecure defaults
    ADMIN_TOKEN: str = ""  # optional; lets an operator change LLM settings via X-Admin-Token
    CORS_ORIGINS: str = "*"  # comma-separated list of allowed origins
    LLM_RATE_LIMIT_PER_MINUTE: int = 20
    MAX_UPLOAD_MB: int = 10
    # Public URL of this deployment (used in MCP protected-resource metadata).
    PUBLIC_BASE_URL: str = "http://localhost:8000"
    # Comma-separated Host header values accepted by the MCP endpoint (DNS-rebinding
    # protection). Empty disables the check; bearer auth still applies.
    MCP_ALLOWED_HOSTS: str = ""

    # Retrieval weights for fusing BM25 and dense rankings (weighted RRF). Tuned on a
    # CUAD dev split, not the test split; see docs/RETRIEVAL_BENCHMARK.md.
    RAG_DENSE_WEIGHT_CONTRACT: float = 0.0
    RAG_DENSE_WEIGHT_PRECEDENTS: float = 0.0
    # Close chunks at embedding topic shifts. Measured: no gain with the local model.
    RAG_EMBEDDING_BOUNDARIES: bool = False

    @property
    def IS_PRODUCTION(self) -> bool:
        return self.VERCEL or self.ENVIRONMENT.lower() == "production"

    @property
    def CORS_ORIGIN_LIST(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()] or ["*"]

    def validate_security(self) -> None:
        """Refuse to start in production with the published default signing secret."""
        if self.IS_PRODUCTION and (
            self.SECRET_KEY == DEFAULT_SECRET_KEY or len(self.SECRET_KEY) < 32
        ):
            raise RuntimeError(
                "SECRET_KEY must be set to a random value of at least 32 characters in production."
            )

    @property
    def DATA_DIR(self) -> Path:
        base = Path("/tmp/contractmind_data") if self.VERCEL else (BACKEND_ROOT / "data")
        base.mkdir(parents=True, exist_ok=True)
        return base

    @property
    def UPLOAD_DIR(self) -> Path:
        path = self.DATA_DIR / "uploads"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def CHROMA_PERSIST_DIR(self) -> str:
        path = self.DATA_DIR / "chroma"
        path.mkdir(parents=True, exist_ok=True)
        return str(path)

    @property
    def DATABASE_URL(self) -> str:
        """POSTGRES_URL / DATABASE_URL env (e.g. Neon) wins; otherwise a local SQLite file.

        Without Postgres on Vercel, data lives in /tmp and is lost on cold starts.
        """
        raw = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""
        if raw.startswith(("postgres://", "postgresql://", "postgresql+asyncpg://")):
            return normalize_postgres_url(raw)[0]
        if self.VERCEL:
            return "sqlite+aiosqlite:////tmp/contractmind.db"
        db_path = self.DATA_DIR / "contractmind.db"
        return f"sqlite+aiosqlite:///{db_path.as_posix()}"

    @property
    def DATABASE_SSL(self) -> bool:
        raw = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""
        return normalize_postgres_url(raw)[1] if raw.startswith("postgres") else False

    @property
    def IS_POSTGRES(self) -> bool:
        return self.DATABASE_URL.startswith("postgresql")

    @property
    def STATIC_DIR(self) -> Path:
        return BACKEND_ROOT / "static"


settings = Settings()

"""Local text embeddings with WordLlama (static token embeddings, 256 dimensions).

Why this model: it ships inside the pip wheel (about 16 MB of weights), runs on CPU
with numpy only, needs no API key or download at runtime, and fits Vercel's bundle
limit. The same model embeds the precedent corpus offline and queries at runtime,
so both live in one vector space. Quality is measured, not assumed: see
docs/RETRIEVAL_BENCHMARK.md.
"""
from __future__ import annotations

import logging
import shutil
import tempfile
import threading
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = "wordllama-l2-supercat-256"
EMBEDDING_DIM = 256

_model = None
_lock = threading.Lock()
_load_error: str | None = None


def _load_model():  # type: ignore[no-untyped-def]
    """Load WordLlama from the files bundled in its wheel, never from the network."""
    import wordllama
    from wordllama import WordLlama

    cache_dir = Path(tempfile.gettempdir()) / "contractmind_wordllama"
    tok_dir = WordLlama.get_file_path("tokenizer", cache_dir)
    tok_name = "l2_supercat_tokenizer_config.json"
    if not (tok_dir / tok_name).exists():
        # The wheel stores the tokenizer under "tokenizers/" but the loader looks in
        # "tokenizer/", then tries Hugging Face. Copy it into the cache instead.
        bundled = Path(wordllama.__file__).parent / "tokenizers" / tok_name
        tok_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy(bundled, tok_dir / tok_name)
    return WordLlama.load(dim=EMBEDDING_DIM, cache_dir=cache_dir, disable_download=True)


def get_model():  # type: ignore[no-untyped-def]
    global _model, _load_error
    if _model is not None or _load_error is not None:
        return _model
    with _lock:
        if _model is None and _load_error is None:
            try:
                _model = _load_model()
            except Exception as exc:  # pragma: no cover - only when the wheel is missing
                _load_error = f"{type(exc).__name__}: {exc}"
                logger.error("Embedding model unavailable, using lexical search only: %s", _load_error)
    return _model


def embeddings_available() -> bool:
    return get_model() is not None


def embed_texts(texts: list[str]) -> np.ndarray:
    """Return L2-normalised float32 vectors, shape (len(texts), 256)."""
    model = get_model()
    if model is None:
        raise RuntimeError("Embedding model unavailable")
    if not texts:
        return np.zeros((0, EMBEDDING_DIM), dtype=np.float32)
    vecs = np.asarray(model.embed(texts, norm=True), dtype=np.float32)
    return vecs


def embed_query(text: str) -> np.ndarray:
    return embed_texts([text])[0]

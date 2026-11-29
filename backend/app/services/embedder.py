"""
backend/app/services/embedder.py
Thin wrapper around sentence-transformers for the backend.
Shared singleton — model is loaded once at startup.
"""

from __future__ import annotations
import logging

from backend.app.config import settings
from backend.app.services.cache import SimpleTTLCache

logger = logging.getLogger(__name__)

_model = None
_embedding_cache = SimpleTTLCache(maxsize=256, ttl=600)


def _get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        logger.info("Loading embedding model: %s", settings.EMBEDDING_MODEL)
        _model = SentenceTransformer(settings.EMBEDDING_MODEL)
    return _model


def warmup_embedder() -> None:
    """Pre-load the embedding model at server startup to eliminate first-query cold start."""
    _get_model()


def embed_query(text: str) -> list[float]:
    """Embed a single query string (cached for 10 min). Returns a 384-dim vector."""
    key = text.strip().lower()
    cached = _embedding_cache.get(key)
    if cached is not None:
        return cached
    model = _get_model()
    vec = model.encode(text, show_progress_bar=False, convert_to_numpy=True).tolist()
    _embedding_cache.set(key, vec)
    return vec

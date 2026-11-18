"""
backend/app/services/embedder.py
Thin wrapper around sentence-transformers for the backend.
Shared singleton — model is loaded once at startup.
"""

from __future__ import annotations
import logging
from functools import lru_cache

from backend.app.config import settings

logger = logging.getLogger(__name__)

_model = None


def _get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        logger.info("Loading embedding model: %s", settings.EMBEDDING_MODEL)
        _model = SentenceTransformer(settings.EMBEDDING_MODEL)
    return _model


def embed_query(text: str) -> list[float]:
    """Embed a single query string. Returns a 384-dim vector."""
    model = _get_model()
    vec = model.encode(text, show_progress_bar=False, convert_to_numpy=True)
    return vec.tolist()

"""
ingestion/embedder/embedder.py
Generates sentence-transformer embeddings locally (no API cost).

Model: all-MiniLM-L6-v2 (384 dimensions, fast, English-focused)
Fallback: paraphrase-multilingual-MiniLM-L12-v2 (384d, multilingual)
"""

import logging
from typing import Sequence

from ingestion.config.settings import EMBEDDING_MODEL, EMBEDDING_BATCH_SIZE

logger = logging.getLogger(__name__)

# Lazy-load the model (only on first use)
_model = None


def _get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        logger.info("Loading embedding model: %s", EMBEDDING_MODEL)
        _model = SentenceTransformer(EMBEDDING_MODEL)
        logger.info("Embedding model loaded. Dimension: %d", _model.get_sentence_embedding_dimension())
    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Encode a list of texts. Returns list of float vectors (384-dim).
    Processes in batches to avoid OOM on large corpora.
    """
    if not texts:
        return []

    model = _get_model()
    all_embeddings: list[list[float]] = []

    for i in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[i : i + EMBEDDING_BATCH_SIZE]
        logger.debug("Embedding batch %d/%d (%d texts)…",
                     i // EMBEDDING_BATCH_SIZE + 1,
                     (len(texts) - 1) // EMBEDDING_BATCH_SIZE + 1,
                     len(batch))
        embeddings = model.encode(batch, show_progress_bar=False, convert_to_numpy=True)
        all_embeddings.extend(embeddings.tolist())

    return all_embeddings


def embed_single(text: str) -> list[float]:
    """Convenience wrapper for a single text (used at query time)."""
    return embed_texts([text])[0]

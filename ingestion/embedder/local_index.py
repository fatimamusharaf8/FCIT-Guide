"""
ingestion/embedder/local_index.py
Provides a fast, local in-memory vector index using NumPy.
Used for:
  1. Offline retrieval testing and Recall@5 benchmark evaluation (Phase 1).
  2. Local fallback for backend retrieval if Supabase credentials are not set.
"""

from __future__ import annotations
import json
import logging
from pathlib import Path
from typing import Any
import numpy as np

from ingestion.config.settings import CHUNKS_DIR
from ingestion.embedder.embedder import embed_texts

logger = logging.getLogger(__name__)

INDEX_EMB_PATH  = CHUNKS_DIR / "local_index_embeddings.npy"
INDEX_META_PATH = CHUNKS_DIR / "local_index_metadata.json"


def build_local_index(chunks_jsonl_path: Path | None = None, max_chunks: int = 1500) -> None:
    """
    Load chunks from JSONL, generate embeddings, and save local numpy index.
    Focuses on the most relevant academic chunks first.
    """
    if chunks_jsonl_path is None:
        files = sorted(CHUNKS_DIR.glob("chunks_*.jsonl"), reverse=True)
        if not files:
            raise FileNotFoundError("No chunks_*.jsonl found in CHUNKS_DIR")
        chunks_jsonl_path = files[0]

    logger.info("Reading chunks from %s ...", chunks_jsonl_path)
    records = []
    with open(chunks_jsonl_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                records.append(json.loads(line))

    # Priority sorting: prioritize pages over posts, and academic topics over generic notices
    def priority_score(rec: dict) -> int:
        title = rec.get("metadata", {}).get("title", "").lower()
        url = rec.get("metadata", {}).get("url", "").lower()
        score = 0
        if any(k in title or k in url for k in ["admission", "criteria", "eligibility", "fee", "merit", "faculty"]):
            score += 5
        if any(k in title or k in url for k in ["computer", "information", "software", "data", "bs", "mphil", "phd"]):
            score += 4
        if rec.get("metadata", {}).get("doc_type") in ["program", "admission", "fee", "faculty"]:
            score += 3
        return score

    records.sort(key=priority_score, reverse=True)
    selected = records[:max_chunks]
    logger.info("Selected top %d academic chunks for local vector index.", len(selected))

    texts = [c["text"] for c in selected]
    logger.info("Generating embeddings for %d chunks ...", len(texts))
    emb_list = embed_texts(texts)
    emb_arr = np.array(emb_list, dtype=np.float32)

    # Save to disk
    np.save(INDEX_EMB_PATH, emb_arr)
    with open(INDEX_META_PATH, "w", encoding="utf-8") as f:
        json.dump(selected, f, ensure_ascii=False)

    logger.info("Local index saved to %s and %s", INDEX_EMB_PATH, INDEX_META_PATH)


class LocalVectorIndex:
    _instance = None

    def __init__(self):
        self.embeddings: np.ndarray | None = None
        self.metadata: list[dict[str, Any]] = []
        self._load()

    def _load(self):
        if INDEX_EMB_PATH.exists() and INDEX_META_PATH.exists():
            self.embeddings = np.load(INDEX_EMB_PATH)
            with open(INDEX_META_PATH, "r", encoding="utf-8") as f:
                self.metadata = json.load(f)
            logger.info("Loaded local vector index with %d chunks.", len(self.metadata))
        else:
            logger.info("Local vector index not found on disk.")

    def is_available(self) -> bool:
        return self.embeddings is not None and len(self.metadata) > 0

    def search(
        self,
        query_vector: list[float],
        top_k: int = 6,
        threshold: float = 0.35,
    ) -> list[tuple[dict[str, Any], float]]:
        """Search using cosine similarity."""
        if not self.is_available():
            return []

        q_vec = np.array(query_vector, dtype=np.float32)
        q_norm = np.linalg.norm(q_vec)
        if q_norm == 0:
            return []

        # Cosine similarity = (A . B) / (||A|| * ||B||)
        emb_norms = np.linalg.norm(self.embeddings, axis=1)
        sims = np.dot(self.embeddings, q_vec) / (emb_norms * q_norm + 1e-9)

        # Filter by threshold and sort
        indices = np.where(sims >= threshold)[0]
        if len(indices) == 0:
            return []

        top_indices = indices[np.argsort(-sims[indices])[:top_k]]
        results = []
        for idx in top_indices:
            results.append((self.metadata[idx], float(sims[idx])))
        return results

"""
ingestion/chunker/chunker.py
Splits clean text into overlapping word-based chunks.

Each chunk is enriched with its metadata prefix so the embedding
captures both the content AND the context (which page, department, program).
"""

import uuid
import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime

from ingestion.config.settings import CHUNK_SIZE_WORDS, CHUNK_OVERLAP_WORDS

logger = logging.getLogger(__name__)


@dataclass
class Chunk:
    chunk_id:          str
    text:              str         # the actual chunk text (with prefix)
    raw_text:          str         # chunk text without metadata prefix
    metadata:          dict        = field(default_factory=dict)
    content_hash:      str         = ""


def _word_chunks(words: list[str], size: int, overlap: int) -> list[list[str]]:
    """Yield overlapping word windows."""
    if not words:
        return []
    chunks = []
    start = 0
    while start < len(words):
        end = min(start + size, len(words))
        chunks.append(words[start:end])
        if end == len(words):
            break
        start += size - overlap
    return chunks


def _build_prefix(metadata: dict) -> str:
    """Build a short context header to prepend to each chunk."""
    parts = []
    if metadata.get("title"):
        parts.append(f"Title: {metadata['title']}")
    if metadata.get("department"):
        parts.append(f"Department: {metadata['department']}")
    if metadata.get("program"):
        parts.append(f"Program: {metadata['program']}")
    if metadata.get("degree_level"):
        parts.append(f"Level: {metadata['degree_level']}")
    if metadata.get("doc_type"):
        parts.append(f"Type: {metadata['doc_type']}")
    return " | ".join(parts)


def chunk_document(
    text: str,
    metadata: dict,
    scrape_date: str | None = None,
    chunk_size: int   = CHUNK_SIZE_WORDS,
    chunk_overlap: int = CHUNK_OVERLAP_WORDS,
) -> list[Chunk]:
    """
    Split `text` into Chunk objects, each enriched with a metadata prefix.

    Args:
        text:         Clean plain text of the document.
        metadata:     Dict from metadata_extractor.extract_metadata().
        scrape_date:  ISO date string; defaults to today.
        chunk_size:   Target words per chunk.
        chunk_overlap: Words shared between adjacent chunks.

    Returns:
        List of Chunk objects.
    """
    if not text or not text.strip():
        logger.warning("Empty text for URL: %s", metadata.get("url", "unknown"))
        return []

    scrape_date = scrape_date or datetime.utcnow().strftime("%Y-%m-%d")
    words = text.split()

    if len(words) < 10:
        logger.debug("Very short document (%d words): %s", len(words), metadata.get("url"))

    prefix = _build_prefix(metadata)
    word_windows = _word_chunks(words, chunk_size, chunk_overlap)

    chunks: list[Chunk] = []
    for i, window in enumerate(word_windows):
        raw_text = " ".join(window)
        full_text = f"{prefix}\n\n{raw_text}" if prefix else raw_text
        content_hash = hashlib.sha256(full_text.encode()).hexdigest()

        chunk_meta = {
            **metadata,
            "chunk_index":    i,
            "total_chunks":   len(word_windows),
            "scrape_date":    scrape_date,
            "content_hash":   content_hash,
        }

        chunks.append(Chunk(
            chunk_id=str(uuid.uuid4()),
            text=full_text,
            raw_text=raw_text,
            metadata=chunk_meta,
            content_hash=content_hash,
        ))

    logger.debug(
        "Chunked '%s' → %d chunks (size=%d, overlap=%d)",
        metadata.get("title", "?"), len(chunks), chunk_size, chunk_overlap
    )
    return chunks

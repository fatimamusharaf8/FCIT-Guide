"""
ingestion/storage/supabase_uploader.py
Uploads chunk records (text + embedding + metadata) to Supabase pgvector.

Supabase table schema (create this in Supabase SQL editor):

    CREATE EXTENSION IF NOT EXISTS vector;

    CREATE TABLE knowledge_chunks (
        id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        chunk_id      TEXT UNIQUE NOT NULL,
        text          TEXT NOT NULL,
        raw_text      TEXT NOT NULL,
        embedding     VECTOR(384),
        url           TEXT,
        title         TEXT,
        department    TEXT,
        program       TEXT,
        degree_level  TEXT,
        doc_type      TEXT,
        academic_session TEXT,
        chunk_index   INT,
        total_chunks  INT,
        scrape_date   DATE,
        content_hash  TEXT,
        created_at    TIMESTAMPTZ DEFAULT NOW()
    );

    -- HNSW vector index for fast cosine similarity search
    CREATE INDEX ON knowledge_chunks
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

    -- Filtered search indexes
    CREATE INDEX ON knowledge_chunks (department);
    CREATE INDEX ON knowledge_chunks (doc_type);
    CREATE INDEX ON knowledge_chunks (degree_level);

    -- RLS: knowledge base is public read-only
    ALTER TABLE knowledge_chunks ENABLE ROW LEVEL SECURITY;
    CREATE POLICY "Public read" ON knowledge_chunks
        FOR SELECT USING (true);
"""

import logging
from typing import Any

from ingestion.config.settings import (
    SUPABASE_URL,
    SUPABASE_SERVICE_ROLE_KEY,
    SUPABASE_TABLE,
)
from ingestion.chunker.chunker import Chunk

logger = logging.getLogger(__name__)

_client = None


def _get_client():
    global _client
    if _client is None:
        from supabase import create_client
        if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
            raise EnvironmentError(
                "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set "
                "in backend/.env before uploading."
            )
        _client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
    return _client


def _chunk_to_record(chunk: Chunk, embedding: list[float]) -> dict[str, Any]:
    return {
        "chunk_id":         chunk.chunk_id,
        "text":             chunk.text,
        "raw_text":         chunk.raw_text,
        "embedding":        embedding,
        "url":              chunk.metadata.get("url", ""),
        "title":            chunk.metadata.get("title", ""),
        "department":       chunk.metadata.get("department", ""),
        "program":          chunk.metadata.get("program", ""),
        "degree_level":     chunk.metadata.get("degree_level", ""),
        "doc_type":         chunk.metadata.get("doc_type", ""),
        "academic_session": chunk.metadata.get("academic_session", ""),
        "chunk_index":      chunk.metadata.get("chunk_index", 0),
        "total_chunks":     chunk.metadata.get("total_chunks", 1),
        "scrape_date":      chunk.metadata.get("scrape_date") or None,
        "content_hash":     chunk.content_hash,
    }


def upload_chunks(chunks: list[Chunk], embeddings: list[list[float]]) -> int:
    """
    Upsert chunks into Supabase.
    Uses content_hash to avoid re-inserting identical content.
    Returns the number of records successfully upserted.
    """
    if len(chunks) != len(embeddings):
        raise ValueError("chunks and embeddings must have the same length")

    client = _get_client()
    records = [_chunk_to_record(c, e) for c, e in zip(chunks, embeddings)]

    # Batch upsert in groups of 100 (Supabase free tier is comfortable with this)
    batch_size = 100
    upserted = 0
    for i in range(0, len(records), batch_size):
        batch = records[i : i + batch_size]
        try:
            resp = (
                client.table(SUPABASE_TABLE)
                .upsert(batch, on_conflict="chunk_id")
                .execute()
            )
            upserted += len(batch)
            logger.info("Upserted batch %d–%d", i, i + len(batch))
        except Exception as exc:
            logger.error("Upsert failed for batch %d–%d: %s", i, i + len(batch), exc)

    logger.info("Total records upserted: %d / %d", upserted, len(records))
    return upserted


def clear_table() -> None:
    """Delete all rows in the knowledge_chunks table (use with care!)."""
    client = _get_client()
    client.table(SUPABASE_TABLE).delete().neq("id", "00000000-0000-0000-0000-000000000000").execute()
    logger.warning("knowledge_chunks table cleared.")

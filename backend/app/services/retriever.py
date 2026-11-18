"""
backend/app/services/retriever.py
Retrieves the top-k most relevant knowledge chunks from Supabase pgvector.

Uses cosine similarity via Supabase RPC function:
    match_knowledge_chunks(query_embedding, match_count, similarity_threshold)

The RPC function must be created in Supabase SQL editor:

    CREATE OR REPLACE FUNCTION match_knowledge_chunks(
        query_embedding  VECTOR(384),
        match_count      INT,
        threshold        FLOAT
    )
    RETURNS TABLE (
        chunk_id         TEXT,
        raw_text         TEXT,
        title            TEXT,
        url              TEXT,
        department       TEXT,
        program          TEXT,
        degree_level     TEXT,
        doc_type         TEXT,
        academic_session TEXT,
        similarity       FLOAT
    )
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RETURN QUERY
        SELECT
            kc.chunk_id,
            kc.raw_text,
            kc.title,
            kc.url,
            kc.department,
            kc.program,
            kc.degree_level,
            kc.doc_type,
            kc.academic_session,
            1 - (kc.embedding <=> query_embedding) AS similarity
        FROM knowledge_chunks kc
        WHERE 1 - (kc.embedding <=> query_embedding) >= threshold
        ORDER BY kc.embedding <=> query_embedding
        LIMIT match_count;
    END;
    $$;
"""

from __future__ import annotations
import logging
from dataclasses import dataclass

from supabase import create_client, Client

from backend.app.config import settings
from ingestion.embedder.local_index import LocalVectorIndex

logger = logging.getLogger(__name__)

_client: Client | None = None
_local_index: LocalVectorIndex | None = None


def _get_local_index() -> LocalVectorIndex:
    global _local_index
    if _local_index is None:
        _local_index = LocalVectorIndex()
    return _local_index


def _get_client() -> Client | None:
    global _client
    if not settings.SUPABASE_URL or not settings.SUPABASE_ANON_KEY:
        return None
    if _client is None:
        try:
            _client = create_client(settings.SUPABASE_URL, settings.SUPABASE_ANON_KEY)
        except Exception as exc:
            logger.warning("Could not initialize Supabase client: %s", exc)
            return None
    return _client


@dataclass
class RetrievedChunk:
    chunk_id:         str
    raw_text:         str
    title:            str
    url:              str
    department:       str
    program:          str
    degree_level:     str
    doc_type:         str
    academic_session: str
    similarity:       float


def retrieve_chunks(
    query_embedding: list[float],
    max_chunks: int | None = None,
    threshold: float | None = None,
) -> list[RetrievedChunk]:
    """
    Retrieves the top-k most relevant chunks using Supabase pgvector,
    falling back to the local vector index when Supabase is unconfigured.
    """
    max_chunks = max_chunks or settings.MAX_RETRIEVED_CHUNKS
    threshold  = threshold  or settings.SIMILARITY_THRESHOLD

    client = _get_client()
    if client:
        try:
            resp = client.rpc(
                "match_knowledge_chunks",
                {
                    "query_embedding": query_embedding,
                    "match_count":     max_chunks,
                    "threshold":       threshold,
                }
            ).execute()
            results: list[RetrievedChunk] = []
            for row in resp.data or []:
                results.append(RetrievedChunk(
                    chunk_id=         row.get("chunk_id", ""),
                    raw_text=         row.get("raw_text", ""),
                    title=            row.get("title", ""),
                    url=              row.get("url", ""),
                    department=       row.get("department", ""),
                    program=          row.get("program", ""),
                    degree_level=     row.get("degree_level", ""),
                    doc_type=         row.get("doc_type", ""),
                    academic_session= row.get("academic_session", ""),
                    similarity=       float(row.get("similarity", 0.0)),
                ))
            if results:
                logger.info("Supabase retrieved %d chunks", len(results))
                return results
        except Exception as exc:
            logger.warning("Supabase RPC retrieval failed (%s), trying local index", exc)

    # Local index fallback
    local_idx = _get_local_index()
    if local_idx.is_available():
        hits = local_idx.search(query_embedding, top_k=max_chunks, threshold=threshold)
        results = []
        for rec, sim in hits:
            meta = rec.get("metadata", {})
            results.append(RetrievedChunk(
                chunk_id=rec.get("chunk_id", ""),
                raw_text=rec.get("raw_text", ""),
                title=meta.get("title", ""),
                url=meta.get("url", ""),
                department=meta.get("department", ""),
                program=meta.get("program", ""),
                degree_level=meta.get("degree_level", ""),
                doc_type=meta.get("doc_type", ""),
                academic_session=meta.get("academic_session", ""),
                similarity=sim,
            ))
        logger.info("Local index retrieved %d chunks (top sim: %.3f)", len(results), results[0].similarity if results else 0.0)
        return results

    logger.warning("Neither Supabase nor Local Index returned chunks.")
    return []

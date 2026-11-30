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
from concurrent.futures import ThreadPoolExecutor
import logging
import re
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


_STOPWORDS = {
    "what", "is", "are", "the", "at", "in", "on", "of", "for", "to", "a", "an",
    "and", "or", "how", "who", "when", "where", "which", "can", "you", "tell",
    "me", "about", "please", "fcit", "pucit", "pu", "university", "punjab",
    "department", "does", "do", "there", "any", "offer", "offered", "available",
    "name", "names", "list", "give", "show", "student", "students",
}


def _stem_keyword(w: str) -> str:
    """Lightweight plural/typo stemmer so 'societies'/'socities' -> 'societ', 'programs' -> 'program'."""
    if len(w) > 5 and w.endswith("ies"):
        return w[:-3]
    if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _extract_keywords(query_text: str) -> list[str]:
    words = re.findall(r"[a-zA-Z0-9]+", query_text.lower())
    # Keep specific domain words even if short, drop generic stopwords
    filtered = [w for w in words if len(w) >= 3 and w not in _STOPWORDS]
    # Also normalize common typo 'socities' -> 'societ'
    stems = []
    for w in filtered:
        s = "societ" if w.startswith("socit") else _stem_keyword(w)
        if s not in stems:
            stems.append(s)
    return stems


def _row_to_chunk(row: dict, default_sim: float = 0.0) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=row.get("chunk_id", ""),
        raw_text=row.get("raw_text", ""),
        title=row.get("title", ""),
        url=row.get("url", ""),
        department=row.get("department", ""),
        program=row.get("program", ""),
        degree_level=row.get("degree_level", ""),
        doc_type=row.get("doc_type", ""),
        academic_session=row.get("academic_session", ""),
        similarity=float(row.get("similarity", default_sim)),
    )


def _keyword_matches(kw: str, haystack: str) -> bool:
    """Match keyword as whole word (or plural/society stem), avoiding 'program' -> 'programming'."""
    if kw == "societ":
        return bool(re.search(r"\bsociet(?:y|ies)\b", haystack))
    return bool(re.search(rf"\b{re.escape(kw)}(?:s|es|ies)?\b", haystack))


def _keyword_title_hits(client: Client, keywords: list[str], limit: int = 8) -> list[RetrievedChunk]:
    """Fetch chunks whose title or url matches the main query keywords."""
    if not keywords:
        return []
    # Use top 2 most specific keywords for title/url matching
    primary_kw = keywords[:2]
    try:
        q = client.table("knowledge_chunks").select(
            "chunk_id,raw_text,title,url,department,program,degree_level,doc_type,academic_session"
        )
        or_parts = []
        for kw in primary_kw:
            or_parts.append(f"title.ilike.%{kw}%")
            or_parts.append(f"url.ilike.%{kw}%")
        resp = q.or_(",".join(or_parts)).order("scrape_date", desc=True).order("chunk_index", desc=False).limit(limit * 3).execute()
        rows = list(resp.data or [])

        # For general "programs" / "degrees" queries, also fetch the official overview pages directly
        if any(k in ("program", "degree") for k in primary_kw):
            overview_resp = (
                client.table("knowledge_chunks")
                .select("chunk_id,raw_text,title,url,department,program,degree_level,doc_type,academic_session")
                .or_("url.ilike.%academic-programs%,url.eq.https://pucit.edu.pk/faq-2/,url.eq.https://pucit.edu.pk/")
                .eq("chunk_index", 0)
                .limit(6)
                .execute()
            )
            rows = (overview_resp.data or []) + rows

        # If query has 3+ keywords (e.g. a person's name + "research interests"), also search raw_text on rarer keywords
        _generic_extra = {"research", "interest", "email", "contact", "prof", "dr", "syed", "chairman", "dean", "information", "technology"}
        extra_kws = [k for k in keywords[2:] if k not in _generic_extra]
        if extra_kws:
            text_kw = extra_kws[0]
            tq = (
                client.table("knowledge_chunks")
                .select("chunk_id,raw_text,title,url,department,program,degree_level,doc_type,academic_session")
                .ilike("raw_text", f"%{text_kw}%")
            )
            if primary_kw:
                tq = tq.ilike("raw_text", f"%{primary_kw[0]}%")
            text_resp = tq.order("chunk_index", desc=False).limit(6).execute()
            rows = (text_resp.data or []) + rows

        hits = []
        for row in rows:
            haystack = f"{row.get('title', '')} {row.get('url', '')}".lower()
            text_lower = row.get("raw_text", "").lower()
            matched = sum(1 for kw in keywords if _keyword_matches(kw, haystack))
            text_matched = sum(1 for kw in keywords if _keyword_matches(kw, text_lower))
            if any(u in row.get("url", "").lower() for u in ("academic-programs", "faq-2")):
                matched += 2
            if matched > 0 or text_matched >= 2:
                sim = 0.45 + 0.08 * min(matched, 3) + 0.04 * min(text_matched, 3)
                hits.append(_row_to_chunk(row, default_sim=sim))
        return hits[:limit]
    except Exception as exc:
        logger.debug("Keyword title search failed: %s", exc)
        return []


def _rerank_and_dedupe(
    chunks: list[RetrievedChunk],
    keywords: list[str],
    max_chunks: int,
) -> list[RetrievedChunk]:
    """Boost chunks whose title/url matches query keywords and deduplicate near-identical chunks."""
    scored: list[tuple[float, RetrievedChunk]] = []
    for c in chunks:
        haystack = f"{c.title} {c.url}".lower()
        text_lower = c.raw_text.lower()
        kw_matches = sum(1 for kw in keywords if _keyword_matches(kw, haystack))
        text_matches = sum(1 for kw in keywords if _keyword_matches(kw, text_lower))
        if "academic-programs" in c.url.lower() and any(k in ("program", "degree") for k in keywords):
            kw_matches += 1
        boost = 0.08 * min(kw_matches, 3) + 0.04 * min(text_matches, 3)
        scored.append((c.similarity + boost, c))

    scored.sort(key=lambda x: x[0], reverse=True)

    deduped: list[RetrievedChunk] = []
    seen_text: set[str] = set()
    per_url_count: dict[str, int] = {}

    for score, c in scored:
        sig = f"{c.url}|{c.raw_text[:120].strip().lower()}"
        if sig in seen_text:
            continue
        url_cnt = per_url_count.get(c.url, 0)
        if url_cnt >= 2:
            continue
        seen_text.add(sig)
        per_url_count[c.url] = url_cnt + 1
        c.similarity = round(min(score, 1.0), 4)
        deduped.append(c)
        if len(deduped) >= max_chunks:
            break

    return deduped


def retrieve_chunks(
    query_embedding: list[float],
    max_chunks: int | None = None,
    threshold: float | None = None,
    query_text: str = "",
) -> list[RetrievedChunk]:
    """
    Retrieves the top-k most relevant chunks using hybrid Supabase pgvector + keyword-title search,
    falling back to the local vector index when Supabase is unconfigured.
    """
    max_chunks = max_chunks or settings.MAX_RETRIEVED_CHUNKS
    threshold  = threshold  or settings.SIMILARITY_THRESHOLD
    keywords = _extract_keywords(query_text) if query_text else []

    client = _get_client()
    if client:
        vector_results: list[RetrievedChunk] = []
        kw_results: list[RetrievedChunk] = []
        try:
            resp = client.rpc(
                "match_knowledge_chunks",
                {
                    "query_embedding": query_embedding,
                    "match_count":     max_chunks * 3,
                    "threshold":       threshold,
                }
            ).execute()
            vector_results = [_row_to_chunk(row) for row in (resp.data or [])]
        except Exception as exc:
            logger.warning("Supabase vector RPC failed (%s)", exc)

        if keywords:
            kw_results = _keyword_title_hits(client, keywords, limit=max_chunks)

        combined = vector_results + kw_results
        if combined:
            results = _rerank_and_dedupe(combined, keywords, max_chunks)
            logger.info("Supabase retrieved %d chunks (vector=%d, kw=%d)", len(results), len(vector_results), len(kw_results))
            return results
        logger.warning("Supabase returned 0 chunks, trying local index")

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

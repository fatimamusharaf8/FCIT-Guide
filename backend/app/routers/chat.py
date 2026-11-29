"""
backend/app/routers/chat.py
Core POST /api/chat endpoint.

Flow:
  1. Detect language
  2. Rewrite to English if Roman Urdu
  3. Embed the query
  4. Retrieve relevant chunks
  5. Generate grounded answer
  6. Return answer + sources
"""

from __future__ import annotations
import logging
import uuid

from fastapi import APIRouter, HTTPException

from backend.app.models.schemas import ChatRequest, ChatResponse, Source
from backend.app.services.cache     import SimpleTTLCache
from backend.app.services.rewriter  import detect_language, prepare_search_query
from backend.app.services.embedder  import embed_query
from backend.app.services.retriever import retrieve_chunks
from backend.app.services.llm       import generate_answer

router = APIRouter()
logger = logging.getLogger(__name__)
_response_cache = SimpleTTLCache(maxsize=128, ttl=300)


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    """
    Main chat endpoint. Accepts English and Roman Urdu queries with multi-turn context memory.
    Returns a grounded answer with source citations.
    """
    query      = request.query.strip()
    session_id = request.session_id or str(uuid.uuid4())
    history    = request.history or []

    logger.info("Chat request | session=%s | history_turns=%d | query='%s'", session_id, len(history), query[:80])

    # 1. Language detection
    language = request.language or detect_language(query)

    # Fast cache hit for standalone queries (no conversation history)
    cache_key = f"{language}:{query.lower()}" if not history else None
    cached = _response_cache.get(cache_key) if cache_key else None
    if cached is not None:
        logger.info("Cache hit for query='%s'", query[:60])
        return ChatResponse(
            answer=cached.answer,
            sources=cached.sources,
            language=cached.language,
            session_id=session_id,
            retrieved_chunks=cached.retrieved_chunks,
        )

    # 2. Contextualize + rewrite Roman Urdu → English in a single call if needed
    search_query = prepare_search_query(query, history=history, language=language)

    # 4. Embed
    try:
        embedding = embed_query(search_query)
    except Exception as exc:
        logger.error("Embedding failed: %s", exc)
        raise HTTPException(status_code=503, detail="Embedding service unavailable.")

    # 5. Retrieve (hybrid vector + keyword-title boost)
    chunks = retrieve_chunks(embedding, query_text=search_query)

    # 6. Generate answer with context memory
    answer = generate_answer(query, chunks, history=history, language=language)

    # 6. Build sources (deduplicate by URL)
    seen_urls: set[str] = set()
    sources: list[Source] = []
    for chunk in chunks:
        if chunk.url and chunk.url not in seen_urls:
            seen_urls.add(chunk.url)
            sources.append(Source(
                title=chunk.title or "FCIT – pucit.edu.pk",
                url=chunk.url,
                score=round(chunk.similarity, 3),
            ))

    response = ChatResponse(
        answer=answer,
        sources=sources,
        language=language,
        session_id=session_id,
        retrieved_chunks=len(chunks),
    )
    if cache_key:
        _response_cache.set(cache_key, response)
    return response

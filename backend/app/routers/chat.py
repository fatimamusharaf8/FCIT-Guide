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
from backend.app.services.rewriter  import detect_language, rewrite_to_english
from backend.app.services.embedder  import embed_query
from backend.app.services.retriever import retrieve_chunks
from backend.app.services.llm       import generate_answer

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    """
    Main chat endpoint. Accepts English and Roman Urdu queries.
    Returns a grounded answer with source citations.
    """
    query      = request.query.strip()
    session_id = request.session_id or str(uuid.uuid4())

    logger.info("Chat request | session=%s | query='%s'", session_id, query[:80])

    # 1. Language detection
    language = request.language or detect_language(query)

    # 2. Query rewriting (Roman Urdu → English for embedding/retrieval)
    search_query = query
    if language == "roman_urdu":
        search_query = rewrite_to_english(query)
        logger.info("Rewritten search query: '%s'", search_query)

    # 3. Embed
    try:
        embedding = embed_query(search_query)
    except Exception as exc:
        logger.error("Embedding failed: %s", exc)
        raise HTTPException(status_code=503, detail="Embedding service unavailable.")

    # 4. Retrieve
    chunks = retrieve_chunks(embedding)

    # 5. Generate answer
    answer = generate_answer(query, chunks, language=language)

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

    return ChatResponse(
        answer=answer,
        sources=sources,
        language=language,
        session_id=session_id,
        retrieved_chunks=len(chunks),
    )

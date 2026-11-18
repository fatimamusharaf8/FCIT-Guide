"""
backend/app/routers/audio.py
POST /api/audio  — Upload an audio file, transcribe via Groq Whisper,
then pass the transcribed text through the standard RAG pipeline.
"""

from __future__ import annotations
import io
import uuid
import logging

from fastapi import APIRouter, UploadFile, File, HTTPException, Form

from backend.app.models.schemas import AudioResponse, Source
from backend.app.services.rewriter  import detect_language, rewrite_to_english
from backend.app.services.embedder  import embed_query
from backend.app.services.retriever import retrieve_chunks
from backend.app.services.llm       import generate_answer
from backend.app.config import settings

router = APIRouter()
logger = logging.getLogger(__name__)

_ALLOWED_AUDIO_TYPES = {
    "audio/mpeg", "audio/mp3", "audio/wav", "audio/ogg",
    "audio/webm", "audio/m4a", "audio/x-m4a",
}
MAX_AUDIO_MB = 25   # Groq Whisper file limit

_groq_client = None


def _get_groq():
    global _groq_client
    if _groq_client is None:
        from groq import Groq
        _groq_client = Groq(api_key=settings.GROQ_API_KEY)
    return _groq_client


@router.post("/audio", response_model=AudioResponse)
async def transcribe_and_chat(
    audio_file: UploadFile = File(...),
    session_id: str = Form(default=""),
) -> AudioResponse:
    # ── Validate file ─────────────────────────────────────────────
    content_type = audio_file.content_type or ""
    if content_type not in _ALLOWED_AUDIO_TYPES:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported audio type: {content_type}. Use mp3, wav, ogg, webm or m4a."
        )

    audio_bytes = await audio_file.read()
    if len(audio_bytes) > MAX_AUDIO_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Audio file must be under {MAX_AUDIO_MB} MB.")

    session_id = session_id or str(uuid.uuid4())

    # ── Transcribe with Groq Whisper ──────────────────────────────
    try:
        transcription = _get_groq().audio.transcriptions.create(
            model=settings.WHISPER_MODEL,
            file=(audio_file.filename or "audio.wav", io.BytesIO(audio_bytes)),
            response_format="text",
        )
        transcribed_text = transcription.strip() if isinstance(transcription, str) else transcription.text.strip()
        logger.info("Transcribed audio → '%s'", transcribed_text[:80])
    except Exception as exc:
        logger.error("Whisper transcription failed: %s", exc)
        raise HTTPException(status_code=503, detail="Transcription service unavailable.")

    if not transcribed_text:
        raise HTTPException(status_code=422, detail="No speech detected in the audio.")

    # ── RAG pipeline (same as chat endpoint) ─────────────────────
    language     = detect_language(transcribed_text)
    search_query = rewrite_to_english(transcribed_text) if language == "roman_urdu" else transcribed_text
    embedding    = embed_query(search_query)
    chunks       = retrieve_chunks(embedding)
    answer       = generate_answer(transcribed_text, chunks, language=language)

    seen_urls: set[str] = set()
    sources: list[Source] = []
    for chunk in chunks:
        if chunk.url and chunk.url not in seen_urls:
            seen_urls.add(chunk.url)
            sources.append(Source(title=chunk.title, url=chunk.url, score=round(chunk.similarity, 3)))

    return AudioResponse(
        transcribed_text=transcribed_text,
        answer=answer,
        sources=sources,
        language=language,
        session_id=session_id,
    )

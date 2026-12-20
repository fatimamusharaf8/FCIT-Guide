"""
backend/app/routers/audio.py
POST /api/audio — Upload or record an audio clip, transcribe via Groq Whisper,
then pass the transcribed text through the hybrid RAG pipeline.
"""

from __future__ import annotations
import io
import logging
import os
import uuid

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from backend.app.config import settings
from backend.app.models.schemas import AudioResponse, Source
from backend.app.services.embedder import embed_query
from backend.app.services.llm import generate_answer
from backend.app.services.retriever import retrieve_chunks
from backend.app.services.rewriter import detect_language, prepare_search_query

router = APIRouter()
logger = logging.getLogger(__name__)

_ALLOWED_AUDIO_TYPES = {
    "audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/wave",
    "audio/ogg", "audio/webm", "video/webm", "audio/m4a", "audio/x-m4a",
    "audio/mp4", "audio/aac", "audio/flac", "application/octet-stream",
}
_ALLOWED_AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".webm", ".m4a", ".mp4", ".aac", ".flac"}
MAX_AUDIO_MB = 25   # Groq Whisper file limit

_groq_client = None


def _get_groq():
    global _groq_client
    if _groq_client is None:
        from groq import Groq
        _groq_client = Groq(api_key=settings.GROQ_API_KEY, max_retries=0)
    return _groq_client


@router.post("/audio", response_model=AudioResponse)
async def transcribe_and_chat(
    audio_file: UploadFile = File(...),
    session_id: str = Form(default=""),
) -> AudioResponse:
    # ── Validate file ─────────────────────────────────────────────
    content_type = (audio_file.content_type or "").split(";")[0].strip().lower()
    ext = os.path.splitext(audio_file.filename or "")[1].lower()
    if content_type not in _ALLOWED_AUDIO_TYPES and ext not in _ALLOWED_AUDIO_EXTS:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported audio type: {content_type or ext}. Use mp3, wav, ogg, webm, or m4a.",
        )

    audio_bytes = await audio_file.read()
    if not audio_bytes:
        raise HTTPException(status_code=422, detail="Audio file is empty.")
    if len(audio_bytes) > MAX_AUDIO_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Audio file must be under {MAX_AUDIO_MB} MB.")

    session_id = session_id or str(uuid.uuid4())

    # ── Transcribe with Groq Whisper (with turbo fallback) ────────
    whisper_models = [settings.WHISPER_MODEL]
    if "whisper-large-v3-turbo" not in whisper_models:
        whisper_models.append("whisper-large-v3-turbo")

    transcribed_text = ""
    last_exc = None
    for model_name in whisper_models:
        try:
            transcription = _get_groq().audio.transcriptions.create(
                model=model_name,
                file=(audio_file.filename or "recording.webm", io.BytesIO(audio_bytes)),
                response_format="text",
            )
            transcribed_text = (
                transcription.strip()
                if isinstance(transcription, str)
                else transcription.text.strip()
            )
            logger.info("Transcribed audio (%s) → '%s'", model_name, transcribed_text[:80])
            break
        except Exception as exc:
            last_exc = exc
            logger.warning("Whisper '%s' failed: %s", model_name, exc)

    if last_exc and not transcribed_text:
        logger.error("All Whisper models failed: %s", last_exc)
        raise HTTPException(status_code=503, detail="Transcription service unavailable.")

    if not transcribed_text:
        raise HTTPException(status_code=422, detail="No speech detected in the audio.")

    # ── Hybrid RAG pipeline ───────────────────────────────────────
    language = detect_language(transcribed_text)
    search_query = prepare_search_query(transcribed_text, language=language)
    embedding = embed_query(search_query)
    chunks = retrieve_chunks(embedding, query_text=search_query)
    answer = generate_answer(transcribed_text, chunks, language=language)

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

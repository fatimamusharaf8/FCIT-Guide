"""
backend/app/routers/image.py
POST /api/image  — Upload an image, extract text via PaddleOCR,
then pass extracted text through the RAG pipeline.
"""

from __future__ import annotations
import uuid
import logging

import numpy as np
from fastapi import APIRouter, UploadFile, File, HTTPException, Form
from PIL import Image
import io

from backend.app.models.schemas import ImageResponse, Source
from backend.app.services.rewriter  import detect_language, rewrite_to_english
from backend.app.services.embedder  import embed_query
from backend.app.services.retriever import retrieve_chunks
from backend.app.services.llm       import generate_answer

router = APIRouter()
logger = logging.getLogger(__name__)

_ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_IMAGE_MB = 10

_ocr = None


def _get_ocr():
    global _ocr
    if _ocr is None:
        from paddleocr import PaddleOCR
        _ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
    return _ocr


def _extract_text_with_ocr(image_bytes: bytes) -> str:
    """Run PaddleOCR on image bytes and return concatenated text."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    img_array = np.array(img)
    result = _get_ocr().ocr(img_array, cls=True)
    lines = []
    for block in (result or []):
        for line in (block or []):
            if line and len(line) >= 2:
                text, confidence = line[1]
                if confidence > 0.5:
                    lines.append(text)
    return " ".join(lines).strip()


@router.post("/image", response_model=ImageResponse)
async def image_to_chat(
    image_file: UploadFile = File(...),
    session_id: str = Form(default=""),
) -> ImageResponse:
    # ── Validate ──────────────────────────────────────────────────
    content_type = image_file.content_type or ""
    if content_type not in _ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported image type: {content_type}. Use jpeg, png, or webp."
        )

    image_bytes = await image_file.read()
    if len(image_bytes) > MAX_IMAGE_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Image must be under {MAX_IMAGE_MB} MB.")

    session_id = session_id or str(uuid.uuid4())

    # ── OCR ───────────────────────────────────────────────────────
    try:
        extracted_text = _extract_text_with_ocr(image_bytes)
        logger.info("OCR extracted: '%s'", extracted_text[:80])
    except Exception as exc:
        logger.error("OCR failed: %s", exc)
        raise HTTPException(status_code=503, detail="OCR processing failed.")

    if not extracted_text:
        raise HTTPException(status_code=422, detail="No readable text found in the image.")

    # ── RAG pipeline ──────────────────────────────────────────────
    language     = detect_language(extracted_text)
    search_query = rewrite_to_english(extracted_text) if language == "roman_urdu" else extracted_text
    embedding    = embed_query(search_query)
    chunks       = retrieve_chunks(embedding)
    answer       = generate_answer(extracted_text, chunks, language=language)

    seen_urls: set[str] = set()
    sources: list[Source] = []
    for chunk in chunks:
        if chunk.url and chunk.url not in seen_urls:
            seen_urls.add(chunk.url)
            sources.append(Source(title=chunk.title, url=chunk.url, score=round(chunk.similarity, 3)))

    return ImageResponse(
        extracted_text=extracted_text,
        answer=answer,
        sources=sources,
        session_id=session_id,
    )

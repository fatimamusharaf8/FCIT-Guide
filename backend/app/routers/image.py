"""
backend/app/routers/image.py
POST /api/image — Upload an image, extract text via Tesseract OCR (with Pillow
preprocessing and optional PaddleOCR fallback), then run the hybrid RAG pipeline.
"""

from __future__ import annotations
import io
import logging
import os
import shutil
import subprocess
import tempfile
import uuid

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from PIL import Image, ImageOps

from backend.app.models.schemas import ImageResponse, Source
from backend.app.services.embedder import embed_query
from backend.app.services.llm import generate_answer
from backend.app.services.retriever import retrieve_chunks
from backend.app.services.rewriter import detect_language, prepare_search_query

router = APIRouter()
logger = logging.getLogger(__name__)

_ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp", "image/gif"}
_ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_IMAGE_MB = 10

_ocr = None


def _find_tesseract() -> str | None:
    """Locate tesseract binary on PATH or standard Windows install location."""
    found = shutil.which("tesseract")
    if found:
        return found
    win_default = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if os.path.exists(win_default):
        return win_default
    return None


def _get_paddle_ocr():
    global _ocr
    if _ocr is None:
        from paddleocr import PaddleOCR
        _ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
    return _ocr


def _preprocess_for_ocr(image_bytes: bytes) -> Image.Image:
    """Convert to grayscale and upscale small images for cleaner OCR accuracy."""
    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img).convert("L")
    if img.width < 1000:
        scale = 2
        img = img.resize((img.width * scale, img.height * scale), Image.Resampling.LANCZOS)
    return img


def _extract_text_with_ocr(image_bytes: bytes) -> str:
    """Extract text using Tesseract OCR, falling back to PaddleOCR if available."""
    tesseract_bin = _find_tesseract()
    if tesseract_bin:
        img = _preprocess_for_ocr(image_bytes)
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                img.save(tmp.name, format="PNG")
                tmp_path = tmp.name
            res = subprocess.run(
                [tesseract_bin, tmp_path, "stdout", "--psm", "6"],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if res.returncode == 0:
                lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
                return " ".join(lines).strip()
            logger.warning("Tesseract exited with code %d: %s", res.returncode, res.stderr)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

    # Fallback to PaddleOCR if installed
    img_rgb = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    result = _get_paddle_ocr().ocr(np.array(img_rgb), cls=True)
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
    content_type = (image_file.content_type or "").lower()
    ext = os.path.splitext(image_file.filename or "")[1].lower()
    if content_type not in _ALLOWED_IMAGE_TYPES and ext not in _ALLOWED_IMAGE_EXTS:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported image type: {content_type or ext}. Use jpeg, png, webp, or gif.",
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

    # ── Hybrid RAG pipeline ───────────────────────────────────────
    language = detect_language(extracted_text)
    search_query = prepare_search_query(extracted_text, language=language)
    embedding = embed_query(search_query)
    chunks = retrieve_chunks(embedding, query_text=search_query)
    answer = generate_answer(extracted_text, chunks, language=language)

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

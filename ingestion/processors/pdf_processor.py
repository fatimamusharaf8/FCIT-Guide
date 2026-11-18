"""
ingestion/processors/pdf_processor.py
Extract text from PDF files (both normal and scanned/image PDFs).

Strategy:
  1. Try PyMuPDF (fitz) for fast native text extraction.
  2. If a page yields < 50 chars (likely scanned), fall back to pdfplumber.
  3. Future: integrate PaddleOCR for fully scanned PDFs.
"""

import io
import logging
from pathlib import Path
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class PDFResult:
    text: str
    page_count: int
    source_path: str
    extraction_method: str   # "fitz" | "pdfplumber" | "ocr"


def _extract_with_fitz(pdf_bytes: bytes) -> tuple[str, int]:
    """Extract text using PyMuPDF. Returns (text, page_count)."""
    import fitz  # PyMuPDF
    text_parts: list[str] = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        page_count = len(doc)
        for page in doc:
            page_text = page.get_text("text")
            text_parts.append(page_text)
    return "\n\n".join(text_parts), page_count


def _extract_with_pdfplumber(pdf_bytes: bytes) -> tuple[str, int]:
    """Fallback extraction using pdfplumber."""
    import pdfplumber
    text_parts: list[str] = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        page_count = len(pdf.pages)
        for page in pdf.pages:
            page_text = page.extract_text() or ""
            # Also extract tables
            for table in page.extract_tables():
                for row in table:
                    row_text = " | ".join(str(cell or "").strip() for cell in row)
                    page_text += f"\n{row_text}"
            text_parts.append(page_text)
    return "\n\n".join(text_parts), page_count


def extract_pdf_text(pdf_bytes: bytes, source_path: str = "") -> PDFResult:
    """
    Main entry point for PDF text extraction.
    Tries fitz first; falls back to pdfplumber on low yield.
    """
    text = ""
    page_count = 0
    method = "fitz"

    try:
        text, page_count = _extract_with_fitz(pdf_bytes)
    except Exception as exc:
        logger.warning("fitz extraction failed for %s: %s", source_path, exc)
        text = ""

    # If fitz gave too little, try pdfplumber
    if len(text.strip()) < 100:
        logger.info("Low fitz yield for %s — trying pdfplumber", source_path)
        method = "pdfplumber"
        try:
            text, page_count = _extract_with_pdfplumber(pdf_bytes)
        except Exception as exc:
            logger.error("pdfplumber also failed for %s: %s", source_path, exc)
            text = ""

    # Still empty → note it for future OCR pass
    if len(text.strip()) < 50:
        logger.warning(
            "Very low text yield for %s (%d chars). "
            "File may be a scanned image PDF — OCR pass needed.",
            source_path, len(text.strip())
        )
        method = "ocr_needed"

    return PDFResult(
        text=text.strip(),
        page_count=page_count,
        source_path=source_path,
        extraction_method=method,
    )


def extract_pdf_from_url(url: str, crawler) -> PDFResult | None:
    """Download a PDF via crawler and extract its text."""
    resp = crawler.get(url)
    if resp is None:
        return None
    if "application/pdf" not in resp.headers.get("Content-Type", ""):
        logger.warning("URL is not a PDF: %s", url)
        return None
    # Save raw PDF
    crawler.save_raw(resp.content, url, ".pdf")
    return extract_pdf_text(resp.content, source_path=url)

"""
ingestion/ingest_all_pdfs.py

Downloads ALL PDF files linked on pucit.edu.pk from the cached WP API data,
extracts text using PyMuPDF, chunks, embeds, and uploads to Supabase.

Skips PDFs already processed via ingest_curricula_pdfs.py.
Handles SSL issues with verify=False and rate-limits downloads.

Usage:
    .\.venv\Scripts\python.exe ingestion/ingest_all_pdfs.py
"""

import hashlib
import json
import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import fitz  # PyMuPDF
import requests
import urllib3

urllib3.disable_warnings()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ingestion.processors.metadata_extractor import extract_metadata
from ingestion.chunker.chunker import chunk_document, Chunk
from ingestion.embedder.embedder import embed_texts
from ingestion.storage.supabase_uploader import upload_chunks, _get_client
from ingestion.config.settings import SUPABASE_TABLE

RAW_DIR = ROOT / "ingestion" / "data" / "raw"

# PDFs already ingested — skip
SKIP_PDFS = {
    "https://pucit.edu.pk/wp-content/uploads/2024/09/BS-Software-Engineering.pdf",
    "https://pucit.edu.pk/wp-content/uploads/2024/09/BS-Computer-Science.pdf",
    "https://pucit.edu.pk/wp-content/uploads/2024/09/BS-Information-Technology.pdf",
    "https://pucit.edu.pk/wp-content/uploads/2024/09/BS-Data-Science.pdf",
    "https://pucit.edu.pk/wp-content/uploads/2021/10/1-Fall-2020-to-onward-batches-BS-MS-CSSE-IT-Curriculum-2017.pdf",
}

PDF_RE = re.compile(
    r'https?://(?:pucit\.edu\.pk|pu\.edu\.pk)/[^\s"\'<>]+\.pdf',
    re.IGNORECASE,
)

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; FCITGuideBot/1.0)"}

BATCH_SIZE = 40
REQUEST_DELAY = 1.0
MIN_TEXT_LEN = 150


def get_existing_pdf_urls() -> set[str]:
    """Query Supabase for PDF URLs already in knowledge_chunks so we can resume cleanly."""
    existing = set()
    try:
        client = _get_client()
        offset = 0
        page_size = 1000
        while True:
            resp = (
                client.table(SUPABASE_TABLE)
                .select("url")
                .ilike("url", "%.pdf%")
                .range(offset, offset + page_size - 1)
                .execute()
            )
            rows = resp.data or []
            for r in rows:
                if r.get("url"):
                    existing.add(r["url"])
            if len(rows) < page_size:
                break
            offset += page_size
        logger.info(f"Found {len(existing)} PDF URLs already in Supabase (will skip)")
    except Exception as e:
        logger.warning(f"Could not fetch existing PDF URLs: {e}")
    return existing


def collect_pdf_urls() -> list:
    pdfs: set = set()
    for f in RAW_DIR.glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            content = d.get("content", {})
            if isinstance(content, dict):
                content = content.get("rendered", "")
            for m in PDF_RE.finditer(str(content)):
                url = m.group(0).rstrip("\"'.,;)>")
                if url not in SKIP_PDFS:
                    pdfs.add(url)
        except Exception:
            pass
    # Prioritize pucit.edu.pk PDFs first, then pu.edu.pk
    pucit_pdfs = sorted(u for u in pdfs if "pucit.edu.pk" in u.lower())
    other_pdfs = sorted(u for u in pdfs if "pucit.edu.pk" not in u.lower())
    ordered = pucit_pdfs + other_pdfs
    logger.info(f"Collected {len(ordered)} unique PDF URLs ({len(pucit_pdfs)} on pucit.edu.pk)")
    return ordered


def download_pdf(url: str, session: requests.Session) -> bytes | None:
    try:
        resp = session.get(url, timeout=(10, 20), stream=True)
        if resp.status_code != 200:
            logger.warning(f"HTTP {resp.status_code}: {url}")
            return None
        chunks = []
        total_bytes = 0
        start = time.time()
        for chunk in resp.iter_content(chunk_size=65536):
            if chunk:
                chunks.append(chunk)
                total_bytes += len(chunk)
            if time.time() - start > 45:
                logger.warning(f"Download timed out (>45s): {url}")
                return None
            if total_bytes > 40 * 1024 * 1024:
                logger.warning(f"PDF too large (>40MB), skipping: {url}")
                return None
        return b"".join(chunks)
    except Exception as e:
        logger.warning(f"Download failed: {url} — {e}")
        return None


def extract_pdf_text(pdf_bytes: bytes) -> str:
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        texts = []
        for n in range(len(doc)):
            page_text = doc[n].get_text("text").strip()
            if page_text:
                texts.append(f"[Page {n+1}]\n{page_text}")
        doc.close()
        return "\n\n".join(texts)
    except Exception as e:
        logger.error(f"PDF parse error: {e}")
        return ""


def run():
    session = requests.Session()
    session.verify = False
    session.headers.update(HEADERS)

    already_in_db = get_existing_pdf_urls()
    pdf_urls = [u for u in collect_pdf_urls() if u not in already_in_db]
    total = len(pdf_urls)
    logger.info(f"Remaining PDFs to process: {total}")
    all_chunks: list[Chunk] = []
    success = 0
    failed = 0
    total_uploaded = 0

    for i, url in enumerate(pdf_urls, 1):
        logger.info(f"[{i}/{total}] {url}")
        pdf_bytes = download_pdf(url, session)
        if not pdf_bytes:
            failed += 1
            time.sleep(REQUEST_DELAY)
            continue

        text = extract_pdf_text(pdf_bytes)
        if len(text) < MIN_TEXT_LEN:
            logger.info(f"  Skipped (too short: {len(text)} chars)")
            time.sleep(REQUEST_DELAY)
            continue

        filename = url.split("/")[-1].replace("-", " ").replace("_", " ").replace(".pdf", "")
        meta = extract_metadata(url, filename, text)
        chunks = chunk_document(
            text=text,
            metadata=meta,
            scrape_date=datetime.utcnow().strftime("%Y-%m-%d"),
        )

        if chunks:
            all_chunks.extend(chunks)
            success += 1
            logger.info(f"  → {len(chunks)} chunks: {filename[:60]}")

        # Batch upload
        if len(all_chunks) >= BATCH_SIZE:
            logger.info(f"  Embedding {len(all_chunks)} chunks...")
            try:
                embeddings = embed_texts([c.text for c in all_chunks])
                upload_chunks(all_chunks, embeddings)
                total_uploaded += len(all_chunks)
                logger.info(f"  ✅ Uploaded → total: {total_uploaded}")
            except Exception as e:
                logger.error(f"  ❌ Upload failed: {e}")
            all_chunks = []

        time.sleep(REQUEST_DELAY)

    # Final batch
    if all_chunks:
        logger.info(f"  Embedding final {len(all_chunks)} chunks...")
        try:
            embeddings = embed_texts([c.text for c in all_chunks])
            upload_chunks(all_chunks, embeddings)
            total_uploaded += len(all_chunks)
            logger.info(f"  ✅ Final upload → total: {total_uploaded}")
        except Exception as e:
            logger.error(f"  ❌ Final upload failed: {e}")

    logger.info(f"\n{'='*55}")
    logger.info(f"PDF ingestion complete!")
    logger.info(f"  Successful: {success}/{total}")
    logger.info(f"  Failed/Skipped: {failed}")
    logger.info(f"  Total chunks uploaded: {total_uploaded}")


if __name__ == "__main__":
    run()

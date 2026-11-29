"""
ingestion/ingest_all_pages.py

Re-processes ALL cached pages (both wp_*.json and html_*.json) in
ingestion/data/raw/ using the updated html_cleaner that now extracts:
  - Images → [Diagram/Image: desc (URL: src)]
  - Videos/iframes → [Video: title (URL: src)]
  - All links → readable text with URLs
  - Tables → plain text grids
  - vc_raw_html → decoded base64 HTML

Uploads to Supabase in batches (upsert by chunk_id deduplicates).

Usage:
    .\.venv\Scripts\python.exe ingestion/ingest_all_pages.py
"""

import json
import logging
import sys
from datetime import datetime
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ingestion.processors.html_cleaner import clean_html
from ingestion.processors.metadata_extractor import extract_metadata
from ingestion.chunker.chunker import chunk_document, Chunk
from ingestion.embedder.embedder import embed_texts
from ingestion.storage.supabase_uploader import upload_chunks

RAW_DIR = ROOT / "ingestion" / "data" / "raw"

BATCH_SIZE = 60       # chunks per upload batch
MIN_TEXT_LEN = 80     # skip pages shorter than this after cleaning


def process_file(path: Path) -> list[Chunk]:
    """Load a raw JSON file and return Chunk objects."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning(f"JSON parse error {path.name}: {e}")
        return []

    # Resolve URL and title
    link = data.get("link", "").strip()
    if link.rstrip("/").endswith("/feed"):
        return []
    title_obj = data.get("title", {})
    title = title_obj.get("rendered", link) if isinstance(title_obj, dict) else str(title_obj)

    # Combine excerpt + content
    content_obj = data.get("content", {})
    raw_html = content_obj.get("rendered", "") if isinstance(content_obj, dict) else str(content_obj)

    excerpt_obj = data.get("excerpt", {})
    if isinstance(excerpt_obj, dict):
        excerpt_html = excerpt_obj.get("rendered", "")
        if excerpt_html:
            raw_html = excerpt_html + "\n" + raw_html

    if not raw_html.strip():
        return []

    text = clean_html(raw_html, base_url=link)
    if not text or len(text) < MIN_TEXT_LEN:
        return []

    modified = data.get("modified", "")[:10] or datetime.utcnow().strftime("%Y-%m-%d")
    meta = extract_metadata(link, title, text)

    return chunk_document(text=text, metadata=meta, scrape_date=modified)


def run(html_only: bool = False):
    if html_only:
        all_files = list(RAW_DIR.glob("html_*.json"))
    else:
        all_files = (
            list(RAW_DIR.glob("wp_*.json")) +
            list(RAW_DIR.glob("html_*.json"))
        )
    total_files = len(all_files)
    logger.info(f"Found {total_files} raw JSON files")

    all_chunks: list[Chunk] = []
    processed = 0
    skipped = 0
    total_uploaded = 0

    for i, f in enumerate(all_files, 1):
        chunks = process_file(f)
        if not chunks:
            skipped += 1
        else:
            all_chunks.extend(chunks)
            processed += 1

        if i % 200 == 0:
            logger.info(
                f"[{i}/{total_files}] processed={processed}, "
                f"skipped={skipped}, pending={len(all_chunks)}"
            )

        # Upload in batches
        if len(all_chunks) >= BATCH_SIZE:
            logger.info(f"  Embedding {len(all_chunks)} chunks...")
            try:
                texts = [c.text for c in all_chunks]
                embeddings = embed_texts(texts)
                upload_chunks(all_chunks, embeddings)
                total_uploaded += len(all_chunks)
                logger.info(f"  ✅ Uploaded batch → total: {total_uploaded}")
            except Exception as e:
                logger.error(f"  ❌ Batch upload failed: {e}")
            all_chunks = []

    # Upload remaining
    if all_chunks:
        logger.info(f"  Embedding final {len(all_chunks)} chunks...")
        try:
            texts = [c.text for c in all_chunks]
            embeddings = embed_texts(texts)
            upload_chunks(all_chunks, embeddings)
            total_uploaded += len(all_chunks)
            logger.info(f"  ✅ Final upload → total: {total_uploaded}")
        except Exception as e:
            logger.error(f"  ❌ Final upload failed: {e}")

    logger.info(f"\n{'='*55}")
    logger.info(f"All-pages ingestion complete!")
    logger.info(f"  Pages processed : {processed}/{total_files}")
    logger.info(f"  Pages skipped   : {skipped}")
    logger.info(f"  Total chunks    : {total_uploaded}")


if __name__ == "__main__":
    run(html_only="--html-only" in sys.argv)

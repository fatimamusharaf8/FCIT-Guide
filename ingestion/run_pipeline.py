"""
ingestion/run_pipeline.py
Master runner for the full ingestion pipeline.

Usage:
    python ingestion/run_pipeline.py [--dry-run] [--skip-upload]

Steps:
    1. Crawl pucit.edu.pk (WP API + HTML allowlist)
    2. Clean HTML content
    3. Extract metadata
    4. Chunk documents
    5. Generate embeddings
    6. Upload to Supabase
"""

import sys
import re
import json
import logging
import argparse
from pathlib import Path
from datetime import datetime

# ── Make sure package imports work from project root ─────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingestion.config.settings import CHUNKS_DIR, CLEANED_DIR
from ingestion.crawlers.pucit_crawler import PucitCrawler
from ingestion.crawlers.recursive_crawler import RecursiveCrawler
from ingestion.processors.html_cleaner import clean_html
from ingestion.processors.metadata_extractor import extract_metadata
from ingestion.chunker.chunker import chunk_document, Chunk
from ingestion.embedder.embedder import embed_texts
from ingestion.embedder.local_index import INDEX_EMB_PATH, INDEX_META_PATH
from ingestion.storage.supabase_uploader import upload_chunks
import numpy as np

# ── Logging ──────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s – %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("pipeline")


def run(dry_run: bool = False, skip_upload: bool = False) -> None:
    start = datetime.utcnow()
    logger.info("=" * 60)
    logger.info("FCIT Guide Ingestion Pipeline – started %s UTC", start.isoformat())
    logger.info("=" * 60)

    # ── Step 1: Crawl ─────────────────────────────────────────────
    logger.info("STEP 1 — Crawling pucit.edu.pk …")
    crawler = PucitCrawler()
    raw_docs = crawler.crawl_all()
    logger.info("Crawled %d documents.", len(raw_docs))

    if dry_run:
        logger.info("[DRY RUN] Stopping after crawl.")
        return

    # ── Step 2 & 3: Clean + Metadata ─────────────────────────────
    logger.info("STEP 2 & 3 — Cleaning HTML and extracting metadata …")
    all_chunks: list[Chunk] = []
    cleaned_records = []

    for doc in raw_docs:
        clean_text = clean_html(doc.html_content, base_url=doc.url)

        if len(clean_text.strip()) < 50:
            logger.debug("Skipping near-empty doc: %s", doc.url)
            continue

        metadata = extract_metadata(doc.url, doc.title, clean_text, extra=doc.extra)

        # Save cleaned text for inspection (sanitize filename for Windows)
        safe_title = re.sub(r'[\\/*?:"<>|\r\n\t]', "_", metadata.get('title', 'doc'))[:50].strip() or "doc"
        doc_id = doc.extra.get("wp_id", abs(hash(doc.url)) % 100000)
        clean_path = CLEANED_DIR / f"{doc_id}_{safe_title}.txt"
        try:
            clean_path.write_text(clean_text, encoding="utf-8")
        except Exception:
            pass

        cleaned_records.append((doc, clean_text, metadata))

    logger.info("Cleaned %d documents (skipped %d empty).",
                len(cleaned_records), len(raw_docs) - len(cleaned_records))

    # ── Step 4: Chunk ─────────────────────────────────────────────
    logger.info("STEP 4 — Chunking …")
    for doc, clean_text, metadata in cleaned_records:
        chunks = chunk_document(
            text=clean_text,
            metadata=metadata,
            scrape_date=doc.scrape_date,
        )
        all_chunks.extend(chunks)

    logger.info("Total chunks produced: %d", len(all_chunks))

    # Save chunks to disk (useful for debugging & re-uploads)
    chunks_file = CHUNKS_DIR / f"chunks_{start.strftime('%Y%m%d_%H%M%S')}.jsonl"
    with open(chunks_file, "w", encoding="utf-8") as f:
        for chunk in all_chunks:
            record = {
                "chunk_id":    chunk.chunk_id,
                "text":        chunk.text,
                "raw_text":    chunk.raw_text,
                "metadata":    chunk.metadata,
                "content_hash": chunk.content_hash,
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    logger.info("Chunks saved to: %s", chunks_file)

    if skip_upload:
        logger.info("[SKIP UPLOAD] Done. No data sent to Supabase.")
        return

    # ── Step 5: Embed ─────────────────────────────────────────────
    logger.info("STEP 5 — Generating embeddings (local, %d texts) …", len(all_chunks))
    texts = [c.text for c in all_chunks]
    embeddings = embed_texts(texts)
    logger.info("Embeddings generated: %d × 384", len(embeddings))

    # ── Step 6: Upload ────────────────────────────────────────────
    logger.info("STEP 6 — Uploading to Supabase …")
    n_uploaded = upload_chunks(all_chunks, embeddings)

    elapsed = (datetime.utcnow() - start).total_seconds()
    logger.info("=" * 60)
    logger.info(
        "Pipeline complete in %.1fs — %d chunks uploaded.",
        elapsed, n_uploaded
    )
    logger.info("=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FCIT Guide ingestion pipeline")
    parser.add_argument("--dry-run",     action="store_true", help="Crawl only, no processing")
    parser.add_argument("--skip-upload", action="store_true", help="Process but skip Supabase upload")
    args = parser.parse_args()
    run(dry_run=args.dry_run, skip_upload=args.skip_upload)

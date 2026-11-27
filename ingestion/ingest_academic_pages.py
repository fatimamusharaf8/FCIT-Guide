"""
ingestion/ingest_academic_pages.py
Extracts, cleans, chunks, embeds, and uploads all core academic pages
(faculty, departments, programs, admission criteria, fee structure, curriculum)
to Supabase pgvector and updates the local vector index.
"""

import sys
import json
import logging
from pathlib import Path
from datetime import datetime

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from ingestion.config.settings import RAW_DIR, CHUNKS_DIR
from ingestion.processors.html_cleaner import clean_html
from ingestion.processors.metadata_extractor import extract_metadata
from ingestion.chunker.chunker import chunk_document, Chunk
from ingestion.embedder.embedder import embed_texts
from ingestion.storage.supabase_uploader import upload_chunks

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("academic_ingest")

ACADEMIC_KEYWORDS = [
    "faculty", "department", "information-technology", "computer-science",
    "software-engineering", "data-science", "admission", "criteria",
    "fee", "curriculum", "academic", "calender", "program", "bs-",
    "m-phil", "phd", "contact", "course", "scheme", "syllabus"
]

def run_academic_ingest():
    raw_files = list(RAW_DIR.glob("wp_*.json"))
    logger.info("Found %d total raw files. Filtering academic pages...", len(raw_files))

    academic_records = []
    seen_urls = set()

    for p in raw_files:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            url = data.get("link", "").strip()
            title = data.get("title", {}).get("rendered", "").strip()
            content = data.get("content", {}).get("rendered", "")
            modified = data.get("modified", "")[:10]

            if not url or url in seen_urls:
                continue

            url_lower = url.lower()
            title_lower = title.lower()

            # Check if this is an academic page
            is_academic = any(k in url_lower or k in title_lower for k in ACADEMIC_KEYWORDS)
            # Also check if it's a page (vs generic post)
            if "wp_page_" in p.name:
                is_academic = True

            if is_academic and len(content) > 100:
                seen_urls.add(url)
                academic_records.append((p.name, url, title, content, modified))
        except Exception:
            pass

    logger.info("Selected %d academic pages for processing.", len(academic_records))

    all_chunks: list[Chunk] = []
    for fname, url, title, content, modified in academic_records:
        clean_text = clean_html(content, base_url=url)
        if len(clean_text.strip()) < 50:
            continue

        meta = extract_metadata(url, title, clean_text)
        chunks = chunk_document(
            text=clean_text,
            metadata=meta,
            scrape_date=modified or datetime.utcnow().strftime("%Y-%m-%d")
        )
        all_chunks.extend(chunks)

    logger.info("Generated %d chunks across %d academic pages.", len(all_chunks), len(academic_records))

    # Embed chunks
    logger.info("Generating embeddings for %d chunks ...", len(all_chunks))
    texts = [c.text for c in all_chunks]
    embeddings = embed_texts(texts)
    logger.info("Generated %d embeddings.", len(embeddings))

    # Upload to Supabase
    logger.info("Uploading %d chunks to Supabase pgvector...", len(all_chunks))
    count = upload_chunks(all_chunks, embeddings)
    logger.info("Uploaded %d chunks to Supabase!", count)

    return count

if __name__ == "__main__":
    run_academic_ingest()

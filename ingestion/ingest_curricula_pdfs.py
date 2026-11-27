"""
ingestion/ingest_curricula_pdfs.py
Downloads, parses, chunks, embeds, and uploads all 4 official approved HEC curriculum
PDFs for FCIT undergraduate programs (BS CS, BS SE, BS IT, BS DS) and links roadmap diagrams.
"""

import sys
import logging
from pathlib import Path
from datetime import datetime
import requests
import urllib3
import fitz  # PyMuPDF

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

urllib3.disable_warnings()

from ingestion.chunker.chunker import chunk_document, Chunk
from ingestion.embedder.embedder import embed_texts
from ingestion.storage.supabase_uploader import upload_chunks

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("curricula_ingest")

CURRICULA_FILES = [
    {
        "name": "BS Software Engineering",
        "dept": "SE",
        "url": "https://pucit.edu.pk/wp-content/uploads/2024/09/BS-Software-Engineering.pdf",
        "page_url": "https://pucit.edu.pk/bs-software-engineering/",
        "roadmap_img": "https://pucit.edu.pk/wp-content/uploads/2024/09/Roadmaps-Undergraduates-F24-BoS-Approved-13-08-2024-Abstract-w.e.f-Fall-23_page-0001.jpg"
    },
    {
        "name": "BS Computer Science",
        "dept": "CS",
        "url": "https://pucit.edu.pk/wp-content/uploads/2024/09/BS-Computer-Science.pdf",
        "page_url": "https://pucit.edu.pk/bs-computer-science/",
        "roadmap_img": "https://pucit.edu.pk/wp-content/uploads/2024/09/Roadmaps-Undergraduates-F24-BoS-Approved-13-08-2024-Abstract-w.e.f-Fall-23_page-0001.jpg"
    },
    {
        "name": "BS Information Technology",
        "dept": "IT",
        "url": "https://pucit.edu.pk/wp-content/uploads/2024/09/BS-Information-Technology.pdf",
        "page_url": "https://pucit.edu.pk/bs-information-technology/",
        "roadmap_img": "https://pucit.edu.pk/wp-content/uploads/2024/09/Roadmaps-Undergraduates-F24-BoS-Approved-13-08-2024-Abstract-w.e.f-Fall-23_page-0001.jpg"
    },
    {
        "name": "BS Data Science",
        "dept": "DS",
        "url": "https://pucit.edu.pk/wp-content/uploads/2024/09/BS-Data-Science.pdf",
        "page_url": "https://pucit.edu.pk/bs-data-science/",
        "roadmap_img": "https://pucit.edu.pk/wp-content/uploads/2024/09/Roadmaps-Undergraduates-F24-BoS-Approved-13-08-2024-Abstract-w.e.f-Fall-23_page-0001.jpg"
    },
]

def process_and_upload_curricula():
    all_chunks: list[Chunk] = []

    for item in CURRICULA_FILES:
        name = item["name"]
        dept = item["dept"]
        pdf_url = item["url"]
        page_url = item["page_url"]
        roadmap_img = item["roadmap_img"]

        logger.info("Downloading and processing %s PDF (%s)...", name, pdf_url)
        try:
            resp = requests.get(pdf_url, verify=False, timeout=60)
            if resp.status_code != 200:
                logger.error("Failed to download %s: status %d", name, resp.status_code)
                continue
            
            doc = fitz.open(stream=resp.content, filetype="pdf")
            logger.info("%s has %d pages.", name, len(doc))

            # Combine key overview and semester scheme pages (first 15 pages cover full model study plan & schemes)
            overview_pages = []
            for pno in range(min(15, len(doc))):
                text = doc[pno].get_text("text").strip()
                if text:
                    overview_pages.append(f"--- Page {pno+1} ---\n{text}")

            full_scheme_text = "\n\n".join(overview_pages)
            
            # Enrich text with roadmap diagram reference
            enriched_text = (
                f"# {name} Approved Curriculum & Scheme of Studies\n"
                f"Official Degree Program: {name} ({dept})\n"
                f"Faculty: Faculty of Computing and Information Technology (FCIT), University of the Punjab\n"
                f"Program Webpage: {page_url}\n"
                f"Degree Roadmap Diagram: {roadmap_img}\n"
                f"Official Approved PDF: {pdf_url}\n\n"
                f"## Degree Structure & Course Roadmap Diagram\n"
                f"The degree subjects and prerequisite flows are illustrated in the official FCIT Roadmap Diagram at: {roadmap_img}\n\n"
                f"## Semester-wise Course Breakdown & Syllabi:\n\n"
                f"{full_scheme_text}"
            )

            meta = {
                "url": page_url,
                "title": f"{name} Curriculum, Scheme of Studies & Roadmap",
                "department": dept,
                "program": name,
                "degree_level": "BS",
                "doc_type": "curriculum",
                "academic_session": "2024-2028",
            }

            chunks = chunk_document(
                text=enriched_text,
                metadata=meta,
                scrape_date=datetime.utcnow().strftime("%Y-%m-%d")
            )
            logger.info("Created %d high-priority curriculum chunks for %s.", len(chunks), name)
            all_chunks.extend(chunks)

            # Also index remaining detailed course syllabus pages in batches of 5 pages
            for batch_start in range(15, len(doc), 5):
                batch_end = min(batch_start + 5, len(doc))
                batch_text = "\n\n".join(doc[pno].get_text("text").strip() for pno in range(batch_start, batch_end) if doc[pno].get_text("text").strip())
                if len(batch_text) < 100:
                    continue

                batch_meta = {
                    "url": pdf_url,
                    "title": f"{name} Detailed Course Syllabi (Pages {batch_start+1}-{batch_end})",
                    "department": dept,
                    "program": name,
                    "degree_level": "BS",
                    "doc_type": "curriculum",
                    "academic_session": "2024-2028",
                }
                c_list = chunk_document(
                    text=f"# {name} Detailed Course Outlines\nSource PDF: {pdf_url}\n\n{batch_text}",
                    metadata=batch_meta,
                    scrape_date=datetime.utcnow().strftime("%Y-%m-%d")
                )
                all_chunks.extend(c_list)

        except Exception as exc:
            logger.error("Error processing %s: %s", name, exc, exc_info=True)

    logger.info("Total curriculum chunks generated across all 4 programs: %d", len(all_chunks))

    # Embed chunks
    logger.info("Generating embeddings for %d curriculum chunks...", len(all_chunks))
    texts = [c.text for c in all_chunks]
    embeddings = embed_texts(texts)
    logger.info("Generated %d embeddings.", len(embeddings))

    # Upload to Supabase
    logger.info("Uploading curriculum chunks to Supabase...")
    uploaded = upload_chunks(all_chunks, embeddings)
    logger.info("Successfully uploaded %d curriculum chunks to Supabase!", uploaded)
    return uploaded

if __name__ == "__main__":
    process_and_upload_curricula()

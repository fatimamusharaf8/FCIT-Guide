"""
ingestion/crawlers/recursive_crawler.py
Multi-level recursive crawler that follows inside links (Depth 1, 2, 3)
across pucit.edu.pk and official FCIT PU pages.
Also extracts and processes linked PDF documents (syllabi, merit lists, fee challans).
"""

import re
import logging
from collections import deque
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

from ingestion.crawlers.base_crawler import BaseCrawler
from ingestion.crawlers.pucit_crawler import RawDocument
from ingestion.processors.pdf_processor import extract_pdf_text
from ingestion.config.settings import RAW_DIR

logger = logging.getLogger(__name__)

# Primary seed URLs covering the entire FCIT faculty and all 4 departments
CORE_SEED_URLS = [
    "https://pucit.edu.pk/",
    "https://pucit.edu.pk/academic-programs/",
    "https://pucit.edu.pk/academic-regulations/",
    "https://pucit.edu.pk/academic-calender/",
    "https://pucit.edu.pk/accreditation/",
    "https://pucit.edu.pk/admission-criteria/",
    "https://pucit.edu.pk/fee-structure/",
    "https://pucit.edu.pk/faculty-fcit/",
    "https://pucit.edu.pk/approved-curriculum/",
    "https://pucit.edu.pk/department-of-computer-science/",
    "https://pucit.edu.pk/department-of-information-technology/",
    "https://pucit.edu.pk/department-of-software-engineering/",
    "https://pucit.edu.pk/department-of-data-science/",
    "https://pucit.edu.pk/bs-computer-science/",
    "https://pucit.edu.pk/bs-information-technology/",
    "https://pucit.edu.pk/bs-software-engineering/",
    "https://pucit.edu.pk/bs-data-science/",
    "https://pucit.edu.pk/m-phil-programs/",
    "https://pucit.edu.pk/phd-programs/",
    "https://pucit.edu.pk/contact-us/",
    "https://pu.edu.pk/page/FCIT",
    "https://pu.edu.pk/page/faculty-of-computing",
]


class RecursiveCrawler(BaseCrawler):
    """
    Crawls FCIT websites using Breadth-First Search (BFS) to discover and scrape
    inside subpages and linked PDF documents.
    """

    def __init__(self, max_depth: int = 2, max_pages: int = 200):
        super().__init__(verify_ssl=False)
        self.max_depth = max_depth
        self.max_pages = max_pages

    def _is_valid_internal_url(self, url: str) -> bool:
        parsed = urlparse(url)
        # Stay strictly within pucit.edu.pk or pu.edu.pk FCIT pages
        if "pucit.edu.pk" in parsed.netloc:
            # Skip media binaries other than PDF
            path_lower = parsed.path.lower()
            if any(path_lower.endswith(ext) for ext in [".jpg", ".jpeg", ".png", ".gif", ".mp4", ".zip"]):
                return False
            # Skip external share links or feed
            if "/feed" in path_lower or "/wp-json" in path_lower:
                return False
            return True
        elif "pu.edu.pk" in parsed.netloc and ("fcit" in parsed.path.lower() or "computing" in parsed.path.lower()):
            return True
        return False

    def crawl_deep(self, seeds: list[str] | None = None) -> list[RawDocument]:
        seeds = seeds or CORE_SEED_URLS
        visited: set[str] = set()
        queue: deque[tuple[str, int]] = deque([(u.rstrip("/"), 0) for u in seeds])
        documents: list[RawDocument] = []

        logger.info("Starting deep recursive crawl with %d seed URLs (max_depth=%d, max_pages=%d)...",
                    len(seeds), self.max_depth, self.max_pages)

        while queue and len(documents) < self.max_pages:
            url, depth = queue.popleft()
            clean_url = url.split("#")[0].rstrip("/")

            if clean_url in visited:
                continue
            visited.add(clean_url)

            logger.info("[Depth %d | Page %d/%d] Fetching: %s", depth, len(documents) + 1, self.max_pages, clean_url)

            # Check if this is a direct PDF link
            if clean_url.lower().endswith(".pdf"):
                resp = self.get(clean_url)
                if resp and resp.status_code == 200:
                    pdf_res = extract_pdf_text(resp.content, source_path=clean_url)
                    if pdf_res.text and len(pdf_res.text.strip()) > 80:
                        filename = clean_url.split("/")[-1].replace(".pdf", "").replace("-", " ")
                        documents.append(RawDocument(
                            url=clean_url,
                            title=f"Document: {filename.title()}",
                            html_content=f"<h1>{filename.title()}</h1>\n<p>{pdf_res.text}</p>",
                            source="pucit_pdf",
                            extra={"type": "pdf", "pages": pdf_res.page_count}
                        ))
                continue

            resp = self.get(clean_url)
            if not resp or resp.status_code != 200:
                continue

            # Save raw HTML
            self.save_raw(resp.content, clean_url, ".html")

            soup = BeautifulSoup(resp.text, "lxml")
            title_tag = soup.find("title")
            title = title_tag.get_text(" ", strip=True) if title_tag else clean_url

            documents.append(RawDocument(
                url=clean_url,
                title=title,
                html_content=resp.text,
                source="pucit_recursive_html",
                extra={"depth": depth}
            ))

            # If depth < max_depth, extract and queue inside links
            if depth < self.max_depth:
                for a in soup.find_all("a", href=True):
                    raw_href = a["href"].strip()
                    if not raw_href or raw_href.startswith(("#", "mailto:", "tel:", "javascript:")):
                        continue
                    full_link = urljoin(clean_url, raw_href).split("#")[0].rstrip("/")
                    if self._is_valid_internal_url(full_link) and full_link not in visited:
                        queue.append((full_link, depth + 1))

        logger.info("Deep recursive crawl complete: collected %d unique inside documents & PDFs.", len(documents))
        return documents

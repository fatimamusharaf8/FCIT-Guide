"""
ingestion/crawlers/pucit_crawler.py
Crawls https://pucit.edu.pk using the WordPress REST API first
(cleaner structured data), then falls back to HTML for any page
not surfaced by the API.

Returns a list of RawDocument dicts ready for the HTML cleaner.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Generator

from bs4 import BeautifulSoup

from ingestion.config.settings import (
    PUCIT_BASE_URL,
    WP_API_PAGES_URL,
    WP_API_POSTS_URL,
    WP_PAGE_SIZE,
    ALLOWLIST_FILE,
    RAW_DIR,
)
from ingestion.crawlers.base_crawler import BaseCrawler

logger = logging.getLogger(__name__)


@dataclass
class RawDocument:
    url: str
    title: str
    html_content: str           # raw HTML body (or plain text for API)
    source: str = "pucit"
    scrape_date: str = field(
        default_factory=lambda: datetime.utcnow().strftime("%Y-%m-%d")
    )
    extra: dict = field(default_factory=dict)


class PucitCrawler(BaseCrawler):
    """
    Strategy:
    1. Paginate through WP REST API /pages and /posts.
    2. For each item, grab rendered content (already HTML-stripped by WP).
    3. Optionally fetch the live URL for JS-rendered content not in API.
    """

    # ── WordPress REST API ────────────────────────────────────────

    def _fetch_wp_items(self, endpoint: str) -> Generator[dict, None, None]:
        page = 1
        while True:
            resp = self.get(endpoint, params={"per_page": WP_PAGE_SIZE, "page": page})
            if resp is None:
                break
            items = resp.json()
            if not items:
                break
            yield from items
            # WP API returns X-WP-TotalPages header
            total_pages = int(resp.headers.get("X-WP-TotalPages", 1))
            if page >= total_pages:
                break
            page += 1

    def crawl_wp_api(self) -> list[RawDocument]:
        """Collect all WordPress pages and posts via REST API."""
        docs: list[RawDocument] = []
        for endpoint_name, endpoint_url in [("page", WP_API_PAGES_URL), ("post", WP_API_POSTS_URL)]:
            logger.info("Crawling WP API endpoint: %s", endpoint_url)
            for item in self._fetch_wp_items(endpoint_url):
                title   = item.get("title", {}).get("rendered", "")
                content = item.get("content", {}).get("rendered", "")
                url     = item.get("link", "")
                modified = item.get("modified", "")[:10]

                # Save raw API JSON
                raw_path = RAW_DIR / f"wp_{endpoint_name}_{item['id']}.json"
                raw_path.write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")

                docs.append(RawDocument(
                    url=url,
                    title=title,
                    html_content=content,
                    source="pucit_wp_api",
                    scrape_date=modified or datetime.utcnow().strftime("%Y-%m-%d"),
                    extra={"wp_id": item.get("id"), "type": endpoint_name},
                ))
        logger.info("WP API: collected %d documents", len(docs))
        return docs

    # ── HTML fallback ─────────────────────────────────────────────

    def crawl_allowlist_html(self) -> list[RawDocument]:
        """Fetch pages from the allowlist that need HTML scraping."""
        docs: list[RawDocument] = []
        if not ALLOWLIST_FILE.exists():
            logger.warning("Allowlist file not found: %s", ALLOWLIST_FILE)
            return docs

        with open(ALLOWLIST_FILE, encoding="utf-8") as f:
            urls = [
                line.strip() for line in f
                if line.strip() and not line.startswith("#")
                and line.strip().startswith("https://pucit.edu.pk")
            ]

        for url in urls:
            logger.info("HTML crawl: %s", url)
            resp = self.get(url)
            if resp is None:
                continue
            soup = BeautifulSoup(resp.text, "lxml")
            title_tag = soup.find("title")
            title = title_tag.get_text(strip=True) if title_tag else url

            # Save raw HTML
            self.save_raw(resp.content, url, ".html")

            docs.append(RawDocument(
                url=url,
                title=title,
                html_content=resp.text,
                source="pucit_html",
            ))
        logger.info("HTML allowlist: collected %d documents", len(docs))
        return docs

    def load_from_cache(self) -> list[RawDocument]:
        """Load previously saved raw JSON files from data/raw/."""
        docs: list[RawDocument] = []
        raw_files = list(RAW_DIR.glob("wp_*.json"))
        if not raw_files:
            return docs

        logger.info("Loading %d cached documents from %s", len(raw_files), RAW_DIR)
        for path in raw_files:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                title = data.get("title", {}).get("rendered", "")
                content = data.get("content", {}).get("rendered", "")
                url = data.get("link", "")
                modified = data.get("modified", "")[:10]
                doc_type = "page" if "wp_page_" in path.name else "post"

                docs.append(RawDocument(
                    url=url,
                    title=title,
                    html_content=content,
                    source="pucit_wp_api",
                    scrape_date=modified or datetime.utcnow().strftime("%Y-%m-%d"),
                    extra={"wp_id": data.get("id"), "type": doc_type},
                ))
            except Exception as exc:
                logger.warning("Error reading %s: %s", path.name, exc)
        return docs

    def crawl_all(self, use_cache: bool = True) -> list[RawDocument]:
        if use_cache:
            cached = self.load_from_cache()
            if cached:
                logger.info("Using %d cached raw documents (no network re-crawl required)", len(cached))
                seen: set[str] = set()
                unique: list[RawDocument] = []
                for doc in cached:
                    if doc.url and doc.url not in seen:
                        seen.add(doc.url)
                        unique.append(doc)
                return unique

        docs = self.crawl_wp_api()
        docs += self.crawl_allowlist_html()
        # deduplicate by URL
        seen: set[str] = set()
        unique: list[RawDocument] = []
        for doc in docs:
            if doc.url not in seen:
                seen.add(doc.url)
                unique.append(doc)
        logger.info("Total unique documents after dedup: %d", len(unique))
        return unique

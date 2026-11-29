"""
ingestion/crawl_full_site.py

BFS full-site crawler for pucit.edu.pk.
Discovers ALL internal links not already in the WordPress API cache,
downloads them, and saves as html_<hash>.json in ingestion/data/raw/.

Usage:
    .\.venv\Scripts\python.exe ingestion/crawl_full_site.py
"""

import hashlib
import json
import logging
import re
import sys
import time
from collections import deque
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
import urllib3

urllib3.disable_warnings()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

RAW_DIR = ROOT / "ingestion" / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

BASE_DOMAIN = "pucit.edu.pk"
START_URLS = [
    "https://pucit.edu.pk/",
    "https://pucit.edu.pk/sitemap.xml",
    "https://pucit.edu.pk/departments/",
    "https://pucit.edu.pk/cs/",
    "https://pucit.edu.pk/se/",
    "https://pucit.edu.pk/it/",
    "https://pucit.edu.pk/ds/",
    "https://pucit.edu.pk/faculty/",
    "https://pucit.edu.pk/admissions/",
    "https://pucit.edu.pk/research/",
    "https://pucit.edu.pk/news/",
    "https://pucit.edu.pk/events/",
    "https://pucit.edu.pk/downloads/",
    "https://pucit.edu.pk/fee-structure/",
    "https://pucit.edu.pk/scholarships/",
    "https://pucit.edu.pk/contact/",
    "https://pucit.edu.pk/about/",
    "https://pucit.edu.pk/academics/",
    "https://pucit.edu.pk/examination/",
    "https://pucit.edu.pk/hostel/",
    "https://pucit.edu.pk/library/",
]

MAX_PAGES = 400
REQUEST_DELAY = 0.25  # seconds between requests

SKIP_EXTENSIONS = {
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp",
    ".mp4", ".mp3", ".avi", ".mov", ".zip", ".rar", ".xlsx",
    ".xls", ".doc", ".docx", ".ppt", ".pptx", ".ico",
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; FCITGuideBot/1.0; +https://pucit.edu.pk)",
    "Accept": "text/html,application/xhtml+xml,*/*",
    "Accept-Language": "en-US,en;q=0.9",
}

LINK_RE = re.compile(
    r'href=["\']([^"\'#?]+)["\']',
    re.IGNORECASE,
)


def normalize_url(url: str) -> str:
    p = urlparse(url)
    # Strip fragment, clean trailing slash consistency
    return p._replace(fragment="", query="").geturl().rstrip("/")


def is_internal(url: str) -> bool:
    return BASE_DOMAIN in urlparse(url).netloc


def has_skip_ext(url: str) -> bool:
    path = urlparse(url).path.lower()
    if any(path.endswith(ext) for ext in SKIP_EXTENSIONS):
        return True
    # Skip WordPress pagination/archive/feed/attachment noise (posts are already in wp_*.json)
    if re.search(r"(/page/\d+|/tag/|/author/|/feed/|/wp-json/|/attachment/)", path):
        return True
    return False


def url_hash(url: str) -> str:
    return hashlib.md5(url.encode()).hexdigest()[:16]


def load_already_known() -> set:
    """Load all URLs already in raw cache (from WP API pages)."""
    known = set()
    for f in RAW_DIR.glob("wp_*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            link = d.get("link", "")
            if link:
                known.add(normalize_url(link))
        except Exception:
            pass
    for f in RAW_DIR.glob("html_*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            link = d.get("link", "")
            if link:
                known.add(normalize_url(link))
        except Exception:
            pass
    logger.info(f"Already cached: {len(known)} URLs")
    return known


def extract_links(html: str, base_url: str) -> list:
    links = []
    for match in LINK_RE.finditer(html):
        href = match.group(1).strip()
        if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
            continue
        full_url = urljoin(base_url, href)
        # Normalize
        full_url = normalize_url(full_url)
        if is_internal(full_url) and not has_skip_ext(full_url):
            links.append(full_url)
    return links


def save_html_page(url: str, html: str, title: str = ""):
    h = url_hash(url)
    out_path = RAW_DIR / f"html_{h}.json"
    data = {
        "id": h,
        "link": url,
        "title": {"rendered": title or url},
        "content": {"rendered": html},
        "type": "html_crawled",
        "source": "bfs_crawler",
    }
    out_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return out_path


def crawl():
    session = requests.Session()
    session.verify = False
    session.headers.update(HEADERS)

    known_urls = load_already_known()
    visited = set(known_urls)  # don't re-crawl already-cached pages
    queue = deque()
    new_pages = 0

    # Seed from START_URLS
    for url in START_URLS:
        norm = normalize_url(url)
        if norm not in visited:
            queue.append(norm)

    # Also extract all internal links from existing wp_*.json files so every inside link is queued
    queued_set = set(queue)
    for f in RAW_DIR.glob("wp_*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            base = d.get("link", "https://pucit.edu.pk/")
            content = d.get("content", {})
            raw_html = content.get("rendered", "") if isinstance(content, dict) else str(content)
            for link in extract_links(raw_html, base):
                if link not in visited and link not in queued_set:
                    queue.append(link)
                    queued_set.add(link)
        except Exception:
            pass

    # Crawl the START_URLS first, then process
    logger.info(f"Starting BFS crawl. Queue size: {len(queue)}, Max pages: {MAX_PAGES}")

    while queue and new_pages < MAX_PAGES:
        url = queue.popleft()

        if url in visited:
            continue
        visited.add(url)

        # Skip sitemap.xml specially — parse it
        if "sitemap" in url:
            try:
                resp = session.get(url, timeout=15)
                if resp.status_code == 200:
                    # Extract URLs from sitemap
                    for m in re.finditer(r"<loc>(.*?)</loc>", resp.text, re.DOTALL):
                        loc = m.group(1).strip()
                        norm = normalize_url(loc)
                        if is_internal(norm) and not has_skip_ext(norm) and norm not in visited:
                            queue.append(norm)
                    logger.info(f"Sitemap processed: {url}")
            except Exception as e:
                logger.warning(f"Sitemap failed: {url} — {e}")
            continue

        try:
            resp = session.get(url, timeout=15)
        except Exception as e:
            logger.warning(f"Request failed: {url} — {e}")
            continue

        if resp.status_code != 200:
            logger.debug(f"Non-200 ({resp.status_code}): {url}")
            continue

        content_type = resp.headers.get("content-type", "")
        if "html" not in content_type and "xml" not in content_type:
            logger.debug(f"Non-HTML skipped: {url}")
            continue

        html = resp.text

        # Extract title
        title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.DOTALL | re.IGNORECASE)
        title = title_match.group(1).strip() if title_match else url

        # Save
        saved = save_html_page(url, html, title)
        new_pages += 1
        logger.info(f"[{new_pages}/{MAX_PAGES}] Saved: {url} → {saved.name}")

        # Extract links and enqueue
        new_links = extract_links(html, url)
        for link in new_links:
            if link not in visited:
                queue.append(link)

        time.sleep(REQUEST_DELAY)

    logger.info(f"BFS crawl complete. New pages saved: {new_pages}")
    return new_pages


if __name__ == "__main__":
    total = crawl()
    print(f"\n✅ Crawl done. {total} new pages saved to ingestion/data/raw/")

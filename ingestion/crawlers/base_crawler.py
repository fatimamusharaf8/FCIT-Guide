"""
ingestion/crawlers/base_crawler.py
Shared HTTP session, rate-limiting, robots.txt check, and retry logic
used by all concrete crawlers.
"""

import time
import hashlib
import logging
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
import urllib3

# Suppress InsecureRequestWarning when connecting to university hosts with untrusted root certs
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Try using the OS certificate store (Windows certificate manager)
try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass

from ingestion.config.settings import (
    REQUEST_DELAY_SECONDS,
    REQUEST_TIMEOUT_SECONDS,
    MAX_RETRIES,
    USER_AGENT,
    RAW_DIR,
)

logger = logging.getLogger(__name__)


class BaseCrawler:
    """Thread-safe base class with politeness controls."""

    def __init__(self, verify_ssl: bool = False):
        self.verify_ssl = verify_ssl
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self._robot_parsers: dict[str, RobotFileParser] = {}
        self._last_request_time: float = 0.0

    # ── Robots.txt ────────────────────────────────────────────────

    def _get_robot_parser(self, base_url: str) -> RobotFileParser:
        if base_url not in self._robot_parsers:
            rp = RobotFileParser()
            robots_url = f"{base_url.rstrip('/')}/robots.txt"
            try:
                # Use requests to fetch robots.txt so verify_ssl is respected
                resp = self.session.get(robots_url, timeout=10, verify=self.verify_ssl)
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                    logger.info("Loaded robots.txt from %s", robots_url)
                else:
                    logger.info("robots.txt not found (%d), defaulting to allow", resp.status_code)
            except Exception as exc:
                logger.warning("Could not load robots.txt (%s): %s", robots_url, exc)
            self._robot_parsers[base_url] = rp
        return self._robot_parsers[base_url]

    def is_allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        base_url = f"{parsed.scheme}://{parsed.netloc}"
        rp = self._get_robot_parser(base_url)
        allowed = rp.can_fetch(USER_AGENT, url)
        if not allowed:
            logger.warning("robots.txt disallows: %s", url)
        return allowed

    # ── HTTP ──────────────────────────────────────────────────────

    def _polite_wait(self):
        """Ensure minimum delay between requests."""
        elapsed = time.time() - self._last_request_time
        if elapsed < REQUEST_DELAY_SECONDS:
            time.sleep(REQUEST_DELAY_SECONDS - elapsed)

    def get(self, url: str, **kwargs) -> requests.Response | None:
        """GET with retry and politeness. Returns None on failure."""
        if not self.is_allowed(url):
            return None

        kwargs.setdefault("verify", self.verify_ssl)

        self._polite_wait()
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = self.session.get(
                    url,
                    timeout=REQUEST_TIMEOUT_SECONDS,
                    **kwargs
                )
                self._last_request_time = time.time()
                resp.raise_for_status()
                logger.debug("GET %s → %d", url, resp.status_code)
                return resp
            except requests.RequestException as exc:
                logger.warning("Attempt %d/%d failed for %s: %s", attempt, MAX_RETRIES, url, exc)
                if attempt < MAX_RETRIES:
                    time.sleep(REQUEST_DELAY_SECONDS * attempt)
        logger.error("All %d attempts failed for %s", MAX_RETRIES, url)
        return None

    # ── Persistence ───────────────────────────────────────────────

    @staticmethod
    def save_raw(content: bytes, url: str, suffix: str = ".html") -> Path:
        """Save raw bytes to data/raw/ keyed by URL hash."""
        url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]
        filename = f"{url_hash}{suffix}"
        path = RAW_DIR / filename
        path.write_bytes(content)
        return path

    @staticmethod
    def content_hash(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

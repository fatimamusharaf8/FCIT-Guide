"""
ingestion/processors/html_cleaner.py
Converts raw HTML (from WP API rendered content or scraped pages)
into clean plain-text with minimal noise.

Removes: navigation, header, footer, sidebars, ads, scripts, styles,
         WP shortcodes, encoded base64 blobs.
Preserves: meaningful headings, paragraphs, tables (as plain text).
"""

import re
import logging
from bs4 import BeautifulSoup, NavigableString

logger = logging.getLogger(__name__)

# Tags whose entire subtree should be dropped
_REMOVE_TAGS = {
    "script", "style", "nav", "header", "footer",
    "aside", "noscript", "iframe", "form",
    "button", "svg", "figure", "img",
}

# CSS classes / IDs that indicate navigational / boilerplate content
_NOISE_CLASSES = {
    "nav", "navbar", "menu", "sidebar", "widget",
    "footer", "header", "breadcrumb", "pagination",
    "social", "share", "cookie", "banner", "ad",
    "advertisement", "popup", "modal",
}

# Dummy template placeholders found in old WordPress theme demos
_DUMMY_PATTERNS = [
    re.compile(r"lorem\s+ipsum", re.IGNORECASE),
    re.compile(r"terraforming\s+of\s+mars", re.IGNORECASE),
    re.compile(r"robert\s+palmer\s+junior", re.IGNORECASE),
    re.compile(r"joana\s+atkinson", re.IGNORECASE),
    re.compile(r"barbara\s+hitchens", re.IGNORECASE),
]


def is_dummy_placeholder(text: str) -> bool:
    """Check if the text is dummy placeholder content from old WordPress themes."""
    return any(pattern.search(text) for pattern in _DUMMY_PATTERNS)

# Runs of whitespace
_WHITESPACE_RE = re.compile(r"\n{3,}")

# Looks like base64 (long alphanum run with = padding common in WP vc_raw_html)
_BASE64_RE = re.compile(r"[A-Za-z0-9+/]{80,}={0,2}")


def _has_noise_class(tag) -> bool:
    if not hasattr(tag, "attrs") or tag.attrs is None:
        return False
    classes = tag.attrs.get("class", [])
    if isinstance(classes, str):
        classes = [classes]
    elif not isinstance(classes, list):
        classes = []
    tag_id = tag.attrs.get("id", "")
    if not isinstance(tag_id, str):
        tag_id = str(tag_id) if tag_id is not None else ""
    combined = " ".join(classes).lower() + " " + tag_id.lower()
    return any(noise in combined for noise in _NOISE_CLASSES)


def _table_to_text(table) -> str:
    """Convert an HTML table to a readable plain-text grid."""
    rows = []
    for tr in table.find_all("tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
        rows.append(" | ".join(cells))
    return "\n".join(rows)


def clean_html(html: str, base_url: str = "") -> str:
    """
    Main entry point.
    Returns clean plain text string.
    """
    if not html or not html.strip():
        return ""

    soup = BeautifulSoup(html, "lxml")

    # 1. Remove noisy tags entirely
    for tag in list(soup.find_all(_REMOVE_TAGS)):
        tag.decompose()

    # 2. Remove noisy class/id containers
    for tag in list(soup.find_all(True)):
        if _has_noise_class(tag):
            tag.decompose()

    # 3. Convert tables to plain text before stripping tags
    table_texts: list[str] = []
    for table in list(soup.find_all("table")):
        table_texts.append(_table_to_text(table))
        table.replace_with("\n[TABLE]\n" + _table_to_text(table) + "\n[/TABLE]\n")

    # 4. Convert headings to markdown-style lines
    for level in range(1, 7):
        for h in list(soup.find_all(f"h{level}")):
            prefix = "#" * level
            text = h.get_text(" ", strip=True)
            h.replace_with(f"\n{prefix} {text}\n")

    # 5. Extract text
    text = soup.get_text(separator="\n")

    # 6. Remove WP shortcodes
    text = _WP_SHORTCODE_RE.sub("", text)

    # 7. Remove base64 blobs
    text = _BASE64_RE.sub("", text)

    # 8. Normalise whitespace
    lines = [line.strip() for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)
    text = _WHITESPACE_RE.sub("\n\n", text).strip()

    # 9. Discard dummy theme demo placeholders
    if is_dummy_placeholder(text):
        return ""

    return text

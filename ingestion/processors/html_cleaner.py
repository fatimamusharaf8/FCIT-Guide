"""
ingestion/processors/html_cleaner.py
Converts raw HTML (from WP API rendered content or scraped pages)
into clean plain-text with minimal noise.

Removes: navigation, header, footer, sidebars, ads, scripts, styles,
         WP shortcodes, encoded base64 blobs.
Preserves: meaningful headings, paragraphs, tables (as plain text).
"""

import re
import base64
import urllib.parse
import logging
from bs4 import BeautifulSoup, NavigableString

logger = logging.getLogger(__name__)

# Tags whose entire subtree should be dropped
_REMOVE_TAGS = {
    "script", "style", "nav", "header", "footer",
    "aside", "noscript", "form", "button", "svg",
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

# Visual Composer shortcodes (excluding vc_raw_html which we decode first)
_WP_SHORTCODE_RE = re.compile(r"\[\/?\w[\w\-]*[^\]]*\]", re.IGNORECASE)


def _decode_vc_raw_html(html: str) -> str:
    """
    WordPress pages on PUCIT heavily use Visual Composer [vc_raw_html] tags
    storing URL-encoded base64 HTML containing the actual tables, headings, and inner content.
    Decode them into plain HTML before extracting text.
    """
    def _repl(match):
        raw_b64 = match.group(1).strip()
        try:
            unquoted = urllib.parse.unquote(raw_b64)
            decoded = base64.b64decode(unquoted).decode("utf-8", errors="ignore")
            if "%3C" in decoded or "%20" in decoded:
                decoded = urllib.parse.unquote(decoded)
            return f"\n{decoded}\n"
        except Exception:
            return ""

    return re.sub(
        r"\[vc_raw_html\](.*?)\[/vc_raw_html\]",
        _repl,
        html,
        flags=re.DOTALL | re.IGNORECASE
    )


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
    Returns clean plain text string with all tables, headings, and inner content preserved.
    """
    if not html or not html.strip():
        return ""

    # 0. Decode any Visual Composer raw HTML base64 blocks first
    html = _decode_vc_raw_html(html)

    soup = BeautifulSoup(html, "lxml")

    # 1. Remove noisy tags entirely
    for tag in list(soup.find_all(_REMOVE_TAGS)):
        tag.decompose()

    # 2. Remove noisy class/id containers
    for tag in list(soup.find_all(True)):
        if _has_noise_class(tag):
            tag.decompose()

    # 3. Convert videos (iframes, video tags) to descriptive text
    for iframe in list(soup.find_all("iframe")):
        src = iframe.get("src", "").strip()
        title = iframe.get("title", "").strip() or "Video Reference"
        if src:
            iframe.replace_with(f"\n[Video: {title} (URL: {src})]\n")
        else:
            iframe.decompose()

    for video in list(soup.find_all("video")):
        src = video.get("src", "").strip()
        if not src:
            source_tag = video.find("source")
            if source_tag:
                src = source_tag.get("src", "").strip()
        if src:
            video.replace_with(f"\n[Video: Media Clip (URL: {src})]\n")
        else:
            video.decompose()

    # 4. Convert images and diagrams to readable markdown references
    for img in list(soup.find_all("img")):
        src = img.get("src", "").strip()
        alt = img.get("alt", "").strip()
        title = img.get("title", "").strip()
        desc = alt or title or (src.split("/")[-1].replace("-", " ").replace("_", " ").split(".")[0] if src else "Diagram")
        # Filter out tiny tracking pixels or spacers
        if src and not any(skip in src.lower() for skip in ["pixel", "spacer", "1x1", "blank.gif"]):
            img.replace_with(f"\n[Diagram/Image: {desc} (URL: {src})]\n")
        else:
            img.decompose()

    # 5. Convert tables to plain text before stripping tags
    for table in list(soup.find_all("table")):
        table_str = _table_to_text(table)
        table.replace_with(f"\n[TABLE]\n{table_str}\n[/TABLE]\n")

    # 6. Convert headings to markdown-style lines
    for level in range(1, 7):
        for h in list(soup.find_all(f"h{level}")):
            prefix = "#" * level
            text = h.get_text(" ", strip=True)
            h.replace_with(f"\n{prefix} {text}\n")

    # 7. Preserve all links, references, and downloads as readable text
    for a in list(soup.find_all("a", href=True)):
        href = a.get("href", "").strip()
        link_text = a.get_text(" ", strip=True)
        if href and not href.startswith(("#", "javascript:", "tel:")):
            if link_text:
                a.replace_with(f" {link_text} ({href}) ")
            else:
                a.replace_with(f" ({href}) ")

    # 6. Extract text
    text = soup.get_text(separator="\n")

    # 7. Remove remaining WP shortcodes
    text = _WP_SHORTCODE_RE.sub("", text)

    # 8. Normalise whitespace
    lines = [line.strip() for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)
    text = _WHITESPACE_RE.sub("\n\n", text).strip()

    # 9. Discard dummy theme demo placeholders
    if is_dummy_placeholder(text):
        return ""

    return text

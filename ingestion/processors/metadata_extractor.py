"""
ingestion/processors/metadata_extractor.py
Heuristically infer metadata fields from document title, URL and content.
Populates department, program, degree_level and doc_type fields.
"""

import re
import logging

logger = logging.getLogger(__name__)

# ── Keyword maps ─────────────────────────────────────────────────

_DEPT_KEYWORDS: dict[str, list[str]] = {
    "IT":   ["information technology", "bs it", "bsit", "ms it"],
    "CS":   ["computer science", "bs cs", "bscs", "ms cs", "mphil cs", "phd cs"],
    "SE":   ["software engineering", "bs se", "bsse", "ms se"],
    "DS":   ["data science", "bs ds", "ms ds", "mphil ds", "phd ds", "ai"],
    "FCIT": ["fcit", "pucit", "faculty of computing", "university of the punjab"],
}

_PROGRAM_PATTERNS: dict[str, list[str]] = {
    "BS IT":    ["bs it", "bsit", "bachelor.*information technology"],
    "BS CS":    ["bs cs", "bscs", "bachelor.*computer science"],
    "BS SE":    ["bs se", "bsse", "bachelor.*software engineering"],
    "BS DS":    ["bs ds", "bachelor.*data science"],
    "MS CS":    ["ms cs", "m\.sc.*computer"],
    "MS DS":    ["ms ds", "ms.*data science"],
    "MPhil CS": ["mphil cs", "m\.phil.*computer"],
    "MPhil AI": ["mphil ai", "m\.phil.*artificial", "mphil.*ai"],
    "MPhil DS": ["mphil ds", "m\.phil.*data"],
    "PhD CS":   ["phd cs", "ph\.d.*computer"],
    "PhD DS":   ["phd ds", "ph\.d.*data"],
}

_DEGREE_KEYWORDS: dict[str, list[str]] = {
    "BS":    ["bs ", "b\.sc", "bachelor", "undergraduate"],
    "MPhil": ["mphil", "m\.phil", "master of philosophy"],
    "MS":    ["ms ", "m\.sc", "master of science"],
    "PhD":   ["phd", "ph\.d", "doctorate", "doctoral"],
}

_DOCTYPE_KEYWORDS: dict[str, list[str]] = {
    "fee":        ["fee", "tuition", "semester fee", "charges"],
    "admission":  ["admission", "eligibility", "merit", "apply", "enroll"],
    "curriculum": ["curriculum", "course outline", "credit hour", "syllabus"],
    "faculty":    ["faculty", "professor", "lecturer", "dr.", "staff", "dean"],
    "regulation": ["regulation", "policy", "rules", "statute", "guideline"],
    "notice":     ["notice", "announcement", "circular", "result", "schedule"],
    "program":    ["program", "degree", "department"],
}


def _match_keywords(text: str, keyword_map: dict[str, list[str]]) -> str | None:
    """Return the first key whose keyword list has a match in text."""
    text_lower = text.lower()
    for key, keywords in keyword_map.items():
        for kw in keywords:
            if re.search(kw, text_lower):
                return key
    return None


def extract_metadata(
    url: str,
    title: str,
    text: str,
    extra: dict | None = None,
) -> dict:
    """
    Returns a metadata dict with inferred fields.
    Callers can override any field after calling this.
    """
    combined = f"{url} {title} {text[:500]}"   # use first 500 chars of content

    department   = _match_keywords(combined, _DEPT_KEYWORDS)
    program      = _match_keywords(combined, _PROGRAM_PATTERNS)
    degree_level = _match_keywords(combined, _DEGREE_KEYWORDS)
    doc_type     = _match_keywords(combined, _DOCTYPE_KEYWORDS) or "general"

    # Try to find academic year/session from text  e.g. "2024-25" or "Fall 2024"
    year_match = re.search(
        r"(20\d{2}[-–]\d{2,4}|fall\s+20\d{2}|spring\s+20\d{2}|autumn\s+20\d{2})",
        combined, re.IGNORECASE
    )
    academic_session = year_match.group(0) if year_match else ""

    return {
        "url":              url,
        "title":            title,
        "department":       department or "FCIT",
        "program":          program or "",
        "degree_level":     degree_level or "",
        "doc_type":         doc_type,
        "academic_session": academic_session,
    }

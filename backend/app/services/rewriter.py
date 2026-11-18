"""
backend/app/services/rewriter.py
Detects whether a query is in English or Roman Urdu, then rewrites
Roman Urdu queries into clean English search queries using Groq.

Roman Urdu detection: simple heuristic (Latin script with Urdu phonemes).
Rewriting: fast llama-3.1-8b-instant via Groq (cheap & quick).
"""

from __future__ import annotations
import re
import logging

from groq import Groq

from backend.app.config import settings

logger = logging.getLogger(__name__)

_groq_client: Groq | None = None

# Common Roman Urdu words / patterns that rarely appear in English
_ROMAN_URDU_MARKERS = re.compile(
    r"\b(mein|hai|hain|ka|ki|ke|ko|se|aur|ya|kya|kaise|kahan|"
    r"ap|aap|hum|yeh|woh|iska|uska|kis|liye|matlab|bata|karo|"
    r"admission|eligibility.*ke|fee.*kya|program.*mein)\b",
    re.IGNORECASE,
)


def detect_language(text: str) -> str:
    """
    Returns 'roman_urdu' or 'en'.
    Heuristic: looks for Roman Urdu marker words.
    """
    if _ROMAN_URDU_MARKERS.search(text):
        return "roman_urdu"
    return "en"


def _get_groq() -> Groq:
    global _groq_client
    if _groq_client is None:
        _groq_client = Groq(api_key=settings.GROQ_API_KEY)
    return _groq_client


def rewrite_to_english(roman_urdu_query: str) -> str:
    """
    Rewrite a Roman Urdu question into a clear English search query.
    Returns the original query if Groq is not configured or on failure.
    """
    if not settings.GROQ_API_KEY or settings.GROQ_API_KEY.startswith("your_"):
        return roman_urdu_query

    prompt = (
        "You are a query rewriter for an FCIT university chatbot. "
        "The user asked a question in Roman Urdu (Urdu written in English letters). "
        "Rewrite it as a clear, concise English search query suitable for a knowledge base. "
        "Output ONLY the English query, nothing else.\n\n"
        f"Roman Urdu query: {roman_urdu_query}\n"
        "English query:"
    )
    try:
        resp = _get_groq().chat.completions.create(
            model=settings.REWRITER_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=100,
            temperature=0.0,
        )
        rewritten = resp.choices[0].message.content.strip()
        logger.info("Rewritten: '%s' → '%s'", roman_urdu_query, rewritten)
        return rewritten
    except Exception as exc:
        logger.error("Query rewriting failed: %s", exc)
        return roman_urdu_query   # fallback: use original

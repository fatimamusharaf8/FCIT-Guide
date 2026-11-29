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
# Note: exclude "se" (Software Engineering) and "is" (English) to avoid false positives
_ROMAN_URDU_MARKERS = re.compile(
    r"\b(mein|hai|hain|ka|ki|ke|ko|aur|ya|kya|kaise|kahan|"
    r"aap|hum|yeh|woh|iska|uska|kis|liye|matlab|bata|karo|kitni|kitna|"
    r"kya\s+hai|batao|bataen|chahiye)\b",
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
        _groq_client = Groq(api_key=settings.GROQ_API_KEY, max_retries=0)
    return _groq_client


def contextualize_query(query: str, history: list | None = None) -> str:
    """
    If conversation history exists, reformulate follow-up questions
    (e.g., 'And what about BS IT?', 'Fee kitni hai iski?') into a complete standalone search query.
    """
    if not history or not settings.GROQ_API_KEY or settings.GROQ_API_KEY.startswith("your_"):
        return query

    # Take up to the last MAX_HISTORY_TURNS * 2 messages
    recent = history[-(settings.MAX_HISTORY_TURNS * 2):]
    history_lines = []
    for m in recent:
        role = getattr(m, "role", None) or (m.get("role") if isinstance(m, dict) else "user")
        content = getattr(m, "content", None) or (m.get("content") if isinstance(m, dict) else "")
        history_lines.append(f"{role.capitalize()}: {content[:200]}")

    history_text = "\n".join(history_lines)
    prompt = (
        "Given the recent conversation history and the user's latest question, "
        "rewrite the latest question into a single standalone search query containing all necessary context "
        "(such as department, degree name, topic like fee or eligibility). "
        "If it is already clear and standalone, return it unchanged. "
        "Output ONLY the rewritten standalone query, nothing else.\n\n"
        f"Conversation History:\n{history_text}\n\n"
        f"Latest Question: {query}\n"
        "Standalone Query:"
    )
    try:
        resp = _get_groq().chat.completions.create(
            model=settings.REWRITER_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=80,
            temperature=0.0,
        )
        reformulated = resp.choices[0].message.content.strip()
        logger.info("Contextualized follow-up: '%s' → '%s'", query, reformulated)
        return reformulated
    except Exception as exc:
        logger.warning("Contextualization skipped (%s)", exc)
        return query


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


def prepare_search_query(
    query: str,
    history: list | None = None,
    language: str = "en",
) -> str:
    """
    Combine follow-up contextualization and Roman Urdu → English translation into a single
    LLM call when needed, avoiding 2 sequential round-trips.
    """
    needs_context = bool(history)
    needs_translation = (language == "roman_urdu")

    if not needs_context and not needs_translation:
        return query
    if not settings.GROQ_API_KEY or settings.GROQ_API_KEY.startswith("your_"):
        return query

    if needs_context and not needs_translation:
        return contextualize_query(query, history=history)
    if needs_translation and not needs_context:
        return rewrite_to_english(query)

    # Both follow-up context AND Roman Urdu translation in one fast call
    recent = history[-(settings.MAX_HISTORY_TURNS * 2):]
    history_lines = []
    for m in recent:
        role = getattr(m, "role", None) or (m.get("role") if isinstance(m, dict) else "user")
        content = getattr(m, "content", None) or (m.get("content") if isinstance(m, dict) else "")
        history_lines.append(f"{role.capitalize()}: {content[:200]}")

    prompt = (
        "You are a search query optimizer for an FCIT university knowledge base. "
        "Given the conversation history and a Roman Urdu follow-up question, "
        "output a single standalone English search query with full context (degree, department, topic). "
        "Output ONLY the English search query.\n\n"
        f"History:\n{chr(10).join(history_lines)}\n\n"
        f"Question: {query}\n"
        "English Search Query:"
    )
    try:
        resp = _get_groq().chat.completions.create(
            model=settings.REWRITER_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=90,
            temperature=0.0,
        )
        optimized = resp.choices[0].message.content.strip()
        logger.info("Combined rewrite+contextualize: '%s' → '%s'", query, optimized)
        return optimized or query
    except Exception as exc:
        logger.warning("Combined query prep failed (%s), using original", exc)
        return query

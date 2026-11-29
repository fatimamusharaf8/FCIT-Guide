"""
backend/app/services/llm.py
Generates grounded answers using Groq LLM.

Rules enforced via system prompt:
  - Answer ONLY from retrieved context
  - Never invent information
  - If context is insufficient, refuse politely
  - Cite sources by title/URL
"""

from __future__ import annotations
import logging

from groq import Groq

from backend.app.config import settings
from backend.app.services.retriever import RetrievedChunk

logger = logging.getLogger(__name__)

_groq_client: Groq | None = None

_SYSTEM_PROMPT = """You are FCIT Guide, an official information assistant for the Faculty of Computing and Information Technology (FCIT), University of the Punjab, Lahore.

STRICT ACCURACY RULES — follow these without exception:
1. Answer ONLY using the provided Context below. Do not use any external knowledge.
2. Never invent, guess, or extrapolate dates, fees, names, or policies. If a specific detail is missing from the Context, state clearly what is missing and share any relevant official link from the Context instead.
3. If the Context does not contain enough information to answer at all, respond with:
   "I'm sorry, I don't have sufficient information about this in my knowledge base. Please visit https://pucit.edu.pk or contact FCIT directly."
4. Always pay close attention to program names (BS CS, BS SE, BS IT, BS DS, MPhil, PhD) and academic sessions/years so you never mix up details across programs or batches.
5. Always answer in the same language as the user's question (English or Roman Urdu).
6. If the question is completely unrelated to FCIT / University of the Punjab, say:
   "I can only answer questions about FCIT, University of the Punjab."

RESPONSE STRUCTURE & CLARITY RULES:
- Start with a direct, 1–2 sentence summary answering the core question immediately.
- Organize details using short Markdown headings (`### Heading`) and clean bullet points (`- **Label:** detail`).
- Never output raw `[TABLE]`, `[/TABLE]`, or unformatted pipe-separated dumps — convert tabular data into clean bullet lists or short sections.
- Keep paragraphs short (2–3 lines max) and easy for students to scan.
- Cite relevant source numbers inline or at the bottom as `**Sources:** [1], [2]`."""

_NO_CONTEXT_RESPONSE_EN = (
    "I'm sorry, I don't have sufficient information about this topic in my knowledge base. "
    "Please visit https://pucit.edu.pk or contact FCIT directly for accurate information."
)

_NO_CONTEXT_RESPONSE_RU = (
    "Mujhe is topic ke baare mein apni knowledge base mein kafi information nahi mili. "
    "Meherbani karke https://pucit.edu.pk visit karein ya FCIT se directly rabta karein."
)


def _get_groq() -> Groq:
    global _groq_client
    if _groq_client is None:
        _groq_client = Groq(api_key=settings.GROQ_API_KEY, max_retries=0)
    return _groq_client


def _build_context(chunks: list[RetrievedChunk]) -> str:
    parts = []
    for i, chunk in enumerate(chunks, 1):
        meta_tags = [
            t for t in [
                chunk.department and f"Dept: {chunk.department}",
                chunk.program and f"Program: {chunk.program}",
                chunk.degree_level and f"Level: {chunk.degree_level}",
                chunk.academic_session and f"Session: {chunk.academic_session}",
            ] if t
        ]
        meta_str = f" | {' | '.join(meta_tags)}" if meta_tags else ""
        source_info = f"[{i}] Source: {chunk.title} ({chunk.url}){meta_str}"
        parts.append(f"{source_info}\n{chunk.raw_text}")
    return "\n\n---\n\n".join(parts)


def generate_answer(
    query: str,
    chunks: list[RetrievedChunk],
    history: list | None = None,
    language: str = "en",
) -> str:
    """
    Generate a grounded answer from retrieved chunks and recent conversation history.

    Args:
        query:    The user query.
        chunks:   Retrieved knowledge chunks.
        history:  Recent conversation messages for context memory.
        language: 'en' or 'roman_urdu' – controls refusal message language.

    Returns:
        Answer string.
    """
    if not chunks:
        logger.info("No chunks retrieved — returning refusal.")
        return _NO_CONTEXT_RESPONSE_RU if language == "roman_urdu" else _NO_CONTEXT_RESPONSE_EN

    if not settings.GROQ_API_KEY or settings.GROQ_API_KEY.startswith("your_"):
        top = chunks[0]
        return (
            f"**Information retrieved from official FCIT source ({top.title}):**\n\n"
            f"{top.raw_text[:400]}...\n\n"
            f"*(Set your `GROQ_API_KEY` in `backend/.env` for synthesized generation.)*"
        )

    context = _build_context(chunks)
    user_message = (
        f"Context from Official FCIT Knowledge Base:\n{context}\n\n"
        f"User Question: {query}\n\n"
        f"Please answer the question using only the Context above. "
        f"Maintain conversational continuity with the previous dialogue if relevant. "
        f"At the end, list the source numbers you used."
    )

    # Build multi-turn messages array
    messages = [{"role": "system", "content": _SYSTEM_PROMPT}]

    # Inject recent history (up to MAX_HISTORY_TURNS turns)
    if history:
        recent = history[-(settings.MAX_HISTORY_TURNS * 2):]
        for m in recent:
            role = getattr(m, "role", None) or (m.get("role") if isinstance(m, dict) else "user")
            content = getattr(m, "content", None) or (m.get("content") if isinstance(m, dict) else "")
            if role in ["user", "assistant"] and content:
                messages.append({"role": role, "content": content})

    messages.append({"role": "user", "content": user_message})

    # Candidate models to try in order of preference for high reliability
    primary = settings.LLM_MODEL
    fallbacks = ["qwen/qwen3.8-27b", "openai/gpt-oss-120b", "openai/gpt-oss-20b"]
    models_to_try = [primary] + [m for m in fallbacks if m != primary]

    last_error = None
    for model_name in models_to_try:
        try:
            logger.info("Attempting LLM generation with model '%s'...", model_name)
            resp = _get_groq().chat.completions.create(
                model=model_name,
                messages=messages,
                max_tokens=800,
                temperature=0.1,   # low for factual accuracy
            )
            raw_content = resp.choices[0].message.content
            if raw_content and raw_content.strip():
                answer = raw_content.strip()
                logger.info("LLM answer generated successfully using '%s' (%d chars)", model_name, len(answer))
                return answer
        except Exception as exc:
            last_error = exc
            logger.warning("LLM model '%s' failed: %s. Trying next candidate...", model_name, exc)

    logger.error("All candidate LLM models failed. Last error: %s", last_error, exc_info=True)

    # Graceful fallback: return top retrieved official chunks directly so the user gets the answer
    top_chunk = chunks[0]
    return (
        f"**Official FCIT Information ({top_chunk.title}):**\n\n"
        f"{top_chunk.raw_text}\n\n"
        f"*(Note: Generated directly from official records: {top_chunk.url})*"
    )

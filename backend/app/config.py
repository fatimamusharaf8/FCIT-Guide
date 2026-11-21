"""
backend/app/config.py
Single source of truth for all backend configuration.
Reads from environment variables (backend/.env).
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from backend directory
_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(_ENV_PATH)


class Settings:
    # ── Supabase ──────────────────────────────────────────────────
    SUPABASE_URL:               str = os.getenv("SUPABASE_URL", "")
    SUPABASE_ANON_KEY:          str = os.getenv("SUPABASE_ANON_KEY", "")
    SUPABASE_SERVICE_ROLE_KEY:  str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    SUPABASE_TABLE:             str = "knowledge_chunks"

    # ── Groq ──────────────────────────────────────────────────────
    GROQ_API_KEY:    str = os.getenv("GROQ_API_KEY", "")
    LLM_MODEL:       str = os.getenv("LLM_MODEL",       "llama-3.3-70b-versatile")
    REWRITER_MODEL:  str = os.getenv("REWRITER_MODEL",  "llama-3.1-8b-instant")
    WHISPER_MODEL:   str = os.getenv("WHISPER_MODEL",   "whisper-large-v3")

    # ── Embedding ─────────────────────────────────────────────────
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")

    # ── RAG tuning ────────────────────────────────────────────────
    SIMILARITY_THRESHOLD:  float = float(os.getenv("SIMILARITY_THRESHOLD", "0.35"))
    MAX_RETRIEVED_CHUNKS:  int   = int(os.getenv("MAX_RETRIEVED_CHUNKS",   "6"))
    MAX_HISTORY_TURNS:     int   = int(os.getenv("MAX_HISTORY_TURNS",      "5"))

    # ── Server ────────────────────────────────────────────────────
    API_HOST:    str = os.getenv("API_HOST", "0.0.0.0")
    API_PORT:    int = int(os.getenv("API_PORT", "8000"))
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")

    # ── Rate limiting ─────────────────────────────────────────────
    RATE_LIMIT_PER_MINUTE: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "20"))

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"


settings = Settings()

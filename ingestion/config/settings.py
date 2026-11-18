"""
ingestion/config/settings.py
Centralised configuration for the ingestion pipeline.
All paths, URLs, model names and tuning knobs live here.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root (two levels up from this file)
_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_ROOT / "backend" / ".env")

# ── Paths ────────────────────────────────────────────────────────
INGESTION_DIR = Path(__file__).resolve().parent.parent
DATA_DIR      = INGESTION_DIR / "data"
RAW_DIR       = DATA_DIR / "raw"
CLEANED_DIR   = DATA_DIR / "cleaned"
CHUNKS_DIR    = DATA_DIR / "chunks"
ALLOWLIST_FILE = INGESTION_DIR / "config" / "allowlist.txt"

RAW_DIR.mkdir(parents=True, exist_ok=True)
CLEANED_DIR.mkdir(parents=True, exist_ok=True)
CHUNKS_DIR.mkdir(parents=True, exist_ok=True)

# ── Target websites ──────────────────────────────────────────────
PUCIT_BASE_URL = "https://pucit.edu.pk"
PU_BASE_URL    = "https://pu.edu.pk"

# WordPress REST API endpoints (pucit.edu.pk is WordPress)
WP_API_PAGES_URL = f"{PUCIT_BASE_URL}/wp-json/wp/v2/pages"
WP_API_POSTS_URL = f"{PUCIT_BASE_URL}/wp-json/wp/v2/posts"
WP_PAGE_SIZE     = 100   # max items per WP API request

# ── Crawling settings ────────────────────────────────────────────
REQUEST_DELAY_SECONDS   = 1.5    # polite delay between HTTP requests
REQUEST_TIMEOUT_SECONDS = 20
MAX_RETRIES             = 3
USER_AGENT = (
    "FCITGuide-AcademicBot/1.0 "
    "(Final Year Project, University of the Punjab; "
    "contact: student@pucit.edu.pk)"
)

# ── Chunking ─────────────────────────────────────────────────────
CHUNK_SIZE_WORDS    = 175
CHUNK_OVERLAP_WORDS = 25

# ── Embedding ────────────────────────────────────────────────────
EMBEDDING_MODEL     = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
EMBEDDING_DIMENSION = 384
EMBEDDING_BATCH_SIZE = 64

# ── Supabase ─────────────────────────────────────────────────────
SUPABASE_URL              = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
SUPABASE_TABLE            = "knowledge_chunks"

# ── Metadata categories ──────────────────────────────────────────
DEPARTMENTS = ["IT", "CS", "SE", "DS", "FCIT"]
DEGREE_LEVELS = ["BS", "MPhil", "PhD", "MS"]
DOC_TYPES = [
    "program", "admission", "fee", "faculty",
    "regulation", "notice", "curriculum", "general"
]

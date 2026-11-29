"""
backend/app/main.py
FastAPI application entry point for FCIT Guide.

Registered routes:
    GET  /api/health        → health check
    POST /api/chat          → main RAG chat
    POST /api/audio         → audio → Whisper → RAG
    POST /api/image         → image → OCR → RAG
"""

from __future__ import annotations
from contextlib import asynccontextmanager
import logging
import threading

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler

from backend.app.config import settings
from backend.app.models.schemas import HealthResponse
from backend.app.middleware.rate_limiter import limiter
from backend.app.routers import chat, audio, image
from backend.app.services.embedder import warmup_embedder

# ── Logging ──────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s – %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("main")

@asynccontextmanager
async def _lifespan(app: FastAPI):
    def _bg_warmup():
        try:
            warmup_embedder()
        except Exception as exc:
            logger.warning("Embedder warmup skipped: %s", exc)
    threading.Thread(target=_bg_warmup, daemon=True).start()
    yield


# ── App ───────────────────────────────────────────────────────────
app = FastAPI(
    title="FCIT Guide API",
    description=(
        "RAG-based multimodal chatbot for Faculty of Computing and Information Technology, "
        "University of the Punjab, Lahore."
    ),
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=_lifespan,
)

# ── Rate limiting ─────────────────────────────────────────────────
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── CORS ──────────────────────────────────────────────────────────
# In production, replace "*" with your Vercel domain
_allowed_origins = (
    ["*"]
    if settings.ENVIRONMENT == "development"
    else [
        "https://fcit-guide.vercel.app",
        "https://fcit-guide.netlify.app",
    ]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────
app.include_router(chat.router,  prefix="/api")
app.include_router(audio.router, prefix="/api")
app.include_router(image.router, prefix="/api")


# ── Health check ─────────────────────────────────────────────────
@app.get("/api/health", response_model=HealthResponse, tags=["System"])
async def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        version="0.1.0",
        environment=settings.ENVIRONMENT,
    )


# ── Global error handler ──────────────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception: %s", exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred. Please try again."},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "backend.app.main:app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=(settings.ENVIRONMENT == "development"),
    )

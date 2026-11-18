"""
backend/app/middleware/rate_limiter.py
Per-IP rate limiting using slowapi (a Starlette/FastAPI wrapper for limits).
Applied globally in main.py.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

from backend.app.config import settings

# One limiter instance shared across the app
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[f"{settings.RATE_LIMIT_PER_MINUTE}/minute"],
)

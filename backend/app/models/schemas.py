"""
backend/app/models/schemas.py
Pydantic request and response models for the FCIT Guide API.
"""

from __future__ import annotations
from typing import Optional
from pydantic import BaseModel, Field


# ── Shared ────────────────────────────────────────────────────────

class Source(BaseModel):
    title: str
    url:   str
    score: float = Field(ge=0.0, le=1.0, description="Cosine similarity score")


# ── Chat ──────────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    role:    str = Field(..., description="'user' or 'assistant'")
    content: str = Field(..., description="Message text")


class ChatRequest(BaseModel):
    query:      str                   = Field(..., min_length=1, max_length=1000)
    session_id: Optional[str]        = None
    language:   Optional[str]        = None   # "en" | "roman_urdu" (auto-detected if None)
    history:    list[ChatMessage]    = Field(default_factory=list, description="Recent conversation turns for context memory")


class ChatResponse(BaseModel):
    answer:          str
    sources:         list[Source]
    language:        str            # "en" | "roman_urdu"
    session_id:      Optional[str]
    retrieved_chunks: int


# ── Audio ─────────────────────────────────────────────────────────

class AudioResponse(BaseModel):
    transcribed_text: str
    answer:           str
    sources:          list[Source]
    language:         str
    session_id:       Optional[str]


# ── Image ─────────────────────────────────────────────────────────

class ImageResponse(BaseModel):
    extracted_text: str
    answer:         str
    sources:        list[Source]
    session_id:     Optional[str]


# ── Health ────────────────────────────────────────────────────────

class HealthResponse(BaseModel):
    status:  str = "ok"
    version: str = "0.1.0"
    environment: str

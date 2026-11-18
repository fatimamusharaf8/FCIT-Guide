"""
backend/tests/test_api.py
Integration tests for FastAPI endpoints.
Tests:
  1. GET /api/health
  2. POST /api/chat with valid FCIT query
  3. POST /api/chat with off-topic query (refusal verification)
"""

from fastapi.testclient import TestClient
from backend.app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "version" in data


def test_chat_positive():
    payload = {
        "query": "What is the eligibility criteria for BS Computer Science?"
    }
    response = client.post("/api/chat", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "answer" in data
    assert "sources" in data
    assert data["retrieved_chunks"] > 0
    assert len(data["sources"]) > 0
    assert any("admission" in s["url"].lower() or "criteria" in s["url"].lower() for s in data["sources"])


def test_chat_negative_refusal():
    payload = {
        "query": "Who won the FIFA World Cup 2022?"
    }
    response = client.post("/api/chat", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["retrieved_chunks"] == 0
    assert "don't have sufficient information" in data["answer"].lower()

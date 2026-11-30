"""
evaluation/evaluate.py
Evaluates retrieval accuracy across the benchmark test dataset.
Metrics calculated:
  - Recall@5 (target: >= 85%)
  - Mean Reciprocal Rank (MRR)
  - Refusal Accuracy for off-topic negative questions (target: >= 95%)
"""

import sys
import json
import logging
from pathlib import Path

# Add project root to sys.path
_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from backend.app.services.embedder import embed_query
from backend.app.services.retriever import retrieve_chunks
from backend.app.services.rewriter import detect_language, rewrite_to_english

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("evaluate")


def run_evaluation(dataset_path: Path | None = None) -> dict:
    if dataset_path is None:
        dataset_path = _ROOT / "evaluation" / "dataset.json"

    with open(dataset_path, "r", encoding="utf-8") as f:
        cases = json.load(f)

    logger.info("Running evaluation on %d benchmark test questions...", len(cases))

    positive_cases = [c for c in cases if c.get("type") == "positive"]
    negative_cases = [c for c in cases if c.get("type") == "negative"]

    hits_at_5 = 0
    reciprocal_ranks = []

    for item in positive_cases:
        q = item["question"]
        expected_kw = item["expected_url_keyword"].lower()

        # Handle Roman Urdu query rewriting if detected
        lang = detect_language(q)
        search_q = rewrite_to_english(q) if lang == "roman_urdu" else q

        vec = embed_query(search_q)
        chunks = retrieve_chunks(vec, max_chunks=5, threshold=0.30, query_text=search_q)

        # Check if any chunk URL contains the expected keyword
        found = False
        rr = 0.0
        for rank, chunk in enumerate(chunks, start=1):
            url_lower = (chunk.url or "").lower()
            title_lower = (chunk.title or "").lower()
            if expected_kw in url_lower or expected_kw in title_lower:
                found = True
                rr = 1.0 / rank
                break

        if found:
            hits_at_5 += 1
        reciprocal_ranks.append(rr)

        logger.info(
            "[%s] Q: '%s' | Hits: %s | Top URL: %s",
            "PASS" if found else "FAIL",
            q[:50],
            found,
            chunks[0].url if chunks else "None",
        )

    # Evaluate refusal on negative cases
    refusal_correct = 0
    for item in negative_cases:
        q = item["question"]
        vec = embed_query(q)
        chunks = retrieve_chunks(vec, max_chunks=5, threshold=0.35)
        # Refusal is correct if 0 chunks are returned above threshold
        is_refused = len(chunks) == 0
        if is_refused:
            refusal_correct += 1
        logger.info(
            "[%s] Negative Q: '%s' | Chunks retrieved: %d",
            "PASS" if is_refused else "FAIL",
            q[:50],
            len(chunks),
        )

    recall_5 = (hits_at_5 / len(positive_cases)) * 100 if positive_cases else 0.0
    mrr = sum(reciprocal_ranks) / len(reciprocal_ranks) if reciprocal_ranks else 0.0
    refusal_acc = (refusal_correct / len(negative_cases)) * 100 if negative_cases else 0.0

    print("\n" + "=" * 55)
    print("           FCIT GUIDE RETRIEVAL EVALUATION")
    print("=" * 55)
    print(f"Positive Test Cases: {len(positive_cases)}")
    print(f"Negative Test Cases: {len(negative_cases)}")
    print(f"Recall@5:            {recall_5:.1f}%   (Target: >= 85%)")
    print(f"MRR:                 {mrr:.3f}")
    print(f"Refusal Accuracy:    {refusal_acc:.1f}%  (Target: >= 95%)")
    print("=" * 55 + "\n")

    return {
        "recall_at_5": recall_5,
        "mrr": mrr,
        "refusal_accuracy": refusal_acc,
    }


if __name__ == "__main__":
    run_evaluation()

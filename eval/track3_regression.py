"""Phase 6 — Track 3: End-to-End Regression Suite.

Runs canned fault scenarios with assertions. Run via pytest:
    uv run pytest eval/track3_regression.py -v

Requirements:
    - Qdrant running at localhost:6333 (make qdrant-up)
    - Cohere API key configured in .env

Each test is independent — failures are reported per scenario.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))

from gfta.ocr.cohere_pool import CohereExhaustedError, CohereKeyPool
from gfta.retrieval.pipeline import retrieve
from qdrant_client import QdrantClient

_RATE_LIMIT_WAIT = 75  # seconds — matches pool cooldown window

from scenarios import SCENARIOS, Scenario

# ── Shared singletons (created once per test session) ─────────────────────────

@pytest.fixture(scope="session")
def pool() -> CohereKeyPool:
    return CohereKeyPool()


@pytest.fixture(scope="session")
def qdrant() -> QdrantClient:
    return QdrantClient(host="localhost", port=6333, check_compatibility=False)


# ── Parametrized regression test ──────────────────────────────────────────────

@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s.id for s in SCENARIOS])
def test_retrieval_regression(scenario: Scenario, pool: CohereKeyPool, qdrant: QdrantClient):
    """Verify that the expected node(s) appear in top-5 for each canned scenario."""
    for attempt in range(2):
        try:
            result = retrieve(
                scenario.query,
                pool=pool,
                client=qdrant,
                vendor=scenario.vendor,
                top_k=20,
                rerank_top_n=5,
            )
            break
        except CohereExhaustedError as e:
            if attempt == 0:
                print(f"\n  [rate-limited] waiting {_RATE_LIMIT_WAIT}s then retrying...")
                time.sleep(_RATE_LIMIT_WAIT)
            else:
                pytest.skip(f"Cohere rate-limited after retry (transient): {e}")

    top_ids = {r.node.node_id for r in result.top_nodes}
    top_list = [r.node.node_id for r in result.top_nodes]
    top_score = result.top_nodes[0].rerank_score if result.top_nodes else 0.0

    # At least one expected node must appear in top-5
    hits = set(scenario.expect_in_top5) & top_ids
    assert hits, (
        f"[{scenario.id}] None of the expected nodes found in top-5.\n"
        f"  Expected one of: {scenario.expect_in_top5}\n"
        f"  Got: {top_list}\n"
        f"  Query: {scenario.query!r}"
    )

    # No forbidden node should appear
    banned_hits = set(scenario.expect_not_in_top5) & top_ids
    assert not banned_hits, (
        f"[{scenario.id}] Forbidden node(s) appeared in top-5: {banned_hits}\n"
        f"  Got: {top_list}"
    )

    # Sanity: top rerank score should be above threshold
    assert top_score is None or top_score >= scenario.min_rerank_score, (
        f"[{scenario.id}] Top rerank score {top_score:.3f} below threshold "
        f"{scenario.min_rerank_score}\n"
        f"  Query: {scenario.query!r}"
    )

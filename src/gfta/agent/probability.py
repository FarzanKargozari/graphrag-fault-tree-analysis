"""Probability helpers for the Phase 5 agent.

Two pure functions — no LangGraph or Cohere dependency.
"""
from __future__ import annotations

from gfta.retrieval.schemas import RetrievedNode

_MODE_B_SCORE_THRESHOLD = 0.85
_MODE_B_GAP_THRESHOLD = 0.20


def normalize_probs(options: list[dict]) -> list[dict]:
    """Normalize the 'probability' field so siblings sum to 1.0.

    If all probabilities are zero (shouldn't happen, but defensive), assign
    uniform probability across siblings.
    """
    total = sum(o["probability"] for o in options)
    if not options:
        return options
    if total <= 0.0:
        uniform = round(1.0 / len(options), 4)
        return [{**o, "probability": uniform} for o in options]
    return [{**o, "probability": round(o["probability"] / total, 4)} for o in options]


def detect_mode(top_nodes: list[RetrievedNode]) -> tuple[str, float]:
    """Return ("A"|"B", top_confidence).

    Mode B activates only when:
      - top rerank_score >= 0.85, AND
      - gap between top and second >= 0.20

    This is the rare fast-path. Mode A (interactive tree) is the default.
    """
    if not top_nodes:
        return "A", 0.0

    top = top_nodes[0]
    top_score = top.rerank_score if top.rerank_score is not None else top.ann_score

    if len(top_nodes) == 1:
        mode = "B" if top_score >= _MODE_B_SCORE_THRESHOLD else "A"
        return mode, float(top_score)

    second = top_nodes[1]
    second_score = second.rerank_score if second.rerank_score is not None else second.ann_score
    gap = top_score - second_score

    if top_score >= _MODE_B_SCORE_THRESHOLD and gap >= _MODE_B_GAP_THRESHOLD:
        return "B", float(top_score)

    return "A", float(top_score)

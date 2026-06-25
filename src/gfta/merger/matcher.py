"""
Semantic scoring, filtering, and equivalence class building.

Pipeline:
  1. For each cosine-similar pair, compute a combined_score using
     symptom and keyword Jaccard overlap from the loaded FaultNodes.
  2. Filter by combined_score threshold.
  3. Union-find to cluster transitively equivalent nodes.
  4. Each cluster resolves to a canonical node (highest confidence,
     ties broken by most evidence spans).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gfta.schemas.node import FaultNode
    from gfta.merger.similarity import SimilarPair

log = logging.getLogger(__name__)

# Combined score = weighted sum of cosine sim + symptom Jaccard + keyword Jaccard
_W_COSINE = 0.70
_W_SYMPTOM = 0.15
_W_KEYWORD = 0.15

DEFAULT_COMBINED_THRESHOLD = 0.40


@dataclass
class ScoredPair:
    node_id_a: str
    node_id_b: str
    cosine_sim: float
    symptom_jaccard: float
    keyword_jaccard: float
    combined_score: float


@dataclass
class EquivalenceClass:
    canonical_id: str               # node with highest confidence (most evidence as tiebreak)
    member_ids: list[str]           # all node_ids in this cluster (including canonical)
    combined_scores: dict[str, float] = field(default_factory=dict)  # node_id → score


def _jaccard(a: list[str], b: list[str]) -> float:
    sa = {x.lower() for x in a}
    sb = {x.lower() for x in b}
    union = sa | sb
    return len(sa & sb) / len(union) if union else 0.0


def _pair_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a < b else (b, a)


def score_pairs(
    raw_pairs: list["SimilarPair"],
    nodes_by_id: dict[str, "FaultNode"],
    combined_threshold: float = DEFAULT_COMBINED_THRESHOLD,
) -> list[ScoredPair]:
    """Enrich raw cosine pairs with semantic features; filter by combined_threshold."""
    scored: list[ScoredPair] = []
    for pair in raw_pairs:
        na = nodes_by_id.get(pair.node_id_a)
        nb = nodes_by_id.get(pair.node_id_b)
        if not na or not nb:
            continue
        sym_j = _jaccard(na.symptoms, nb.symptoms)
        kw_j = _jaccard(na.keywords, nb.keywords)
        combined = _W_COSINE * pair.cosine_sim + _W_SYMPTOM * sym_j + _W_KEYWORD * kw_j
        if combined >= combined_threshold:
            scored.append(ScoredPair(
                node_id_a=pair.node_id_a,
                node_id_b=pair.node_id_b,
                cosine_sim=pair.cosine_sim,
                symptom_jaccard=sym_j,
                keyword_jaccard=kw_j,
                combined_score=combined,
            ))
    log.info(
        "%d/%d pairs pass combined_threshold=%.2f",
        len(scored), len(raw_pairs), combined_threshold,
    )
    return scored


class _UnionFind:
    def __init__(self) -> None:
        self._parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self._parent.setdefault(x, x)
        if self._parent[x] != x:
            self._parent[x] = self.find(self._parent[x])
        return self._parent[x]

    def union(self, x: str, y: str) -> None:
        rx, ry = self.find(x), self.find(y)
        if rx != ry:
            self._parent[ry] = rx

    def clusters(self) -> list[list[str]]:
        groups: dict[str, list[str]] = {}
        for x in self._parent:
            root = self.find(x)
            groups.setdefault(root, []).append(x)
        return [m for m in groups.values() if len(m) > 1]


def build_equivalence_classes(
    scored_pairs: list[ScoredPair],
    nodes_by_id: dict[str, "FaultNode"],
) -> list[EquivalenceClass]:
    """
    Group transitively equivalent nodes via union-find.
    Only returns clusters with >= 2 members (cross-manual matches).
    """
    uf = _UnionFind()
    best_score: dict[tuple[str, str], float] = {}

    for sp in scored_pairs:
        uf.union(sp.node_id_a, sp.node_id_b)
        key = _pair_key(sp.node_id_a, sp.node_id_b)
        best_score[key] = max(best_score.get(key, 0.0), sp.combined_score)

    classes: list[EquivalenceClass] = []
    for members in uf.clusters():
        def _rank(nid: str) -> tuple[float, int]:
            n = nodes_by_id.get(nid)
            return (n.confidence, len(n.evidence)) if n else (0.0, 0)

        canonical = max(members, key=_rank)
        score_map = {
            m: best_score.get(_pair_key(canonical, m), 0.0)
            for m in members
        }
        classes.append(EquivalenceClass(
            canonical_id=canonical,
            member_ids=sorted(members),
            combined_scores=score_map,
        ))

    log.info("Formed %d equivalence classes from %d pairs", len(classes), len(scored_pairs))
    return classes

"""Output types for the Phase 4 retrieval pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from gfta.schemas.node import FaultNode, Specificity


@dataclass
class SearchHit:
    """Raw ANN result from Qdrant before reranking."""
    node_id: str
    payload: dict
    ann_score: float


@dataclass
class RetrievedNode:
    """Final ranked node after ANN + rerank."""
    node: FaultNode
    ann_score: float
    rerank_score: Optional[float]   # None if reranker was skipped
    final_rank: int


@dataclass
class ExpandedContext:
    """A matched node with its direct sub-tree pre-fetched."""
    root: RetrievedNode
    children: list[FaultNode] = field(default_factory=list)   # direct SUB_PROBLEM children
    solutions: list[FaultNode] = field(default_factory=list)  # direct SOLUTION_LEAF children
    related: list[FaultNode] = field(default_factory=list)    # cross-manual related_ids


@dataclass
class RetrievalResult:
    query: str
    specificity: Specificity
    top_nodes: list[RetrievedNode]
    expanded: list[ExpandedContext]
    elapsed_ms: float
    ann_top_k: int
    rerank_top_n: int

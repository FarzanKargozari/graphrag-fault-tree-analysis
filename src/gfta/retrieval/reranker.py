"""Cohere reranker: re-score ANN shortlist → ranked list[RetrievedNode]."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from gfta.ocr.cohere_pool import CohereKeyPool
from gfta.retrieval.schemas import RetrievedNode, SearchHit

if TYPE_CHECKING:
    from gfta.schemas.node import FaultNode

log = logging.getLogger(__name__)

# rerank-v4.0-pro: highest accuracy. Use rerank-v4.0-fast for lower latency.
_RERANK_MODEL = "rerank-v4.0-pro"


def _node_to_rerank_doc(node: "FaultNode") -> str:
    """Embedding doc plus extra evidence snippets for richer reranking signal."""
    parts = [node.to_embedding_doc()]
    for ev in node.evidence[1:3]:
        if ev.text_snippet:
            parts.append(ev.text_snippet[:150])
    return "\n".join(parts)


def rerank(
    query: str,
    hits: list[SearchHit],
    nodes_by_id: dict[str, "FaultNode"],
    pool: CohereKeyPool,
    *,
    top_n: int = 5,
    model: str = _RERANK_MODEL,
) -> list[RetrievedNode]:
    """Re-rank ANN hits with Cohere Rerank. Returns up to top_n RetrievedNode objects."""
    if not hits:
        return []

    docs: list[str] = []
    for hit in hits:
        node = nodes_by_id.get(hit.node_id)
        docs.append(
            _node_to_rerank_doc(node) if node else f"Title: {hit.payload.get('title', '')}"
        )

    log.info("Reranking %d candidates → top %d  [%s]", len(hits), top_n, model)
    results = pool.rerank(query=query, documents=docs, top_n=top_n, model=model)

    out: list[RetrievedNode] = []
    for rank, r in enumerate(results, start=1):
        hit = hits[r.index]
        node = nodes_by_id.get(hit.node_id)
        if node is None:
            continue
        out.append(RetrievedNode(
            node=node,
            ann_score=hit.ann_score,
            rerank_score=r.relevance_score,
            final_rank=rank,
        ))
    return out

"""Raw retrieval inspector — wraps the Phase 4 ``retrieve()`` pipeline."""
from __future__ import annotations

from gfta.dashboard import deps
from gfta.memory import recall, remember
from gfta.retrieval.pipeline import retrieve
from gfta.schemas.node import FaultNode


def _node_brief(n: FaultNode) -> dict:
    return {
        "node_id": n.node_id,
        "title": n.title,
        "node_type": n.node_type.value,
        "vendor": n.machine_context.vendor,
        "machine": n.machine_context.machine,
        "description": n.description,
        "prior_probability": n.prior_probability,
        "depth": n.depth,
        "n_evidence": len(n.evidence),
    }


def run_retrieval(
    query: str,
    vendor: str | None = None,
    top_k: int = 40,
    rerank_top_n: int = 5,
    hyde: bool = False,
) -> dict:
    mems = recall(query, deps.MEM0_USER_ID)
    aug_query = (
        query
        if not mems
        else f"{query}\n\n[Relevant context: " + "; ".join(m["memory"] for m in mems[:3]) + "]"
    )

    result = retrieve(
        aug_query,
        pool=deps.get_pool(),
        client=deps.get_qdrant(),
        vendor=vendor,
        top_k=top_k,
        rerank_top_n=rerank_top_n,
        hyde=hyde,
    )

    remember(
        [{"role": "user", "content": query}],
        deps.MEM0_USER_ID,
        metadata={"mode": "retrieve"},
    )

    top_nodes = []
    for rn in result.top_nodes:
        top_nodes.append({
            **_node_brief(rn.node),
            "ann_score": rn.ann_score,
            "rerank_score": rn.rerank_score,
            "final_rank": rn.final_rank,
        })

    expanded = []
    for ec in result.expanded:
        expanded.append({
            "root": _node_brief(ec.root.node),
            "children": [_node_brief(c) for c in ec.children],
            "solutions": [_node_brief(c) for c in ec.solutions],
            "related": [_node_brief(c) for c in ec.related],
        })

    return {
        "query": result.query,
        "specificity": result.specificity.value,
        "elapsed_ms": result.elapsed_ms,
        "ann_top_k": result.ann_top_k,
        "rerank_top_n": result.rerank_top_n,
        "top_nodes": top_nodes,
        "expanded": expanded,
        "recalled": mems,
    }

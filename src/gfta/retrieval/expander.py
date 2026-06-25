"""Node sub-tree expander: matched node → children + solutions + cross-manual related."""
from __future__ import annotations

from typing import TYPE_CHECKING

from gfta.retrieval.schemas import ExpandedContext, RetrievedNode

if TYPE_CHECKING:
    from gfta.schemas.node import FaultNode


def expand(
    ranked: list[RetrievedNode],
    nodes_by_id: dict[str, "FaultNode"],
) -> list[ExpandedContext]:
    """For each ranked node, attach its direct children, solutions, and related nodes."""
    out: list[ExpandedContext] = []
    for r in ranked:
        node = r.node
        children = [nodes_by_id[c] for c in node.children_ids if c in nodes_by_id]
        solutions = [nodes_by_id[s] for s in node.solution_ids if s in nodes_by_id]
        related = [nodes_by_id[rel] for rel in node.related_ids if rel in nodes_by_id]
        out.append(ExpandedContext(root=r, children=children, solutions=solutions, related=related))
    return out

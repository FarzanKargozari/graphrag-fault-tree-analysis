"""
Build the unified FaultGraph from per-manual graphs + equivalence classes.

Strategy (non-destructive topology):
  - Keep all 418 nodes in their per-manual topologies.
  - For each equivalence class, enrich every cluster member:
      * evidence spans from all cluster members are merged into each member
      * related_ids are extended with cross-manual sibling node_ids
  - The result is a single FaultGraph containing all 5 manuals' nodes,
    with cross-manual provenance links on equivalent faults.
  - Validates with FaultGraph schema (leaf_leak hard-gate must pass).
"""
from __future__ import annotations

import logging
from pathlib import Path

from gfta.merger.matcher import EquivalenceClass
from gfta.schemas.node import EvidenceSpan, FaultGraph, FaultNode

log = logging.getLogger(__name__)

_FAULT_GRAPHS_DIR = (
    Path(__file__).resolve().parents[3] / "data" / "processed" / "fault_graphs"
)


def load_all_graphs() -> dict[str, FaultGraph]:
    """Load all per-manual FaultGraph JSONs from the fault_graphs directory."""
    graphs: dict[str, FaultGraph] = {}
    for path in sorted(_FAULT_GRAPHS_DIR.glob("*.json")):
        g = FaultGraph.model_validate_json(path.read_text())
        graphs[path.stem] = g
        log.info("Loaded %d nodes from %s", len(g.nodes), path.stem)
    if not graphs:
        raise RuntimeError(f"No fault graphs found in {_FAULT_GRAPHS_DIR}")
    return graphs


def _merged_evidence(
    cluster_ids: list[str],
    nodes_by_id: dict[str, FaultNode],
) -> list[EvidenceSpan]:
    """Collect and deduplicate evidence from all cluster members."""
    seen: set[tuple[str, int]] = set()
    result: list[EvidenceSpan] = []
    for nid in cluster_ids:
        n = nodes_by_id.get(nid)
        if not n:
            continue
        for ev in n.evidence:
            key = (ev.source_document_id, ev.page)
            if key not in seen:
                seen.add(key)
                result.append(ev)
    return result


def build_unified_graph(
    graphs: dict[str, FaultGraph],
    equivalence_classes: list[EquivalenceClass],
) -> tuple[FaultGraph, int]:
    """
    Merge all per-manual graphs into a single FaultGraph.

    Returns (unified_graph, n_nodes_enriched).
    Equivalent clusters get merged evidence + cross-manual related_ids.
    Topology (parent/children/solution links) is unchanged.
    """
    # Deep-copy all nodes so we don't mutate the source graphs
    all_nodes: list[FaultNode] = [
        n.model_copy(deep=True)
        for g in graphs.values()
        for n in g.nodes
    ]
    nodes_by_id: dict[str, FaultNode] = {n.node_id: n for n in all_nodes}
    log.info("Total nodes before enrichment: %d", len(all_nodes))

    enriched: set[str] = set()

    for ec in equivalence_classes:
        merged_ev = _merged_evidence(ec.member_ids, nodes_by_id)

        for nid in ec.member_ids:
            n = nodes_by_id.get(nid)
            if not n:
                continue

            # Enrich evidence with cross-manual spans
            n.evidence = merged_ev

            # Add cross-manual related_ids (preserve existing, no self-ref, dedup)
            existing = set(n.related_ids)
            additions = [
                m for m in ec.member_ids
                if m != nid and m not in existing
            ]
            if additions:
                n.related_ids = n.related_ids + additions

            enriched.add(nid)

    log.info(
        "Enriched %d nodes across %d equivalence classes",
        len(enriched), len(equivalence_classes),
    )

    # FaultGraph validator checks all related_ids exist in the graph — they do
    # because the unified graph contains every node from every manual.
    unified = FaultGraph(nodes=all_nodes)
    return unified, len(enriched)

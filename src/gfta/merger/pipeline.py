"""
Phase 3.5 orchestrator: cross-manual graph merger.

Steps:
  1. Load all 5 per-manual FaultGraph JSONs
  2. Fetch all 418 vectors from Qdrant
  3. Compute cross-manual cosine similarities (numpy in-memory)
  4. Score candidate pairs with symptom/keyword Jaccard
  5. Union-find clustering → equivalence classes
  6. Build unified FaultGraph (enriched evidence + related_ids)
  7. Validate (leaf-leak hard gate)
  8. Write data/processed/unified_fault_graph.json
  9. Write data/processed/merge_map.json
  10. Update Qdrant payloads: add related_node_ids field to merged nodes
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from qdrant_client import QdrantClient

from gfta.indexing.collection import COLLECTION_NAME
from gfta.indexing.indexer import node_point_id
from gfta.merger.matcher import (
    DEFAULT_COMBINED_THRESHOLD,
    EquivalenceClass,
    build_equivalence_classes,
    score_pairs,
)
from gfta.merger.merger import build_unified_graph, load_all_graphs
from gfta.merger.similarity import (
    compute_cross_manual_similarities,
    fetch_all_vectors,
)

log = logging.getLogger(__name__)

_PROCESSED_DIR = Path(__file__).resolve().parents[3] / "data" / "processed"
_UNIFIED_PATH = _PROCESSED_DIR / "unified_fault_graph.json"
_MERGE_MAP_PATH = _PROCESSED_DIR / "merge_map.json"

DEFAULT_COSINE_THRESHOLD = 0.48


def run_merger(
    client: QdrantClient,
    cosine_threshold: float = DEFAULT_COSINE_THRESHOLD,
    combined_threshold: float = DEFAULT_COMBINED_THRESHOLD,
    dry_run: bool = False,
) -> dict:
    """
    Run the full Phase 3.5 cross-manual graph merger.
    Returns a summary dict with counts and pass/fail status.
    """
    log.info("=== Phase 3.5: Cross-Manual Graph Merger ===")
    log.info(
        "Thresholds — cosine: %.2f  combined: %.2f",
        cosine_threshold, combined_threshold,
    )

    # Step 1: load all per-manual graphs
    graphs = load_all_graphs()
    all_nodes_by_id = {
        n.node_id: n
        for g in graphs.values()
        for n in g.nodes
    }
    log.info("Loaded %d total nodes from %d manuals", len(all_nodes_by_id), len(graphs))

    # Step 2: fetch vectors from Qdrant
    records = fetch_all_vectors(client, collection=COLLECTION_NAME)
    if not records:
        raise RuntimeError(
            "No vectors found in Qdrant — run `make index-all` first"
        )

    # Step 3: cross-manual cosine similarity
    raw_pairs = compute_cross_manual_similarities(records, threshold=cosine_threshold)

    # Step 4: semantic scoring + filter
    scored_pairs = score_pairs(raw_pairs, all_nodes_by_id, combined_threshold)

    # Step 5: equivalence classes
    eq_classes = build_equivalence_classes(scored_pairs, all_nodes_by_id)

    # Step 6: build unified graph
    unified_graph, n_enriched = build_unified_graph(graphs, eq_classes)

    # Step 7: validate
    check = unified_graph.leaf_leak_check()
    if not check["passes_hard_gate"]:
        raise RuntimeError(
            f"Unified graph failed leaf-leak hard gate: "
            f"{check['leaky_leaves']} leaky leaves"
        )
    log.info("Leaf-leak hard gate PASSED: %s", check)

    summary = unified_graph.summary()

    # Steps 8-10: persist (unless dry-run)
    if not dry_run:
        _UNIFIED_PATH.write_text(unified_graph.model_dump_json(indent=2))
        log.info("Wrote unified graph → %s", _UNIFIED_PATH)

        merge_map = _build_merge_map(
            eq_classes,
            all_nodes_by_id,
            cosine_threshold,
            combined_threshold,
            summary,
        )
        _MERGE_MAP_PATH.write_text(json.dumps(merge_map, indent=2))
        log.info("Wrote merge map → %s", _MERGE_MAP_PATH)

        _update_qdrant_payloads(client, eq_classes)
    else:
        log.info("[DRY RUN] Skipping file writes and Qdrant updates")

    return {
        "total_nodes": summary["total_nodes"],
        "raw_pairs_found": len(raw_pairs),
        "scored_pairs": len(scored_pairs),
        "equivalence_classes": len(eq_classes),
        "nodes_enriched": n_enriched,
        "leaf_leak_passes": check["passes_hard_gate"],
        "dry_run": dry_run,
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_merge_map(
    eq_classes: list[EquivalenceClass],
    nodes_by_id: dict,
    cosine_threshold: float,
    combined_threshold: float,
    summary: dict,
) -> dict:
    classes_out = []
    for ec in eq_classes:
        members_detail = []
        for nid in ec.member_ids:
            n = nodes_by_id.get(nid)
            if n:
                members_detail.append({
                    "node_id": nid,
                    "title": n.title,
                    "source_document_id": n.source_document_id,
                    "node_type": n.node_type.value,
                    "confidence": n.confidence,
                    "n_evidence": len(n.evidence),
                    "combined_score": round(ec.combined_scores.get(nid, 0.0), 4),
                })
        classes_out.append({
            "canonical_id": ec.canonical_id,
            "member_ids": ec.member_ids,
            "members": members_detail,
        })

    return {
        "version": "3.5",
        "generated_at": datetime.now(tz=timezone.utc).isoformat(),
        "thresholds": {
            "cosine_sim": cosine_threshold,
            "combined_score": combined_threshold,
        },
        "summary": {
            "total_nodes": summary["total_nodes"],
            "equivalence_classes": len(eq_classes),
            "nodes_enriched": sum(len(ec.member_ids) for ec in eq_classes),
        },
        "equivalence_classes": classes_out,
    }


def _update_qdrant_payloads(
    client: QdrantClient,
    eq_classes: list[EquivalenceClass],
) -> None:
    """Add related_node_ids payload field to Qdrant points for all merged nodes."""
    updated = 0
    for ec in eq_classes:
        for nid in ec.member_ids:
            others = [m for m in ec.member_ids if m != nid]
            if not others:
                continue
            client.set_payload(
                collection_name=COLLECTION_NAME,
                payload={"related_node_ids": others},
                points=[node_point_id(nid)],
            )
            updated += 1
    log.info("Updated related_node_ids in Qdrant for %d nodes", updated)

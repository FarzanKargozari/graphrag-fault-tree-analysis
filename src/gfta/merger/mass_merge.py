"""CLI: Phase 3.5 cross-manual graph merger.

Usage:
    uv run python -m gfta.merger.mass_merge
    uv run python -m gfta.merger.mass_merge --dry-run
    uv run python -m gfta.merger.mass_merge --cosine-threshold 0.90 --combined-threshold 0.85
"""
from __future__ import annotations

import argparse
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> None:
    ap = argparse.ArgumentParser(description="Phase 3.5: Cross-manual graph merger")
    ap.add_argument(
        "--cosine-threshold", type=float, default=0.48,
        help="Cosine similarity threshold for candidate pairs (default: 0.48)",
    )
    ap.add_argument(
        "--combined-threshold", type=float, default=0.40,
        help="Combined score threshold (cosine + semantic Jaccard) (default: 0.40)",
    )
    ap.add_argument("--qdrant-host", default="localhost")
    ap.add_argument("--qdrant-port", type=int, default=6333)
    ap.add_argument(
        "--dry-run", action="store_true",
        help="Find and score pairs but skip writing output files and Qdrant updates",
    )
    args = ap.parse_args()

    from qdrant_client import QdrantClient
    from gfta.merger.pipeline import run_merger

    client = QdrantClient(host=args.qdrant_host, port=args.qdrant_port)

    try:
        result = run_merger(
            client=client,
            cosine_threshold=args.cosine_threshold,
            combined_threshold=args.combined_threshold,
            dry_run=args.dry_run,
        )
    except Exception as e:
        log.error("Merger failed: %s", e, exc_info=True)
        sys.exit(1)

    tag = "[DRY RUN] " if result["dry_run"] else ""
    print(f"\n{tag}=== Phase 3.5 Complete ===")
    print(f"  Total nodes:         {result['total_nodes']}")
    print(f"  Cross-manual pairs:  {result['raw_pairs_found']} found  →  "
          f"{result['scored_pairs']} pass scoring")
    print(f"  Equivalence classes: {result['equivalence_classes']}")
    print(f"  Nodes enriched:      {result['nodes_enriched']}")
    print(f"  Leaf-leak gate:      {'PASS' if result['leaf_leak_passes'] else 'FAIL'}")
    if not result["dry_run"]:
        print("  Outputs:")
        print("    data/processed/unified_fault_graph.json")
        print("    data/processed/merge_map.json")
        print("  Qdrant: related_node_ids added to merged nodes")


if __name__ == "__main__":
    main()

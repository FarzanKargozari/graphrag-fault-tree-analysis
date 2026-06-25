"""CLI: index fault graphs into Qdrant.

Usage:
    uv run python -m gfta.indexing.mass_index --manual <id>
    uv run python -m gfta.indexing.mass_index --all
    uv run python -m gfta.indexing.mass_index --all --collection custom_name
    uv run python -m gfta.indexing.mass_index --all --dry-run
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

_FAULT_GRAPHS_DIR = Path(__file__).resolve().parents[3] / "data" / "processed" / "fault_graphs"

_ALL_MANUALS = [
    "axiom_ar500_operator_manual",
    "helios_troubleshooting_guide",
    "nova_mill_user_manual",
    "vertex_lathe_operator_manual",
    "orion_press_operator_manual",
]


def _build_client(host: str = "localhost", port: int = 6333):
    from qdrant_client import QdrantClient
    return QdrantClient(host=host, port=port)


def main():
    ap = argparse.ArgumentParser(description="Index FaultGraph nodes into Qdrant")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--manual", metavar="ID", help="Index one manual by ID")
    group.add_argument("--all", action="store_true", help="Index all 5 manuals")
    ap.add_argument("--collection", default=None, help="Qdrant collection name (default: fault_nodes)")
    ap.add_argument("--dry-run", action="store_true", help="Embed but skip Qdrant upsert")
    ap.add_argument("--qdrant-host", default="localhost")
    ap.add_argument("--qdrant-port", type=int, default=6333)
    args = ap.parse_args()

    from gfta.indexing.collection import COLLECTION_NAME
    from gfta.indexing.pipeline import run_indexing
    from gfta.ocr.cohere_pool import CohereKeyPool

    collection_name = args.collection or COLLECTION_NAME
    pool = CohereKeyPool()
    client = _build_client(host=args.qdrant_host, port=args.qdrant_port)

    manuals = [args.manual] if args.manual else _ALL_MANUALS
    all_stats = []

    for manual_id in manuals:
        try:
            stats = run_indexing(
                manual_id=manual_id,
                client=client,
                pool=pool,
                collection_name=collection_name,
                dry_run=args.dry_run,
            )
            all_stats.append(stats)
            tag = "[DRY RUN] " if args.dry_run else ""
            print(f"{tag}✅ {manual_id}: {stats['total']} nodes, {stats['upserted']} upserted")
        except Exception as e:
            log.error("Failed to index %s: %s", manual_id, e)
            print(f"❌ {manual_id}: {e}", file=sys.stderr)
            sys.exit(1)

    total_nodes = sum(s["total"] for s in all_stats)
    total_upserted = sum(s["upserted"] for s in all_stats)
    print(f"\nSummary: {total_nodes} nodes across {len(manuals)} manuals, {total_upserted} upserted")

    if not args.dry_run:
        info = client.get_collection(collection_name)
        print(f"Qdrant collection '{collection_name}': {info.points_count} total points")


if __name__ == "__main__":
    main()

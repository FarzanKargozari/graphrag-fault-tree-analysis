"""Per-manual indexing orchestration: load → embed → upsert."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from qdrant_client import QdrantClient

from gfta.indexing.collection import COLLECTION_NAME, ensure_collection
from gfta.indexing.embedder import embed_nodes
from gfta.indexing.indexer import index_nodes
from gfta.ocr.cohere_pool import CohereKeyPool
from gfta.schemas.node import FaultGraph

log = logging.getLogger(__name__)

_FAULT_GRAPHS_DIR = Path(__file__).resolve().parents[3] / "data" / "processed" / "fault_graphs"


def run_indexing(
    manual_id: str,
    client: QdrantClient,
    pool: CohereKeyPool,
    collection_name: str = COLLECTION_NAME,
    dry_run: bool = False,
) -> dict:
    """Index one manual's FaultGraph into Qdrant.

    Returns stats: {manual_id, total, upserted}.
    """
    graph_path = _FAULT_GRAPHS_DIR / f"{manual_id}.json"
    if not graph_path.exists():
        raise FileNotFoundError(f"Fault graph not found: {graph_path}")

    log.info("[%s] Loading fault graph from %s", manual_id, graph_path)
    graph = FaultGraph.model_validate(json.loads(graph_path.read_text()))
    nodes = graph.nodes
    log.info("[%s] %d nodes loaded", manual_id, len(nodes))

    log.info("[%s] Embedding %d nodes...", manual_id, len(nodes))
    vectors = embed_nodes(nodes, pool)

    if dry_run:
        log.info("[%s] dry-run: skipping Qdrant upsert", manual_id)
        return {"manual_id": manual_id, "total": len(nodes), "upserted": 0, "dry_run": True}

    ensure_collection(client, collection_name)
    upserted = index_nodes(nodes, vectors, client, collection_name)
    log.info("[%s] Done — %d points upserted", manual_id, upserted)
    return {"manual_id": manual_id, "total": len(nodes), "upserted": upserted, "dry_run": False}

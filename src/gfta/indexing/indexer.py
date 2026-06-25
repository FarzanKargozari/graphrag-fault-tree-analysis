"""Upsert FaultNode embeddings into Qdrant."""
from __future__ import annotations

import logging
import uuid
from typing import TYPE_CHECKING

from qdrant_client import QdrantClient
from qdrant_client.http.models import PointStruct

if TYPE_CHECKING:
    from gfta.schemas.node import FaultNode

log = logging.getLogger(__name__)

_UPSERT_BATCH_SIZE = 256

# Stable namespace for deterministic UUID generation from node_id strings
_UUID_NS = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")  # uuid.NAMESPACE_DNS


def node_point_id(node_id: str) -> str:
    """Deterministic UUID string for a node_id — enables idempotent upserts."""
    return str(uuid.uuid5(_UUID_NS, node_id))


def index_nodes(
    nodes: list["FaultNode"],
    vectors: list[list[float]],
    client: QdrantClient,
    collection_name: str,
) -> int:
    """Upsert nodes+vectors into Qdrant. Returns number of points upserted."""
    assert len(nodes) == len(vectors), "nodes and vectors must have equal length"

    points = [
        PointStruct(
            id=node_point_id(node.node_id),
            vector=vector,
            payload=node.to_qdrant_payload(),
        )
        for node, vector in zip(nodes, vectors)
    ]

    total = 0
    for batch_start in range(0, len(points), _UPSERT_BATCH_SIZE):
        batch = points[batch_start : batch_start + _UPSERT_BATCH_SIZE]
        client.upsert(collection_name=collection_name, points=batch)
        total += len(batch)
        log.info(
            "Upserted %d–%d / %d points into '%s'",
            batch_start + 1,
            batch_start + len(batch),
            len(points),
            collection_name,
        )

    return total
